"""MCP contract for the pinned CAPE readings and optional finite models.

The library checks catalogue membership, continuation bindings, model references
and consistency. Discovery needs neither archive access nor an evaluator.
"""

__all__ = ("TOOLS",)


def _record(optional=(), **fields):
    return dict(type="object", properties=fields, additionalProperties=False,
                required=[k for k in fields if k not in optional])


def _array(item, maximum, minimum=0, *, unique=False):
    schema = dict(type="array", items=item, minItems=minimum, maxItems=maximum)
    if unique:
        schema["uniqueItems"] = True
    return schema


def _map(item, maximum, minimum=0, key=None):
    schema = dict(type="object", additionalProperties=item,
                  minProperties=minimum, maxProperties=maximum)
    if key:
        schema["propertyNames"] = key
    return schema


def _integer(minimum, maximum):
    return dict(type="integer", minimum=minimum, maximum=maximum)


def _choice(*options):
    return dict(type="string", enum=list(options))


def _literal(value):
    return dict(type="string", const=value)


def _nullable(schema):
    return dict(anyOf=[schema, {"type": "null"}])


def _describe(schema, text):
    return dict(schema, description=text)


def _tool(name, description, arguments, answer):
    dialect = {"$schema": "https://json-schema.org/draft/2020-12/schema"}
    return dict(name=name, description=description, inputSchema={**dialect, **arguments},
                outputSchema={**dialect, **answer},
                annotations=dict(readOnlyHint=True, destructiveHint=False,
                                 idempotentHint=True, openWorldHint=False))


_TEXT = dict(type="string", minLength=1)
_SELECTOR = dict(_TEXT, maxLength=80)
_EDITION = _literal("v1.0.0")
_LICENSE = _choice("CC-BY-4.0", "CC0-1.0")
_MIT = _literal("MIT")
_CURSOR = dict(type="string", minLength=64, maxLength=64, pattern="^[0-9a-f]{64}$")
_NUMBER = _integer(1, 580)
_CHAPTER = _choice(*(f"{n:02}" for n in range(1, 16)))
_RECIPE = _choice("adapt-cape-to-a-project", "architect-an-agent", "design-an-mcp-server",
                  "diagnose-agent-failure", "eliminate-unnecessary-work",
                  "preserve-future-freedom", "restore-creative-freedom")
_SKILL = ("skill", "guide", "decisions", "conclusions")
_RESEARCH = ("reference", "concepts", "propositions", "formulations")
_READS = ("get_overview", "get_guidance", "list_recipes", "get_recipe", "list_conclusions",
          "get_conclusion", "get_formalism", "get_evidence")
_ARGUMENT = _choice("topic", "section", "slug", "id", "view", "claim", "study", "conclusion")
_CALL = _record(tool=_choice(*_READS), arguments=_map(_SELECTOR, 2, key=_ARGUMENT))
_LINKS = _map(_CALL, 57)
_STUDY_SCOPE = _choice("Full", "Subset", "Report", "Demonstration")
_STUDY_STATUS = _choice("complete", "partial", "stopped", "demonstration")
_CHAPTERS = _array(_CHAPTER, 15, 1, unique=True)
_CITATIONS = dict(id=_CHAPTER, title=_TEXT, claimType=_TEXT, studies=_array(_SELECTOR, 97),
                  chapterLinks=_array(_SELECTOR, 97), limit=_TEXT, limitSource=_TEXT,
                  registry=_TEXT, metadataLicense=_MIT, links=_LINKS, text=_TEXT)
_FOLLOW = " To continue a document, append text verbatim and pass next as the same tool's arguments until null."


def _reading(*variants, **common):
    """Keep shared fields in one closed object. Require each variant's exact remaining keys."""
    kinds = list(dict.fromkeys(kind for kind, _ in variants))
    base = dict(edition=_EDITION, kind=_choice(*kinds), source=_TEXT, credit=_TEXT,
                license=_LICENSE, **common)
    if len(variants) == 1:
        return _record(**base, **variants[0][1])
    optional = {}
    checks = []
    for kind, fields in variants:
        for key, schema in fields.items():
            if key in base or optional.setdefault(key, schema) != schema:
                raise ValueError("Inconsistent CAPE reading schema")
        checks.append(dict(properties=dict(kind=_literal(kind), **dict.fromkeys(fields, {})),
                           required=list(fields), maxProperties=len(base) + len(fields)))
    return dict(_record(optional, **base, **optional), oneOf=checks)


def _page(**selector):
    return dict(text=_TEXT, page=_NUMBER, pages=_NUMBER,
                next=_nullable(_record(**selector, cursor=_CURSOR)))


def _overview():
    answer = _reading(("excerpt", dict(
        text=_TEXT, links=_LINKS, notice=_TEXT,
        applications=_map(_array(_RECIPE, 7, 1), 5, 5),
        guidance=_array(_choice(*_SKILL), 4, 4), decisionSections=_array(_SELECTOR, 6, 6))))
    return _tool("get_overview",
                 "Read the CAPE foundations and starting points for diagnosing limitations, improving "
                 "workflows, adapting guidance, comparing architectures or starting a project. Use recipe slugs "
                 "with get_recipe or decisionSections with get_guidance topic decisions. "
                 "Every reading is available directly. Search and calculations are optional.",
                 _record(), answer)


def _guidance():
    research = _choice(*_RESEARCH)
    section = dict(_SELECTOR, pattern=(
        r"^(?:(?:[1-4]-)?[a-z][a-z-]*|[Cc](?:00[1-9]|0[1-9][0-9]|10[0-9]|11[0-8]))(?![\s\S])"))
    args = _record(("section", "cursor"), topic=_choice(*_SKILL, *_RESEARCH),
                   section=_describe(section, "Exact section key, or index for a research topic."),
                   cursor=_CURSOR)
    # A section is a single reading. Only full research documents have pages.
    short = {
        "skill": ("start-from-the-application", "choose-the-closest-objective", "apply-the-advice"),
        "guide": ("two-foundations", "the-four-fundamental-specifications", "the-operational-synthesis",
                  "the-philosophical-aspiration", "choose-or-improve-the-environment", "control-the-effects",
                  "make-recovery-safe-under-uncertainty", "when-adapting-cape"),
        "decisions": ("one-success-or-every-choice", "three-layers-of-freedom", "four-practical-tests",
                      "make-recovery-safe-under-uncertainty", "worked-example--from-exploration-to-approval",
                      "test-the-advice"),
    }
    choices = [dict(properties=dict(topic=_literal(k), section=_choice(*v))) for k, v in short.items()]
    choices.append(dict(properties=dict(topic=research)))
    args.update(maxProperties=2, dependentSchemas=dict(
        section=dict(oneOf=choices), cursor=dict(properties=dict(topic=research))))
    item = _record(section=_SELECTOR, title=_TEXT, level=_integer(2, 4))
    excerpt = dict(text=_TEXT, links=_LINKS, notice=_TEXT)
    answer = _reading(
        ("document", dict(text=_TEXT, links=_LINKS, sections=_array(_SELECTOR, 8))),
        ("excerpt", excerpt), ("excerpt", dict(excerpt, foundations=_TEXT)),
        ("document", dict(licenseUrl=_TEXT, topic=research, **_page(topic=research))),
        ("index", dict(licenseUrl=_TEXT, items=_array(item, 134, 1))),
        ("excerpt", dict(licenseUrl=_TEXT, section=_SELECTOR, text=_TEXT)))
    return _tool("get_guidance",
                 "Read the official CAPE skill, agent guide, decisions or compact conclusions. "
                 "Use sections from a full reading where available. For reference, concepts, "
                 "propositions or formulations, use section index to find keys or omit it for the full text."
                 + _FOLLOW, args, answer)


def _recipes():
    row = _record(slug=_RECIPE, title=_TEXT, objective=_TEXT, conclusions=_CHAPTERS)
    return [
        _tool("list_recipes", "Find the seven CAPE recipe slugs, objectives and related conclusion IDs.",
              _record(), _reading(("index", dict(items=_array(row, 7, 7), metadataLicense=_MIT, notice=_TEXT)))),
        _tool("get_recipe",
              "Read an exact CAPE skill recipe with its test, what could change the advice and follow-up "
              "readings in links. Choose any combination of readings. No project changes.",
              _record(slug=_RECIPE), _reading(("document", dict(text=_TEXT, links=_LINKS,
                                                                conclusions=_CHAPTERS)))),
    ]


def _conclusions():
    row = _record(id=_CHAPTER, title=_TEXT, question=_TEXT, type=_TEXT)
    answer = _reading(
        ("excerpt", dict(text=_TEXT, links=_LINKS, notice=_TEXT, claimType=_TEXT,
                         chapter=_TEXT, evidence=_TEXT)),
        ("chapter", dict(_CITATIONS, licenseUrl=_TEXT)))
    return [
        _tool("list_conclusions", "Find all 15 CAPE conclusions by question, title, claim type and two-digit ID.",
              _record(), _reading(("index", dict(items=_array(row, 15, 15), notice=_TEXT)))),
        _tool("get_conclusion",
              "Read a CAPE skill excerpt with qualifications and citations. Set view to chapter for "
              "the full argument. Pass the same ID as conclusion to get_evidence for its support and limits.",
              _record(("view",), id=_CHAPTER, view=_literal("chapter")), answer),
    ]


def _selection(sections, **selectors):
    # Empty object selects the index. Each other selector stands alone,
    # except an exact edition-bound continuation of section all.
    args = _record(("section", "cursor", *selectors), section=_choice(*sections, "all"),
                   **selectors, cursor=_CURSOR)
    rules = {name: dict(maxProperties=1) for name in selectors}
    rules["cursor"] = dict(properties=dict(section=_literal("all")), required=["section"])
    return dict(args, dependentSchemas=rules)


def _formalism():
    sections = ("foundations", *map(str, range(1, 11)))
    section = _choice(*sections)
    claim = dict(_SELECTOR, pattern=(
        r"^(?:A[1-4]|D(?:[1-9]|1[0-4])|H1|I[1-5]|M[1-8]|T[1-9]|[a-z]+(?:-[a-z0-9]+)*)(?![\s\S])"))
    labels = _map(_TEXT, 49)
    item = _record(section=section, title=_TEXT, claims=labels, named=labels)
    context = _record(section=section, text=_TEXT, source=_TEXT)
    reading = dict(section=section, text=_TEXT, claims=labels, context=_map(context, 5))
    answer = _reading(
        ("index", dict(text=_TEXT, items=_array(item, 11, 11))),
        ("document", _page(section=_literal("all"))),
        ("section", reading), ("section", dict(reading, claim=claim)),
        ("section", dict(reading, claim=claim, label=_TEXT)), licenseUrl=_TEXT)
    return _tool("get_formalism",
                 "Call with {} for the CAPE question and claim index. Choose a section or a key from "
                 "claims or named (e.g. T2) for its parent argument, conditions and context. "
                 "Use section all for the full text." + _FOLLOW,
                 _selection(sections, claim=claim), answer)


def _evidence():
    study = _describe(dict(_SELECTOR, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ,.?\u00b7]*(?![\s\S])"),
                      "Exact study ID or unambiguous indexed title. Distinguish the two 10F IDs.")
    row = _record(id=_SELECTOR, title=_TEXT, scope=_STUDY_SCOPE, status=_STUDY_STATUS)
    registry = dict(registry=_TEXT, metadataLicense=_MIT)
    answer = _reading(
        ("index", dict(**registry, items=_array(row, 97, 97), demonstrations=_TEXT, scopeNote=_TEXT)),
        ("document", _page(section=_literal("all"))),
        ("excerpt", _CITATIONS),
        ("excerpt", dict(**registry, study=_SELECTOR, title=_TEXT, scope=_STUDY_SCOPE, status=_STUDY_STATUS,
                         scopeNote=_TEXT, citedBy=_array(_CHAPTER, 15), text=_TEXT,
                         lines=_array(_array(_integer(1, 100_000), 2, 2), 4, 1))),
        licenseUrl=_TEXT)
    return _tool("get_evidence",
                 "Call with {} for the 89 CAPE investigations and eight demonstrations. Choose a study for "
                 "its status, result, boundary and source lines, or a conclusion for its evidence and study IDs. "
                 "Stopped comparisons have no paired verdict. Use section all for all conclusion evidence."
                 + _FOLLOW, _selection((), conclusion=_CHAPTER, study=study), answer)


def _search():
    scopes = ("all", "recipes", "applications", "guidance", "conclusions", "formalism",
              "evidence", *_RESEARCH, "recipe_text")
    # Python strip() and ECMAScript whitespace differ, including on U+FEFF.
    query = dict(_TEXT, maxLength=256, pattern=(
        r"^(?=[\s\S]*[^\t\n\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000])"
        r"[^\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\ud800-\udfff]+(?![\s\S])"))
    args = _record(("scope", "cursor"), query=query,
                   scope=_describe(_choice(*scopes), "Defaults to all. Use recipes for CLI terms or recipe_text for prose."),
                   cursor=_CURSOR)
    extra = dict(line=_integer(1, 100_000), conclusions=_CHAPTERS, objective=_TEXT, guidance=_TEXT,
                 recipes=_array(_CALL, 7, 1), matchedRecipes=_array(_RECIPE, 7, 1),
                 brief=_CALL, evidence=_CALL, claimType=_TEXT, limit=_TEXT, section=_SELECTOR,
                 status=_STUDY_STATUS, scopeNote=_TEXT)
    hit = _record(extra, id=_TEXT, title=_TEXT, type=_TEXT, scope=_choice(*scopes[1:]),
                  next=_CALL, source=_TEXT, license=_LICENSE, score=_integer(0, 4), rank=_NUMBER,
                  tied={"type": "boolean"}, reason=_TEXT, terms=_array(_TEXT, 256, 1), **extra)
    answer = _record(("continuation",), edition=_EDITION, sourceBase=_TEXT, credit=_TEXT,
                     scope=_choice(*scopes), status=_choice("matches", "no_match"), guidance=_TEXT,
                     total=_integer(0, 580), page=_NUMBER, pages=_NUMBER, next=_nullable(_CURSOR),
                     continuation=_TEXT, items=_array(hit, 7))
    return _tool("search_cape",
                 "Find CAPE readings by objective, question, term or ID. Each hit explains its rank and "
                 "offers a direct next call. Ties can span pages. Repeat query and scope with the top-level "
                 "next as cursor until null. A miss says nothing about feasibility. Suggestions grant no authority.",
                 args, answer)


# Finite models. IDs are case-sensitive. Every price counts whole calls.
_ID = dict(_TEXT, maxLength=16, pattern=r"^[A-Za-z][A-Za-z0-9_]*(?![\s\S])")
_LONG_ID = dict(_ID, maxLength=32)
_COST = _integer(0, 1_000)
_ALLOWANCE = _integer(0, 1_000_000)
_PRICES = _map(_COST, 4, 1, _ID)
_ACTIONS = _describe(_PRICES, "Action ID to complete response cost in calls.")
_MENU = _array(_ID, 4, unique=True)


def _calculator(name, description, model, conclusion, rule, statuses, witness, **fields):
    links = _record(
        conclusion=_record(tool=_literal("get_conclusion"), arguments=_record(id=_literal(conclusion))),
        formalism=_record(tool=_literal("get_formalism"), arguments=_record(section=_literal("4"))))
    answer = _record(tool=_literal(name), contract=_literal("cape-finite/1"), unit=_literal("call"),
                     rule=_literal(rule), status=statuses, scope=_TEXT, boundary=_TEXT, links=links,
                     witness=witness, **fields)
    return _tool(name, description + " Check the supplied model separately. No authority to act.",
                 _record(model=model), answer)


def _context():
    world = _record(full=_ID, summary=_ID, allow=_describe(
        _map(_MENU, 3, 1, _ID), "Every query ID to its allowed action IDs, possibly empty."))
    model = _record(
        budget=_describe(_COST, "Total calls for recovery and response."),
        actions=_ACTIONS, queries=_array(_ID, 3, 1, unique=True),
        worlds=_describe(_map(world, 5, 1, _ID),
                         "All possible worlds by ID. Each full observation class maps to one summary class."),
        recovery=_describe(dict(anyOf=[_COST, _literal("none"), {"type": "null"}]),
                           "Cost to restore the full class reliably in time. Use 'none' if unavailable or null if unresolved."))
    menus = _map(_map(_MENU, 3, 1, _ID), 5, 1, _ID)
    witness = _record(
        full=menus, direct=menus, recovered=_nullable(menus),
        previous=_array(_array(_ID, 2, 2), 15), lost=_array(_array(_ID, 3, 3), 48),
        policy=_nullable(_map(_choice("restore", "keep"), 5, 1, _ID)))
    return _calculator(
        "evaluate_context_loss",
        "Check a CAPE handoff for newly lost choices versus previously empty menus. Decide recovery once "
        "per summary before one future question is revealed. Protect every previously affordable choice.",
        model, "03", "handoff", _choice("preserved", "restored", "loss", "unknown"), witness,
        missing=_array(_literal("recovery"), 1))


def _information():
    world = _record(allow=_describe(_MENU, "Allowed action IDs, possibly empty."),
                    seen=_describe(_map(_nullable(_ID), 4, 1, _ID),
                                   "Every field ID to its observed value ID or null for a missing value."))
    model = _record(
        budget=_describe(_COST, "Total calls for observations and response."), actions=_ACTIONS,
        fields=_describe(_PRICES, "Field ID to observation cost in calls."),
        worlds=_describe(_map(world, 5, 1, _ID), "All possible worlds by ID."),
        mode=_describe(_choice("one", "preserve"),
                       "one requires a shared affordable action per group. preserve also retains every prior choice."))
    fields = _array(_ID, 4, unique=True)
    minima = _nullable(_array(fields, 16))
    cell = _record(worlds=_array(_ID, 5, 1, unique=True), choices=_MENU)
    row = _record(fields=fields, cost=_integer(0, 4000), cells=_array(cell, 5),
                  state=_choice("yes", "no", "unknown"))
    return _calculator(
        "identify_required_information",
        "Find minimal and cheapest sufficient sets of CAPE observations, including the empty set. "
        "Choose one timely set before responding. Reading may change only information and remaining calls. "
        "Missing values can leave the answer unknown.",
        model, "05", "observable_choice", _choice("ok", "none", "unknown"), _array(row, 16, 2),
        missing=_array(_array(_ID, 2, 2), 20), minimal=minima, cheapest=minima, required=_nullable(fields))


def _freedom():
    def policies(item):
        return _map(item, 16, 1, _LONG_ID)

    def requests(item):
        return _map(item, 32, 1, _LONG_ID)

    flag = {"type": ["boolean", "null"]}
    branch = _record(
        cost=_describe(_nullable(_ALLOWANCE), "Worst additional calls, including recovery and verification."),
        authorized=_describe(flag, "Every admitted execution respects authority."),
        delivers=_describe(flag, "Every execution delivers and verifies. Refusal is false."))
    ids = _array(_LONG_ID, 32, 1, unique=True)
    model = _record(
        budget=_describe(_ALLOWANCE, "Total call allowance."),
        preparation=_describe(_ALLOWANCE, "Fixed authorized calls before disclosure."),
        requests=_describe(ids, "All possible request IDs, including permitted refusals."),
        required=_describe(ids, "Subset of requests promised delivery."),
        policies=_describe(policies(requests(branch)),
                           "Policy ID to request ID to facts. Cover every request in each implementable "
                           "policy. Use null for an unresolved cost, authority or delivery."))
    total = _nullable(_integer(0, 2_000_000))
    verdict = _choice("pass", "fail", "unknown")
    passing = _array(_LONG_ID, 16, unique=True)
    blocker = _record(request=_LONG_ID, reason=_choice("authority", "budget", "delivery"),
                      scope=_choice("joint", "singleton"), verdict=_choice("fail", "unknown"))
    name = "check_future_freedom"
    rule = "CAPE v1.0.0 D2–D5 · Conclusion 02"
    witness = _record(
        tool=_literal(name), definition=_literal(rule), verdict=verdict, scope=_TEXT,
        budget=_ALLOWANCE, preparation=_ALLOWANCE, preparationExcess=_ALLOWANCE, required=ids,
        totals=policies(requests(total)), shortfalls=policies(requests(total)), thresholds=policies(total),
        eligibility=policies(verdict), promises=policies(verdict), blockers=policies(_array(blocker, 96)),
        witnesses=passing, singletons=requests(verdict), singletonWitnesses=requests(passing))
    return _calculator(
        name, "Check whether one supplied CAPE policy chosen before disclosure guarantees the whole promise "
        "for one later request. Every branch, including refusals, must be authorized and affordable. "
        "Compare joint and individual witnesses.", model, "02", rule, verdict, witness)


TOOLS = [_overview(), _guidance(), *_recipes(), *_conclusions(), _formalism(), _evidence(),
         _search(), _context(), _information(), _freedom()]
