# Using CAPE over MCP

Start with any operation. You can inspect a conclusion without adopting the guide or running a calculator. Each call stands on its own.

| Decision | Where to look |
| --- | --- |
| Get oriented | `get_overview` with `{}` or `get_guidance` with `{"topic":"skill"}` for the original instructions |
| Find a relevant passage | `search_cape` with a short `query`. Repeat query and scope with the returned `next` token as `cursor` for another page. |
| Follow a practical example | `list_recipes` then `get_recipe` with a slug |
| Challenge the advice | `list_conclusions` then `get_conclusion` with a two-digit ID and optionally `"view":"chapter"` |
| Inspect assumptions or evidence | `get_formalism` or `get_evidence` with `{}` for an index. Follow a selector. For paged documents, pass the whole `next` object as arguments to the same tool. |
| Test a supplied finite model | `evaluate_context_loss`, `identify_required_information` or `check_future_freedom` with a `model` matching the listed schema |

For a single reference, `search_cape` recognizes `Conclusion 8` and `Conclusion #8?`. The first hit offers the brief, chapter and evidence for 08. If you know the ID, call `get_conclusion` directly with `{"id":"08"}`. For a pair such as `Conclusion 8 and Conclusion 9`, read the two briefs separately. The combined search returns `no_match` and suggests both calls. It runs neither.

## Read one answer

Check `isError` first. On error, read the repair message and correct the request. On success, use `structuredContent` when available. Text-only clients can parse the JSON in `content[0].text`. Both carry the same answer. Forward one copy to the model. Keep the scope, limits, credit and source with each passage.

A negative verdict, an unknown result or an empty search can be valid. Validate the translation independently and use synthetic identifiers. Citations are references. The server does not fetch them.

**Repair an ambiguous request.** Calling `get_evidence` with `{"study":"10F"}` returns a tool error. Select the exact study from the index. With `{"study":"10F · Replication"}` the call succeeds and the study has status `partial`. The original study stopped. Keep the two findings separate.

## Inspect large results in Codex

The client can receive a complete report and still shorten what the model sees. For large calculations, retain the structured result locally before displaying it. Inspect the rule, status and relevant witnesses first. If the display cuts off, never infer a verdict from a fragment.

For example, in a Codex JavaScript session with the server named `cape` and an already prepared `model`, run

```js
store("cape-report", null)
const reply = await tools.mcp__cape__check_future_freedom({ model })
if (reply.isError) {
  text(reply.content[0].text)
} else {
  const answer = reply.structuredContent ?? JSON.parse(reply.content[0].text)
  const report = JSON.stringify(answer)
  store("cape-report", report)
  text({ rule: answer.rule, status: answer.status, length: report.length })
}
```

After a successful call, read consecutive slices from that same session as needed. Start with `text(load("cape-report").slice(0, 16000))`, then use offsets 16000–32000 and so on. Reduce the slice size if the client still truncates. For a complete copy, join the slices in order, verify the recorded length and parse the JSON. This uses one calculation. A server refusal returns no report to recover.

## Three finite decisions

| Conclusion | Decision | Optional calculation |
| --- | --- | --- |
| 02 · The Price of Freedom | From one fixed preparation, can a policy chosen before the request handle every branch within authority and budget, including refusals, and deliver every promised choice? | [`check_future_freedom`](#check_future_freedom) |
| 03 · The Intelligence of Forgetting | Before seeing the query, can you choose whether to keep the summary or restore full detail and preserve every previously affordable choice after paying for recovery? | [`evaluate_context_loss`](#evaluate_context_loss) |
| 05 · The Freedom to Remain Uncertain | Which observations leave enough budget for one common response? Which preserve every originally affordable choice? | [`identify_required_information`](#identify_required_information) |

Skip the calculation when the decision is already clear. If you lack a premise, check it independently or mark it unknown where the model allows. A verdict grants no authority to act. If a proof exceeds 64 KiB, the server returns no verdict. Never split requests to justify a joint promise.

Use each block as the arguments to the named tool. Costs count whole calls. Include verification and recovery once. Use symbolic identifiers and keep the correspondence to real records outside the request. Results describe the supplied model. Check that it represents all relevant choices, obligations, timings and limits.

## evaluate_context_loss

A list is either [5, 2] or [5, 3]. A summary remembers only the maximum. The next question asks for the maximum after appending 4 or deleting 5. Is the summary sufficient?

```json
{"model":{
  "budget":1, "actions":{"two":1,"three":1,"five":1},
  "queries":["append","delete"], "recovery":"none",
  "worlds":{
    "h":{"full":"h","summary":"max","allow":{"append":["five"],"delete":["two"]}},
    "k":{"full":"k","summary":"max","allow":{"append":["five"],"delete":["three"]}}
  }
}}
```

**Result · loss.** Both histories still admit five after appending. The summary loses two distinct answers after deletion. Free, reliable recovery changes the status to `restored`. A one-call restoration would consume the entire allowance before answering.

Try `"recovery":0` and then `"recovery":1`. The status changes from `restored` to `loss`. With an unresolved recovery cost, use `"recovery":null` and expect `unknown`.

[The Intelligence of Forgetting](https://github.com/rcaferati/cape-principle/blob/0415820bce598264332e226f567688bba549f669/research/conclusions/03-better-representations.md) asks which distinctions must survive compression. A correct answer to the append question alone cannot settle that question.

- Each world lists a full observation class, its summary class and the permitted responses for every query. A full class cannot split. Exactly one future query is revealed. Actions map to complete response costs.
- Recovery is `"none"` if unavailable, an integer for a timely reliable restoration of the full class, or `null` when the offer or its cost is unresolved. Choose keep or restore per summary **before** learning the query. Restoring must retain even the choices that survived without it.
- `full`, `direct` and `recovered` give common affordable responses per class and query. `lost` lists full class, query and newly lost action. `previous` records originally empty cells. A previously impossible request can stay impossible under `preserved`. `policy` records the common decision where one is established. `unknown` applies when restoration is needed and unresolved. `missing` identifies that gap.

## identify_required_information

One history allows A and B. Another allows A and C. Either free observation distinguishes them. Do we need an observation?

```json
{"model":{
  "budget":1, "mode":"preserve", "actions":{"A":1,"B":1,"C":1},
  "fields":{"X":0,"Y":0},
  "worlds":{
    "h":{"allow":["A","B"],"seen":{"X":"u","Y":"u"}},
    "k":{"allow":["A","C"],"seen":{"X":"v","Y":"v"}}
  }
}}
```

**Result · ok.** X alone or Y alone suffices. Both tie on cost. Neither is individually required. Change the mode to `one` and the empty set suffices because A works in both histories. If both observations cost one call, neither leaves enough budget to preserve all responses.

**A usable choice with incomplete evidence.** In the original example, set only the value of Y in history h to `null`. The status becomes `unknown` because the full list of minimal sets is unresolved. The witness still certifies X alone. If you only need one sufficient set, you can stop there.

[The Freedom to Remain Uncertain](https://github.com/rcaferati/cape-principle/blob/0415820bce598264332e226f567688bba549f669/research/conclusions/05-sufficient-information.md) explains why the information needed depends on the guarantee.

- Supply every possible world, its allowed actions and an observation value for every field. Use `null` for a missing value. Every affordable subset of observations must be timely. Reading can affect only information and the remaining allowance. A lookup across observation classes must be implementable.
- In `one`, every indistinguishable group needs at least one common affordable action. In `preserve`, every originally feasible choice of every member must also survive. An empty menu fails both tests. All subsets are evaluated, including the empty subset. An additional reading can make a sufficient plan unaffordable.
- The witness gives the fields, total read cost, state and cells for each subset. Over-budget subsets have no cells. Missing values are separated as far as possible. Failure even then is decisive. Otherwise a subset using a missing value stays uncertain. `missing` lists world and field pairs.
- `minimal` lists every certified inclusion-minimal subset. `cheapest` keeps all cost ties among them. `required` is their intersection. `[[]]` means no reading is needed. Under `none` there is no solution, the two lists are empty and `required` is null. Under `unknown` an unresolved possibility could affect the minimal family under the conservative test. All three summaries are then null.

## check_future_freedom

A desk must be chosen before a reviewer requests A or B. The left desk can serve A and decline B. The right desk can serve B and decline A. Can the reviewer be promised both choices?

```json
{"model":{
  "requests":["A","B"], "required":["A","B"], "budget":2, "preparation":1,
  "policies":{
    "Left":{"A":{"authorized":true,"delivers":true,"cost":1},
            "B":{"authorized":true,"delivers":false,"cost":0}},
    "Right":{"A":{"authorized":true,"delivers":false,"cost":0},
             "B":{"authorized":true,"delivers":true,"cost":1}}
  }
}}
```

**Result · fail.** Both singletons pass, each through a different policy. No single listed policy supports the joint promise. If only A is required, Left passes provided declining B remains authorized and affordable.

To test that change, set `required` to `["A"]` and keep both requests. Left passes. Now set `policies.Left.B.authorized` to `false`. Left fails because B can still arrive.

**Counterexample.** Having a policy for each request does not imply having one policy for every request. Compare `witness.singletonWitnesses` with the empty `witness.witnesses`. Switching desks after the request would change the model. See [The Price of Freedom](https://github.com/rcaferati/cape-principle/blob/0415820bce598264332e226f567688bba549f669/research/conclusions/02-future-freedom.md) and the [formalism](https://github.com/rcaferati/cape-principle/blob/0415820bce598264332e226f567688bba549f669/FORMALISM.md).

- Fix one known, authorized preparation. Exactly one later request is revealed in full. List every request that can arrive and the nonempty subset requiring delivery. Every policy is an implementable rule selected before disclosure with one branch per admitted request.
- Each branch gives worst additional `cost`, whether every admitted execution is `authorized` and whether every execution `delivers` the verified result. Use `null` for any of these unresolved facts. A refusal has delivery false. A known failure defeats uncertainty within a conjunction. One proven policy suffices for a pass. All policies must fail for a negative result. Otherwise the status is `unknown`.
- The witness records eligibility, promises, all passing policies, singletons and their witnesses. Blockers distinguish joint failures from delivery issues specific to optional requests. Totals and shortfalls are null for missing costs. Preparation alone can already exceed the allowance. With established authority, required delivery and complete prices, the fixed-rule threshold is preparation plus the **maximum** branch cost, including refusals. A failure applies only to the supplied rules.

## Limits and local testing

Clients using `2025-11-25` initialize and send `notifications/initialized` before calling tools. Use distinct live request IDs. Up to four calls can be active. Each call gets three seconds. Requests allow 512 KiB and 24 JSON levels. The mathematical report allows 64 KiB. The complete response allows 200 KiB including the text copy. Oversize reports return no partial verdict.

The [first call](../README.md) uses `2026-07-28` with protocol and client metadata on the request. Use stdio by default. For authenticated local loopback tests only, review the [HTTP limits and privacy guidance](../SECURITY.md) before enabling `--http`.
