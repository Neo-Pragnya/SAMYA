"""Split calls into the native module: the envelope is parsed at once, a large record stays as text.

``call_parts(operation, request_text)`` returns the result object (without its bulky member) and, when the core
detached one, the list of canonical JSON texts holding it, one per element. :class:`LazyList` parses an element
only when it is read, so a caller that never looks at a full round record never pays for one Python object per
number in it.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Sequence
from typing import Any, Generic, TypeVar, overload

from samya import _native
from samya.errors import SamyaError, error_from_payload

JSONDict = dict[str, Any]
T = TypeVar("T")


def request_text(**documents: str) -> str:
    """Join already-serialized JSON documents into one request object (keys in the given order)."""
    return "{" + ",".join(f"{json.dumps(k)}:{v}" for k, v in documents.items()) + "}"


def call_parts(operation: str, text: str) -> tuple[JSONDict, list[str] | None]:
    """Run ``operation`` on a JSON request text; returns ``(result, detached)`` or raises the typed error."""
    envelope_text, detached = _native.execute_parts(operation, text)
    envelope = json.loads(envelope_text)
    if envelope.get("ok") is True:
        result = envelope["result"]
        if not isinstance(result, dict):  # pragma: no cover - the core always returns an object
            raise SamyaError("internal", "the core returned a non-object result")
        return result, detached
    raise error_from_payload(envelope.get("error") or {})


class LazyList(Sequence[T], Generic[T]):
    """A read-only sequence built element by element on first access, from JSON texts or decoded objects."""

    __slots__ = ("_build", "_cache", "_items")

    def __init__(self, items: Sequence[str | JSONDict], build: Callable[[JSONDict], T]) -> None:
        self._items = items
        self._build = build
        self._cache: list[T | None] = [None] * len(items)

    def raw(self, index: int) -> JSONDict:
        """The element as a decoded JSON object (a fresh copy)."""
        item = self._items[index]
        decoded = json.loads(item) if isinstance(item, str) else json.loads(json.dumps(item))
        if not isinstance(decoded, dict):  # pragma: no cover - elements are objects
            raise SamyaError("internal", "expected a JSON object")
        return decoded

    def text(self, index: int) -> str:
        """The element as canonical JSON text."""
        item = self._items[index]
        return item if isinstance(item, str) else json.dumps(item, sort_keys=True)

    def __len__(self) -> int:
        return len(self._items)

    @overload
    def __getitem__(self, index: int) -> T: ...

    @overload
    def __getitem__(self, index: slice) -> tuple[T, ...]: ...

    def __getitem__(self, index: int | slice) -> T | tuple[T, ...]:
        if isinstance(index, slice):
            return tuple(self[i] for i in range(*index.indices(len(self))))
        i = index + len(self) if index < 0 else index
        if not 0 <= i < len(self):
            raise IndexError(index)
        cached = self._cache[i]
        if cached is None:
            cached = self._build(self.raw(i))
            self._cache[i] = cached
        return cached

    def __iter__(self) -> Iterator[T]:
        return (self[i] for i in range(len(self)))

    def __eq__(self, other: object) -> bool:
        if isinstance(other, LazyList):
            return len(self) == len(other) and all(
                self.text(i) == other.text(i) or self[i] == other[i] for i in range(len(self))
            )
        if isinstance(other, tuple | list):
            return tuple(self) == tuple(other)
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"LazyList(<{len(self)} items>)"

    def decoded(self) -> list[JSONDict]:
        """Every element decoded (used to rebuild the full result document)."""
        if self._items and isinstance(self._items[0], str):
            return json.loads("[" + ",".join(self._items) + "]")  # type: ignore[arg-type,no-any-return]
        return [self.raw(i) for i in range(len(self))]
