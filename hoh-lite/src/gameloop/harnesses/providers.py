"""Pinned provider configuration shared by role harness adapters."""

from __future__ import annotations

from typing import Any, Mapping


PI_PROVIDER_IDS = ("pjlab", "deepseek", "kimi")

_PI_PROVIDER_ALIASES = {
    "pjlab": "pjlab",
    "deepseek": "deepseek",
    "kimi": "kimi",
    "moonshot": "kimi",
}

PI_PROVIDER_KEY_ENV = {
    "pjlab": "PJLAB_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "kimi": "KIMI_API_KEY",
}

PI_PROVIDER_DEFAULT_BASE_URLS = {
    "pjlab": "https://api.pjlab.org.cn/v1",
    "deepseek": "https://api.deepseek.com",
    "kimi": "https://api.kimi.com/coding/v1",
}

_DEEPSEEK_REASONING_COMPAT = {
    "requiresReasoningContentOnAssistantMessages": True,
    "thinkingFormat": "deepseek",
    "reasoningEffortMap": {
        "minimal": "high",
        "low": "high",
        "medium": "high",
        "high": "high",
        "xhigh": "max",
    },
}

_KIMI_THINKING_LEVEL_MAP = {
    "minimal": None,
    "low": "low",
    "medium": "high",
    "high": "high",
    "xhigh": "max",
}


def build_bailian_opencode_config(base_url: str) -> dict[str, Any]:
    if not base_url.strip():
        raise ValueError("BAILIAN_BASE_URL is required")
    return {
        "snapshot": False,
        "autoupdate": False,
        "plugin": [],
        "permission": {"task": "deny"},
        "agent": {
            "compaction": {
                "prompt": (
                    "You are compacting an agent session. Return only the requested "
                    "Markdown summary as plain text. Never call tools or emit tool-call "
                    "syntax, JSON tool requests, code execution requests, or commentary. "
                    "Do not continue the implementation; only summarize it."
                ),
                "temperature": 0,
                "steps": 1,
                "permission": {"*": "deny"},
            }
        },
        "compaction": {
            "auto": True,
            "prune": True,
            "tail_turns": 1,
            "preserve_recent_tokens": 4000,
            "reserved": 32768,
        },
        "watcher": {
            "ignore": ["assets/library/**", "assets/library-oga/**", ".godot/**"]
        },
        "provider": {
            "bailian": {
                "npm": "@ai-sdk/openai-compatible",
                "name": "Bailian",
                "options": {
                    "baseURL": base_url.rstrip("/"),
                    "apiKey": "{env:BAILIAN_API_KEY}",
                },
                "models": {
                    "deepseek-v4-pro": {
                        "name": "deepseek-v4-pro",
                        "limit": {"context": 131072, "output": 32768},
                    }
                },
            }
        },
    }


def _pjlab_pi_models() -> list[dict[str, Any]]:
    return [
        {
            "id": "minimax-m3",
            "name": "MiniMax M3 (PJLab)",
            "reasoning": True,
            "input": ["text", "image"],
            "contextWindow": 954112,
            "maxTokens": 32768,
            "cost": {
                "input": 0,
                "output": 0,
                "cacheRead": 0,
                "cacheWrite": 0,
            },
        }
    ]


def build_pjlab_pi_models_config(base_url: str) -> dict[str, Any]:
    if not base_url.strip():
        raise ValueError("PJLAB_BASE_URL is required")
    return {
        "providers": {
            "pjlab": {
                "baseUrl": base_url.rstrip("/"),
                "api": "openai-completions",
                "apiKey": "$PJLAB_API_KEY",
                "authHeader": True,
                "compat": {
                    "supportsDeveloperRole": False,
                    "supportsReasoningEffort": False,
                },
                "models": _pjlab_pi_models(),
            }
        }
    }


def build_pi_settings_config(
    *,
    default_provider: str = "pjlab",
    default_model: str = "minimax-m3",
) -> dict[str, Any]:
    return {
        "defaultProvider": default_provider,
        "defaultModel": default_model,
        "defaultThinkingLevel": "high",
        "defaultProjectTrust": "never",
        "enableInstallTelemetry": False,
        "retry": {
            "enabled": True,
            "maxRetries": 10,
            "baseDelayMs": 1000,
            "provider": {"maxRetries": 2, "maxRetryDelayMs": 60000},
        },
    }


def _deepseek_pi_models() -> list[dict[str, Any]]:
    models: list[dict[str, Any]] = []
    for model_id, name, context_window, max_tokens in (
        ("deepseek-v4-pro", "DeepSeek V4 Pro", 1000000, 384000),
        ("deepseek-v4-flash", "DeepSeek V4 Flash", 1000000, 384000),
    ):
        models.append(
            {
                "id": model_id,
                "name": name,
                "contextWindow": context_window,
                "maxTokens": max_tokens,
                "input": ["text"],
                "reasoning": True,
                "compat": dict(_DEEPSEEK_REASONING_COMPAT),
            }
        )
    return models


def _kimi_pi_models() -> list[dict[str, Any]]:
    models: list[dict[str, Any]] = []
    entries = (
        ("kimi-k3", "Kimi K3", 262144, 32768, True),
        ("kimi-k3.1-pro", "Kimi K3.1 Pro", 1048576, 32768, True),
        ("kimi-for-coding", "Kimi For Coding", 262144, 32768, True),
        ("kimi-k2.6", "Kimi K2.6", 262144, 32768, False),
        ("k3.1-pro", "Kimi K3.1 Pro", 1048576, 32768, True),
        ("k3", "Kimi K3", 262144, 32768, True),
        ("k3-256k", "Kimi K3 256K", 262144, 32768, True),
        ("k2.8-preview", "Kimi K2.8 Preview", 1048576, 32768, True),
        ("k2.7-code-highspeed", "Kimi K2.7 Code Highspeed", 262144, 32768, False),
    )
    for model_id, name, context_window, max_tokens, vision in entries:
        models.append(
            {
                "id": model_id,
                "name": name,
                "contextWindow": context_window,
                "maxTokens": max_tokens,
                "input": ["text", "image"] if vision else ["text"],
                "reasoning": True,
                "thinkingLevelMap": dict(_KIMI_THINKING_LEVEL_MAP),
            }
        )
    return models


def select_pi_provider(
    model: str,
    environment: Mapping[str, str] | None = None,
) -> str:
    """Select the Pi provider route, honoring an explicit environment override."""

    env = environment or {}
    explicit = str(env.get("GAMELOOP_PI_PROVIDER", "")).strip().lower()
    if explicit:
        provider = _PI_PROVIDER_ALIASES.get(explicit)
        if provider is None:
            raise ValueError(
                "GAMELOOP_PI_PROVIDER must be one of "
                + ", ".join(PI_PROVIDER_IDS)
                + f", got {explicit!r}"
            )
        return provider
    lowered = model.strip().lower()
    if lowered == "minimax-m3":
        return "pjlab"
    if lowered.startswith("deepseek"):
        return "deepseek"
    if lowered.startswith(("kimi", "k3", "k2", "moonshot")):
        return "kimi"
    raise ValueError(
        f"cannot infer a Pi provider for model {model!r}; set "
        "GAMELOOP_PI_PROVIDER to pjlab, deepseek, or kimi"
    )


def pi_provider_base_url(
    provider: str,
    environment: Mapping[str, str] | None = None,
) -> str:
    env = environment or {}
    if provider == "pjlab":
        base_url = (
            env.get("PJLAB_BASE_URL") or PI_PROVIDER_DEFAULT_BASE_URLS["pjlab"]
        )
    elif provider == "deepseek":
        base_url = (
            env.get("DEEPSEEK_BASE_URL")
            or PI_PROVIDER_DEFAULT_BASE_URLS["deepseek"]
        )
    elif provider == "kimi":
        base_url = ""
        for name in ("KIMI_BASE_URL", "MOONSHOT_BASE_URL"):
            value = env.get(name, "").strip()
            if value:
                base_url = value
                break
        if not base_url:
            if env.get("MOONSHOT_API_KEY") and not env.get("KIMI_API_KEY"):
                base_url = "https://api.moonshot.ai/v1"
            else:
                base_url = PI_PROVIDER_DEFAULT_BASE_URLS["kimi"]
    else:
        raise ValueError(
            "unsupported Pi provider: "
            f"{provider!r}; expected one of {', '.join(PI_PROVIDER_IDS)}"
        )
    return base_url.strip().rstrip("/")


def _positive_int(value: str | None, default: int) -> int:
    try:
        parsed = int(str(value))
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _parse_model_inputs(value: str | None) -> list[str]:
    items = [part.strip() for part in str(value or "").split(",") if part.strip()]
    return items or ["text"]


def _env_flag(value: str | None, default: bool) -> bool:
    if value is None or not str(value).strip():
        return default
    return str(value).strip().lower() not in {"0", "false", "no", "off"}


def _append_requested_model(
    models: list[dict[str, Any]],
    model: str,
    env: Mapping[str, str],
    provider: str = "pjlab",
) -> None:
    if any(item.get("id") == model for item in models):
        return
    entry: dict[str, Any] = {
        "id": model,
        "name": model,
        "contextWindow": _positive_int(
            env.get("GAMELOOP_PI_CONTEXT_WINDOW"), 262144
        ),
        "maxTokens": _positive_int(env.get("GAMELOOP_PI_MAX_TOKENS"), 32768),
        "input": _parse_model_inputs(env.get("GAMELOOP_PI_MODEL_INPUT")),
        "reasoning": _env_flag(env.get("GAMELOOP_PI_MODEL_REASONING"), True),
    }
    if provider == "deepseek":
        entry["compat"] = dict(_DEEPSEEK_REASONING_COMPAT)
    elif provider == "kimi":
        entry["thinkingLevelMap"] = dict(_KIMI_THINKING_LEVEL_MAP)
    models.append(entry)


def build_pi_models_config(
    provider: str,
    model: str,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Build a Pi ``models.json`` document for one provider/model binding."""

    env = environment or {}
    if provider == "pjlab":
        config = build_pjlab_pi_models_config(pi_provider_base_url("pjlab", env))
        _append_requested_model(
            config["providers"]["pjlab"]["models"], model, env, provider
        )
        return config
    if provider == "deepseek":
        models = _deepseek_pi_models()
    elif provider == "kimi":
        models = _kimi_pi_models()
    else:
        raise ValueError(
            "unsupported Pi provider: "
            f"{provider!r}; expected one of {', '.join(PI_PROVIDER_IDS)}"
        )
    _append_requested_model(models, model, env, provider)
    return {
        "providers": {
            provider: {
                "baseUrl": pi_provider_base_url(provider, env),
                "api": "openai-completions",
                "apiKey": f"${PI_PROVIDER_KEY_ENV[provider]}",
                "models": models,
            }
        }
    }
