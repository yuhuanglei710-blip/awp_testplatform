"""Resolve environment values from an external deployment configuration."""

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_environment_config():
    path = Path(os.environ.get("TESTTOOLS_CONFIG", ROOT / "config" / "local.json"))
    if not path.is_file():
        path = ROOT / "config" / "example.json"
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    values = data.get("values")
    if not isinstance(values, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in values.items()):
        raise ValueError("Environment configuration values must be text.")
    return {"values": values}


def environment_value(value):
    for source, target in sorted(load_environment_config()["values"].items(), key=lambda item: -len(item[0])):
        value = value.replace(source, target)
    return value
