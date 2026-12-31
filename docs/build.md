# Reproduce the distribution

Start from a clean source tree. The PEP 517 backend uses only Python's standard library. The reference archive toolchain is CPython 3.11.11 with zlib 1.2.12. It fixes member order, modes, ownership and timestamps. Other compatible Python installations can build an installation wheel without claiming an identical archive digest.

```sh
(
  set -e
  python3.11 -ISB tools/build_backend.py --check
  python3.11 -ISB tests/test_contract.py
  python3.11 -ISB tools/build_backend.py --out ../artifacts
)
```

Choose an empty output directory outside the checkout. Compare the generated list with a separately trusted `SHA256SUMS` in the parent directory. Check every archive before opening it.

```sh
(
  set -e
  cmp ../SHA256SUMS ../artifacts/SHA256SUMS
  (cd ../artifacts && shasum -a 256 -c ../SHA256SUMS)
)
```

A wheel built from the extracted source distribution on the same toolchain must match the direct build. The wheel installs one executable and bundles the package, collection, manifest, attribution and licenses. The portable ZIP contains the same package with the README, usage and installation guides, contribution and security information and terms. It needs no installer. The source and wheel metadata link to the versioned source for documents that would otherwise be relative to a package index.

## Regenerate the readings separately

Supply a clean [research tree at the pinned commit](https://github.com/rcaferati/cape-principle/tree/0415820bce598264332e226f567688bba549f669) with the original executable bits and the [published catalogue tarball](https://registry.npmjs.org/cape-principle/-/cape-principle-0.1.0.tgz). Verify `tools/sources.json` against a trusted source before regeneration. The compiler reads the tarball as data and checks it before parsing. It never installs npm dependencies or runs scripts from either input.

```sh
(
  set -e
  python3.11 -ISB tools/compile_collection.py --research ../cape-principle --npm ../cape-principle-0.1.0.tgz > ../rebuilt.json
  cmp ../rebuilt.json src/cape_principle_mcp/data/collection.json
)
```

Use the sibling paths above for the two inputs. The compiler checks the Git tree, the full file map and the selected research and package members. Continuations in `tools/sources.json` are fixed identifiers for this edition. Skill bytes and credit must agree across inputs. Regeneration is separate from installation and startup.

## Check what ships

In `data/manifest.json`, `buildInputs` uses source-root paths and `shippedModules` uses package-root paths. Both map relative POSIX names to lowercase SHA-256 hex digests. Hash sorted compact UTF-8 JSON for each map without a trailing newline. The collection also has its own digest. The manifest excludes itself, repository metadata, bytecode caches and generated `PKG-INFO`. Compare the external archive digest to establish the identity of the entire distribution. Internal checks detect drift and assume a trusted installation.

`identitySHA256` covers the canonical object containing `format`, `package`, `version`, `research`, `npm`, `credit` and `collectionSHA256`. `pyproject.toml` supplies the distribution and runtime version. After reviewing a deliberate change to the source inventory, run `python3.11 -ISB tools/build_backend.py --refresh-manifest` in the original tree and review the resulting diff. Normal builds check the manifest and never refresh it.
