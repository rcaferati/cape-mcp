"""Authenticated loopback binding. One length-delimited POST per connection, JSON replies only."""
import asyncio
import hmac
from http import HTTPStatus
import re
import secrets
import signal
from time import monotonic

from .rpc import Channel, Fault, LEGACY, PREFIX, REQUEST, _header_name, decode

HEADER_LIMIT = 16 * 1024
IO_SECONDS = 5
MAX_CONNECTIONS = 16
MAX_SESSIONS = 16
IDLE_SECONDS = 300


class Reject(Exception):
    def __init__(self, status):
        self.status = status


def _headers(raw):
    lines = raw[:-4].split(b"\r\n")
    match = re.fullmatch(rb"([A-Z]+) ([!-~]+) HTTP/1\.1", lines[0])
    if not match:
        raise Reject(400)
    headers = {}
    for line in lines[1:]:
        if not re.fullmatch(rb"[A-Za-z0-9!#$%&'*+.^_`|~-]+:[\t -~]*", line):
            raise Reject(400)
        name, value = line.decode("ascii").split(":", 1)
        name = name.lower()
        if name in headers:
            raise Reject(400)
        headers[name] = value.strip()
    return *match.groups(), headers


def _admit(headers, authority, token):
    if (headers.get("host") != authority or
            ("origin" in headers and headers["origin"] != "http://" + authority)):
        raise Reject(403)
    if not hmac.compare_digest(headers.get("authorization", ""), "Bearer " + token):
        raise Reject(401)
    if any(k in headers for k in ("transfer-encoding", "content-encoding", "expect", "upgrade")):
        raise Reject(400)
    raw = headers.get("content-length", "0")
    if not re.fullmatch(r"[0-9]{1,12}", raw):
        raise Reject(400)
    length = int(raw)
    if length > REQUEST:
        raise Reject(413)
    return length


async def _watch(job, reader):
    # Each POST owns its response. A disconnected peer cannot receive a late result.
    closed = asyncio.create_task(reader.read(1))
    try:
        done, _ = await asyncio.wait((job, closed), return_when=asyncio.FIRST_COMPLETED)
        if closed in done or job.cancelled():
            return None
        return job.result()
    finally:
        closed.cancel()
        if not job.done() and not job.cancelling():
            job.cancel()
        await asyncio.gather(closed, job, return_exceptions=True)


class Binding:
    def __init__(self, pool, token):
        self.pool = pool
        self.token = token
        self.sessions = {}
        self.connections = set()

    def _legacy(self, key):
        now = monotonic()
        for sid, (t, channel) in list(self.sessions.items()):
            if now - t > IDLE_SECONDS and not channel.pending:
                del self.sessions[sid]
        if key is None:
            return Channel()
        if key not in self.sessions:
            raise Reject(404)
        channel = self.sessions[key][1]
        self.sessions[key] = now, channel
        return channel

    async def dispatch(self, headers, raw, reader):
        msg = None
        try:
            msg = decode(raw)
            sid = headers.get("mcp-session-id")
            params = msg.get("params")
            meta = params.get("_meta") if isinstance(params, dict) else None
            metadata = isinstance(meta, dict) and PREFIX + "protocolVersion" in meta
            version = headers.get("mcp-protocol-version")
            if metadata and version != meta[PREFIX + "protocolVersion"]:
                raise Fault(-32020, "Match the protocol header to the request metadata.")
            channel = self._legacy(sid)
            method = msg["method"]
            if "mcp-method" in headers and headers["mcp-method"] != method:
                raise Fault(-32020, "Match the MCP method header to the request.")
            if "mcp-name" in headers and (method != "tools/call" or not isinstance(params, dict)
                    or _header_name(headers["mcp-name"]) != params.get("name")):
                raise Fault(-32020, "Match the MCP name header to the request.")
            if method == "initialize" and version not in (None, LEGACY):
                raise Fault(-32602, "Use a legacy initialization or a self-contained request.")
            if sid is not None:
                if version != LEGACY or metadata:
                    raise Fault(-32602, "Use the negotiated legacy version for this session.")
            elif method == "initialize" and len(self.sessions) >= MAX_SESSIONS:
                raise Reject(503)
            elif method != "initialize" and version == LEGACY and not metadata:
                raise Fault(-32600, "Supply the session ID from initialization.")
            reply = channel.begin(msg, headers)
            if reply is None:
                return 202, b"", None
            if method == "initialize":
                key = secrets.token_urlsafe(32)
                self.sessions[key] = monotonic(), channel
                return 200, reply, key
            if isinstance(reply, tuple):
                reply = await _watch(self.pool.start(channel, reply), reader)
                if reply is None:
                    return None
            return 200, reply, None
        except Fault as exc:
            if msg is not None and "id" not in msg:
                return exc.status, b"", None
            return exc.status, exc.encode(msg.get("id") if msg else None), None

    async def handle(self, reader, writer):
        async with asyncio.timeout(IO_SECONDS):
            head = await reader.readuntil(b"\r\n\r\n")
            if len(head) > HEADER_LIMIT:
                raise Reject(431)
            method, path, headers = _headers(head)
            host, port = writer.get_extra_info("sockname")
            size = _admit(headers, f"{host}:{port}", self.token)
            if path != b"/mcp":
                raise Reject(404)
            if method == b"DELETE":
                sid = headers.get("mcp-session-id")
                if not sid or size or headers.get("mcp-protocol-version") != LEGACY:
                    raise Reject(400)
                channel = self._legacy(sid)
                del self.sessions[sid]
                for job in channel.pending.values():
                    if not job.cancelling():
                        job.cancel()
                return 204, b"", None
            if method != b"POST":
                raise Reject(405)
            if "content-length" not in headers:
                raise Reject(411)
            if not re.fullmatch(r'application/json(?:\s*;\s*charset\s*=\s*(?:utf-8|"utf-8"))?',
                                headers.get("content-type", ""), re.I):
                raise Reject(415)
            accepts = {part.strip().lower() for part in headers.get("accept", "").split(",")}
            if not {"application/json", "text/event-stream"} <= accepts:
                raise Reject(406)
            raw = await reader.readexactly(size)
        return await self.dispatch(headers, raw, reader)

    def accept(self, reader, writer):
        if len(self.connections) >= MAX_CONNECTIONS:
            writer.close()
            return
        task = asyncio.create_task(self.connection(reader, writer))
        self.connections.add(task)
        task.add_done_callback(self.connections.discard)

    async def connection(self, reader, writer):
        try:
            try:
                result = await self.handle(reader, writer)
                if result is None:
                    return
                status, payload, new_key = result
            except Reject as exc:
                status, payload, new_key = exc.status, b"", None
            except asyncio.LimitOverrunError:
                status, payload, new_key = 431, b"", None
            except TimeoutError:
                status, payload, new_key = 408, b"", None
            except asyncio.IncompleteReadError:
                status, payload, new_key = 400, b"", None
            except Exception:
                # Never expose a parser exception, token, URL or request to diagnostics.
                status, payload, new_key = 500, b"", None
            lines = [f"HTTP/1.1 {status} {HTTPStatus(status).phrase}", "Connection: close",
                     "Cache-Control: no-store", "X-Content-Type-Options: nosniff"]
            if status != 204:
                lines.append(f"Content-Length: {len(payload)}")
            if payload:
                lines.append("Content-Type: application/json")
            if new_key:
                lines.append("MCP-Session-Id: " + new_key)
            if status == 405:
                lines.append("Allow: POST, DELETE")
            if status == 401:
                lines.append('WWW-Authenticate: Bearer realm="cape-loopback"')
            writer.write(("\r\n".join(lines) + "\r\n\r\n").encode("ascii") + payload)
            await asyncio.wait_for(writer.drain(), IO_SECONDS)
        except (ConnectionError, TimeoutError):
            pass
        finally:
            writer.close()


async def serve(pool, token):
    binding = Binding(pool, token)
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    server = await asyncio.start_server(binding.accept, "127.0.0.1", 0, limit=HEADER_LIMIT, backlog=16)
    try:
        async with server:
            print(f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/mcp", flush=True)
            await stop.wait()
    finally:
        connections = list(binding.connections)
        for task in connections:
            task.cancel()
        await asyncio.gather(*connections, return_exceptions=True)
