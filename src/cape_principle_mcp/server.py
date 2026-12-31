"""CAPE skill-equivalent MCP. Local stdio or opt-in authenticated loopback."""
import asyncio
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
from .rpc import Channel, Fault, REQUEST, RESPONSE, decode, tool_error

WORK_SECONDS = 3
IO_SECONDS = 5
START_SECONDS = 10
MAX_WORKERS = 4


async def _discard(stream):
    while await stream.read(16384):
        pass


async def _finish(cleanup):
    # Reaping is mandatory even when the caller disconnects during cleanup.
    try:
        await asyncio.shield(cleanup)
    except asyncio.CancelledError:
        await cleanup
        raise


class Slot:
    """One process owns one immutable edition and at most one outstanding frame."""

    def __init__(self):
        self.child = None
        self.diagnostics = None

    async def prepare(self):
        # No shell, client environment, token, project directory or caller paths.
        spawn = asyncio.create_task(asyncio.create_subprocess_exec(
            sys.executable, "-ISB", str(HERE / "bootstrap.py"), "--worker", env={}, cwd=HERE,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, limit=RESPONSE + 1))
        try:
            self.child = await asyncio.shield(spawn)
        except asyncio.CancelledError:
            self.child = await spawn
            raise
        finally:
            if self.child is not None:
                self.diagnostics = asyncio.create_task(_discard(self.child.stderr))
        if await self.child.stdout.readline() != b"ready\n":
            raise RuntimeError

    async def close(self):
        child, self.child = self.child, None
        if child is None:
            return
        child.stdin.close()
        if child.returncode is None:
            try:
                child.kill()
            except ProcessLookupError:
                pass
        await asyncio.gather(child.wait(), _discard(child.stdout), self.diagnostics,
                             return_exceptions=True)
        self.diagnostics = None

    async def run(self, call):
        # If a call is abandoned, retire that process and its pipes. A late
        # response can never become the next client's answer.
        try:
            if self.child is None:
                await self.prepare()
            body = json.dumps(call, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
            if len(body) > REQUEST:
                return tool_error(*call[:2], "Reduce the request to fit the 512 KiB worker limit.")
            self.child.stdin.write(body + b"\n")
            await self.child.stdin.drain()
            reply = await self.child.stdout.readline()
            if not reply.endswith(b"\n") or not 1 < len(reply) <= RESPONSE + 1:
                raise RuntimeError
            return reply[:-1]
        except BaseException:
            await _finish(asyncio.create_task(self.close()))
            raise


class Pool:
    def __init__(self):
        self.available = [Slot() for _ in range(MAX_WORKERS)]
        self.jobs = set()

    async def prepare(self):
        async with asyncio.timeout(START_SECONDS), asyncio.TaskGroup() as group:
            for slot in self.available:
                group.create_task(slot.prepare())

    def start(self, channel, call):
        ident, modern = call[:2]
        if not self.available:
            raise Fault(-32603, "Worker limit reached. Retry when a call completes.", 503)
        slot = self.available.pop()

        async def bounded():
            work = asyncio.create_task(slot.run(call))
            try:
                done, _ = await asyncio.wait((work,), timeout=WORK_SECONDS)
                if not done:
                    return tool_error(ident, modern, "Request timed out. No result was returned.")
                return work.result()
            except Exception:
                return Fault(-32603, "Operation unavailable. No result was returned.").encode(ident)
            finally:
                if not work.done():
                    work.cancel()
                    await _finish(asyncio.gather(work, return_exceptions=True))

        def finished(job):
            self.jobs.discard(job)
            channel.pending.pop(ident, None)
            self.available.append(slot)

        job = asyncio.create_task(bounded())
        self.jobs.add(job)
        channel.pending[ident] = job
        job.add_done_callback(finished)
        return job

    async def close(self):
        jobs = list(self.jobs)
        for job in jobs:
            if not job.cancelling():
                job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        await asyncio.gather(*(slot.close() for slot in self.available))


async def _line(reader):
    # Allow an idle client. Once a frame starts, it has a fixed deadline.
    first = await reader.read(1)
    if not first:
        return None
    if first == b"\n":
        return b""
    async with asyncio.timeout(IO_SECONDS):
        try:
            frame = first + await reader.readuntil(b"\n")
        except asyncio.LimitOverrunError:
            # Drain only to the delimiter. A trailing fragment cannot be a new request.
            while True:
                try:
                    await reader.readuntil(b"\n")
                    break
                except asyncio.LimitOverrunError as error:
                    await reader.readexactly(error.consumed)
            raise Fault(-32600, "Request exceeds 512 KiB. Use the direct library.")
    return frame[:-1].removesuffix(b"\r")


async def stdio(pool):
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(limit=REQUEST + 1)
    incoming, _ = await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer)
    outgoing, flow = await loop.connect_write_pipe(asyncio.streams.FlowControlMixin, sys.stdout.buffer)
    # drain() must include the last buffered bytes even if the client closes
    # stdin before reading two large responses from stdout.
    outgoing.set_write_buffer_limits(high=0, low=0)
    writer = asyncio.StreamWriter(outgoing, flow, None, loop)
    channel = Channel()
    writing = set()
    active = set()

    async def send(payload):
        if payload is None:
            return
        writer.write(payload + b"\n")
        async with asyncio.timeout(IO_SECONDS):
            await writer.drain()

    async def deliver(ident, job):
        try:
            try:
                payload = await job
            finally:
                active.discard(ident)
            await send(payload)
        except (ConnectionError, TimeoutError):
            incoming.close()
        finally:
            writing.discard(asyncio.current_task())

    try:
        while True:
            msg = None
            try:
                raw = await _line(reader)
                if raw is None:
                    break
                msg = decode(raw)
                if msg.get("id") in active:
                    # A second response with the original ID could settle the
                    # wrong promise on this shared stream.
                    await send(Fault(-32600, "Request ID already in use.").encode())
                    continue
                reply = channel.begin(msg)
                if isinstance(reply, tuple):
                    if len(writing) >= MAX_WORKERS:
                        raise Fault(-32603, "Too many pending responses. Retry after reading results.")
                    ident = reply[0]
                    job = pool.start(channel, reply)
                    active.add(ident)
                    writing.add(asyncio.create_task(deliver(ident, job)))
                else:
                    await send(reply)
            except Fault as exc:
                if msg is None or "id" in msg:
                    await send(exc.encode(None if msg is None else msg["id"]))
        await asyncio.gather(*writing, return_exceptions=True)
    except (asyncio.IncompleteReadError, TimeoutError, ConnectionError):
        pass
    finally:
        incoming.close()
        writer.close()


async def main():
    if sys.argv[1:] not in ([], ["--http"]):
        raise SystemExit("Use cape-principle-mcp [--http]")
    http = bool(sys.argv[1:])
    if http:
        token = os.environ.pop("CAPE_MCP_TOKEN", "")
        if not re.fullmatch("[a-zA-Z0-9_-]{32,128}", token):
            raise SystemExit("Supply an ephemeral CAPE_MCP_TOKEN of 32 to 128 URL-safe characters.")
        from .loopback import serve
    pool = Pool()
    try:
        try:
            await pool.prepare()
        except Exception:
            raise SystemExit("CAPE unavailable. Check the pinned edition and runtime.") from None
        if http:
            await serve(pool, token)
        else:
            await stdio(pool)
    finally:
        await pool.close()


def run():
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
