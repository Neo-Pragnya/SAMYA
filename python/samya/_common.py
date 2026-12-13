"""Small shared types: solver identity, source references, exact-number conversion."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import Any, TypeVar

from samya.errors import ValidationError

#: An exact number as accepted by the core: an integer, a decimal or fraction string, or a Fraction.
ExactNumber = int | str | Fraction


#: JSON integers the core reads exactly; larger ones would be read as binary floating point.
_I64_MIN = -(2**63)
_U64_LIMIT = 2**64


def exact_to_json(value: ExactNumber | float) -> int | str | float:
    """Fractions travel as ``"p/q"`` text so nothing is rounded. Integers outside the 64-bit range travel as
    decimal text for the same reason. Floats pass through (the core rejects them in exact fields)."""
    if isinstance(value, Fraction):
        return str(value)
    if (
        isinstance(value, int)
        and not isinstance(value, bool)
        and not _I64_MIN <= value < _U64_LIMIT
    ):
        return str(value)
    return value


def encode_json(document: Any, *, sort_keys: bool = False) -> str:
    """Serialize a request for the core. Anything JSON cannot carry exactly is a typed ``ValidationError``:
    NaN and infinities (``validation.invalid_number``), values of other types, circular references and nesting
    too deep for Python's encoder (``validation.invalid_json``)."""
    try:
        return json.dumps(
            document,
            ensure_ascii=True,
            allow_nan=False,
            sort_keys=sort_keys,
            separators=(",", ":"),
        )
    except ValueError as exc:
        if "Circular" in str(exc):
            raise ValidationError("validation.invalid_json", str(exc)) from None
        raise ValidationError(
            "validation.invalid_number", f"JSON has no NaN or infinity: {exc}"
        ) from None
    except (TypeError, RecursionError) as exc:
        raise ValidationError("validation.invalid_json", f"not encodable as JSON: {exc}") from None


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValidationError("validation.invalid_json", f"duplicate JSON key: {key}")
        out[key] = value
    return out


def _no_constant(name: str) -> Any:
    raise ValidationError("validation.invalid_json", f"{name} is not JSON")


_MAX_DEPTH = 128
_DROP_REST = bytes(i for i in range(256) if i not in b'[]{}"\\')
_JSON_STRING = re.compile(rb'"(?:[^"\\]|\\.)*"')


def _too_deep(text: str) -> bool:
    """Whether well-formed JSON text nests arrays and objects more than ``_MAX_DEPTH`` deep. Everything but
    brackets, quotes and backslashes is dropped first, then the strings, then innermost empty pairs once per
    level, so an ordinary document takes a few passes over a short string."""
    brackets = _JSON_STRING.sub(b"", text.encode("utf-8").translate(None, _DROP_REST))
    for _ in range(_MAX_DEPTH):
        if not brackets:
            return False
        brackets = brackets.replace(b"[]", b"").replace(b"{}", b"")
    return bool(brackets)


def loads_strict(data: str | bytes) -> Any:
    """Parse JSON text as the core does: repeated keys, NaN and Infinity are refused (with "last one wins" the
    core would seal a different document from the one in the file). Bytes must be UTF-8, and arrays and
    objects may nest at most 128 deep, whatever the interpreter's own limit is. Every failure is a
    ``ValidationError`` with code ``validation.invalid_json``."""
    try:
        text = data.decode("utf-8") if isinstance(data, bytes) else data
        document = json.loads(text, object_pairs_hook=_unique_keys, parse_constant=_no_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValidationError("validation.invalid_json", str(exc)) from None
    if _too_deep(text):
        raise ValidationError("validation.invalid_json", f"nested more than {_MAX_DEPTH} deep")
    return document


def check_integers(document: Any) -> None:
    """Refuse integers outside [-2**63, 2**64): the core would read them as binary floating point, so two
    different integers could share a digest."""
    stack = [document]
    while stack:
        item = stack.pop()
        if isinstance(item, int) and not isinstance(item, bool):
            if not _I64_MIN <= item < _U64_LIMIT:
                raise ValidationError(
                    "validation.invalid_number",
                    f"integer {item} is outside the 64-bit range; write it as a decimal string",
                )
        elif isinstance(item, Mapping):
            stack.extend(item.values())
        elif isinstance(item, list | tuple):
            stack.extend(item)


#: Digits per piece when decoding long integers: CPython limits ``int(str)`` to 4300 digits by default.
_CHUNK = 4000


def _int_from_text(text: str) -> int:
    digits = text.lstrip("+-")
    if len(digits) <= _CHUNK:
        return int(text)
    value = 0
    for start in range(0, len(digits), _CHUNK):
        piece = digits[start : start + _CHUNK]
        value = value * 10 ** len(piece) + int(piece)
    return -value if text.startswith("-") else value


def parse_fraction(value: Any) -> Fraction:
    """Parse the core's exact text (``"p/q"``, an integer, or an integer JSON number) into a Fraction.

    Unlike ``Fraction(str)``, numerators and denominators of any length decode (the core has no 4300-digit
    limit, and an exact cascade can produce longer values).
    """
    if isinstance(value, int) and not isinstance(value, bool):
        return Fraction(value)
    text = str(value)
    if len(text) <= _CHUNK:
        return Fraction(text)
    num, _, den = text.partition("/")
    return Fraction(_int_from_text(num), _int_from_text(den) if den else 1)


def fraction_or_none(value: Any) -> Fraction | None:
    """Parse the core's reduced-fraction text; ``None`` stays ``None`` (unknown is not zero)."""
    return None if value is None else parse_fraction(value)


_E = TypeVar("_E", bound=StrEnum)


def enum_value(cls: type[_E], value: object, path: str) -> str:
    """The wire value of an enum field, or a typed ``validation.field`` error for an unknown value."""
    try:
        if not isinstance(value, str):
            raise ValueError(value)
        return cls(value).value
    except ValueError:
        allowed = ", ".join(repr(m.value) for m in cls)
        raise ValidationError(
            "validation.field", f"expected one of {allowed}, found {value!r}", path
        ) from None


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
