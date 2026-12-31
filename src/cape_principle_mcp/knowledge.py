"""Read the sealed CAPE edition in this directory."""
from hashlib import sha256
import json
from pathlib import Path
from types import MappingProxyType

COMMIT = "0415820bce598264332e226f567688bba549f669"
EDITION = "v1.0.0"
COLLECTION_SHA = "0f7281868ee8436a0da369ab6459fb3014914286ef680a1a27a7817ab24e5f1c"
MAX_BYTES = 24 * 1024
TOPICS = {"skill": "SKILL.md", "guide": "references/guide.md",
          "decisions": "references/decisions.md", "conclusions": "references/conclusions.md"}
HELP = {
    "get_overview": "Supply an empty object.",
    "get_guidance": "Choose skill, guide, decisions, conclusions, reference, concepts, propositions or formulations. For research headings use section index.",
    "list_recipes": "Supply an empty object.",
    "get_recipe": "Use a slug from list_recipes.",
    "list_conclusions": "Supply an empty object.",
    "get_conclusion": "Use a two-digit id from list_conclusions. Set view to chapter for the full argument.",
    "get_formalism": "Use a section or claim from get_formalism with no arguments.",
    "get_evidence": "Use conclusion or study. Call get_evidence with no arguments to see all study IDs.",
}


class RequestError(ValueError):
    """Safe request errors do not include submitted material."""


def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def _key(tool, args):
    return tool, tuple(sorted(args.items()))


class Library:
    """A fixed collection. Every call returns a fresh value and needs no session."""

    def __init__(self, readings):
        encoded = {}
        for tool, args, document in readings:
            key = _key(tool, args)
            value = encode(document)
            if key in encoded or len(value) > MAX_BYTES:
                raise ValueError("Duplicate or oversized reading.")
            encoded[key] = value
        self._index = MappingProxyType(encoded)
        for value in encoded.values():
            for target in json.loads(value).get("links", {}).values():
                if _key(target["tool"], target["arguments"]) not in encoded:
                    raise ValueError("Unresolved reading link.")

    def call(self, tool, arguments):
        if type(tool) is not str or len(tool) > 32 or tool not in HELP:
            raise RequestError("Unknown CAPE reading operation.")
        if (type(arguments) is not dict or len(arguments) > 2 or
                any(type(v) is not str or len(v) > 80 for pair in arguments.items() for v in pair)):
            raise RequestError(HELP[tool])
        body = self._index.get(_key(tool, arguments))
        if body is None:
            if "cursor" in arguments:
                raise RequestError("Invalid continuation. Restart this reading or use its exact next arguments.")
            raise RequestError(HELP[tool])
        return json.loads(body)


def bundled():
    path = Path(__file__).resolve().parent / "data" / "collection.json"
    if path.is_symlink() or not path.is_file() or path.stat().st_size != 2999959:
        raise ValueError("CAPE collection unavailable.")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != COLLECTION_SHA:
        raise ValueError("Unexpected CAPE collection.")
    data = json.loads(raw)
    return Library(data["readings"]), data["catalogue"]
