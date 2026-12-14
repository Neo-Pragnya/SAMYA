"""Small shared types: solver identity, source references, exact-number conversion."""

from __future__ import annotations

import dataclasses
import functools
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from itertools import accumulate
from typing import Any, ParamSpec, TypeVar

from samya.errors import SamyaError, ValidationError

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
_DROP_REST = bytes(i for i in range(256) if i not in b"[]{}")
_STEPS = bytes.maketrans(b"[{]}", b"\x02\x02\x00\x00")
_JSON_STRING = re.compile(rb'"[^"\\]*(?:\\.[^"\\]*)*"')


def _too_deep(text: str) -> bool:
    """Whether well-formed JSON text nests arrays and objects more than ``_MAX_DEPTH`` deep. Only structure
    counts: the strings are removed first, whole and with their escapes, then every character but brackets and
    braces; the depth is the deepest running count of opened minus closed ones.

    Before 0.1.2 the characters were dropped before the strings, which broke escapes such as ``\\u00e9`` apart
    and refused valid documents, and innermost pairs were removed ``[]`` then ``{}`` once per pass, so a document
    alternating arrays and objects lost two levels per pass and could nest up to 256 deep unnoticed."""
    brackets = _JSON_STRING.sub(b"", text.encode("utf-8")).translate(None, _DROP_REST)
    if len(brackets) <= 2 * _MAX_DEPTH:  # too few brackets to nest past the limit
        return False
    steps = brackets.translate(_STEPS)  # an opening bracket is 2, a closing one 0
    return max(accumulate(step - 1 for step in steps), default=0) > _MAX_DEPTH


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


# --- Malformed documents and arguments (one rule for the whole public API) ---------------------------------

#: What Python raises when a document or argument has the wrong shape: a missing key, a value of the wrong type,
#: an unknown enum value, an object without the expected methods.
_MALFORMED = (KeyError, IndexError, TypeError, ValueError, AttributeError)

_P = ParamSpec("_P")
_R = TypeVar("_R")


def _malformed(what: str, exc: BaseException, path: str = "") -> ValidationError:
    detail = str(exc)
    if len(detail) > 200:
        detail = detail[:200] + "..."
    if isinstance(exc, KeyError):
        detail = f"missing key {detail}"
    return ValidationError(
        "validation.field",
        f"malformed {what}: {type(exc).__name__}: {detail}",
        path,
        {"exception": type(exc).__name__},
    )


def document_reader(what: str) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    """Decorate a ``from_dict``: a malformed document raises ``ValidationError`` (``validation.field``) instead of
    whatever Python raised while reading it."""

    def wrap(read: Callable[_P, _R]) -> Callable[_P, _R]:
        @functools.wraps(read)
        def reader(*args: _P.args, **kwargs: _P.kwargs) -> _R:
            try:
                return read(*args, **kwargs)
            except SamyaError:
                raise
            except _MALFORMED as exc:
                raise _malformed(f"{what} document", exc) from exc

        return reader

    return wrap


def argument(value: object, expected: type | tuple[type, ...], name: str) -> None:
    """Refuse an argument that is not of the documented class with ``ValidationError`` at ``/<name>``."""
    if not isinstance(value, expected):
        names = (
            " or ".join(t.__name__ for t in expected)
            if isinstance(expected, tuple)
            else expected.__name__
        )
        raise ValidationError(
            "validation.field",
            f"`{name}` must be {names}, not {type(value).__name__}",
            f"/{name}",
            {"expected": names, "found": type(value).__name__},
        )


def converted(name: str, convert: Callable[[], _R]) -> _R:
    """Run the conversion of the caller's argument ``name`` into a document; a malformed value (a field of the
    wrong type, an iterable that is not one) raises ``ValidationError`` at ``/<name>``."""
    try:
        return convert()
    except SamyaError:
        raise
    except _MALFORMED as exc:
        raise _malformed(f"`{name}`", exc, f"/{name}") from exc


def to_document(value: object, expected: type | tuple[type, ...], name: str) -> dict[str, Any]:
    """``value.to_dict()`` after :func:`argument`, with conversion errors typed as by :func:`converted`."""
    argument(value, expected, name)
    return converted(name, value.to_dict)  # type: ignore[attr-defined]


# --- repr() that never raises ----------------------------------------------------------------------------------

#: Integers longer than this many bits are shown by their digit count: CPython refuses to turn integers of more
#: than 4300 digits into text by default, which made ``repr()`` of some results raise.
_LONG_BITS = 14_000


def _short_int(n: int) -> str:
    return f"<integer of about {round(abs(n).bit_length() * 0.30103)} digits>"


def short_repr(value: Any) -> str:
    """``repr(value)``, with integers and fractions too long for text shown by their size instead."""
    if isinstance(value, bool):
        return repr(value)
    if isinstance(value, int):
        return _short_int(value) if value.bit_length() > _LONG_BITS else repr(value)
    if isinstance(value, Fraction):
        num, den = value.numerator, value.denominator
        if num.bit_length() > _LONG_BITS or den.bit_length() > _LONG_BITS:
            return f"Fraction({short_repr(num)}, {short_repr(den)})"
        return repr(value)
    if isinstance(value, tuple):
        inner = ", ".join(short_repr(v) for v in value)
        return f"({inner},)" if len(value) == 1 else f"({inner})"
    if isinstance(value, list):
        return "[" + ", ".join(short_repr(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{short_repr(k)}: {short_repr(v)}" for k, v in value.items()) + "}"
    return repr(value)


def _dataclass_repr(self: Any) -> str:
    fields = (f for f in dataclasses.fields(self) if f.repr)
    body = ", ".join(f"{f.name}={short_repr(getattr(self, f.name))}" for f in fields)
    return f"{type(self).__qualname__}({body})"


def install_safe_repr(classes: list[type]) -> None:
    """Give each dataclass that uses the generated ``repr`` one that never raises (same text otherwise)."""
    for cls in classes:
        generated = cls.__dict__.get("__repr__")
        # The dataclass-generated repr is wrapped by ``reprlib.recursive_repr`` (it has ``__wrapped__``).
        if dataclasses.is_dataclass(cls) and hasattr(generated, "__wrapped__"):
            cls.__repr__ = _dataclass_repr  # type: ignore[method-assign]


@dataclass(frozen=True)
class Solver:
    """Solver name and version recorded in a result."""

    name: str
    version: str

    @classmethod
    @document_reader("solver")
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
    @document_reader("source ref")
    def from_dict(cls, data: Mapping[str, Any]) -> SourceRef:
        return cls(id=str(data["id"]), ref=str(data["ref"]), note=data.get("note"))


def sources_from(data: Mapping[str, Any]) -> tuple[SourceRef, ...]:
    return tuple(SourceRef.from_dict(s) for s in data.get("sources", ()))
