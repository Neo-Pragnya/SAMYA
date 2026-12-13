"""Small shared types: solver identity, source references, exact-number conversion."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

#: An exact number as accepted by the core: an integer, a decimal or fraction string, or a Fraction.
ExactNumber = int | str | Fraction


def exact_to_json(value: ExactNumber | float) -> int | str | float:
    """Fractions travel as ``"p/q"`` text so nothing is rounded. Floats pass through (the core rejects them in
    exact fields)."""
    if isinstance(value, Fraction):
        return str(value)
    return value


def fraction_or_none(value: Any) -> Fraction | None:
    """Parse the core's reduced-fraction text; ``None`` stays ``None`` (unknown is not zero)."""
    return None if value is None else Fraction(str(value))


@dataclass(frozen=True)
class Solver:
    """Solver name and version recorded in a result."""

    name: str
    version: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Solver:
        return cls(name=str(data["name"]), version=str(data["version"]))


@dataclass(frozen=True)
class SourceRef:
    """A source reference carried verbatim by a model (a dataset, a document, a commit)."""

    id: str
    ref: str
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "ref": self.ref}
        if self.note is not None:
            out["note"] = self.note
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SourceRef:
        return cls(id=str(data["id"]), ref=str(data["ref"]), note=data.get("note"))


def sources_from(data: Mapping[str, Any]) -> tuple[SourceRef, ...]:
    return tuple(SourceRef.from_dict(s) for s in data.get("sources", ()))
