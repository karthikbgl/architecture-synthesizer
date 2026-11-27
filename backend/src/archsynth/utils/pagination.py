"""Reusable pagination primitives."""

from __future__ import annotations

from typing import Generic, List, Sequence, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    """Generic offset-paginated response container."""

    items: List[T]
    total: int
    offset: int
    limit: int


def paginate(items: Sequence[T], offset: int = 0, limit: int = 50) -> Page[T]:
    """Slice a sequence safely into a Page with bounded offset and limit."""
    safe_offset = max(0, offset)
    safe_limit = max(1, min(limit, 200))
    sliced = list(items[safe_offset : safe_offset + safe_limit])
    return Page(items=sliced, total=len(items), offset=safe_offset, limit=safe_limit)
