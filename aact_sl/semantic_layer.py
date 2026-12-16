"""Condition B context: the semantic layer as one string."""

from pathlib import Path

LAYER_PATH = Path(__file__).resolve().parent.parent / "semantic_layer" / "layer.yaml"


def semantic_layer_text() -> str:
    """Return the semantic layer file exactly as written."""
    return LAYER_PATH.read_text(encoding="utf-8")
