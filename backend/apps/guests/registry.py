"""GST-06: every app that stores guest-linked data registers how to export and anonymize it.

CLAUDE.md §8: when you add a guest-linked model, register it here, or export/delete breaks.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID


@dataclass(frozen=True)
class GuestDataProvider:
    name: str
    export: Callable[[UUID], list[dict[str, Any]]]
    anonymize: Callable[[UUID], int]


_providers: dict[str, GuestDataProvider] = {}


def register(
    name: str, *, export: Callable[[UUID], list[dict[str, Any]]], anonymize: Callable[[UUID], int]
) -> None:
    _providers[name] = GuestDataProvider(name, export, anonymize)


def providers() -> list[GuestDataProvider]:
    return list(_providers.values())
