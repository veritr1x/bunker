"""Shared JSON and text-provider types for the typed HTTP core."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeAlias

__all__ = ["JsonObject", "JsonValue", "Translator"]

JsonValue: TypeAlias = bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"] | None
JsonObject: TypeAlias = dict[str, JsonValue]
Translator: TypeAlias = Callable[[str], str]
