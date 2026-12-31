# Installation and recovery

The [wheel walkthrough](../README.md) uses an empty virtual environment. The wheel, portable ZIP and source distribution were tested on Apple silicon macOS with CPython 3.11.11, 3.13.2 and 3.14.7. Other hosts, including Intel macOS, Linux and Windows, and Python 3.12 remain unverified. The MCP package version is `0.1.0`. The bundled research edition is `v1.0.0`.

## Choose the launch boundary

Use a trusted Python installation. A console wrapper can import Python code before the server isolates itself. Clear `PYTHONPATH` and `PYTHONHOME` in the launching process, including the client. A setting in a terminal may never reach a desktop client. Keep the environment dedicated. The package installs only the `cape-principle-mcp` command. An executable called `cape-mcp` or `cape` may belong to another product.

For isolation from the first import, use the absolute interpreter and bootstrap paths with `-ISB`. This bypasses Python path overrides and site initialization and disables bytecode writes. For the README's CPython 3.11 environment the launch is

```sh
"$PWD/.cape-env/bin/python" -ISB "$PWD/.cape-env/lib/python3.11/site-packages/cape_principle_mcp/bootstrap.py"
```

### Portable ZIP

In a new directory place the archive and a trusted `SHA256SUMS`. Check the digest before extracting. A checksum supplied by an untrusted party alongside an archive cannot establish its origin. Use a trusted absolute path to Python. Stop on any failure.

```sh
(
  set -e
  grep -E '^[0-9a-f]{64}  cape-principle-mcp-0\.1\.0\.zip$' SHA256SUMS | shasum -a 256 -c - >&2
  mkdir portable
  unzip -q cape-principle-mcp-0.1.0.zip -d portable
  "$(command -v python3.11)" -ISB "$PWD/portable/cape_principle_mcp/bootstrap.py"
)
```

Close stdin before discarding only the extracted `portable` directory. The archive needs no installer. For a source build, follow `docs/build.md` in the source distribution.

### Pinned local uvx

Tested with uvx 0.14.0 and CPython 3.11.11. Start in a fresh directory with the same verified wheel as in the README. Use a new wheel directory and a dedicated cache. The command runs offline without dependency downloads or a project installation.

```sh
(
  set -e
  unset PYTHONHOME PYTHONPATH
  mkdir wheels installer-cache
  cp cape_principle_mcp-0.1.0-py3-none-any.whl wheels/
  uvx --isolated --offline --no-index --no-config --no-python-downloads \
    --python "$(command -v python3.11)" --find-links "$PWD/wheels" \
    --cache-dir "$PWD/installer-cache" --quiet cape-principle-mcp@0.1.0
)
```

The installer can retain a cached environment after the server exits. After closing stdin and removing your client entry, discard only the `wheels` and `installer-cache` directories created here. Leave shared caches alone.

## Connect a client

Choose stdio. Use an absolute command and separate arguments, expanding any paths in advance. The server needs no project path, credentials or shell. For the ZIP, the command is the absolute Python executable. Its two arguments are `-ISB` and the absolute bootstrap path.

In Codex, inspect `codex mcp list --json` and the active configuration before adding anything. Treat disabled and managed entries as occupied. When `cape` is free, use `codex mcp add cape --` followed by your absolute command and arguments. A bare add can replace an entry. If occupied, choose a free alias such as `cape-principle` and adjust tool names accordingly. Check `codex mcp get cape --json` against the intended command. Confirm twelve tools and run the [first call](../README.md) through the client. Actual managed policies depend on the installation.

Registration changes client configuration. Record the entry you added. To disconnect, check the alias, command, arguments and settings again. Only if they still match your entry, use `codex mcp remove cape` with the chosen alias. Stop if ownership is unclear. Then remove the local installation. The independent CAPE skill and CLI can stay installed.

## Recover safely

- **No response.** Use one UTF-8 JSON object per line with a newline, keep stdin open and check stderr. A client using the older protocol must initialize first. See the [tool guide](usage.md).
- **Wrong command or missing module.** Check the interpreter version, absolute path and environment. A different console command on PATH can start unrelated software.
- **Checksum or startup mismatch.** Stop. Obtain a trusted copy and verify again. Regenerating the manifest locally would erase the signal.
- **Interrupted install or upgrade.** Prepare the replacement separately. Check its identity and first call before switching the client. Keep the previous verified path until the replacement works. On failure restore the original entry and discard only the incomplete environment after its processes exit.
