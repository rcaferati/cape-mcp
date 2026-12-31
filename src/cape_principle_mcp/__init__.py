"""Read-only CAPE MCP. Keep the console wrapper free of server imports."""


def main():
    """Restart with the same interpreter, without site or project imports."""
    import os
    from pathlib import Path
    import sys

    if sys.argv[1:] not in ([], ["--http"]):
        raise SystemExit("Use cape-principle-mcp [--http]")
    script = Path(__file__).resolve().with_name("bootstrap.py")
    os.execv(sys.executable, [sys.executable, "-ISB", str(script), *sys.argv[1:]])
