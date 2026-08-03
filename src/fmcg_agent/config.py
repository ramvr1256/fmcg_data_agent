"""Load settings.yaml and environment variables."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _expand_env(value: Any) -> Any:
    """Replace ${VAR} placeholders with environment values."""
    if isinstance(value, str):

        def repl(m: re.Match[str]) -> str:
            return os.getenv(m.group(1), m.group(0))

        return re.sub(r"\$\{([A-Z0-9_]+)\}", repl, value)
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    return value


@lru_cache(maxsize=1)
def get_settings() -> dict[str, Any]:
    """Return expanded project settings."""
    path = ROOT / "config" / "settings.yaml"
    with path.open() as f:
        raw = yaml.safe_load(f)
    settings = _expand_env(raw)
    # Prefer explicit env overrides for models
    settings["models"]["router"] = os.getenv(
        "ROUTER_MODEL", settings["models"]["router"]
    )
    settings["models"]["worker"] = os.getenv(
        "WORKER_MODEL", settings["models"]["worker"]
    )
    return settings


def resolve_path(key: str) -> Path:
    """Resolve a settings.paths entry relative to repo root."""
    settings = get_settings()
    return ROOT / settings["paths"][key]
