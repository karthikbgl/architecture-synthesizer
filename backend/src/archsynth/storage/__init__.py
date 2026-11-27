"""Pluggable repository persistence layer (SQLite default, PostgreSQL ready)."""

from __future__ import annotations

from archsynth.storage.base import Repository
from archsynth.storage.sql_repository import SqlRepository

__all__ = ["Repository", "SqlRepository"]
