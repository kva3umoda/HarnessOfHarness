"""Pi Coding Agent adapter for PJLab, DeepSeek, and Kimi profiles."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys

from gameloop.core.roles import RoleName
from gameloop.harnesses.base import HarnessRequest, PreparedHarness
from gameloop.harnesses.providers import (
    build_pi_models_config,
    build_pi_settings_config,
    pi_provider_base_url,
    select_pi_provider,
)


class PiHarness:
    harness_id = "pi"

    def prepare(self, request: HarnessRequest) -> PreparedHarness:
        env = dict(request.environment)
        provider = select_pi_provider(request.binding.model, env)
        self._hydrate_key(env, provider)
        executable = shutil.which("pi", path=env.get("PATH"))
        if not executable:
            raise RuntimeError("pi executable is required")

        base_url = pi_provider_base_url(provider, env)
        home = request.output_path.parent / ".pi-home"
        config_dir = home / ".pi" / "agent"
        config_dir.mkdir(parents=True, exist_ok=True)
        (config_dir / "models.json").write_text(
            json.dumps(
                build_pi_models_config(provider, request.binding.model, env),
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (config_dir / "settings.json").write_text(
            json.dumps(
                build_pi_settings_config(
                    default_provider=provider,
                    default_model=request.binding.model,
                ),
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        env.update(
            {
                "HOME": str(home),
                "PI_CODING_AGENT_DIR": str(config_dir),
                "PI_OFFLINE": "1",
                "PI_TELEMETRY": "0",
                "GAMELOOP_OPENAI_BRIDGE_PROVIDER": provider,
                "GAMELOOP_OPENAI_BRIDGE_UPSTREAM": base_url,
            }
        )
        prompt = request.prompt_path.read_text(encoding="utf-8")
        command = [
            sys.executable,
            "-m",
            "gameloop.adapters.gamecraft_bench.openai_bridge_exec",
            "--",
            executable,
            "--print",
            "--mode",
            "json",
            "--no-session",
            "--provider",
            provider,
            "--model",
            request.binding.model,
            "--thinking",
            request.binding.reasoning_effort or "high",
        ]
        if request.binding.role is RoleName.PLANNER:
            command.append("--no-tools")
        else:
            command.extend(["--tools", "read,bash,edit,write"])
        command.extend(
            [
                "--no-extensions",
                "--no-skills",
                "--no-prompt-templates",
                "--no-context-files",
                "--no-approve",
                prompt,
            ]
        )
        return PreparedHarness(
            command=tuple(command),
            environment=env,
            stdin_path=None,
            output_mode="pi-json",
            preserved_paths=(Path(executable), Path(sys.executable)),
        )

    @staticmethod
    def _hydrate_key(env: dict[str, str], provider: str = "pjlab") -> None:
        if provider == "pjlab":
            key_env = "PJLAB_API_KEY"
            file_envs: tuple[str, ...] = ("PJLAB_API_KEY_FILE",)
        elif provider == "deepseek":
            key_env = "DEEPSEEK_API_KEY"
            file_envs = ("DEEPSEEK_API_KEY_FILE",)
        elif provider == "kimi":
            key_env = "KIMI_API_KEY"
            if not env.get("KIMI_API_KEY") and env.get("MOONSHOT_API_KEY"):
                env["KIMI_API_KEY"] = env["MOONSHOT_API_KEY"]
            file_envs = ("KIMI_API_KEY_FILE", "MOONSHOT_API_KEY_FILE")
        else:
            raise ValueError(f"unsupported Pi provider: {provider!r}")
        if env.get(key_env):
            return
        for file_env in file_envs:
            raw_path = env.get(file_env, "").strip()
            if not raw_path:
                continue
            path = Path(raw_path).expanduser()
            if path.is_file():
                value = path.read_text(encoding="utf-8").strip()
                if value:
                    env[key_env] = value
                    return
        if provider == "kimi":
            raise RuntimeError(
                "KIMI_API_KEY, MOONSHOT_API_KEY, KIMI_API_KEY_FILE, or "
                "MOONSHOT_API_KEY_FILE is required for Pi (kimi)"
            )
        raise RuntimeError(
            f"{key_env} or {key_env}_FILE is required for Pi ({provider})"
        )
