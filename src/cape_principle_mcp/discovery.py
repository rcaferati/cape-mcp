"""CAPE discovery. Build once from the approved readings, then search in memory."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from types import MappingProxyType
import unicodedata

from . import knowledge

SCOPES = ("all", "recipes", "applications", "guidance", "conclusions", "formalism",
          "evidence", "reference", "concepts", "propositions", "formulations", "recipe_text")
PAGE = 7
MAX_SEARCH_BYTES = 12 * 1024
_LABEL = r"conclusion\s+#?\s*([0-9]{1,2})"
_SINGLE = re.compile(_LABEL + r"[.?]?")
_PAIR = re.compile(r"(?:compare\s+)?" + _LABEL + r"\s+and\s+" + _LABEL + r"[.?]?")
_INDEX = "Unknown conclusion ID. Use list_conclusions({}) for the available IDs."
BASE = f"https://github.com/rcaferati/cape-principle/blob/{knowledge.COMMIT}/"
HELP = ("Use query (1–256 characters), optional scope (" + ", ".join(SCOPES)
        + ") and optional cursor from the same search.")
ADVICE = ("Suggestions only. Choose one or more readings, or none. Keep what already works. "
          "A match grants no authority to edit, retry or publish.")
# Concrete objects in the public worked examples. Keep this vocabulary apart
# from CLI terms. Each object must occur in its own recipe in the pinned skill.
SUBJECTS = {
    "adapt-cape-to-a-project": ("letters", "project"),
    "architect-an-agent": ("proposals", "drafts"),
    "design-an-mcp-server": ("meetings", "calendar"),
    "diagnose-agent-failure": ("orders", "receipts"),
    "eliminate-unnecessary-work": ("settings", "captions"),
    "preserve-future-freedom": ("patches", "summary"),
    "restore-creative-freedom": ("buttons", "posters", "drafts"),
}


def _normal(text):
    return unicodedata.normalize("NFKC", text).lower().strip()


def _words(text):
    return tuple(re.findall(r"[^\W_]+", _normal(text)))


def _target(tool, **args):
    return {"tool": tool, "arguments": args}


def _recipe(slug):
    return _target("get_recipe", slug=slug)


def _guide(topic, **args):
    return _target("get_guidance", topic=topic, **args)


def _recipe_hit(row, literal, words):
    # Match the public CLI. A partial match needs one term containing every word.
    if literal == row["slug"]:
        return 3, "exact_slug", [row["slug"]]
    for name in ("title", "slug"):
        if _words(row[name]) == words:
            return 3, "exact_" + name, [row[name]]
    exact, partial = [], []
    for term in row["searchTerms"]:
        tokens = _words(term)
        if tokens == words:
            exact.append(term)
        elif set(words).issubset(tokens):
            partial.append(term)
    if exact:
        return 2, "exact_term", exact
    if partial:
        return 1, "all_words_in_term", partial
    return None


def _lines(text):
    """Keep visible words together on their own source line. Exclude link destinations."""
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith(("<a ", "<!--")):
            continue
        visible = re.sub(r"\]\([^)]+\)", "]", line)
        tokens = _words(visible)
        if tokens:
            yield number, frozenset(tokens)


@dataclass(frozen=True)
class Entry:
    scope: str
    key: str
    header: bytes
    fields: tuple
    lines: tuple

    def match(self, literal, words, wanted):
        if literal == self.key.lower():
            return 4, "exact_id", [self.key], None
        partial = None
        for field, label, tokens in self.fields:
            if words == tokens:
                return 3, "exact_" + field, [label], None
            if partial is None and wanted.issubset(tokens):
                partial = 1, "all_words_in_" + field, [label], None
        if partial:
            return partial
        for number, tokens in self.lines:
            if wanted <= tokens:
                # The reason points to the returned Markdown, never to a query echo.
                return 0, "words_in_line", sorted(wanted), number
        return None


def _entries(call, data, overview):
    def fetch(target):
        return call(target["tool"], target["arguments"])

    def entry(scope, key, title, kind, target, *, aliases=(), questions=(), body=None, **extra):
        reading = fetch(target)
        src = reading["source"]
        if not src.startswith(BASE) or reading["edition"] != knowledge.EDITION:
            raise ValueError("Mixed CAPE sources")
        header = dict(id=key, title=title, type=kind, scope=scope, next=target,
                      source=src[len(BASE):], license=reading["license"], **extra)
        fields = [("title", title), *(("alias", v) for v in aliases),
                  *(("question", q) for q in questions)]
        lines = _lines(reading["text"] if body is None else body)
        return Entry(scope, key, knowledge.encode(header),
                     tuple((k, v, _words(v)) for k, v in fields if v), tuple(lines))

    for r in data["recipes"]:
        yield entry("recipes", r["slug"], r["title"], "recipe", _recipe(r["slug"]),
                    conclusions=r["conclusions"], objective=r["objective"])
    application = _guide("skill", section="start-from-the-application")
    for number, line in enumerate(fetch(application)["text"].splitlines(), 1):
        if not line.startswith("- **"):
            continue
        title = line.split("**")[1]
        paths = [_recipe(slug) for slug in overview["applications"][title]]
        yield entry("applications", "-".join(_words(title)), title, "application", application,
                    guidance=line, recipes=paths, body="\n" * (number - 1) + line)
    for c in data["conclusions"]:
        key = c["id"]
        chapter = _target("get_conclusion", id=key, view="chapter")
        brief = _target("get_conclusion", id=key)
        evidence = _target("get_evidence", conclusion=key)
        yield entry("conclusions", key, c["title"], "conclusion", chapter,
                    aliases=["Conclusion " + key], questions=[c["question"]], brief=brief,
                    evidence=evidence, claimType=c["type"], limit=c["limits"])
        yield entry("evidence", "evidence-" + key, c["title"], "conclusion evidence", evidence,
                    questions=[c["question"]], claimType=c["type"], limit=c["limits"])
    for item in call("get_evidence", {})["items"]:
        key, title = item["id"], item["title"]
        route = _target("get_evidence", study=key)
        reading = fetch(route)
        question = re.match(r"^\*\*([^*\n]+\?)\*\*", reading["text"])
        demo = item["scope"] == "Demonstration"
        short = title.removeprefix("The ") if demo else title.removeprefix(key + " · ")
        yield entry("evidence", key, title, "demonstration" if demo else "investigation", route,
                    aliases=[short, "Study " + key], questions=[question[1]] if question else [],
                    status=item["status"], scopeNote=reading["scopeNote"])
    for key, title, target, aliases in (
        ("overview", "CAPE", _target("get_overview"), ["CAPE overview"]),
        ("recipes", "CAPE recipes", _target("list_recipes"), ["recipe catalogue"]),
        ("conclusions", "CAPE conclusions", _target("list_conclusions"), ["list conclusions"]),
        ("applications", "Using CAPE", application, ["CAPE applications"]),
    ):
        yield entry("guidance", key, title, "directory", target, aliases=aliases, body="")
    yield entry("evidence", "evidence", "Experiments and demonstrations", "index",
                _target("get_evidence"), aliases=["experiments", "demonstrations", "studies"], body="")
    guide_names = {"skill": ["official skill", "CAPE skill"], "guide": ["agent guide", "AGENTS.md"],
                   "decisions": ["decision excerpts"]}
    for topic in guide_names:
        doc = call("get_guidance", {"topic":topic})
        name = next(line[2:] for line in doc["text"].splitlines() if line.startswith("# "))
        yield entry("guidance", topic, name, "document", _guide(topic),
                    aliases=[knowledge.TOPICS[topic].split("/")[-1], *guide_names[topic]],
                    body=doc["text"].split("\n## ", 1)[0])
        for section in doc["sections"]:
            route = _guide(topic, section=section)
            title = fetch(route)["text"].splitlines()[0].lstrip("# ")
            yield entry("guidance", topic + "/" + section, title, topic, route)
    for topic in ("reference", "concepts", "propositions", "formulations"):
        toc = call("get_guidance", {"topic":topic, "section":"index"})
        name = call("get_guidance", {"topic":topic})["text"].splitlines()[0].removeprefix("# ")
        yield entry(topic, topic, name, "index", _guide(topic, section="index"),
                    aliases=[name.removeprefix("CAPE "), topic + ".md"], body="")
        for row in toc["items"]:
            key, title = row["section"], row["title"]
            route = _guide(topic, section=key)
            # Nested headings have their own readings. Avoid matching an entire
            # theme just because a descendant contains a matching sentence.
            text = fetch(route)["text"]
            body = re.split(r"(?m)^#{2,4} ", text.partition("\n")[2], maxsplit=1)[0]
            extra = {}
            if topic == "propositions" and row["level"] == 3:
                extra["claimType"] = text.splitlines()[2].strip("*").split(" · ")[0]
            yield entry(topic, key, title, "section", route,
                        aliases=[title.removeprefix(key + " · ")] if extra else [],
                        body=text.splitlines()[0] + "\n" + body, **extra)
    math = call("get_formalism", {})
    yield entry("formalism", "formalism", "The mathematical formalism of CAPE", "index",
                _target("get_formalism"), aliases=["formalism.md", "read by question"], body="")
    for row in math["items"]:
        key = row["section"]
        questions = [line.split("|")[1].strip() for line in math["text"].splitlines()
                     if f"[§{key} " in line]
        target = _target("get_formalism", section=key)
        yield entry("formalism", key, row["title"], "section", target, questions=questions,
                    aliases=[row["title"].split(". ")[-1]])
        for code, label in {**row["claims"], **row["named"]}.items():
            title = label.split(" · ")[-1]
            if code in row["claims"]:
                kind = re.search(r"^\*\*(\w+) " + code + r" · ", fetch(target)["text"], re.M)[1]
            else:
                kind = label.split(" · ")[0]
            yield entry("formalism", code, title, kind, _target("get_formalism", claim=code),
                        aliases=[label, code + " " + title], body="", section=key)


def _request(args):
    if (type(args) is not dict or not 1 <= len(args) <= 3
            or any(type(k) is not str or len(k) > 6 or k not in ("query", "scope", "cursor")
                   or type(v) is not str for k, v in args.items())):
        raise knowledge.RequestError(HELP)
    query, scope = args.get("query", ""), args.get("scope", "all")
    if (not 1 <= len(query) <= 256 or not query.strip() or len(scope) > 16 or scope not in SCOPES
            or any(unicodedata.category(c) in ("Cs", "Cc") and c not in "\t\r\n" for c in query)):
        raise knowledge.RequestError(HELP)
    cursor = args.get("cursor")
    if cursor is not None and (len(cursor) != 64 or not re.fullmatch("[0-9a-f]{64}", cursor)):
        raise knowledge.RequestError("Invalid search continuation.")
    return scope, query, cursor


def _application_hit(row, recipe_hits, examples):
    choices = [r["arguments"]["slug"] for r in row["recipes"]]
    matches = [s for s in choices if s in recipe_hits]
    if matches:
        best = max(recipe_hits[s][0] for s in matches)
        winners = [s for s in matches if recipe_hits[s][0] == best]
        labels = [t for s in winners for t in recipe_hits[s][2]]
        return (1, "related_recipe", labels, None), winners
    cases = [s for s in choices if s in examples]
    if cases:
        terms = [t for s in cases for t in examples[s]]
        return (1, "application_example", terms, None), cases
    return None, []


def _examples(recipes, words):
    # Combine one concrete example with one term from that recipe. Preserve
    # the two sources of the hint so the caller can decide if it transfers.
    wanted = set(words)
    if words[:1] in (("why",), ("how",)):
        wanted -= {"why", "how", "do", "does", "did", "can", "are", "is", "my", "our", "the", "i", "we"}
    hits = {}
    for slug, subjects in SUBJECTS.items():
        for subject in subjects:
            forms = {subject}
            if subject.endswith("s"):
                forms.add(subject[:-2] if subject.endswith("ches") else subject[:-1])
            rest = wanted - forms
            if not rest or rest == wanted or not any(len(word) > 2 for word in rest):
                continue
            for term in recipes[slug]["searchTerms"]:
                if rest.issubset(_words(term)):
                    hits[slug] = [subject, term]
                    break
            if slug in hits:
                break
    return hits


class Library:
    """Use the eight direct operations unchanged. Discovery is optional and stateless."""
    def __init__(self, readings, data):
        self._readings = readings
        self._recipes = MappingProxyType({r["slug"]: MappingProxyType(dict(
            slug=r["slug"], title=r["title"], searchTerms=tuple(r["searchTerms"]))) for r in data["recipes"]})
        for slug, subjects in SUBJECTS.items():
            if not set(subjects).issubset(_words(readings.call("get_recipe", {"slug":slug})["text"])):
                raise ValueError("Missing worked example in the approved recipe.")
        overview = readings.call("get_overview", {})
        self._credit = overview["credit"]
        self._entries = tuple(_entries(readings.call, data, overview))
        self._chapters = MappingProxyType({r.key: r for r in self._entries if r.scope == "conclusions"})
        ids = {(row.scope, row.key) for row in self._entries}
        if len(ids) != len(self._entries):
            raise ValueError("Duplicate search entry.")
        self._version = knowledge.encode([knowledge.EDITION, knowledge.COMMIT, data["contentId"],
                                          "search-1", PAGE])

    def call(self, tool, arguments):
        if type(tool) is not str or tool != "search_cape":
            return self._readings.call(tool, arguments)
        scope, query, cursor = _request(arguments)
        words = _words(query)
        literal = _normal(query)
        matches = self._matches(scope, literal, words) if words else []
        repair = None
        if scope in ("all", "conclusions") and literal.startswith(("conclusion", "compare")):
            matches, repair = self._references(literal, matches)
        # Bind to this exact request, without sending the user's words back.
        total = len(matches)
        binding = self._version + knowledge.encode([scope, query])
        tokens = [None] + [sha256(binding + str(i).encode()).hexdigest()
                           for i in range(PAGE, total, PAGE)]
        if cursor not in tokens:
            raise knowledge.RequestError("Invalid search continuation. Repeat the original search.")
        page = tokens.index(cursor)
        start = page * PAGE
        scores = [score for score, _ in matches]
        counts = Counter(scores)
        hits = [dict(item, score=score, rank=scores.index(score) + 1, tied=counts[score] > 1)
                for score, item in matches[start:start+PAGE]]
        following = tokens[page + 1] if page + 1 < len(tokens) else None
        result = dict(edition=knowledge.EDITION, scope=scope, credit=self._credit, sourceBase=BASE,
                      status="matches" if hits else "no_match", guidance=ADVICE, total=total,
                      page=page+1, pages=len(tokens), next=following, items=hits)
        if following:
            result["continuation"] = "Repeat this query and scope with next as cursor."
        if not hits:
            result["guidance"] = repair or (
                "No matching reading in this scope. Try a shorter term or a direct ID, "
                "or skip CAPE. A missing match says nothing about feasibility.")
        if len(knowledge.encode(result)) > MAX_SEARCH_BYTES:
            raise ValueError("Search page exceeds its budget.")
        return result

    def _references(self, literal, matches):
        """Resolve whole labels only. Ordinary aliases would also affect bare number searches."""
        pair = _PAIR.fullmatch(literal)
        if pair:
            left, right = (n.zfill(2) for n in pair.groups())
            if left == right:
                return matches, None
            if left not in self._chapters or right not in self._chapters:
                return [], _INDEX
            # One comparison is not a reading. Offer both direct reads in the requested order.
            return [], (f'Read separately with get_conclusion({{"id":"{left}"}}) '
                        f'and get_conclusion({{"id":"{right}"}}).')

        single = _SINGLE.fullmatch(literal)
        if not single:
            return matches, None
        key = single[1].zfill(2)
        chapter = self._chapters.get(key)
        if chapter is None:
            return [], _INDEX if matches else None
        if key == single[1]:
            return matches, None

        # Promote only the intended chapter. Keep secondary matches from the original wording.
        hit = dict(json.loads(chapter.header), reason="exact_alias", terms=["Conclusion " + key])
        others = [(score, row) for score, row in matches
                  if row["scope"] != "conclusions" or row["id"] != key]
        return [(3, hit), *others], None

    def _matches(self, scope, literal, words):
        wanted = frozenset(words)
        recipes = {}
        examples = _examples(self._recipes, words) if scope in ("applications", "all") else {}
        if scope in ("recipes", "applications", "all"):
            for key, row in self._recipes.items():
                hit = _recipe_hit(row, literal, words)
                if hit:
                    recipes[key] = hit
        hits = []
        for row in self._entries:
            if row.scope != scope and scope != "all" and not (scope == "recipe_text" and row.scope == "recipes"):
                continue
            if row.scope == "recipes" and scope != "recipe_text" and row.key in recipes:
                match = (*recipes[row.key], None)
            elif scope == "recipes":
                continue
            else:
                match = row.match(literal, words, wanted)
            header = None
            if row.scope == "applications":
                header = json.loads(row.header)
                related, slugs = _application_hit(header, recipes, examples)
                if related and (not match or match[0] < related[0]):
                    match = related
                    header["matchedRecipes"] = slugs
            if match is None:
                continue
            score, reason, terms, line = match
            header = header or json.loads(row.header)
            if row.scope == "recipes" and (scope == "recipe_text" or row.key not in recipes):
                header["scope"] = "recipe_text"
            if line:
                header["line"] = line
            hits.append((score, dict(header, reason=reason, terms=terms)))
        # Retain the release order for equal scores, including ties spanning pages.
        return sorted(hits, key=lambda pair: -pair[0])


def load():
    return Library(*knowledge.bundled())
