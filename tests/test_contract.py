"""Offline public contract checks. Run with python3.11 -ISB tests/test_contract.py."""
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "src/cape_principle_mcp/bootstrap.py"
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {}}


def examples(file):
    text = (ROOT / file).read_text("utf-8")
    return [json.loads(s) for s in re.findall(r"^```json\n(.*?)\n```", text, re.M | re.S)]


class Contract(unittest.TestCase):
    def test_isolated_session(self):
        with TemporaryDirectory() as project:
            for module in ("cape_principle_mcp", "sitecustomize", "rpc", "knowledge", "calculators"):
                Path(project, module + ".py").write_text("raise RuntimeError('unexpected import')\n")
            env = {"PYTHONPATH": project, "HOME": project}
            with subprocess.Popen([sys.executable, "-ISB", ENTRY], cwd=project, env=env,
                                  stdin=-1, stdout=-1, stderr=-1) as child:
                try:
                    self.exercise(child)
                finally:
                    out, err = child.communicate(timeout=15)
                self.assertEqual((child.returncode, out, err), (0, b"", b""))

    def exercise(self, child):
        def request(method, **params):
            params["_meta"] = META
            message = dict(jsonrpc="2.0", id=1, method=method, params=params)
            child.stdin.write(json.dumps(message).encode() + b"\n")
            child.stdin.flush()
            result = json.loads(child.stdout.readline())
            self.assertEqual(result["id"], 1)
            return result["result"]

        def call(name, arguments):
            result = request("tools/call", name=name, arguments=arguments)
            self.assertFalse(result["isError"])
            self.assertEqual(result["structuredContent"], json.loads(result["content"][0]["text"]))
            return result["structuredContent"]

        discovery = request("server/discover")
        self.assertEqual(discovery["ttlMs"], 0)
        self.assertEqual(discovery["cacheScope"], "private")
        self.assertEqual(discovery["supportedVersions"], ["2026-07-28", "2025-11-25"])
        self.assertEqual(discovery["_meta"]["io.modelcontextprotocol/serverInfo"],
                         dict(name="cape-mcp", version=PROJECT["version"]))
        tools = request("tools/list")["tools"]
        readings = {"get_overview": {}, "get_guidance": {"topic": "skill"},
                    "list_recipes": {}, "get_recipe": {"slug": "restore-creative-freedom"},
                    "list_conclusions": {}, "get_conclusion": {"id": "02", "view": "chapter"},
                    "get_formalism": {}, "get_evidence": {"conclusion": "02"},
                    "search_cape": {"query": "repetitive buttons"}}
        models = {"evaluate_context_loss": "loss", "identify_required_information": "ok",
                  "check_future_freedom": "fail"}
        self.assertEqual(len(tools), 12)
        self.assertEqual({t["name"] for t in tools}, readings.keys() | models.keys())
        for tool in tools:
            self.assertEqual(tool["annotations"], dict(readOnlyHint=True, destructiveHint=False,
                                                        idempotentHint=True, openWorldHint=False))
            self.assertTrue(tool["inputSchema"] and tool["outputSchema"])
        for name, args in readings.items():
            self.assertTrue(call(name, args))
        self.check_references(call)
        for (name, status), model in zip(models.items(), examples("docs/usage.md"), strict=True):
            result = call(name, model)
            self.assertTrue(result["witness"])
            self.assertEqual(result["status"], status)
        self.assertEqual(result["witness"]["singletonWitnesses"], {"A": ["Left"], "B": ["Right"]})
        self.assertEqual(result["witness"]["witnesses"], [])
        model["model"]["required"] = ["A"]
        self.assertEqual(call("check_future_freedom", model)["witness"]["witnesses"], ["Left"])
        loss, info, _ = examples("docs/usage.md")
        loss["model"]["recovery"] = 0
        self.assertEqual(call("evaluate_context_loss", loss)["status"], "restored")
        self.assertEqual(call("identify_required_information", info)["minimal"], [["X"], ["Y"]])
        info["model"]["mode"] = "one"
        self.assertEqual(call("identify_required_information", info)["minimal"], [[]])
        error = request("tools/call", name="get_evidence", arguments={"study": "10F"})
        self.assertTrue(error["isError"])
        self.assertNotIn("structuredContent", error)
        self.assertEqual(call("get_evidence", {"study": "10F · Replication"})["status"], "partial")
        first, = examples("README.md")
        self.assertEqual(first["params"], dict(_meta=META, name="get_recipe", arguments=readings["get_recipe"]))
        bad = request("tools/call", name="get_recipe", arguments={"slug": "../outside"})
        self.assertTrue(bad["isError"])
        self.assertNotIn("structuredContent", bad)
        self.assertEqual(call("get_overview", {})["edition"], "v1.0.0")

    def check_references(self, call):
        for scope in ({}, {"scope": "conclusions"}):
            def search(query):
                return call("search_cape", dict(scope, query=query))

            for n in range(1, 10):
                key = f"{n:02}"
                chapter = search("Conclusion " + key)["items"][0]
                for q in (f"Conclusion {n}", f"  CONCLUSION #{n}? ", f"conclusion {n}."):
                    page = search(q)
                    self.assertTrue(page["items"], q)
                    self.assertEqual(page["items"][0], chapter)
                    self.assertFalse(chapter["tied"])
                    self.assertIsNone(page["next"])
                    for link in ("brief", "next", "evidence"):
                        self.assertIn(key, chapter[link]["arguments"].values())
            for q in ("Conclusion 0", "Conclusion 16", "Conclusion 37", "Conclusion 74"):
                page = search(q)
                self.assertEqual((page["status"], page["items"], page["next"]), ("no_match", [], None))
            self.assertIn("list_conclusions", search("Conclusion 37")["guidance"])
            pair = search("Compare Conclusion #09 and Conclusion 8.")
            self.assertEqual(pair["status"], "no_match")
            self.assertLess(pair["guidance"].index('"09"'), pair["guidance"].index('"08"'))
            self.assertEqual(search("Conclusion 8 and Conclusion 9")["items"], [])
            self.assertIn("list_conclusions", search("Conclusion 8 and Conclusion 37")["guidance"])
            self.assertEqual([r["id"] for r in search("Conclusion 8")["items"]], ["08", "14"])

        self.assertEqual(call("search_cape", {"query": "8"})["items"][0]["scope"], "formalism")
        for row in call("list_recipes", {})["items"]:
            first = call("search_cape", {"query": row["objective"]})["items"][0]
            self.assertEqual(first["id"], "skill/choose-the-closest-objective")

    def test_manifest(self):
        record = json.loads((ENTRY.parent / "data/manifest.json").read_bytes())
        self.assertEqual(record["version"], PROJECT["version"])
        self.assertEqual(record["package"], PROJECT["name"])
        subprocess.run([sys.executable, "-ISB", ROOT / "tools/build_backend.py", "--check"], check=True)


if __name__ == "__main__":
    unittest.main()
