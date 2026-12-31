"""Bounded decision models. Inputs have already passed the calculator contract."""
from itertools import combinations


def _partition(worlds, observation):
    groups = {}
    for world in sorted(worlds):
        groups.setdefault(observation(world), []).append(world)
    return groups


def _common(actions, remaining, menus):
    available = {a for a, charge in actions.items() if charge <= remaining}
    for menu in menus:
        available.intersection_update(menu)
    return sorted(available)


def context_loss(model):
    worlds, budget = model["worlds"], model["budget"]
    originals = _partition(worlds, lambda w: worlds[w]["full"])
    summaries = _partition(worlds, lambda w: worlds[w]["summary"])
    retained = {f: worlds[group[0]]["summary"] for f, group in originals.items()}

    def choices(groups, charge):
        return {label: {q: _common(model["actions"], budget - charge,
                                    (worlds[w]["allow"][q] for w in group))
                        for q in sorted(model["queries"])}
                for label, group in sorted(groups.items())}

    full, direct = choices(originals, 0), choices(summaries, 0)
    price = model["recovery"]
    recovered = choices(originals, price) if type(price) is int else None
    lost, previous = [], []
    for f, answers in full.items():
        for q, menu in answers.items():
            if not menu:
                previous.append([f, q])
            lost.extend([f, q, a] for a in menu if a not in direct[retained[f]][q])

    # One choice for a summary precedes knowing either the full class or
    # the future query. Pay for recovery on every affected continuation.
    needs = {retained[f] for f, _, _ in lost}
    status = "preserved"
    policy = {s: "restore" if s in needs else "keep" for s in direct}
    if needs:
        if recovered is not None and all(recovered[f] == full[f] for f in full if retained[f] in needs):
            status = "restored"
        else:
            status = "unknown" if price is None else "loss"
            policy = None
    return dict(rule="handoff", status=status, missing=["recovery"] if status == "unknown" else [],
                witness=dict(full=full, direct=direct, recovered=recovered,
                             previous=previous, lost=lost, policy=policy))


def required_information(model):
    actions, worlds, costs = model["actions"], model["worlds"], model["fields"]
    budget = model["budget"]
    fields = sorted(costs)
    original = {w: _common(actions, budget, [worlds[w]["allow"]]) for w in worlds}
    missing = [[w, f] for w in sorted(worlds) for f in fields if worlds[w]["seen"][f] is None]

    def evaluate(subset):
        price = sum(costs[f] for f in subset)
        cells = []
        state = "no"
        if price <= budget:
            # No possible completion separates more worlds than assigning
            # each missing observation its own value. This tests impossibility
            # only. It cannot certify that the actual readings separate them.
            def vector(w):
                seen = worlds[w]["seen"]
                return tuple(seen[f] if seen[f] is not None else (w, f) for f in subset)

            state = "unknown" if any(f in subset for _, f in missing) else "yes"
            for group in _partition(worlds, vector).values():
                shared = _common(actions, budget - price, (original[w] for w in group))
                cells.append(dict(worlds=group, choices=shared))
                if not shared or (model["mode"] == "preserve" and
                                  any(original[w] != shared for w in group)):
                    state = "no"
        return dict(fields=list(subset), cost=price, cells=cells, state=state)

    rows = [evaluate(s) for n in range(len(fields)+1) for s in combinations(fields, n)]
    certain = [r for r in rows if r["state"] == "yes"]
    # Extra readings may consume the response allowance. Never infer a
    # superset succeeds from a successful subset, or conversely.
    def dominated(row):
        return any(set(p["fields"]) < set(row["fields"]) for p in certain)

    result = dict(rule="observable_choice", missing=missing, witness=rows)
    if any(r["state"] == "unknown" and not dominated(r) for r in rows):
        return dict(result, status="unknown", minimal=None, cheapest=None, required=None)
    minima = [r for r in certain if not dominated(r)]
    if not minima:
        return dict(result, status="none", minimal=[], cheapest=[], required=None)
    least = min(r["cost"] for r in minima)
    return dict(result, status="ok", minimal=[r["fields"] for r in minima],
                cheapest=[r["fields"] for r in minima if r["cost"] == least],
                required=[f for f in fields if all(f in r["fields"] for r in minima)])


def future_freedom(model):
    budget, prep = model["budget"], model["preparation"]
    requests, required = sorted(model["requests"]), set(model["required"])
    policies = sorted(model["policies"])
    totals, shortfalls, thresholds, blockers = {}, {}, {}, {}
    eligibility, promises = {}, {}
    singles = {g: {} for g in requests}

    def verdict(issues):
        flags = {b["verdict"] for b in issues}
        return "fail" if "fail" in flags else "unknown" if flags else "pass"

    def any_policy(results):
        values = results.values()
        return "pass" if "pass" in values else "unknown" if "unknown" in values else "fail"

    def passing(results):
        return [p for p in policies if results[p] == "pass"]

    for p in policies:
        totals[p], shortfalls[p], blockers[p] = {}, {}, []
        for g in requests:
            branch = model["policies"][p][g]
            extra = branch["cost"]
            total = None if extra is None else prep + extra
            totals[p][g] = total
            shortfalls[p][g] = None if total is None else max(0, total - budget)
            fits = (False if prep > budget else None) if total is None else total <= budget
            for key, value in (("authority", branch["authorized"]), ("budget", fits),
                               ("delivery", branch["delivers"])):
                if value is not True:
                    scope = "singleton" if key == "delivery" and g not in required else "joint"
                    blockers[p].append(dict(request=g, reason=key, scope=scope,
                                            verdict="unknown" if value is None else "fail"))

        # The same rule has to be safe and affordable on every admitted
        # branch, including refusals. Only delivery is conditional on demand.
        issues = blockers[p]
        gate = [b for b in issues if b["reason"] != "delivery"]
        joint = [b for b in issues if b["scope"] == "joint"]
        eligibility[p] = verdict(gate)
        promises[p] = verdict(joint)
        for g in requests:
            singles[g][p] = verdict(gate + [b for b in issues
                                           if b["request"] == g and b["reason"] == "delivery"])
        priced = None not in totals[p].values()
        valid = all(b["reason"] == "budget" for b in joint)
        thresholds[p] = max(totals[p].values()) if priced and valid else None

    status = any_policy(promises)
    rule = "CAPE v1.0.0 D2–D5 · Conclusion 02"
    witness = dict(tool="check_future_freedom", definition=rule, verdict=status,
                   scope="One prepared state, supplied policies, one later request",
                   budget=budget, preparation=prep, preparationExcess=max(0, prep - budget),
                   required=sorted(required), totals=totals, shortfalls=shortfalls,
                   eligibility=eligibility, promises=promises, thresholds=thresholds,
                   blockers=blockers, witnesses=passing(promises),
                   singletons={g: any_policy(singles[g]) for g in requests},
                   singletonWitnesses={g: passing(singles[g]) for g in requests})
    return dict(rule=rule, status=status, witness=witness)
