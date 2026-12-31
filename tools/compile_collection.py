"""Compile the CAPE collection to standard output from two local public inputs."""

import argparse
from hashlib import sha1, sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import sys
import tarfile

HERE = Path(__file__).resolve().parent
SOURCES_SHA256 = "49560a13d87a56a940e9fb3d6569672efed04c4fa71435ca2810d58029cadff9"
READINGS_SHA256 = "601afe76fde1643d113e10eca70fa4fdd7c4e00ff25ba6d24c17ce6a3a210f89"


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def digest(raw):
    return sha256(raw).hexdigest()


def check_name(name):
    # This edition uses a small ASCII subset of relative POSIX paths.
    parts = name.split("/")
    if len(parts) > 7 or any(part in (".", "..") or not re.fullmatch(r"[a-zA-Z0-9_.-]+", part)
                             for part in parts):
        raise ValueError("Noncanonical source member.")


def pinned_file(path, expected, size):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size != size:
        raise ValueError("Expected a regular file of the pinned size.")
    raw = path.read_bytes()
    if digest(raw) != expected:
        raise ValueError("Source digest mismatch.")
    return raw


def git_id(kind, raw):
    # Match the object format of the published repository. SHA-256 pins below
    # independently cover the file contents and their canonical paths.
    header = kind + b" " + str(len(raw)).encode() + b"\0"
    return sha1(header + raw, usedforsecurity=False).digest()


def research_files(root, pin):
    """Verify the entire tree and retain only the named members for compilation."""
    if not stat.S_ISDIR(root.lstat().st_mode):
        raise ValueError("Expected a research directory.")
    files = {}
    members = {}
    selected = pin["membersSHA256"]

    def tree(folder):
        entries = []
        for path in folder.iterdir():
            info = path.lstat()
            name = path.relative_to(root).as_posix()
            check_name(name)
            if name == ".git" and stat.S_ISDIR(info.st_mode):
                # A checkout can include repository metadata outside the Git tree.
                continue
            key = path.name.encode("ascii")
            if stat.S_ISDIR(info.st_mode):
                mode, order, obj = b"40000", key + b"/", tree(path)
            elif stat.S_ISREG(info.st_mode):
                if name in files or len(files) >= pin["files"] or info.st_size > 17_905_966:
                    raise ValueError("Unexpected research inventory.")
                data = path.read_bytes()
                files[name] = digest(data)
                if name in selected:
                    if files[name] != selected[name]:
                        raise ValueError("Research member digest mismatch.")
                    members[name] = data
                mode = b"100755" if info.st_mode & 0o111 else b"100644"
                order, obj = key, git_id(b"blob", data)
            else:
                raise ValueError("Research contains a link or special file.")
            entries.append((order, mode + b" " + key + b"\0" + obj))
        return git_id(b"tree", b"".join(row for _, row in sorted(entries)))

    if (tree(root).hex() != pin["gitTree"] or len(files) != pin["files"]
            or digest(encode(files)) != pin["filesSHA256"] or members.keys() != selected.keys()):
        raise ValueError("Expected the complete, unchanged research tree for " + pin["edition"])
    return members


def npm_files(path, pin):
    """Check the whole tarball before parsing. Never extract or execute any files."""
    raw = pinned_file(path, pin["tarballSHA256"], 108_665)
    selected = pin["membersSHA256"]
    seen = set()
    members = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        for item in archive:
            name = item.name
            check_name(name)
            if not item.isfile() or not name.startswith("package/") or name in seen:
                raise ValueError("Unexpected npm member.")
            seen.add(name)
            if name in selected:
                with archive.extractfile(item) as stream:
                    data = stream.read()
                if digest(data) != selected[name]:
                    raise ValueError("npm member digest mismatch.")
                members[name] = data
    if members.keys() != selected.keys():
        raise ValueError("Incomplete npm package.")
    package = json.loads(members["package/package.json"])
    if package["name"] + "@" + package["version"] != pin["package"]:
        raise ValueError("Unexpected npm package identity.")
    return members


def check_catalogue(npm, research, sources):
    catalogue = json.loads(npm["package/data/catalogue.json"])
    notices = catalogue["notices"]
    if catalogue["contentId"] != sources["catalogue"] or notices["credit"] != sources["credit"]:
        raise ValueError("Unexpected catalogue identity or credit.")
    for row in catalogue["inputs"]:
        if digest(research[row["source"]]) != row["sha256"]:
            raise ValueError("Catalogue and research inputs disagree.")
    if notices["terms"]["content"].encode() != research["LICENSE.md"]:
        raise ValueError("Mismatched terms.")
    for code, text in notices["licenses"].items():
        if text.encode() != research[f"docs/LICENSES/{code}.txt"]:
            raise ValueError("Mismatched license text.")
    skills = {"package/" + name: raw for name, raw in research.items()
              if name.startswith("skills/cape/")}
    if len(skills) != 11 or skills != {k: v for k, v in npm.items() if k.startswith("package/skills/cape/")}:
        raise ValueError("Mismatched skill files.")
    return catalogue


def collection(readings, catalogue, sources):
    index = {}
    for tool, args, document in readings:
        key = tool, tuple(sorted(args.items()))
        if key in index or len(encode(document)) > 24 * 1024:
            raise ValueError("Duplicate or oversized reading.")
        if document["edition"] != sources["research"]["edition"] or document["credit"] != sources["credit"]:
            raise ValueError("Unexpected reading edition or credit.")
        index[key] = document
    for document in index.values():
        for target in document.get("links", {}).values():
            if (target["tool"], tuple(sorted(target["arguments"].items()))) not in index:
                raise ValueError("Unresolved reading link.")

    rows = [[tool, dict(args), doc] for (tool, args), doc in sorted(index.items())]
    summary = {"contentId": catalogue["contentId"]}
    for name, fields in (("recipes", ("slug", "title", "objective", "conclusions", "searchTerms")),
                         ("conclusions", ("id", "title", "question", "type", "limits"))):
        summary[name] = [{k: row[k] for k in fields} for row in catalogue[name]]
    result = encode({"catalogue": summary, "readings": rows})
    if len(rows) != 924 or len(result) != 2_999_959 or digest(result) != sources["collectionSHA256"]:
        raise ValueError("Compiled collection differs from the pinned edition.")
    return result


def compile_collection(research, npm):
    sources = json.loads(pinned_file(HERE / "sources.json", SOURCES_SHA256, 21_779))
    package = npm_files(npm, sources["npm"])
    members = research_files(research, sources["research"])
    catalogue = check_catalogue(package, members, sources)
    texts = {name: raw.decode("utf-8") for name, raw in members.items()}

    # Load the compiler helper directly, keeping input directories off sys.path.
    helper = HERE / "readings.py"
    pinned_file(helper, READINGS_SHA256, 18_961)
    # A file as the cache prefix rules out stale bytecode reads even with -B.
    sys.pycache_prefix = str(helper)
    spec = spec_from_file_location("readings", helper)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return collection(module.readings(texts, catalogue, sources), catalogue, sources)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--research", type=Path, required=True, help="clean CAPE v1.0.0 source tree")
    parser.add_argument("--npm", type=Path, required=True, help="cape-principle@0.1.0 npm tarball")
    args = parser.parse_args()
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        parser.error("Run with python3.11 -ISB.")
    try:
        output = compile_collection(args.research, args.npm)
    except (OSError, ValueError, tarfile.TarError) as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write(output)


if __name__ == "__main__":
    main()
