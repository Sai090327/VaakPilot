#!/usr/bin/env python3
"""VaakPilot portable configuration & external CLI agent discovery.

Stored at ~/.config/vaakpilot/config.json with mode 0600 (private per user,
never committed to git, works out-of-the-box for any user on first boot).
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parent
CONFIG_DIR = Path.home() / ".config" / "vaakpilot"
CONFIG_PATH = CONFIG_DIR / "config.json"

PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "sarvam": {
        "label": "Sarvam AI (Recommended — Voice + Vision + Clef + Memory)",
        "base_url": "https://api.sarvam.ai/v2",
        "models": [
            "glm5.3-flash",
            "gemma4",
            "deepseekv4.1-flash-1017",
            "deepseekv4.1-flash-1214",
            "qwen38-27b",
            "glm5.3",
            "sarvam-105b",
            "sarvam-105b-conversations",
        ],
        "default_model": "glm5.3-flash",
        "needs_key": True,
        "env_var": "SARVAM_API_KEY",
    },
    "openai": {
        "label": "OpenAI (GPT-4o / o-series)",
        "base_url": "https://api.openai.com/v1",
        "models": ["gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini"],
        "default_model": "gpt-4o-mini",
        "needs_key": True,
        "env_var": "OPENAI_API_KEY",
    },
    "openrouter": {
        "label": "OpenRouter (Any model, one key)",
        "base_url": "https://openrouter.ai/api/v1",
        "models": ["anthropic/claude-sonnet-4", "google/gemini-2.5-flash", "openai/gpt-4o-mini", "qwen/qwen2.5-vl-72b-instruct"],
        "default_model": "google/gemini-2.5-flash",
        "needs_key": True,
        "env_var": "OPENROUTER_API_KEY",
    },
    "anthropic": {
        "label": "Anthropic (Claude Messages API)",
        "base_url": "https://api.anthropic.com/v1",
        "models": ["claude-sonnet-4-20250514", "claude-3-5-haiku-latest"],
        "default_model": "claude-sonnet-4-20250514",
        "needs_key": True,
        "env_var": "ANTHROPIC_API_KEY",
    },
    "gemini": {
        "label": "Google Gemini (OpenAI-compatible endpoint)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "models": ["gemini-2.5-flash", "gemini-2.5-pro"],
        "default_model": "gemini-2.5-flash",
        "needs_key": True,
        "env_var": "GEMINI_API_KEY",
    },
    "local": {
        "label": "Local Model (Ollama / LM Studio / llama.cpp — no key)",
        "base_url": "http://127.0.0.1:11434/v1",
        "models": ["gemma3:12b", "qwen2.5vl:7b", "llava:latest", "llama3.2-vision"],
        "default_model": "gemma3:12b",
        "needs_key": False,
        "env_var": "",
    },
    "custom": {
        "label": "Custom OpenAI-Compatible API",
        "base_url": "http://127.0.0.1:8000/v1",
        "models": [],
        "default_model": "",
        "needs_key": False,
        "env_var": "",
    },
}

KNOWN_CLI_AGENTS: list[dict[str, str]] = [
    {"id": "agy", "name": "Antigravity (agy)", "bin": "agy", "cmd_template": "agy -p {prompt}"},
    {"id": "codex", "name": "OpenAI Codex", "bin": "codex", "cmd_template": "codex {prompt}"},
    {"id": "hermes", "name": "Hermes", "bin": "hermes", "cmd_template": "hermes {prompt}"},
    {"id": "claude", "name": "Claude Code", "bin": "claude", "cmd_template": "claude -p {prompt}"},
    {"id": "openclaw", "name": "OpenClaw", "bin": "openclaw", "cmd_template": "openclaw {prompt}"},
    {"id": "aider", "name": "Aider", "bin": "aider", "cmd_template": "aider --message {prompt}"},
    {"id": "gemini", "name": "Gemini CLI", "bin": "gemini", "cmd_template": "gemini -p {prompt}"},
]

DEFAULTS: dict[str, Any] = {
    "configured": False,
    "provider": "sarvam",
    "base_url": "https://api.sarvam.ai/v2",
    "api_key": "",
    "sarvam_api_key": "",
    "model": "glm5.3-flash",
    "lang": "Auto",
    "live_mode": True,
    "speak": True,
    "show_reticle": True,
    "use_memory": True,
    "max_steps": 0,  # 0 = Auto (dynamically adapts to prompt complexity)
    "silence_seconds": 2.6,
    "always_listen": True,
    "agents": [],
    "mcp_servers": [],
}


def load_dotenv_into_env(env_path: Path | None = None) -> None:
    path = env_path or (PROJECT_DIR / ".env")
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


LOCAL_BACKENDS: list[dict[str, Any]] = [
    {"id": "ollama", "name": "Ollama", "bin": "ollama", "port": 11434, "base_url": "http://127.0.0.1:11434/v1", "models": ["gemma3:4b", "gemma3:12b", "qwen2.5vl:7b", "llama3.2-vision"]},
    {"id": "lmstudio", "name": "LM Studio", "bin": "lms", "port": 1234, "base_url": "http://127.0.0.1:1234/v1", "models": ["qwen2.5-vl-7b-instruct", "gemma-3-12b-it", "llava-v1.6"]},
    {"id": "llamacpp", "name": "llama.cpp", "bin": "llama-server", "port": 8080, "base_url": "http://127.0.0.1:8080/v1", "models": ["local-model"]},
    {"id": "vllm", "name": "vLLM", "bin": "vllm", "port": 8000, "base_url": "http://127.0.0.1:8000/v1", "models": ["Qwen/Qwen2.5-VL-7B-Instruct"]},
]


def detect_local_backends(timeout: float = 0.7) -> list[dict[str, Any]]:
    """Detect installed local LLM binaries and probe running OpenAI-compatible servers."""
    import httpx

    results: list[dict[str, Any]] = []
    for item in LOCAL_BACKENDS:
        bin_path = shutil.which(item["bin"])
        running = False
        models: list[str] = []
        try:
            r = httpx.get(f"{item['base_url']}/models", timeout=timeout)
            if r.status_code == 200:
                running = True
                raw = r.json().get("data", [])
                models = [str(m.get("id", "")) for m in raw if isinstance(m, dict) and m.get("id")]
        except Exception:
            pass
        results.append(
            {
                **item,
                "installed": bool(bin_path),
                "bin_path": bin_path or "",
                "running": running,
                "detected_models": models,
            }
        )
    return results


def detect_cli_agents() -> list[dict[str, Any]]:
    """Auto-detect installed external coding/task CLI agents on this machine."""
    found: list[dict[str, Any]] = []
    for item in KNOWN_CLI_AGENTS:
        path = shutil.which(item["bin"])
        found.append(
            {
                "id": item["id"],
                "name": item["name"],
                "bin": item["bin"],
                "path": path or "",
                "installed": bool(path),
                "enabled": False,
                "cmd_template": item["cmd_template"],
            }
        )
    return found


def needs_first_run() -> bool:
    if not CONFIG_PATH.exists():
        return True
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return not bool(raw.get("configured", False))
    except Exception:
        return True


def load_settings() -> dict[str, Any]:
    load_dotenv_into_env()
    data = json.loads(json.dumps(DEFAULTS))
    if CONFIG_PATH.exists():
        try:
            loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                for k, v in loaded.items():
                    data[k] = v
        except Exception:
            pass
    # Seamless env fallback if keys aren't saved in config.json
    if not data.get("sarvam_api_key"):
        data["sarvam_api_key"] = os.environ.get("SARVAM_API_KEY", "")
    if not data.get("api_key"):
        preset = PROVIDER_PRESETS.get(data.get("provider", "sarvam"), {})
        env_var = preset.get("env_var", "")
        if env_var:
            data["api_key"] = os.environ.get(env_var, "")
    if data.get("provider") == "sarvam" and not data.get("api_key") and data.get("sarvam_api_key"):
        data["api_key"] = data["sarvam_api_key"]
    return data


def save_settings(settings: dict[str, Any]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except OSError:
        pass


def get_active_sarvam_key(cfg: dict[str, Any]) -> str:
    if cfg.get("sarvam_api_key"):
        return str(cfg["sarvam_api_key"])
    if cfg.get("provider") == "sarvam" and cfg.get("api_key"):
        return str(cfg["api_key"])
    return os.environ.get("SARVAM_API_KEY", "")


def get_enabled_agents(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    return [a for a in cfg.get("agents", []) if isinstance(a, dict) and a.get("enabled") and a.get("cmd_template")]


def get_enabled_mcp_servers(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for s in cfg.get("mcp_servers", []) if isinstance(s, dict) and s.get("enabled") and s.get("command")]
