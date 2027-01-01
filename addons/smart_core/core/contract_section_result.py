from __future__ import annotations

from typing import Any, TypedDict


class SectionProducerResult(TypedDict):
    """Internal ownership envelope for a pure Contract section producer."""

    owner: str
    paths: tuple[str, ...]
    patches: dict[str, dict[str, Any]]
