from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from turku_finance.paths import CONFIG_DIR


def load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Expected mapping in {path}")
    return data


def load_sources_config() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "sources.yml")


def load_metrics_config() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "metrics.yml")


def load_modeling_config() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "modeling.yml")
