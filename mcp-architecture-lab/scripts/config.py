"""TOML configuration loader and live state helpers for MCP Architecture Lab."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

LAB_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = LAB_ROOT / "config.toml"
RESULTS_DIR = LAB_ROOT / "results"
LIVE_STATE_PATH = RESULTS_DIR / "live_state.json"


def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open("rb") as fh:
        return tomllib.load(fh)


def load_live_state() -> dict[str, Any]:
    if not LIVE_STATE_PATH.exists():
        return {}
    return json.loads(LIVE_STATE_PATH.read_text(encoding="utf-8"))


def save_live_state(state: dict[str, Any]) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    LIVE_STATE_PATH.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
