"""Start the verified package directly, without adding site-packages to sys.path."""
import sys

if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
    raise SystemExit("Use python3.11 -ISB /absolute/path/to/bootstrap.py [--http]")

from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
NAME = "cape_principle_mcp"
MODULES = ("__init__", "bootstrap", "calculators", "discovery", "finite", "knowledge",
           "loopback", "mcp_schemas", "rpc", "server", "worker")


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate manifest field")
    return result


def digest(data):
    return sha256(data).hexdigest()


def fingerprint(value):
    return digest(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())


def check():
    # Only known local names are opened. Manifest strings are never paths to read.
    files = {m + ".py" for m in MODULES}
    for folder, allowed in ((HERE, files | {"data"}), (HERE / "data", {"manifest.json", "collection.json"})):
        found = set()
        for path in folder.iterdir():
            if path.is_symlink():
                raise ValueError
            if folder == HERE and path.name == "__pycache__" and path.is_dir():
                continue
            if not (path.is_dir() if path.name == "data" else path.is_file()):
                raise ValueError
            found.add(path.name)
        if found != allowed:
            raise ValueError

    data = HERE / "data"
    record = json.loads((data / "manifest.json").read_bytes(), object_pairs_hook=unique)
    hashes = {name: digest((HERE / name).read_bytes()) for name in files}
    identity = {k: record[k] for k in ("format", "package", "version", "research",
                                       "npm", "credit", "collectionSHA256")}
    inputs = record["buildInputs"]
    prefix = "src/cape_principle_mcp/"
    collection = data / "collection.json"
    if (record["format"] != "cape-mcp/1" or record["package"] != "cape-principle-mcp"
            or not re.fullmatch(r"\d+\.\d+\.\d+", record["version"])
            or record["identitySHA256"] != fingerprint(identity)
            or record["buildInputsSHA256"] != fingerprint(inputs)
            or record["shippedModules"] != hashes or record["shippedModulesSHA256"] != fingerprint(hashes)
            or any(inputs[prefix + key] != value for key, value in hashes.items())
            or inputs[prefix + "data/collection.json"] != record["collectionSHA256"]
            or collection.stat().st_size != 2999959
            or digest(collection.read_bytes()) != record["collectionSHA256"]):
        raise ValueError
    return record


def start():
    try:
        record = check()
    except (KeyError, TypeError, ValueError, OSError, RecursionError):
        raise SystemExit("CAPE unavailable. Check the pinned edition and runtime.") from None

    # -B prevents cache writes. A regular file as prefix also prevents cache
    # reads, so only the checked .py files can supply the package modules.
    sys.pycache_prefix = str(HERE / "bootstrap.py")
    spec = importlib.util.spec_from_file_location(NAME, HERE / "__init__.py")
    package = importlib.util.module_from_spec(spec)
    sys.modules[NAME] = package
    spec.loader.exec_module(package)
    package.__version__ = record["version"]
    if sys.argv[1:] == ["--worker"]:
        from cape_principle_mcp.worker import serve
        serve()
    else:
        from cape_principle_mcp.server import run
        run()


if __name__ == "__main__":
    start()
