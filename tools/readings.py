"""Build CAPE reading selectors and citations from verified text in memory."""

from collections import Counter
import json
import re

TOPICS = {
    "skill": "SKILL.md",
    "guide": "references/guide.md",
    "decisions": "references/decisions.md",
    "conclusions": "references/conclusions.md",
}
FORMALISM = "FORMALISM.md"
EVIDENCE = "research/conclusions/evidence.md"
GUIDANCE = {
    "reference": "REFERENCE.md",
    "concepts": "research/concepts/README.md",
    "propositions": "research/concepts/PROPOSITIONS.md",
    "formulations": "research/concepts/FORMULATIONS.md",
}
STATUS = {"Full": "complete", "Subset": "partial", "Report": "stopped",
          "Demonstration": "demonstration"}
SCOPE_NOTE = {
    "Full": "The stated comparison can be checked offline. A forecast may still have missed.",
    "Subset": "Only the retained subset supports offline checks. Respect the stated omissions.",
    "Report": "Collection stopped. The report supports inspection only and no paired verdict.",
    "Demonstration": "The result applies to the constructed example under its stated assumptions.",
}
SCOPE = {"Full": "Full study", "Subset": "Portable subset", "Report": "Reported evidence"}
# Reviewed public line ranges pair each result with its boundary. A different
# edition must choose these again. Retain the missed forecast and protocol correction.
DEMOS = {
    "D01": [(11, 13), (47, 47), (165, 165)],
    "D02": [(11, 13), (140, 140)],
    "D03": [(13, 15), (199, 201)],
    "D04": [(13, 17), (218, 218)],
    "D05": [(15, 15), (21, 31), (256, 256)],
    "D06": [(13, 19), (215, 215)],
    "D07": [(13, 17), (220, 220)],
    "D08": [(11, 11), (25, 25), (36, 40), (138, 138)],
}
# Supply the supporting definitions from other sections with the local
# argument. A whole parent section accompanies every label, including proofs.
CONTEXT = {
    "2": ("D1",),
    "3": ("A1", "D2", "D3"),
    "4": ("D3",),
    "5": ("D3", "D5", "A3"),
    "6": ("M3", "D8"),
    "7": ("D5", "A3", "M3", "D8"),
    "8": ("A4", "D5", "A3", "D10", "M6"),
    "9": ("A1", "D5", "A3"),
    "10": ("H1", "D9", "D14"),
}
# Include unnumbered qualifications before the next result or example.
CONTEXT_END = {"D1": "**Model M1 ·", "M3": "**Definition D8 ·",
               "D9": "**Counterexample · A match at one target.",
               "M6": "**Definition D11 ·"}
LABEL = re.compile(r"^\*\*(?:Definition|Model|Assumption|Theorem|Identity|Hypothesis) "
                   r"([A-Z]\d+) · (.+?)\.\*\*", re.M)


def _slug(title):
    return re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")


def _headings(text):
    headers = list(re.finditer(r"^(#{2,4}) (.+)$", text, re.M))
    for i, header in enumerate(headers):
        depth = len(header[1])
        end = next((h.start() for h in headers[i+1:] if len(h[1]) <= depth), len(text))
        # An explicit anchor immediately before the next heading belongs to it.
        body = re.sub(r'\n<a id="[^"]+"></a>\s*\Z', '\n', text[header.start():end])
        yield depth, header[2], body.rstrip() + "\n"


def _pages(tool, args, metadata, text, cursors):
    """Keep entire top-level arguments together. Retain every separator byte."""
    chunks = []
    for block in re.split(r"(?m)(?=^## )", text):
        if chunks and len((chunks[-1] + block).encode()) <= 18 * 1024:
            chunks[-1] += block
        else:
            chunks.append(block)
    # Page 1 uses the base arguments. The edition fixes the opaque selectors
    # for pages 2 onward, in order, so saved continuations stay usable.
    if len(chunks) != len(cursors) + 1:
        raise ValueError("Unexpected page boundaries.")
    here = args
    for index, chunk in enumerate(chunks, 1):
        following = dict(args, cursor=cursors[index - 1]) if index < len(chunks) else None
        yield tool, here, dict(metadata, page=index, pages=len(chunks), next=following, text=chunk)
        here = following


def _guidance(topic, path, text, cite, cursors):
    tool = "get_guidance"
    base = {"topic": topic}
    yield from _pages(tool, base, cite(path, "document", topic=topic), text, cursors)
    items = []
    for depth, title, part in _headings(text):
        anchor = key = _slug(title)
        if topic == "propositions" and depth == 3:
            key = title.split()[0]
            anchor = key.lower()
        items.append(dict(section=key, title=title, level=depth))
        entry = cite(path, "excerpt", anchor, text=part, section=key)
        yield tool, dict(base, section=key), entry
        if topic == "propositions" and depth == 3:
            yield tool, dict(base, section=anchor), entry
        if topic == "reference":
            for alias in re.findall(r'^<a id="([^"]+)"></a>\n\n' + re.escape(part.splitlines()[0]) + '$', text, re.M):
                yield tool, dict(base, section=alias), entry
    yield tool, dict(base, section="index"), cite(path, "index", items=items)


def _formalism(text, cite, cursors):
    tool = "get_formalism"
    yield from _pages(tool, {"section": "all"}, cite(FORMALISM, "document"), text, cursors)
    sections, definitions, index = {}, {}, []
    for level, title, body in _headings(text):
        if level != 2:
            continue
        if title == "Read by question":
            guide = body
            continue
        section = "foundations" if title == "The two foundations" else title.split(".")[0]
        claims = dict(LABEL.findall(body))
        # Preserve the author's claim codes. A named example or corollary
        # gets a heading selector, never an invented theorem number.
        named = {}
        for label in re.findall(r"^\*\*([^*\n]+?)\.\*\*", body, re.M):
            if re.match(r"\w+ [A-Z]\d+ · ", label):
                continue
            if " · " in label or label in ("Restricted converse to T2", "Proposed test of H1"):
                named[_slug(label.split(" · ")[-1])] = label
        sections[section] = (title, body, claims, named)
        index.append(dict(section=section, title=title, claims=claims, named=named))
        for match in LABEL.finditer(body):
            tail = body[match.start():]
            if match[1] == "H1":
                block = tail.strip()
            elif match[1] in CONTEXT_END:
                block = tail[:tail.index("\n" + CONTEXT_END[match[1]])].strip()
            else:
                block = re.split(r"\n(?=^(?:\*\*|### ))", tail, maxsplit=1, flags=re.M)[0].strip()
            definitions[match[1]] = dict(section=section, text=block,
                                         source=cite(FORMALISM, "excerpt", _slug(title))["source"])
    if len(definitions) != 41 or set(sections) != {"foundations", *map(str, range(1, 11))}:
        raise ValueError("Unexpected formalism inventory.")
    yield tool, {}, cite(FORMALISM, "index", "read-by-question", text=guide, items=index)
    for section, (title, body, claims, named) in sections.items():
        supporting = {key: definitions[key] for key in CONTEXT.get(section, ())}
        entry = cite(FORMALISM, "section", _slug(title), section=section, text=body,
                     claims=claims, context=supporting)
        yield tool, {"section": section}, entry
        for key in claims:
            yield tool, {"claim": key}, dict(entry, claim=key)
        for key, label in named.items():
            yield tool, {"claim": key}, dict(entry, claim=key, label=label)


def _study_passages(row, text):
    if row["scope"] == "Demonstration":
        return DEMOS[row["id"]]
    lines = text.splitlines()
    heading = lines.index("## " + SCOPE[row["scope"]])
    # Keep all material between the question and the scope heading, including
    # post-run comparisons. Omit file inventories and reproduction commands.
    limit = next(i for i in range(heading + 1, len(lines)) if lines[i].startswith(
        ("The comparison holds under", "The check uses the retained", "**Inspection only.")))
    start = limit if row["scope"] == "Report" else limit - 2
    # Same job IDs, different orderings. Keep the public pairing warning.
    spans = [(5, heading - 1)]
    for i in range(heading, start):
        if "`modelJobs`" in lines[i]:
            spans.append((i + 1, i + 1))
    return spans + [(start + 1, limit + 1)]


def _studies(records, texts, cite):
    tool = "get_evidence"
    items = []
    choices = []
    for row in records:
        key = row["id"]
        path = row["path"] + "/README.md"
        text = texts[path]
        lines = text.splitlines()
        title = lines[0].removeprefix("# ")
        scope = row["scope"]
        items.append(dict(id=key, title=title, scope=scope, status=STATUS[scope]))
        spans = _study_passages(row, text)
        excerpts = ["\n".join(lines[a-1:b]) for a, b in spans]
        if any(not excerpt or "```" in excerpt for excerpt in excerpts):
            raise ValueError("Unexpected evidence excerpt.")
        result = cite(path, "excerpt", study=key, title=title, scope=scope, status=STATUS[scope],
                      scopeNote=SCOPE_NOTE[scope], citedBy=row["citedBy"],
                      registry=cite("scripts/collection.json", "index")["source"], metadataLicense="MIT",
                      text="\n\n".join(excerpts), lines=spans)
        choices.append((key, title, result))
    # Retain both 10F studies. A title such as "Replication" is ambiguous.
    shorts = Counter(title.partition(" · ")[2] for _, title, _ in choices)
    for key, title, result in choices:
        yield tool, {"study": key}, result
        if title != key:
            yield tool, {"study": title}, result
        if result["scope"] == "Demonstration" and title.startswith("The "):
            yield tool, {"study": title[4:]}, result
        short = title.partition(" · ")[2]
        if short and shorts[short] == 1 and title.startswith(key + " · "):
            yield tool, {"study": short}, result
    yield tool, {}, cite("experiments/README.md", "index", "evidence", items=items,
                         demonstrations=cite("demonstrations/README.md", "index")["source"],
                         registry=cite("scripts/collection.json", "index")["source"],
                         metadataLicense="MIT",
                         scopeNote="Status describes the available evidence, not whether a prediction held. "
                                   "Stopped comparisons have no paired verdict.")


def _conclusions(chapters, records, texts, cite, cursors):
    evidence = texts[EVIDENCE]
    yield from _pages("get_evidence", {"section": "all"}, cite(EVIDENCE, "document"), evidence, cursors)
    parts = re.split(r'(?m)^<a id="evidence-(\d\d)"></a>\n\n', evidence)[1:]
    entries = dict(zip(parts[::2], parts[1::2], strict=True))
    for chapter in chapters:
        key = chapter["id"]
        path = chapter["source"]
        text = texts[path]
        article = entries[key].split("\n[Back to the questions]", 1)[0].rstrip() + "\n"
        if not (text.startswith(f'# {key} · {chapter["title"]}\n')
                and article.startswith(f'### {key} · {chapter["title"]}\n')):
            raise ValueError("Inconsistent chapter and evidence headings.")
        citations = [r["id"] for r in records if key in r["citedBy"]]
        # The collection's curated citations and each chapter's direct links
        # answer different questions. Keep both sets independently selectable.
        direct = [r["id"] for r in records if f"../../{r['path']}/" in text]
        common = dict(id=key, title=chapter["title"], claimType=chapter["type"],
                      studies=citations, chapterLinks=direct, limit=chapter["limits"],
                      registry=cite("scripts/collection.json", "index")["source"], metadataLicense="MIT",
                      limitSource=cite(chapter["limitsSource"], "excerpt", "conclusions")["source"])
        chapter_call = {"tool": "get_conclusion", "arguments": {"id": key, "view": "chapter"}}
        evidence_call = {"tool": "get_evidence", "arguments": {"conclusion": key}}
        yield "get_conclusion", chapter_call["arguments"], cite(
            path, "chapter", text=text, links={"evidence": evidence_call}, **common)
        yield "get_evidence", evidence_call["arguments"], cite(
            EVIDENCE, "excerpt", "evidence-" + key, text=article, links={"chapter": chapter_call}, **common)


def _links(text):
    """Attach next calls to author-supplied links without changing the Markdown."""
    links = {}
    for href in re.findall(r"\]\(([^)\n]+)\)", text):
        if href.startswith("https://creativecommons.org/"):
            continue
        path, _, anchor = href.removeprefix("references/").partition("#")
        topic = path.removesuffix(".md")
        if topic.startswith("recipe-"):
            tool, args = "get_recipe", {"slug": topic[7:]}
        elif topic == "conclusions" and anchor:
            tool, args = "get_conclusion", {"id": anchor.removeprefix("conclusion-")}
        else:
            tool, args = "get_guidance", {"topic": topic}
            if anchor:
                args["section"] = anchor
        links[href] = {"tool": tool, "arguments": args}
    return links


def _sections(text, pattern):
    """Split at peer headings without splitting their nested examples."""
    body = text.rsplit("\n---\n", 1)[0]
    matches = list(re.finditer(pattern, body, re.MULTILINE))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        yield m.group(1), body[m.start():end].rstrip() + "\n"


def _skill(docs, data, base, edition):
    def result(path, kind, *, text=None, anchor="", **fields):
        src = "skills/cape/" + path + ("#" + anchor if anchor else "")
        out = dict(edition=edition, kind=kind, credit=data["notices"]["credit"], source=base + src,
                   license="CC0-1.0" if path == TOPICS["guide"] else "CC-BY-4.0", **fields)
        if kind != "document":
            # Standalone selections need the original adaptation and license notice too.
            out["notice"] = docs[path].rsplit("\n---\n", 1)[1].strip()
        if text is not None:
            out.update(text=text, links=_links(text))
        return out

    entry = docs["SKILL.md"]
    intro = entry.split("## Choose the closest objective", 1)[0].rstrip() + "\n"
    # Derive the five examples and their starting points from the skill itself.
    applications = {}
    for label, line in re.findall(r"^- \*\*(.+?)\*\* · (.+)$", intro, re.MULTILINE):
        titles = re.findall(r"\*([^*]+)\*", line)
        applications[label] = [next(r["slug"] for r in data["recipes"] if r["title"] == title)
                               for title in titles]
    overview = result("SKILL.md", "excerpt", text=intro, applications=applications,
                      guidance=list(TOPICS))
    overview["links"]["#apply-the-advice"] = {
        "tool": "get_guidance", "arguments": {"topic": "skill", "section": "apply-the-advice"}}
    for topic, path in TOPICS.items():
        text = docs[path]
        sections = []
        if topic in ("decisions", "guide", "skill"):
            pattern = r"^### (.+)$" if topic == "decisions" else r"^## (.+)$"
            for title, part in _sections(text, pattern):
                section = _slug(title)
                sections.append(section)
                reading = result(path, "excerpt", text=part, anchor=section)
                if topic == "skill" and section == "apply-the-advice":
                    # The excerpt explicitly asks the agent to quote "both foundations above".
                    start = intro.index("**The Effective Intelligence Hypothesis**")
                    end = intro.index("Start with the user's objective.")
                    reading["foundations"] = intro[start:end].strip()
                yield "get_guidance", {"topic": topic, "section": section}, reading
        if topic == "decisions":
            overview["decisionSections"] = sections
        yield "get_guidance", {"topic": topic}, result(path, "document", text=text, sections=sections)
    yield "get_overview", {}, overview

    recipes = []
    for recipe in data["recipes"]:
        slug = recipe["slug"]
        recipes.append({k: recipe[k] for k in ("slug", "title", "objective", "conclusions")})
        path = f"references/recipe-{slug}.md"
        yield "get_recipe", {"slug": slug}, result(path, "document", text=docs[path],
                                                   conclusions=recipe["conclusions"])
    yield "list_recipes", {}, result("SKILL.md", "index", anchor="choose-the-closest-objective",
                                    items=recipes, metadataLicense="MIT")

    path = TOPICS["conclusions"]
    excerpts = dict(_sections(docs[path], r'^<a id="conclusion-([0-9]{2})"></a>$'))
    chapters = []
    for chapter in data["conclusions"]:
        number = chapter["id"]
        part = excerpts[number]
        chapters.append({k: chapter[k] for k in ("id", "title", "question", "type")})
        yield "get_conclusion", {"id": number}, result(
            path, "excerpt", text=part, anchor="conclusion-" + number,
            claimType=chapter["type"], chapter=chapter["source"], evidence=chapter["evidence"])
    yield "list_conclusions", {}, result(path, "index", items=chapters)


def readings(texts, catalogue, sources):
    """Yield (tool, arguments, reading) triples for this edition."""
    research = sources["research"]
    edition = research["edition"]
    base = f"{research['repository']}/blob/{research['commit']}/"
    cursors = sources["continuations"]

    def cite(path, kind, anchor="", **fields):
        if path not in texts:
            raise ValueError("Missing cited document.")
        return dict(edition=edition, kind=kind, credit=catalogue["notices"]["credit"],
                    license="CC-BY-4.0", licenseUrl="https://creativecommons.org/licenses/by/4.0/",
                    source=base + path + ("#" + anchor if anchor else ""), **fields)

    skill = {key.removeprefix("skills/cape/"): text for key, text in texts.items()
             if key.startswith("skills/cape/")}
    names = set(TOPICS.values()) | {f"references/recipe-{r['slug']}.md" for r in catalogue["recipes"]}
    if skill.keys() != names or f"<!-- catalogue {catalogue['contentId']} -->" not in skill["SKILL.md"]:
        raise ValueError("Mismatched skill and catalogue.")
    records = json.loads(texts["scripts/collection.json"])
    if Counter(r["scope"] for r in records) != Counter(Full=49, Subset=38, Report=2, Demonstration=8):
        raise ValueError("Unexpected research collection.")
    yield from _skill(skill, catalogue, base, edition)
    yield from _conclusions(catalogue["conclusions"], records, texts, cite, cursors[EVIDENCE])
    yield from _studies(records, texts, cite)
    yield from _formalism(texts[FORMALISM], cite, cursors[FORMALISM])
    for topic, path in GUIDANCE.items():
        yield from _guidance(topic, path, texts[path], cite, cursors[path])
