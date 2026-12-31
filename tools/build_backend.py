"""CAPE's dependency-free PEP 517 backend. Only the reviewed members can ship."""
import argparse
from base64 import urlsafe_b64encode
import csv
import gzip
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
import sys
import tarfile
import tomllib
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import zlib

ROOT = Path(__file__).resolve().parents[1]
MODULE = "cape_principle_mcp"
SRC = f"src/{MODULE}/"
MANIFEST = SRC + "data/manifest.json"
COLLECTION = SRC + "data/collection.json"
CODE = ("__init__", "bootstrap", "calculators", "discovery", "finite", "knowledge",
        "loopback", "mcp_schemas", "rpc", "server", "worker")
TERMS = ("NOTICE.md", "LICENSES/MIT.txt", "LICENSES/CC-BY-4.0.txt", "LICENSES/CC0-1.0.txt")
DOCS = ("README.md", "docs/usage.md", "docs/installation.md", "CONTRIBUTING.md", "SECURITY.md", *TERMS)
INPUTS = (*DOCS, ".gitattributes", "docs/build.md", "pyproject.toml", "tests/test_contract.py",
          "tools/build_backend.py", "tools/compile_collection.py", "tools/readings.py",
          "tools/sources.json", COLLECTION, *(SRC + name + ".py" for name in CODE))
PIN = "0f7281868ee8436a0da369ab6459fb3014914286ef680a1a27a7817ab24e5f1c"


def digest(data):
    return sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def inventory():
    allowed = {*INPUTS, MANIFEST, "PKG-INFO"}
    parents = {p.as_posix() for name in allowed for p in Path(name).parents}

    def walk(folder):
        for path in folder.iterdir():
            key = path.relative_to(ROOT).as_posix()
            if path.is_symlink():
                raise ValueError("Source links are not allowed")
            if path.is_dir():
                if key in (".git", "tools/__pycache__", "tests/__pycache__", SRC + "__pycache__"):
                    continue
                if key not in parents:
                    raise ValueError("Unexpected source directory")
                yield from walk(path)
            elif key in allowed and path.is_file():
                yield key, path.read_bytes()
            else:
                raise ValueError("Unexpected source file")

    files = dict(walk(ROOT))
    if len(set(INPUTS)) != len(INPUTS) or not set(INPUTS) <= files.keys():
        raise ValueError("Incomplete or duplicate source inputs")
    if digest(files[COLLECTION]) != PIN:
        raise ValueError("Collection does not match this edition")
    return files


def record(files, project):
    sources = json.loads(files["tools/sources.json"])
    if sources["collectionSHA256"] != PIN:
        raise ValueError("Inconsistent edition")
    inputs = {name: digest(files[name]) for name in INPUTS}
    modules = {name.removeprefix(SRC): value for name, value in inputs.items()
               if name.startswith(SRC) and name.endswith(".py")}
    identity = dict(
        format="cape-mcp/1", package=project["name"], version=project["version"],
        research={k: v for k, v in sources["research"].items() if k != "membersSHA256"},
        npm={k: v for k, v in sources["npm"].items() if k != "membersSHA256"},
        credit=sources["credit"], collectionSHA256=PIN)
    return canonical(dict(**identity, identitySHA256=digest(canonical(identity)),
        buildInputs=inputs, buildInputsSHA256=digest(canonical(inputs)),
        shippedModules=modules, shippedModulesSHA256=digest(canonical(modules)))) + b"\n"


def metadata(project, files):
    author, = project["authors"]
    fields = [("Metadata-Version", "2.4"), ("Name", project["name"]),
              ("Version", project["version"]), ("Summary", project["description"]),
              ("Author", author["name"]), ("Requires-Python", project["requires-python"]),
              ("License-Expression", project["license"]),
              *(("License-File", name) for name in TERMS),
              *(("Project-URL", f"{name}, {link}") for name, link in project["urls"].items()),
              ("Description-Content-Type", "text/markdown")]
    if any(len(value.splitlines()) != 1 or "\n" in value or "\r" in value for _, value in fields):
        raise ValueError("Expected a single line for each metadata field")
    # The package description lives outside the source tree.
    base = f"{project['urls']['Source']}/blob/v{project['version']}/".encode()
    description = re.sub(rb"\]\(((?:docs/)?[A-Za-z0-9_-]+\.md)\)",
                         lambda match: b"](" + base + match[1] + b")", files["README.md"])
    return ("".join(f"{key}: {value}\n" for key, value in fields) + "\n").encode() + description


def snapshot(refresh=False):
    files = inventory()
    project = tomllib.loads(files["pyproject.toml"].decode())["project"]
    if (project["name"] != "cape-principle-mcp" or not re.fullmatch(r"\d+\.\d+\.\d+", project["version"])
            or project["scripts"] != {project["name"]: MODULE + ":main"}
            or project["dependencies"] or project["readme"] != "README.md"
            or project["license-files"] != ["LICENSES/*.txt", "NOTICE.md"]):
        raise ValueError("Unexpected package or launcher contract")
    expected = record(files, project)
    info = metadata(project, files)
    if "PKG-INFO" in files and files["PKG-INFO"] != info:
        raise ValueError("Source metadata mismatch")
    if refresh:
        if "PKG-INFO" in files:
            raise ValueError("Regenerate the manifest in the source tree only")
        (ROOT / MANIFEST).write_bytes(expected)
        files[MANIFEST] = expected
    if files.get(MANIFEST) != expected:
        raise ValueError("Missing or stale release manifest")
    return project, files, info


def zipped(members):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, data in sorted(members.items()):
            entry = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    return stream.getvalue()


def make_wheel(project, files, info):
    base = MODULE + "-" + project["version"]
    prefix = base + ".dist-info/"
    members = {n.removeprefix("src/"): b for n, b in files.items() if n.startswith(SRC)}
    members.update({prefix + "licenses/" + n: files[n] for n in TERMS})
    members[prefix + "METADATA"] = info
    members[prefix + "WHEEL"] = (b"Wheel-Version: 1.0\nGenerator: cape-principle-mcp\n"
                                 b"Root-Is-Purelib: true\nTag: py3-none-any\n")
    script, = project["scripts"].items()
    members[prefix + "entry_points.txt"] = ("[console_scripts]\n%s = %s\n" % script).encode()
    output = StringIO()
    rows = csv.writer(output, lineterminator="\n")
    for name, data in sorted(members.items()):
        tag = urlsafe_b64encode(sha256(data).digest()).decode().rstrip("=")
        rows.writerow((name, "sha256=" + tag, len(data)))
    rows.writerow((prefix + "RECORD", "", ""))
    members[prefix + "RECORD"] = output.getvalue().encode()
    return base + "-py3-none-any.whl", zipped(members)


def make_sdist(project, files, info):
    base = MODULE + "-" + project["version"]
    stream = BytesIO()
    with gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0, compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as archive:
            for name, data in sorted({**files, "PKG-INFO": info}.items()):
                member = tarfile.TarInfo(base + "/" + name)
                member.size = len(data)
                member.mode = 0o644
                archive.addfile(member, BytesIO(data))
    return base + ".tar.gz", stream.getvalue()


def make_portable(project, files, info):
    members = {n.removeprefix("src/"): b for n, b in files.items() if n.startswith("src/") or n in DOCS}
    return project["name"] + "-" + project["version"] + ".zip", zipped(members)


def save(directory, artifact):
    name, data = artifact
    with (Path(directory) / name).open("xb") as out:
        out.write(data)
    return name


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    return save(wheel_directory, make_wheel(*snapshot()))


def build_sdist(sdist_directory, config_settings=None):
    return save(sdist_directory, make_sdist(*snapshot()))


def release():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--refresh-manifest", action="store_true", help="after reviewing a source change")
    action.add_argument("--check", action="store_true")
    action.add_argument("--out", type=Path, help="empty directory outside the source tree")
    args = parser.parse_args()
    state = snapshot(args.refresh_manifest)
    if args.out is None:
        return
    if (sys.implementation.name, sys.version_info[:3], zlib.ZLIB_RUNTIME_VERSION) != (
            "cpython", (3, 11, 11), "1.2.12"):
        raise SystemExit("Reference builds require CPython 3.11.11 with zlib 1.2.12")
    target = args.out.resolve()
    if target.is_relative_to(ROOT) or args.out.is_symlink():
        raise SystemExit("Choose a separate output directory")
    target.mkdir(exist_ok=True)
    if any(target.iterdir()):
        raise SystemExit("Choose an empty output directory")
    products = [make(*state) for make in (make_wheel, make_sdist, make_portable)]
    for artifact in products:
        save(target, artifact)
    sums = "".join(f"{digest(data)}  {name}\n" for name, data in sorted(products))
    save(target, ("SHA256SUMS", sums.encode()))


if __name__ == "__main__":
    release()
