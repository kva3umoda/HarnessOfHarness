"""Preflight configured harness/model profiles without printing secrets."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any

from gameloop.env import load_runtime_env, project_env_defaults
from gameloop.harnesses.deepseek import (
    MINIMAL_CORDIS_SHA256,
    MINIMAL_PRESET_SHA256,
    validate_minimal_bundle,
)
from gameloop.harnesses.providers import PI_PROVIDER_IDS, pi_provider_base_url


EXPECTED = {
    "codex": ("codex", None, "gpt-5.5"),
    "opencode": ("opencode", "1.14.30", "deepseek-v4-pro"),
}

# The upstream adapter was written against 0.80.10; the managed Pi installer
# now ships 1.10.0 with the same non-interactive flags and JSON event shapes.
PI_SUPPORTED_VERSIONS = ("0.80.10", "1.10.0")
PI_EXPECTED_VERSION = PI_SUPPORTED_VERSIONS[0]
PI_PROVIDER_CREDENTIALS = {
    "pjlab": (
        ("PJLAB_API_KEY",),
        ("PJLAB_API_KEY_FILE",),
    ),
    "deepseek": (
        ("DEEPSEEK_API_KEY",),
        ("DEEPSEEK_API_KEY_FILE",),
    ),
    "kimi": (
        ("KIMI_API_KEY", "MOONSHOT_API_KEY"),
        ("KIMI_API_KEY_FILE", "MOONSHOT_API_KEY_FILE"),
    ),
}


def _cli_check(harness: str, env: dict[str, str]) -> dict[str, Any]:
    executable_name, expected, model = EXPECTED[harness]
    executable = shutil.which(executable_name, path=env.get("PATH"))
    if not executable:
        return {
            "ready": False,
            "model": model,
            "expected_version": expected,
            "error": f"{executable_name} is not installed on PATH",
        }
    completed = subprocess.run(
        [executable, "--version"],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
        env=env,
    )
    output = (completed.stdout or completed.stderr).strip()
    version_ready = completed.returncode == 0 and (
        expected is None or expected in output
    )
    credential_errors: list[str] = []
    credentials: dict[str, str] = {}
    if harness == "opencode":
        for name in ("BAILIAN_API_KEY", "BAILIAN_BASE_URL"):
            present = bool(env.get(name, "").strip())
            credentials[name] = "set" if present else "missing"
            if not present:
                credential_errors.append(f"{name} is missing")
    ready = version_ready and not credential_errors
    return {
        "ready": ready,
        "model": model,
        "expected_version": expected or "latest installed",
        "observed_version": output,
        "executable": str(Path(executable).resolve()),
        "credentials": credentials,
        "error": (
            None
            if ready
            else (
                "; ".join(credential_errors)
                if version_ready
                else (
                    "CLI version command failed"
                    if expected is None
                    else "CLI version does not match the configured pin"
                )
            )
        ),
    }


def _has_credential(
    env: dict[str, str],
    names: tuple[str, ...],
    file_names: tuple[str, ...],
) -> bool:
    for name in names:
        if env.get(name, "").strip():
            return True
    for name in file_names:
        raw_path = env.get(name, "").strip()
        if not raw_path:
            continue
        path = Path(raw_path).expanduser()
        if path.is_file() and path.stat().st_size:
            return True
    return False


def _pi_check(env: dict[str, str]) -> dict[str, Any]:
    executable = shutil.which("pi", path=env.get("PATH"))
    if not executable:
        return {
            "ready": False,
            "models": sorted(
                {
                    "minimax-m3",
                    "deepseek-v4-flash",
                    "deepseek-v4-pro",
                    "kimi-k3",
                    "kimi-k3.1-pro",
                }
            ),
            "expected_version": PI_EXPECTED_VERSION,
            "supported_versions": list(PI_SUPPORTED_VERSIONS),
            "error": "pi is not installed on PATH",
        }
    completed = subprocess.run(
        [executable, "--version"],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
        env=env,
    )
    output = (completed.stdout or completed.stderr).strip()
    version_ready = completed.returncode == 0 and any(
        version in output for version in PI_SUPPORTED_VERSIONS
    )
    provider_credentials: dict[str, str] = {}
    ready_providers: list[str] = []
    for provider in PI_PROVIDER_IDS:
        names, file_names = PI_PROVIDER_CREDENTIALS[provider]
        present = _has_credential(env, names, file_names)
        provider_credentials[provider] = "set" if present else "missing"
        if present:
            ready_providers.append(provider)
    ready = version_ready and bool(ready_providers)
    error: str | None = None
    if not ready:
        if not version_ready:
            error = "CLI version does not match the configured pin"
        else:
            error = (
                "one provider credential is required: PJLAB_API_KEY, "
                "DEEPSEEK_API_KEY, or KIMI_API_KEY/MOONSHOT_API_KEY "
                "(or their *_FILE variants)"
            )
    return {
        "ready": ready,
        "models": sorted(
            {
                "minimax-m3",
                "deepseek-v4-flash",
                "deepseek-v4-pro",
                "kimi-k3",
                "kimi-k3.1-pro",
            }
        ),
        "expected_version": PI_EXPECTED_VERSION,
        "supported_versions": list(PI_SUPPORTED_VERSIONS),
        "observed_version": output,
        "executable": str(Path(executable).resolve()),
        "credentials": provider_credentials,
        "ready_providers": ready_providers,
        "base_urls": {
            provider: pi_provider_base_url(provider, env)
            for provider in PI_PROVIDER_IDS
        },
        "error": error,
    }


def _dsh_check(env: dict[str, str]) -> dict[str, Any]:
    package_versions: dict[str, str] = {}
    errors: list[str] = []
    for package in ("deepseek-harness-sdk", "deepseek-harness-runtime-bin"):
        try:
            package_versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            package_versions[package] = "missing"
        if package_versions[package] != "0.1.0rc6":
            errors.append(f"{package} must be 0.1.0rc6")
    key_file_value = env.get("DEEPSEEK_API_KEY_FILE", "").strip()
    key_file = Path(key_file_value).expanduser() if key_file_value else None
    has_key = bool(env.get("DEEPSEEK_API_KEY", "").strip()) or bool(
        key_file and key_file.is_file() and key_file.stat().st_size
    )
    if not has_key:
        errors.append("DEEPSEEK_API_KEY or DEEPSEEK_API_KEY_FILE is missing")
    if not env.get("DEEPSEEK_BASE_URL"):
        errors.append("DEEPSEEK_BASE_URL is missing")
    try:
        bundle = validate_minimal_bundle()
    except RuntimeError as error:
        errors.append(str(error))
        runtime_command = None
    else:
        runtime_command = [str(path) for path in bundle.runtime_command]
    danger_allowed = env.get("GAMELOOP_DSH_ALLOW_DANGER_FULL_ACCESS") == "1"
    if not danger_allowed:
        errors.append(
            "GAMELOOP_DSH_ALLOW_DANGER_FULL_ACCESS=1 is required for the official "
            "standalone minimal composition"
        )
    return {
        "ready": not errors,
        "model": "deepseek-v4-flash",
        "preset": "minimal",
        "expected_version": "0.1.0rc6",
        "package_versions": package_versions,
        "runtime_command": runtime_command,
        "minimal_cordis_sha256": MINIMAL_CORDIS_SHA256,
        "minimal_preset_sha256": MINIMAL_PRESET_SHA256,
        "sandbox_policy": "danger-full-access",
        "danger_full_access_acknowledged": danger_allowed,
        "credentials": {
            "DEEPSEEK_API_KEY": "set" if has_key else "missing",
            "DEEPSEEK_BASE_URL": "set" if env.get("DEEPSEEK_BASE_URL") else "missing",
        },
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--harness",
        choices=["all", "codex", "opencode", "pi", "deepseek-harness"],
        default="all",
    )
    args = parser.parse_args(argv)
    selected = (
        ("codex", "opencode", "pi", "deepseek-harness")
        if args.harness == "all"
        else (args.harness,)
    )
    project_root = Path.cwd()
    defaults = project_env_defaults(project_root)
    bench_value = defaults.get("GAMELOOP_BENCH", "").strip()
    bench = Path(bench_value).expanduser().resolve() if bench_value else None
    env = load_runtime_env(project_root=project_root, bench=bench)
    payload = {
        harness: (
            _dsh_check(env)
            if harness == "deepseek-harness"
            else _pi_check(env)
            if harness == "pi"
            else _cli_check(harness, env)
        )
        for harness in selected
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    raise SystemExit(0 if all(item["ready"] for item in payload.values()) else 1)


if __name__ == "__main__":
    main()
