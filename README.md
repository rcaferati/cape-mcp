# CAPE MCP

<!-- mcp-name: io.github.rcaferati/cape-mcp -->

**CAPE means Creative Agency, Predictable Execution.** Use [The CAPE Principle for Agentic Systems](https://github.com/rcaferati/cape-principle) to review an agent’s tools or workflow when a useful choice disappears, actions have surprising effects, or verification consumes the budget. Decide what should be free to change and what must stay predictable.

Call any of the twelve read-only tools directly. You can inspect a claim, challenge its evidence or check a finite model without installing the skill.

| Use | When you want to |
| --- | --- |
| [CAPE skill](https://github.com/rcaferati/cape-principle/tree/0415820bce598264332e226f567688bba549f669/skills/cape) | Give an agent reusable instructions and readings. |
| [CAPE CLI](https://www.npmjs.com/package/cape-principle) | Browse the catalogue in a terminal or prepare a project document. |
| CAPE MCP | Let a client query the pinned research, inspect evidence and run three finite calculations offline. All eleven skill files are included. |

## Choose a starting point

Each call works on its own. Skip CAPE when the task needs no review.

| What you need | Direct call |
| --- | --- |
| Understand the two foundations | `get_guidance({"topic":"guide","section":"two-foundations"})` |
| Find an application | `get_overview({})` |
| Read the skill entry and its ten supporting links | `get_guidance({"topic":"skill"})` |
| Browse titles, questions and claim types | `list_conclusions({})` |
| Read all fifteen summaries with their qualifications | `get_guidance({"topic":"conclusions"})` |
| Inspect the evidence and limits for Conclusion 08 | `get_evidence({"conclusion":"08"})` |

**Why does every design look the same?** Call `list_recipes({})` and use the slug for **Restore creative freedom** in `get_recipe({"slug":"restore-creative-freedom"})`. For a palette comparison, keep the composition fixed. If the brief asks what viewers should notice first, let the illustration lead on one draft and the title on another. Check that each saved draft keeps the approved words, illustration and club mark.

**When to stop.** If you use `search_cape` to choose a reading, stop once the question is settled. Follow another page if a tie or an unseen alternative could change the decision. For a complete inventory or a full document, follow every page until `next` is null.

## Install locally

Requires CPython 3.11 or later. Tested on Apple silicon macOS with 3.11.11, 3.13.2 and 3.14.7. The commands below use 3.11. Start in a fresh directory with the [0.1.0 release](https://github.com/rcaferati/cape-mcp/releases/tag/v0.1.0) wheel and a trusted `SHA256SUMS`. Stop if verification fails.

```sh
(
  set -e
  unset PYTHONHOME PYTHONPATH
  grep -E '^[0-9a-f]{64}  cape_principle_mcp-0\.1\.0-py3-none-any\.whl$' SHA256SUMS | shasum -a 256 -c -
  python3.11 -I -m venv .cape-env
  .cape-env/bin/python -IB -m pip --isolated --disable-pip-version-check install --no-index --no-deps --no-cache-dir ./cape_principle_mcp-0.1.0-py3-none-any.whl
)
```

Use the absolute path to `.cape-env/bin/cape-principle-mcp` as the stdio command. Clear the same Python overrides in the client. For isolation from the first import, see the [bootstrap, portable ZIP and client setup](docs/installation.md).

## Make a first call

For a manual test, start the server in that directory. Silence means it is waiting for input.

```sh
(
  unset PYTHONHOME PYTHONPATH
  "$PWD/.cape-env/bin/cape-principle-mcp"
)
```

Send this single line and wait for the response before closing input.

```json
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}},"name":"get_recipe","arguments":{"slug":"restore-creative-freedom"}}}
```

Expect `result.isError` to be `false` and the **Restore creative freedom** recipe in `result.structuredContent`. On error, check the request and the repair message. If an answer looks incomplete, see [worked examples and large results](docs/usage.md).

The server reads its bundled material locally. Your client decides what to store or forward. Use synthetic examples and review the [privacy and security boundaries](SECURITY.md).

## Remove

Close stdin (Ctrl-D on an empty line) and remove only the client entry you created. From the installation directory run

```sh
.cape-env/bin/python -IB -m pip --isolated --disable-pip-version-check uninstall --yes cape-principle-mcp
```

You can now discard the dedicated `.cape-env` directory. No persistent service remains.

[Get support or challenge a result](CONTRIBUTING.md) · [Report a vulnerability privately](SECURITY.md) · [Rights and attribution](NOTICE.md)
