"""Public contracts that need no benchmark checkout or provider credentials."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gameloop import cli
from gameloop.adapters.gamecraft_bench import planner, runner
from gameloop.adapters.gamecraft_bench.adapter import GameCraftBenchAdapter
from gameloop.adapters.gamecraft_bench.artifacts import select_resume_trial
from gameloop.benchmarks.base import BenchmarkContext, CandidateRef, EvaluationResult, TaskSpec
from gameloop.benchmarks.registry import BenchmarkRegistry
from gameloop.core.documents import write_json
from gameloop.core.loop_engine import LoopEngine
from gameloop.core.reproducibility import build_reproducibility_manifest
from gameloop.core.roles import (
    GodotMCPAccess,
    RoleBinding,
    RoleName,
    WorkspaceAccess,
    default_role_bindings,
)
from gameloop.core.runtime import GameLoopRuntime
from gameloop.harnesses.base import HarnessRequest
from gameloop.harnesses.doctor import _pi_check
from gameloop.harnesses.pi import PiHarness
from gameloop.harnesses.providers import (
    build_pi_models_config,
    pi_provider_base_url,
    select_pi_provider,
)


class PublicContracts(unittest.TestCase):
    def test_existing_runtime_receipt_is_never_overwritten(self) -> None:
        with TemporaryDirectory() as directory:
            run_dir = Path(directory)
            runtime = GameLoopRuntime(run_dir=run_dir, roles=default_role_bindings())
            runtime.begin_loop(1)
            before = runtime.receipt_path.read_bytes()
            with self.assertRaises(FileExistsError):
                GameLoopRuntime(run_dir=run_dir, roles=default_role_bindings())
            self.assertEqual(runtime.receipt_path.read_bytes(), before)

    def test_json_replacement_failure_keeps_previous_record(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "record.json"
            write_json(path, {"state": "before"})
            before = path.read_bytes()
            with patch("gameloop.core.documents.os.replace", side_effect=OSError("disk error")):
                with self.assertRaises(OSError):
                    write_json(path, {"state": "after"})
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(sorted(path.parent.iterdir()), [path])

    def test_resume_selects_last_completed_loop(self) -> None:
        with TemporaryDirectory() as directory:
            run_dir = Path(directory) / "old-run"
            run_dir.mkdir()
            complete_trial = run_dir / "trial-1"
            partial_trial = run_dir / "trial-2"
            complete_trial.mkdir()
            partial_trial.mkdir()
            write_json(
                run_dir / "summary.json",
                {
                    "run_id": "old-run",
                    "task": "tasks/demo",
                    "attempts": [
                        {"attempt": 1, "returncode": 0, "trial_valid": True,
                         "reported_trial": {"trial_dir": str(complete_trial)}},
                        {"attempt": 2, "returncode": 0, "trial_valid": True,
                         "reported_trial": {"trial_dir": str(partial_trial)}},
                    ],
                },
            )
            write_json(
                run_dir / "runtime_receipt.json",
                {"schema_version": 1, "active_loop": 2, "events": [
                    {"loop_index": 1, "role": "tester"},
                    {"loop_index": 2, "role": "tester"},
                ]},
            )
            self.assertEqual(
                select_resume_trial(run_dir), (complete_trial, 2, "tasks/demo")
            )

    def test_complete_generic_loop_writes_role_receipt(self) -> None:
        class Adapter:
            benchmark_id = "example"

            def load_task(self, task_id: str) -> TaskSpec:
                return TaskSpec(self.benchmark_id, task_id, "Build a demo")

            def create_context(self, *, run_dir: Path, task: TaskSpec,
                               loop_index: int, parent: CandidateRef | None = None) -> BenchmarkContext:
                return BenchmarkContext(run_dir, run_dir, task, loop_index)

            def evaluate(self, *, context: BenchmarkContext,
                         candidate: CandidateRef) -> EvaluationResult:
                return EvaluationResult("completed", score=1.0)

        order: list[str] = []
        with TemporaryDirectory() as directory:
            run_dir = Path(directory)
            engine = LoopEngine(
                runtime=GameLoopRuntime(run_dir=run_dir, roles=default_role_bindings()),
                benchmark=Adapter(),
            )
            result = engine.run(
                run_dir=run_dir,
                task_id="demo",
                loop_index=1,
                planner=lambda inputs: order.append("planner") or "plan",
                developer=lambda inputs, plan: order.append("developer") or CandidateRef(
                    run_dir / "game", "candidate-1"
                ),
                tester=lambda inputs, plan, candidate: order.append("tester") or "pass",
            )
            self.assertEqual(order, ["planner", "developer", "tester"])
            self.assertEqual(result.evaluation.score, 1.0)
            receipt = json.loads((run_dir / "runtime_receipt.json").read_text())
            self.assertIsNone(receipt["active_loop"])
            self.assertEqual(
                [event["role"] for event in receipt["events"]], order
            )

    def test_gamecraft_dry_run_completes_public_entry_point(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            bench = root / "bench"
            task = bench / "tasks" / "demo"
            task.mkdir(parents=True)
            (task / "instruction.md").write_text("Build a simple game.\n")
            run_dir = root / "runs" / "demo"
            with patch.object(runner, "RUNS_ROOT", root / "runs"):
                result = runner.main([
                    "--bench", str(bench), "--task", "tasks/demo",
                    "--jobs-dir", str(root / "jobs"), "--run-id", "demo",
                    "--dry-run", "--planner-mode", "template",
                    "--no-external-verifier",
                ])
            self.assertEqual(result, 0)
            receipt = json.loads((run_dir / "runtime_receipt.json").read_text())
            self.assertIsNone(receipt["active_loop"])
            self.assertEqual(
                [event["role"] for event in receipt["events"]],
                ["planner", "developer", "tester"],
            )
            self.assertTrue((run_dir / "summary.json").is_file())
            self.assertTrue((run_dir / "reproducibility.json").is_file())

    def test_reproducibility_manifest_excludes_environment_secrets(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = build_reproducibility_manifest(
                source=root,
                benchmark=root,
                roles=default_role_bindings(),
                environment={"PATH": "", "API_KEY": "private-value"},
                config=None,
                paper_harness_version="0.142.5",
            )
            self.assertNotIn("private-value", json.dumps(manifest))
            self.assertEqual(manifest["paper_harness_version"], "0.142.5")

    def test_cli_dispatches_registered_benchmark(self) -> None:
        class Adapter:
            benchmark_id = "example"

            def run_cli(self, argv: list[str]) -> int:
                self.argv = argv
                return 7

        adapter = Adapter()
        registry = BenchmarkRegistry((adapter,))
        with patch.object(cli, "default_benchmark_registry", return_value=registry):
            result = cli.main(["--benchmark", "example", "--task", "demo"])
        self.assertEqual(result, 7)
        self.assertEqual(adapter.argv, ["--task", "demo"])

    def test_gamecraft_cli_keeps_its_default_backend(self) -> None:
        with patch(
            "gameloop.adapters.gamecraft_bench.runner.main", return_value=0
        ) as gamecraft_main:
            self.assertEqual(GameCraftBenchAdapter().run_cli(["--task", "demo"]), 0)
        gamecraft_main.assert_called_once_with(
            ["--task", "demo", "--developer-backend", "harness"]
        )

    def test_planner_retries_invalid_overlay(self) -> None:
        headings = planner._REQUIRED_DOCUMENT_HEADINGS
        scaffold = (
            "# GameCraft development document v001\n"
            + "\n".join(headings)
            + "\n"
            + "A" * 2700
        )
        overlay = (
            "## Project Planner Priorities\n"
            "### Priority Order\n"
            "1. Build one verifiable capability.\n"
            "### Preservation Gate\n"
            "Keep existing behavior working.\n"
            "### Acceptance Gate\n"
            "Verify the new behavior with an observable result.\n"
            + "Provide concrete steps and evidence. " * 7
        )
        process = SimpleNamespace(
            returncode=0,
            timed_out=False,
            idle_timed_out=False,
            wall_timed_out=False,
        )
        with TemporaryDirectory() as directory:
            with (
                patch.object(planner, "_planner_command", return_value=(["stub"], "stub")),
                patch.object(planner, "run_command_with_idle_timeout", return_value=process),
                patch.object(
                    planner,
                    "parse_harness_output",
                    side_effect=[("invalid", None), (overlay, None)],
                ) as parse_output,
            ):
                result = planner.run_project_planner(
                    attempt_dir=Path(directory),
                    loop_index=1,
                    prompt="Write a plan.",
                    scaffold_document=scaffold,
                    experiment_id="codex-gpt-5.5",
                    environment={},
                    reasoning_effort="high",
                    wall_timeout_seconds=0,
                    idle_timeout_seconds=30,
                    dry_run=False,
                )
            self.assertEqual(parse_output.call_count, 2)
            self.assertEqual(result.status["attempts"], 2)
            self.assertFalse(result.status["used_fallback"])
            self.assertIn(overlay.rstrip(), result.document)
            retry_prompt = (Path(directory) / "planner" / "planner_prompt.md").read_text()
            self.assertIn("failed validation", retry_prompt)
            self.assertTrue(
                (Path(directory) / "planner" / "planner_prompt.attempt-01.md").is_file()
            )

    def _fake_pi_environment(self, root: Path) -> dict[str, str]:
        bin_dir = root / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        pi_bin = bin_dir / "pi"
        pi_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        pi_bin.chmod(0o755)
        return {
            "PATH": os.pathsep.join(
                (str(bin_dir), os.environ.get("PATH", ""))
            ).rstrip(os.pathsep)
        }

    def _pi_request(
        self,
        root: Path,
        model: str,
        environment: dict[str, str],
        *,
        role: RoleName = RoleName.DEVELOPER,
    ) -> HarnessRequest:
        workspace = root / "workspace"
        workspace.mkdir(parents=True, exist_ok=True)
        prompt = root / "prompt.md"
        prompt.write_text("Build the game.", encoding="utf-8")
        output = root / "attempt" / "raw_output.md"
        output.parent.mkdir(parents=True, exist_ok=True)
        binding = RoleBinding(
            role=role,
            harness="pi",
            model=model,
            reasoning_effort="high",
            workspace_access=(
                WorkspaceAccess.READ_WRITE
                if role is RoleName.DEVELOPER
                else WorkspaceAccess.READ_ONLY
            ),
            godot_mcp=GodotMCPAccess.DISABLED,
        )
        return HarnessRequest(
            binding=binding,
            workspace=workspace,
            prompt_path=prompt,
            output_path=output,
            environment=environment,
        )

    def test_pi_provider_selection_and_base_urls(self) -> None:
        self.assertEqual(select_pi_provider("minimax-m3", {}), "pjlab")
        self.assertEqual(select_pi_provider("deepseek-v4-flash", {}), "deepseek")
        self.assertEqual(select_pi_provider("kimi-k3", {}), "kimi")
        self.assertEqual(select_pi_provider("k3.1-pro", {}), "kimi")
        self.assertEqual(
            select_pi_provider(
                "custom-model", {"GAMELOOP_PI_PROVIDER": "moonshot"}
            ),
            "kimi",
        )
        with self.assertRaises(ValueError):
            select_pi_provider("custom-model", {})
        with self.assertRaises(ValueError):
            select_pi_provider("kimi-k3", {"GAMELOOP_PI_PROVIDER": "unknown"})
        self.assertEqual(
            pi_provider_base_url("deepseek", {}), "https://api.deepseek.com"
        )
        self.assertEqual(
            pi_provider_base_url(
                "kimi", {"KIMI_BASE_URL": "https://example.test/v1/"}
            ),
            "https://example.test/v1",
        )
        self.assertEqual(
            pi_provider_base_url(
                "kimi",
                {
                    "MOONSHOT_API_KEY": "secret",
                    "MOONSHOT_BASE_URL": "https://api.moonshot.ai/v1/",
                },
            ),
            "https://api.moonshot.ai/v1",
        )

    def test_pi_models_config_builds_provider_routes(self) -> None:
        deepseek = build_pi_models_config(
            "deepseek", "deepseek-v4-flash", {}
        )
        provider = deepseek["providers"]["deepseek"]
        self.assertEqual(provider["baseUrl"], "https://api.deepseek.com")
        self.assertEqual(provider["api"], "openai-completions")
        self.assertEqual(provider["apiKey"], "$DEEPSEEK_API_KEY")
        flash = next(
            item
            for item in provider["models"]
            if item["id"] == "deepseek-v4-flash"
        )
        self.assertTrue(flash["reasoning"])
        self.assertEqual(flash["compat"]["thinkingFormat"], "deepseek")

        kimi = build_pi_models_config(
            "kimi",
            "custom-kimi-model",
            {
                "GAMELOOP_PI_CONTEXT_WINDOW": "128000",
                "GAMELOOP_PI_MODEL_INPUT": "text,image",
            },
        )
        kimi_provider = kimi["providers"]["kimi"]
        self.assertEqual(kimi_provider["baseUrl"], "https://api.kimi.com/coding/v1")
        self.assertEqual(kimi_provider["apiKey"], "$KIMI_API_KEY")
        custom = next(
            item
            for item in kimi_provider["models"]
            if item["id"] == "custom-kimi-model"
        )
        self.assertEqual(custom["contextWindow"], 128000)
        self.assertEqual(custom["input"], ["text", "image"])
        self.assertEqual(
            custom["thinkingLevelMap"]["xhigh"], "max"
        )

    def test_pi_prepare_deepseek_profile(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            env = self._fake_pi_environment(root)
            key_file = root / "deepseek.key"
            key_file.write_text("secret-deepseek-key\n", encoding="utf-8")
            env["DEEPSEEK_API_KEY_FILE"] = str(key_file)
            request = self._pi_request(root, "deepseek-v4-flash", env)
            prepared = PiHarness().prepare(request)
            self.assertEqual(prepared.output_mode, "pi-json")
            provider_index = prepared.command.index("--provider")
            self.assertEqual(prepared.command[provider_index + 1], "deepseek")
            model_index = prepared.command.index("--model")
            self.assertEqual(
                prepared.command[model_index + 1], "deepseek-v4-flash"
            )
            self.assertEqual(
                prepared.environment["DEEPSEEK_API_KEY"],
                "secret-deepseek-key",
            )
            self.assertEqual(
                prepared.environment["GAMELOOP_OPENAI_BRIDGE_PROVIDER"],
                "deepseek",
            )
            self.assertEqual(
                prepared.environment["GAMELOOP_OPENAI_BRIDGE_UPSTREAM"],
                "https://api.deepseek.com",
            )
            config_dir = Path(
                prepared.environment["PI_CODING_AGENT_DIR"]
            )
            models = json.loads((config_dir / "models.json").read_text())
            self.assertIn("deepseek", models["providers"])
            settings = json.loads(
                (config_dir / "settings.json").read_text()
            )
            self.assertEqual(settings["defaultProvider"], "deepseek")
            self.assertEqual(settings["defaultModel"], "deepseek-v4-flash")

    def test_pi_prepare_kimi_profile_accepts_moonshot_key(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            env = self._fake_pi_environment(root)
            env["MOONSHOT_API_KEY"] = "secret-moonshot-key"
            env["MOONSHOT_BASE_URL"] = "https://api.moonshot.ai/v1"
            request = self._pi_request(
                root, "kimi-k3", env, role=RoleName.TESTER
            )
            prepared = PiHarness().prepare(request)
            provider_index = prepared.command.index("--provider")
            self.assertEqual(prepared.command[provider_index + 1], "kimi")
            self.assertEqual(
                prepared.environment["KIMI_API_KEY"], "secret-moonshot-key"
            )
            self.assertEqual(
                prepared.environment["GAMELOOP_OPENAI_BRIDGE_PROVIDER"],
                "kimi",
            )
            self.assertEqual(
                prepared.environment["GAMELOOP_OPENAI_BRIDGE_UPSTREAM"],
                "https://api.moonshot.ai/v1",
            )
            self.assertIn("--tools", prepared.command)
            tools_index = prepared.command.index("--tools")
            self.assertEqual(
                prepared.command[tools_index + 1], "read,bash,edit,write"
            )
            config_dir = Path(
                prepared.environment["PI_CODING_AGENT_DIR"]
            )
            models = json.loads((config_dir / "models.json").read_text())
            self.assertEqual(
                models["providers"]["kimi"]["apiKey"], "$KIMI_API_KEY"
            )

    def test_pi_prepare_keeps_legacy_minimax_profile(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            env = self._fake_pi_environment(root)
            env["PJLAB_API_KEY"] = "secret-pjlab-key"
            request = self._pi_request(
                root, "minimax-m3", env, role=RoleName.PLANNER
            )
            prepared = PiHarness().prepare(request)
            provider_index = prepared.command.index("--provider")
            self.assertEqual(prepared.command[provider_index + 1], "pjlab")
            self.assertIn("--no-tools", prepared.command)
            self.assertEqual(
                prepared.environment["GAMELOOP_OPENAI_BRIDGE_PROVIDER"],
                "pjlab",
            )
            self.assertEqual(
                prepared.environment["GAMELOOP_OPENAI_BRIDGE_UPSTREAM"],
                "https://api.pjlab.org.cn/v1",
            )
            config_dir = Path(
                prepared.environment["PI_CODING_AGENT_DIR"]
            )
            settings = json.loads(
                (config_dir / "settings.json").read_text()
            )
            self.assertEqual(settings["defaultProvider"], "pjlab")
            self.assertEqual(settings["defaultModel"], "minimax-m3")

    def test_pi_prepare_requires_selected_provider_credential(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            env = self._fake_pi_environment(root)
            with self.assertRaisesRegex(RuntimeError, "DEEPSEEK_API_KEY"):
                PiHarness().prepare(
                    self._pi_request(root, "deepseek-v4-flash", env)
                )
            with self.assertRaisesRegex(RuntimeError, "KIMI_API_KEY"):
                PiHarness().prepare(self._pi_request(root, "kimi-k3", env))

    def test_pi_doctor_accepts_managed_release(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            env = self._fake_pi_environment(root)
            pi_bin = Path(env["PATH"].split(os.pathsep)[0]) / "pi"
            pi_bin.write_text("#!/bin/sh\necho 1.10.0\n", encoding="utf-8")
            report = _pi_check(env)
            self.assertFalse(report["ready"])
            self.assertIn("provider credential", report["error"])
            env["DEEPSEEK_API_KEY"] = "secret"
            report = _pi_check(env)
            self.assertTrue(report["ready"])
            self.assertEqual(report["observed_version"], "1.10.0")
            self.assertIn("1.10.0", report["supported_versions"])
            self.assertEqual(report["ready_providers"], ["deepseek"])
            self.assertNotIn("secret", json.dumps(report))


if __name__ == "__main__":
    unittest.main()
