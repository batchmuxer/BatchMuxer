"""Small, strict JSON/YAML documents for portable user-authored configuration."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from .errors import SelectionError
from .models import Contract

MAX_DOCUMENT_BYTES = 16 * 1024 * 1024


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


class _StrictLoader(yaml.SafeLoader):
    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError("YAML aliases are not supported")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        pairs = self.construct_pairs(node, deep=deep)
        return _unique_pairs(pairs)


def read_document(path: str | Path) -> Any:
    path = Path(path)
    try:
        with path.open("rb") as f:
            content = f.read(MAX_DOCUMENT_BYTES + 1)
        if len(content) > MAX_DOCUMENT_BYTES:
            raise ValueError("document exceeds size limit")
        text = content.decode("utf-8-sig")
        if path.suffix.lower() == ".json":
            return json.loads(text, object_pairs_hook=_unique_pairs)
        if path.suffix.lower() in (".yaml", ".yml"):
            return yaml.load(text, Loader=_StrictLoader)
        raise ValueError("document extension must be .json, .yaml or .yml")
    except (OSError, UnicodeError, TypeError, ValueError, yaml.YAMLError, RecursionError) as exc:
        raise SelectionError(f"cannot read document {path}: {exc}") from exc


def render_document(value: Contract, *, format: str = "json") -> str:
    if format == "json":
        return value.model_dump_json(indent=2)
    if format in ("yaml", "yml"):
        return yaml.safe_dump(value.model_dump(mode="json"), sort_keys=False, allow_unicode=True)
    raise SelectionError("unsupported document format")
