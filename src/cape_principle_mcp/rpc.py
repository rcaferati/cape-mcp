"""One bounded JSON-RPC message. Shared by the stdio and loopback bindings."""
import base64
import json
import math
import re

from . import __version__
from .mcp_schemas import TOOLS

REQUEST = 512 * 1024
# Full JSON for text-only and structured consumers. At most one additional
# escape per byte of the compact 65 KiB payload, plus the RPC envelope.
RESPONSE = 200 * 1024
CURRENT = "2026-07-28"
LEGACY = "2025-11-25"
PREFIX = "io.modelcontextprotocol/"
INFO = {"name": "cape-mcp", "version": __version__}
CAPABILITIES = {"tools": {}}
METHODS = {t["name"] for t in TOOLS}


class Fault(Exception):
    """Only fixed, non-sensitive messages may reach the caller."""

    def __init__(self, code, message, status=400, data=None):
        self.status = status
        self.error = dict(code=code, message=message)
        if data is not None:
            self.error["data"] = data

    def encode(self, ident=None):
        return pack(dict(jsonrpc="2.0", id=ident, error=self.error))


class Oversize(Exception):
    pass


def pack(obj):
    # Bound serialization as well as the final frame. Never send a prefix.
    out = bytearray()
    for chunk in json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":")).iterencode(obj):
        out.extend(chunk.encode())
        if len(out) > RESPONSE:
            raise Oversize
    return bytes(out)


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise Fault(-32600, "Remove duplicate object keys.")
        result[k] = v
    return result


def _number(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError
    return value


def _depth(raw):
    depth = 0
    string = escape = False
    for b in raw:
        if escape:
            escape = False
        elif string and b == 92:
            escape = True
        elif b == 34:
            string = not string
        elif not string:
            depth += (b in (123, 91)) - (b in (125, 93))
            if depth > 24:
                raise Fault(-32600, "Use at most 24 levels of JSON nesting.")


def valid_id(value):
    return ((type(value) is int and abs(value) <= 2**53 - 1)
            or (type(value) is str and len(value) <= 128 and value.isprintable()))


def _unicode(value):
    # JSON permits isolated UTF-16 surrogate escapes. The worker channel is UTF-8.
    if type(value) is str:
        value.encode()
    elif type(value) is list:
        for item in value:
            _unicode(item)
    elif type(value) is dict:
        for key, item in value.items():
            key.encode()
            _unicode(item)


def decode(raw):
    if len(raw) > REQUEST:
        raise Fault(-32600, "Request exceeds 512 KiB. Reduce the request or use the direct library.", 413)
    _depth(raw)
    try:
        msg = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                         parse_float=_number, parse_constant=_number)
        if b"\\u" in raw:
            _unicode(msg)
    except (ValueError, RecursionError):
        raise Fault(-32700, "Supply one valid UTF-8 JSON message.") from None
    if (type(msg) is not dict or msg.get("jsonrpc") != "2.0"
            or msg.keys() - {"jsonrpc", "id", "method", "params"}
            or type(msg.get("method")) is not str or not msg["method"]
            or ("id" in msg and not valid_id(msg["id"]))):
        raise Fault(-32600, "Supply a single JSON-RPC 2.0 request or notification.")
    return msg


def success(ident, modern, **result):
    if modern:
        result["resultType"] = "complete"
    return pack(dict(jsonrpc="2.0", id=ident, result=result))


def tool_error(ident, modern, message):
    return success(ident, modern, content=[dict(type="text", text=message)], isError=True)


def _client(info):
    return (type(info) is dict and all(type(info.get(k)) is str for k in ("name", "version")))


def _header_name(value):
    if value.startswith("=?base64?") and value.endswith("?="):
        try:
            return base64.b64decode(value[9:-2], validate=True).decode("utf-8")
        except ValueError:
            return None
    return value


def _metadata(method, params, headers):
    meta = params.get("_meta", {})
    if type(meta) is not dict:
        raise Fault(-32602, "Use an object for request metadata.")
    version = meta.get(PREFIX + "protocolVersion")
    if type(version) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", version):
        raise Fault(-32602, "Declare a protocol version in request metadata.")
    if headers is not None:
        if (headers.get("mcp-protocol-version") != version or headers.get("mcp-method") != method
                or (method == "tools/call" and ("mcp-name" not in headers
                    or _header_name(headers["mcp-name"]) != params.get("name")))):
            raise Fault(-32020, "Match MCP version, method and tool headers to the body.")
    if version != CURRENT:
        raise Fault(-32022, "Unsupported protocol version", data=dict(
            supported=[CURRENT, LEGACY], requested=version))
    if (type(meta.get(PREFIX + "clientCapabilities")) is not dict or
            (PREFIX + "clientInfo" in meta and not _client(meta[PREFIX + "clientInfo"]))):
        raise Fault(-32602, "Declare client capabilities and valid optional client information.")


class Channel:
    """Per-process or per-legacy-session handshake. Modern requests are self-contained."""

    def __init__(self):
        self.phase = "new"
        self.pending = {}

    def begin(self, msg, headers=None):
        """Return a reply or None for a notification. Tool evaluations return a worker tuple."""
        method, ident = msg["method"], msg.get("id")
        params = msg.get("params", {})
        if type(params) is not dict or type(params.get("_meta", {})) is not dict:
            raise Fault(-32602, "Supply parameters and metadata as objects.")
        if self.phase != "new" and PREFIX + "protocolVersion" in params.get("_meta", {}):
            raise Fault(-32602, "Use the negotiated protocol for this session.")
        if ident is None:
            if method == "notifications/initialized" and self.phase == "waiting":
                self.phase = "ready"
            if method == "notifications/cancelled":
                target = params.get("requestId")
                job = self.pending.get(target) if valid_id(target) else None
                if job is not None and not job.cancelling():
                    job.cancel()
            return None
        if method.startswith("notifications/"):
            raise Fault(-32600, "Notifications must omit the request ID.")
        if ident in self.pending:
            raise Fault(-32600, "Use a unique ID for each in-flight request.")
        if method == "initialize":
            if self.phase != "new" or PREFIX + "protocolVersion" in params.get("_meta", {}):
                raise Fault(-32600, "Use initialize only once for a legacy session.")
            if (type(params.get("protocolVersion")) is not str or not _client(params.get("clientInfo"))
                    or type(params.get("capabilities")) is not dict):
                raise Fault(-32602, "Supply protocolVersion, clientInfo and capabilities.")
            self.phase = "waiting"
            return success(ident, False, protocolVersion=LEGACY, capabilities=CAPABILITIES, serverInfo=INFO)

        modern = self.phase == "new"
        if modern:
            _metadata(method, params, headers)
        elif self.phase != "ready" and method != "ping":
            raise Fault(-32600, "Send notifications/initialized before using tools.")
        if method == "ping":
            return success(ident, modern)
        if method == "server/discover" and modern:
            # Discovery belongs to this client. Recheck on the next connection.
            return success(ident, True, supportedVersions=[CURRENT, LEGACY],
                           capabilities=CAPABILITIES, ttlMs=0, cacheScope="private",
                           _meta={PREFIX + "serverInfo": INFO})
        if method == "tools/list":
            if params.keys() - {"_meta", "cursor"} or "cursor" in params:
                raise Fault(-32602, "Omit the cursor. All tools fit in one page.")
            return success(ident, modern, tools=TOOLS)
        if method != "tools/call":
            raise Fault(-32601, "Method not found", 404)
        name = params.get("name")
        if type(name) is not str or name not in METHODS:
            raise Fault(-32602, "Unknown tool. Select a name from tools/list.")
        if params.keys() - {"name", "arguments", "_meta"} or type(params.get("arguments", {})) is not dict:
            raise Fault(-32602, "Use name and an arguments object for a tool call.")
        return ident, modern, name, params.get("arguments", {})
