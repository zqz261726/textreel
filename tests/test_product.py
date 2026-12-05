"""CLI, MCP contract, and setup tests."""

import json
import os
import site
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path
from tempfile import TemporaryDirectory

from textreel.jobs import plan_job, references_from_specs
from textreel.mcp_server import PROTOCOL_MODERN, handle
from textreel.providers import provider_status
from textreel.setup_cmd import run_doctor, run_setup, skill_text

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xf0"
    b"\x1f\x00\x05\xfe\x02\xfe\xa7\x9d\x81\x00\x00\x00\x00IEND\xaeB`\x82"
)
ROOT = Path(__file__).resolve().parents[1]
MODERN_META = {
    "io.modelcontextprotocol/protocolVersion": PROTOCOL_MODERN,
    "io.modelcontextprotocol/clientInfo": {"name": "textreel-test", "version": "0"},
    "io.modelcontextprotocol/clientCapabilities": {},
}


def _message(method: str, params: dict | None = None, request_id: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}


class ProductTests(unittest.TestCase):
    def test_plan_job_writes_reference_into_prompts(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            image = folder / "cup.png"
            image.write_bytes(PNG)
            out = folder / "out"
            workflow, written = plan_job(
                "做一个 12 秒的陶瓷杯短片",
                references_from_specs([(str(image), "product")]),
                constraints="不要出现字幕",
                duration_override=12,
                language="zh",
                provider="local",
                output_dir=out,
            )
            prompts = (out / "prompts.md").read_text(encoding="utf-8")
            plan = (out / "generation-plan.md").read_text(encoding="utf-8")
        self.assertEqual(written, out)
        self.assertEqual(workflow.total_duration, 12)
        self.assertEqual(workflow.planner, "local")
        self.assertIn("cup.png", prompts)
        self.assertIn("不要重新设计", prompts)
        self.assertIn("景别", prompts)
        self.assertIn("不要出现字幕", prompts)
        self.assertIn("不是已经生成的视频", plan)
        self.assertIn("cup.png", plan)

    def test_legacy_and_modern_mcp_contracts(self):
        init = handle(_message("initialize"))
        self.assertEqual(init["result"]["protocolVersion"], "2025-11-25")
        self.assertNotIn("resultType", init["result"])
        self.assertIn("plan_film", {tool["name"] for tool in handle(_message("tools/list"))["result"]["tools"]})

        missing = handle(_message("server/discover", {}))
        self.assertEqual(missing["error"]["code"], -32602)

        unsupported = handle(
            _message(
                "server/discover",
                {"_meta": {**MODERN_META, "io.modelcontextprotocol/protocolVersion": "1999-01-01"}},
            )
        )
        self.assertEqual(unsupported["error"]["code"], -32022)
        self.assertIn(PROTOCOL_MODERN, unsupported["error"]["data"]["supported"])

        discovered = handle(_message("server/discover", {"_meta": MODERN_META}))
        self.assertEqual(discovered["result"]["resultType"], "complete")
        self.assertEqual(discovered["result"]["supportedVersions"][0], PROTOCOL_MODERN)
        self.assertEqual(discovered["result"]["_meta"]["io.modelcontextprotocol/serverInfo"]["name"], "textreel")

        listed = handle(_message("tools/list", {"_meta": MODERN_META}, request_id=2))
        self.assertEqual(listed["result"]["resultType"], "complete")
        self.assertEqual(
            [tool["name"] for tool in listed["result"]["tools"]],
            ["plan_film", "list_providers", "generate_media"],
        )
        self.assertIn("ttlMs", listed["result"])

        providers = handle(
            _message("tools/call", {"name": "list_providers", "arguments": {}, "_meta": MODERN_META}, request_id=3)
        )
        payload = providers["result"]["structuredContent"]
        self.assertFalse(payload["rendered"])
        by_id = {row["id"]: row for row in payload["providers"]}
        self.assertFalse(by_id["local"]["renders_media"])
        self.assertFalse(by_id["grok"]["renders_media"])
        self.assertTrue(by_id["grok-image"]["renders_media"])
        self.assertTrue(by_id["grok-video"]["renders_media"])
        self.assertFalse(by_id["grok-video"]["connected"])

        unknown = handle(_message("tools/call", {"name": "render_video", "arguments": {}}))
        self.assertEqual(unknown["error"]["code"], -32602)
        self.assertIsNone(handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_mcp_stdio_plan_uses_the_reference_and_does_not_render(self):
        with TemporaryDirectory() as directory:
            image = Path(directory) / "cup.png"
            image.write_bytes(PNG)
            out = Path(directory) / "job"
            requests = [
                _message("initialize"),
                _message(
                    "tools/call",
                    {
                        "name": "plan_film",
                        "arguments": {
                            "idea": "Make a 12 second film about a ceramic cup",
                            "references": [{"path": str(image), "role": "product"}],
                            "duration_seconds": 12,
                            "language": "en",
                            "provider": "local",
                            "output_dir": str(out),
                        },
                    },
                    request_id=2,
                ),
            ]
            env = os.environ.copy()
            env["GROK_API_KEY"] = "sk-test-secret-should-not-leak"
            completed = subprocess.run(
                [sys.executable, "-m", "textreel.mcp_server"],
                input="".join(json.dumps(item) + "\n" for item in requests),
                text=True,
                capture_output=True,
                cwd=ROOT,
                env=env,
                timeout=30,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            lines = [json.loads(line) for line in completed.stdout.splitlines() if line.strip()]
            self.assertEqual(len(lines), 2)
            payload = lines[1]["result"]["structuredContent"]
            self.assertFalse(payload["rendered"])
            self.assertEqual(payload["planner"], "local")
            self.assertIn("cup.png", payload["reference_filenames"])
            self.assertIn("cup.png", payload["workflow"]["shots"][1]["image_prompt"])
            self.assertIn("Do not redesign", payload["workflow"]["shots"][1]["reference_usage"])
            self.assertIn("Shot type:", (out / "prompts.md").read_text(encoding="utf-8"))
            self.assertNotIn("sk-test-secret-should-not-leak", completed.stdout)
            self.assertNotIn("Target duration:", payload["workflow"]["shots"][1]["image_prompt"])

    def test_setup_is_dry_run_safe_and_preserves_other_servers(self):
        with TemporaryDirectory() as directory:
            home = Path(directory)
            cursor = home / ".cursor" / "mcp.json"
            cursor.parent.mkdir(parents=True)
            cursor.write_text(
                json.dumps({"mcpServers": {"other": {"command": "other", "args": ["stay"]}}}) + "\n",
                encoding="utf-8",
            )
            preview = run_setup(["cursor", "grok_bot"], home=home, dry_run=True, skill=True, force=False)
            self.assertFalse(cursor.with_name("mcp.json.textreel-backup").exists())
            self.assertEqual(preview["clients"]["grok_bot"]["state"], "planned")
            self.assertIn("npx", preview["clients"]["grok_bot"]["detail"])
            self.assertEqual(preview["clients"]["grok_bot"]["connector"]["command"], "python3")
            self.assertEqual(
                preview["clients"]["grok_bot"]["connector"]["arguments"],
                ["-m", "textreel.mcp_server"],
            )
            self.assertFalse((home / ".cursor" / "skills").exists())
            self.assertFalse((home / ".textreel").exists())

            applied = run_setup(
                ["cursor", "claude_code", "codex", "grok_build"],
                home=home,
                dry_run=False,
                skill=True,
                force=False,
            )
            saved = json.loads(cursor.read_text(encoding="utf-8"))
            self.assertEqual(saved["mcpServers"]["other"]["command"], "other")
            self.assertEqual(saved["mcpServers"]["textreel"]["args"][-1], "textreel.mcp_server")
            self.assertEqual(applied["clients"]["cursor"]["state"], "aligned")
            claude = json.loads((home / ".claude.json").read_text(encoding="utf-8"))
            self.assertIn("textreel", claude["mcpServers"])
            codex = (home / ".codex" / "config.toml").read_text(encoding="utf-8")
            grok = (home / ".grok" / "config.toml").read_text(encoding="utf-8")
            self.assertIn("[mcp_servers.textreel]", codex)
            self.assertIn("startup_timeout_sec = 30", grok)
            self.assertIn("startup_timeout_sec = 20", codex)
            skill = home / ".agents" / "skills" / "textreel" / "SKILL.md"
            self.assertEqual(skill.read_text(encoding="utf-8"), skill_text())
            self.assertEqual((home / ".cursor" / "skills" / "textreel" / "SKILL.md").read_text(encoding="utf-8"), skill_text())
            backup = cursor.with_name("mcp.json.textreel-backup")
            original = backup.read_text(encoding="utf-8")
            run_setup(["cursor"], home=home, dry_run=False, skill=False, force=False)
            self.assertEqual(backup.read_text(encoding="utf-8"), original)

            cursor.write_text(
                json.dumps({"mcpServers": {"textreel": {"command": "node", "args": ["someone-else.js"]}}}) + "\n",
                encoding="utf-8",
            )
            blocked = run_setup(["cursor"], home=home, dry_run=False, skill=False, force=False)
            self.assertEqual(blocked["clients"]["cursor"]["state"], "foreign")
            self.assertIn("someone-else.js", json.dumps(json.loads(cursor.read_text(encoding="utf-8"))))

            report = run_doctor(home)
            self.assertEqual(report["clients"]["cursor"]["state"], "foreign")
            self.assertEqual(report["clients"]["grok_bot"]["state"], "missing")
            self.assertEqual(report["skills"][str(skill.parent)]["state"], "aligned")

    def test_cli_plan_and_version(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            image = folder / "grade.png"
            image.write_bytes(PNG)
            out = folder / "out"
            env = os.environ.copy()
            env.pop("GROK_API_KEY", None)
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "textreel",
                    "plan",
                    "--idea",
                    "一条关于玻璃杯的安静广告",
                    "--reference",
                    f"{image}:style",
                    "--duration",
                    "15",
                    "--provider",
                    "local",
                    "--out",
                    str(out),
                ],
                text=True,
                capture_output=True,
                cwd=ROOT,
                env=env,
                timeout=30,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("rendered: false", completed.stdout)
            self.assertIn("grade.png", (out / "workflow.json").read_text(encoding="utf-8"))
            self.assertIn("只借用色调", (out / "prompts.md").read_text(encoding="utf-8"))
        version = subprocess.run(
            [sys.executable, "-m", "textreel", "--version"],
            text=True,
            capture_output=True,
            cwd=ROOT,
            check=False,
        )
        self.assertEqual(version.returncode, 0)
        self.assertIn("textreel", version.stdout)

    def test_packaged_skill_matches_the_repo_copy(self):
        repo_skill = (ROOT / ".agents" / "skills" / "textreel" / "SKILL.md").read_text(encoding="utf-8")
        self.assertEqual(repo_skill, skill_text())
        self.assertIn("rendered", repo_skill)
        self.assertIn("plan_film", repo_skill)
        self.assertIn("Grok Bot", repo_skill)
        self.assertIn("Any agent", repo_skill)

    def test_mcp_reports_a_missing_file_and_an_unconfigured_grok_provider(self):
        missing = handle(
            _message(
                "tools/call",
                {
                    "name": "plan_film",
                    "arguments": {
                        "idea": "a cup",
                        "references": ["/no/such/cup.png"],
                        "provider": "local",
                    },
                },
            )
        )
        self.assertTrue(missing["result"]["isError"])
        self.assertIn("not found", missing["result"]["structuredContent"]["message"])
        self.assertFalse(missing["result"]["structuredContent"]["rendered"])

        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GROK_API_KEY", None)
            os.environ.pop("XAI_API_KEY", None)
            refused = handle(
                _message(
                    "tools/call",
                    {"name": "plan_film", "arguments": {"idea": "a cup", "provider": "grok"}},
                )
            )
        self.assertTrue(refused["result"]["isError"])
        self.assertIn("GROK_API_KEY", refused["result"]["structuredContent"]["message"])
        self.assertFalse(refused["result"]["structuredContent"]["rendered"])

    def test_setup_cli_dry_run_writes_nothing(self):
        with TemporaryDirectory() as directory:
            env = os.environ.copy()
            env["HOME"] = directory
            # A temporary HOME hides the user site that holds dependencies.
            env["PYTHONPATH"] = os.pathsep.join([str(ROOT), site.getusersitepackages()])
            completed = subprocess.run(
                [sys.executable, "-m", "textreel", "setup", "--client", "cursor", "--dry-run"],
                text=True,
                capture_output=True,
                cwd=ROOT,
                env=env,
                timeout=30,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("planned", completed.stdout)
            self.assertFalse((Path(directory) / ".cursor").exists())

    def test_node_wrapper_uses_the_local_package(self):
        env = os.environ.copy()
        env["TEXTREEL_PYTHON"] = sys.executable
        completed = subprocess.run(
            ["node", "bin/textreel.js", "--version"],
            text=True,
            capture_output=True,
            cwd=ROOT,
            env=env,
            timeout=30,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("textreel 0.1.0", completed.stdout)

    def test_grok_bot_setup_writes_a_skill_and_keeps_the_key_out(self):
        secret = "sk-test-secret-should-not-leak"
        with TemporaryDirectory() as directory:
            home = Path(directory)
            workspace = home / "bot-workspace"
            workspace.mkdir()
            with unittest.mock.patch.dict(os.environ, {"XAI_API_KEY": secret, "GROK_API_KEY": secret}):
                preview = run_setup(["grok_bot"], home=home, dry_run=True, skill=True, force=False, workspace=workspace)
                self.assertFalse((home / ".textreel").exists())
                self.assertFalse((workspace / "textreel").exists())
                applied = run_setup(
                    ["grok_bot"],
                    home=home,
                    dry_run=False,
                    skill=True,
                    force=False,
                    workspace=workspace,
                )
            self.assertEqual(applied["clients"]["grok_bot"]["state"], "ready")
            skill = home / ".textreel" / "grok-bot" / "SKILL.md"
            card = home / ".textreel" / "grok-bot" / "connector.json"
            self.assertEqual(skill.read_text(encoding="utf-8"), skill_text())
            self.assertEqual((workspace / "textreel" / "SKILL.md").read_text(encoding="utf-8"), skill_text())
            self.assertEqual((home / ".agents" / "skills" / "textreel" / "SKILL.md").read_text(encoding="utf-8"), skill_text())
            payload = json.loads(card.read_text(encoding="utf-8"))
            self.assertEqual(payload["command"], "python3")
            self.assertEqual(payload["arguments"], ["-m", "textreel.mcp_server"])
            self.assertEqual(payload["published"]["arguments"], ["-y", "textreel", "mcp"])
            blob = json.dumps(applied) + card.read_text(encoding="utf-8") + skill.read_text(encoding="utf-8")
            self.assertNotIn(secret, blob)
            report = run_doctor(home, workspace=workspace)
            self.assertEqual(report["clients"]["grok_bot"]["state"], "ready")
            self.assertEqual(report["clients"]["grok_bot"]["workspace_state"], "aligned")

    def test_default_setup_dry_run_includes_grok_bot_and_writes_nothing(self):
        with TemporaryDirectory() as directory:
            env = os.environ.copy()
            env["HOME"] = directory
            env["PYTHONPATH"] = os.pathsep.join([str(ROOT), site.getusersitepackages()])
            env.pop("XAI_API_KEY", None)
            env.pop("GROK_API_KEY", None)
            completed = subprocess.run(
                [sys.executable, "-m", "textreel", "setup", "--dry-run"],
                text=True,
                capture_output=True,
                cwd=ROOT,
                env=env,
                timeout=30,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn('"grok_bot"', completed.stdout)
            self.assertIn('"cursor"', completed.stdout)
            self.assertIn("python3", completed.stderr)
            self.assertIn("-m textreel.mcp_server", completed.stderr)
            self.assertFalse((Path(directory) / ".cursor").exists())
            self.assertFalse((Path(directory) / ".textreel").exists())

    def test_provider_list_never_claims_media(self):
        rows = {row["id"]: row for row in provider_status()}
        self.assertTrue(rows["local"]["connected"])
        self.assertFalse(rows["grok-image"]["connected"])
        self.assertFalse(rows["grok-video"]["connected"])
        self.assertFalse(rows["local"]["renders_media"])
        self.assertTrue(rows["grok-image"]["renders_media"])
        self.assertTrue(rows["grok-video"]["renders_media"])


if __name__ == "__main__":
    unittest.main()
