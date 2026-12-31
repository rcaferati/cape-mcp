"""CAPE finite models v1. No files, tools, processes or study dependencies on a calculation."""
import json
import re
from types import MappingProxyType

from . import finite

CONTRACT = "cape-finite/1"
INPUT_BYTES = 512 * 1024
RESULT_BYTES = 64 * 1024
REPLY_BYTES = RESULT_BYTES + 1024
CONTEXT = "evaluate_context_loss"
INFORMATION = "identify_required_information"
FREEDOM = "check_future_freedom"
# These are reading links in the released CAPE collection, never study IDs.
TOOLS = MappingProxyType({
    CONTEXT: (finite.context_loss, "03",
              "One summary, one future question. Choose recovery before the question. "
              "Preserving prior choices can leave an already empty menu empty."),
    INFORMATION: (finite.required_information, "05",
                  "One timely reading set and one response. Reading changes only information "
                  "and remaining calls. Missing observations show the finest possible separation."),
    FREEDOM: (finite.future_freedom, "02",
              "One supplied policy must handle all admitted branches safely within budget, "
              "including refusals. Delivery is required on the promised subset."),
})


class ModelError(ValueError):
    """Only fixed field names and guidance may appear in an error."""
    def __init__(self, field, repair, code="invalid"):
        self.code, self.field, self.repair = code, field, repair
        super().__init__(f"{code} at {field}. {repair}")


def _record(value, keys, field):
    if (type(value) is not dict or len(value) != len(keys)
            or any(type(k) is not str or len(k) > 32 for k in value)
            or value.keys() != set(keys)):
        raise ModelError(field, "Supply exactly the required fields.")


def _cost(value, field, maximum=1000):
    if type(value) is not int or value < 0:
        raise ModelError(field, "Use a nonnegative whole number of calls.")
    if value > maximum:
        raise ModelError(field, f"Use at most {maximum} calls per input.",
                         "limit" if maximum == 1000 else "invalid")


def _id(value, field, width=16):
    if type(value) is not str:
        raise ModelError(field, "Supply a symbolic identifier.")
    if len(value) > width:
        raise ModelError(field, f"Use at most {width} ASCII characters per ID.",
                         "limit" if width == 16 else "invalid")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", value):
        raise ModelError(field, "Begin with an ASCII letter. Use letters, digits and underscores.")


def _ids(value, field, maximum, *, mapping=False, empty=False, allowed=None, width=16):
    expected = dict if mapping else list
    if type(value) is not expected or (not empty and not value):
        raise ModelError(field, "Check collection shape and minimum size.")
    if len(value) > maximum:
        raise ModelError(field, f"Use a model with at most {maximum} entries.",
                         "limit" if width == 16 else "invalid")
    for key in value:
        _id(key, field, width)
    if len(set(value)) != len(value) or (allowed is not None and not set(value).issubset(allowed)):
        raise ModelError(field, "Use distinct, declared IDs.")


def _priced(mapping, field):
    _ids(mapping, field, 4, mapping=True)
    for price in mapping.values():
        _cost(price, field)


def _information(model):
    _record(model, ("budget", "actions", "fields", "worlds", "mode"), "model")
    _cost(model["budget"], "budget")
    if type(model["mode"]) is not str or model["mode"] not in ("one", "preserve"):
        raise ModelError("mode", "Choose one or preserve.")
    _priced(model["actions"], "actions")
    _priced(model["fields"], "fields")
    _ids(model["worlds"], "worlds", 5, mapping=True)
    for world in model["worlds"].values():
        _record(world, ("allow", "seen"), "worlds")
        _ids(world["allow"], "allow", 5, empty=True, allowed=model["actions"])
        _record(world["seen"], model["fields"], "seen")
        for value in world["seen"].values():
            if value is not None:
                _id(value, "seen")


def _context(model):
    _record(model, ("budget", "actions", "queries", "worlds", "recovery"), "model")
    _cost(model["budget"], "budget")
    _priced(model["actions"], "actions")
    _ids(model["queries"], "queries", 3)
    price = model["recovery"]
    if price is not None and not (type(price) is str and price == "none"):
        _cost(price, "recovery")
    _ids(model["worlds"], "worlds", 5, mapping=True)
    summaries = {}
    for world in model["worlds"].values():
        _record(world, ("full", "summary", "allow"), "worlds")
        for label in ("full", "summary"):
            _id(world[label], label)
        if summaries.setdefault(world["full"], world["summary"]) != world["summary"]:
            raise ModelError("summary", "One full class cannot split into different summaries.")
        _record(world["allow"], model["queries"], "allow")
        for choices in world["allow"].values():
            _ids(choices, "allow", 5, empty=True, allowed=model["actions"])


def _freedom(model):
    _record(model, ("requests", "required", "policies", "budget", "preparation"), "model")
    for field in ("budget", "preparation"):
        _cost(model[field], field, 1_000_000)
    _ids(model["requests"], "requests", 32, width=32)
    _ids(model["required"], "required", 32, width=32, allowed=model["requests"])
    _ids(model["policies"], "policies", 16, mapping=True, width=32)
    for row in model["policies"].values():
        _record(row, model["requests"], "policies")
        for branch in row.values():
            _record(branch, ("cost", "authorized", "delivers"), "branch")
            if branch["cost"] is not None:
                _cost(branch["cost"], "cost", 1_000_000)
            for name in ("authorized", "delivers"):
                if branch[name] is not None and type(branch[name]) is not bool:
                    raise ModelError(name, "Use true, false or null for an unresolved fact.")


def validate(tool, arguments):
    if type(tool) is not str or len(tool) > 32 or tool not in TOOLS:
        raise ModelError("tool", "Choose a supported finite calculator.")
    _record(arguments, ("model",), "arguments")
    model = arguments["model"]
    {CONTEXT: _context, INFORMATION: _information, FREEDOM: _freedom}[tool](model)
    return model


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def calculate(tool, arguments):
    """Exactly one model. Never call the reader, infer missing facts or return partial evidence."""
    model = validate(tool, arguments)
    solve, chapter, scope = TOOLS[tool]
    result = solve(model)
    if len(_encode(result)) > RESULT_BYTES:
        raise ModelError("result", "The complete proof exceeds 64 KiB. Withhold the verdict.", "limit")
    response = dict(result, tool=tool, contract=CONTRACT, unit="call", scope=scope,
                    boundary="Conditional on the supplied model. Verify the translation separately. No authority to act.",
                    links={"conclusion": dict(tool="get_conclusion", arguments={"id": chapter}),
                           "formalism": dict(tool="get_formalism", arguments={"section":"4"})})
    if len(_encode(response)) > REPLY_BYTES:
        raise ModelError("result", "The complete response exceeds the local bound.", "limit")
    return response


def _reject(*_):
    raise ModelError("arguments", "Use unambiguous UTF-8 JSON with integer costs.")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        _reject()
    return result


def calculate_json(tool, raw):
    """Strict offline input check before repeated JSON keys could be lost."""
    if type(raw) is not bytes:
        _reject()
    if len(raw) > INPUT_BYTES:
        raise ModelError("arguments", "Input exceeds 512 KiB.", "limit")
    depth = 0
    quoted = escaped = False
    for byte in raw:
        if escaped:
            escaped = False
        elif quoted and byte == 92:
            escaped = True
        elif byte == 34:
            quoted = not quoted
        elif not quoted and byte in (91, 123):
            depth += 1
            if depth > 24:
                raise ModelError("arguments", "Use at most 24 nesting levels.", "limit")
        elif not quoted and byte in (93, 125):
            depth -= 1
            if depth < 0:
                _reject()
    try:
        arguments = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                               parse_float=_reject, parse_constant=_reject)
    except ValueError:
        raise ModelError("arguments", "Use unique keys and valid UTF-8 JSON with integer costs.") from None
    return calculate(tool, arguments)


class Library:
    """The nine direct/search operations and three optional calculations."""
    def __init__(self, reader):
        self._reader = reader

    def call(self, tool, arguments):
        if type(tool) is str and len(tool) <= 32 and tool in TOOLS:
            return calculate(tool, arguments)
        return self._reader.call(tool, arguments)


def load():
    from . import discovery
    return Library(discovery.load())
