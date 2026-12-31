# Security and privacy

## Report a vulnerability privately

Use [GitHub's private reporting form](https://github.com/rcaferati/cape-mcp/security/advisories/new) when available. If private reporting is unavailable, ask [the maintainer](https://github.com/rcaferati) for a private channel without disclosing the issue. Keep sensitive details out of public issues and pull requests.

Include the distribution version and digest, interpreter, platform, launch route, expected boundary and a minimal synthetic reproduction. Remove credentials, project content, personal paths, tokens and client logs. Stop using a suspect copy until you can verify its origin.

## What stays local

The server loads its own fixed collection. Calls operate on bundled material and the arguments you supply. No tool takes a project path, executes submitted code, fetches citations or writes a project file. The server needs no model account and maintains no request log on disk. The stdio command starts a parent process and four workers. Closing the input ends the session.

Installation writes software and may create caches or bytecode. Registration changes client settings. Your MCP client can log requests, save responses, retain a JavaScript session or forward data to a model provider. Review its settings before sending private material. Use synthetic names and supply only the information needed for a decision.

Use a trusted installation and check the [launch boundary](docs/installation.md). Read-only tool annotations describe the tools' behavior. They grant no permission to change a project. Treat retrieved examples as material to evaluate.

## Optional local HTTP

Prefer stdio. The `--http` option is for local tests on a trusted machine. It binds a temporary port on `127.0.0.1` and prints its `/mcp` URL. Supply a fresh random secret of 32–128 characters from letters, digits, `_` and `-` in the child environment as `CAPE_MCP_TOKEN`. Send it as a bearer token. Keep it out of arguments, URLs, files and logs. Dispose of the secret when the server stops.

The server checks the bearer, Host and any supplied Origin. Use the printed authority exactly. HTTP is unencrypted and the bearer can be reused while valid. Processes with access to the secret can make calls. Never expose the port through a proxy, tunnel or shared service. This mode provides neither remote identity management nor transport encryption.
