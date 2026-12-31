"""One pinned CAPE reader per worker. No session state or tools beyond Library.call."""
import json
import sys

from . import calculators, knowledge
from .rpc import REQUEST, Oversize, success, tool_error


def answer(library, ident, modern, name, arguments):
    try:
        value = library.call(name, arguments)
    except (knowledge.RequestError, calculators.ModelError) as exc:
        # These two public exception types contain only fixed repair instructions.
        return tool_error(ident, modern, str(exc))
    try:
        # A client showing only text still gets every link, caveat and witness.
        text = knowledge.encode(value).decode()
        return success(ident, modern, structuredContent=value, isError=False,
                       content=[dict(type="text", text=text)])
    except Oversize:
        return tool_error(ident, modern, "Complete reply exceeds 200 KiB. Use the direct library.")


def _in_memory(event, args):
    # Tripwire for accidental I/O after loading. The trust boundary is the fixed
    # program and its closed set of operations. No caller code runs here.
    if event == "open" or event.startswith(("os.", "socket.", "subprocess.", "ctypes.")):
        raise RuntimeError("Unexpected I/O in CAPE request.")


def serve():
    library = calculators.load()
    sys.addaudithook(_in_memory)
    source, dest = sys.stdin.buffer, sys.stdout.buffer
    dest.write(b"ready\n")
    dest.flush()
    while frame := source.readline(REQUEST + 2):
        if not frame.endswith(b"\n"):
            raise ValueError
        dest.write(answer(library, *json.loads(frame)) + b"\n")
        dest.flush()
        del frame
