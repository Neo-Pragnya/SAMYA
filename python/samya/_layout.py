"""Write the core's compact JSON text in the layout of ``json.dumps(value, sort_keys=True, indent=indent)``,
a piece at a time, without building ``value``.

The command line prints results in that layout. It used to parse the whole result into Python objects and write
it again, which needed many times the memory of the output (a 100 MB fracture result took 2.8 GB). This module
reads the text the core already wrote, about 1 MiB at a time, and writes the same bytes.

It relies on what is true of every text the core writes: valid JSON, compact (no whitespace outside strings), and
the keys of each object in code-point order without duplicates. Under those, the output equals
``json.dumps(json.loads(text), sort_keys=True, indent=indent)``:

- separators and line breaks are inserted around ``,`` ``:`` and brackets outside strings, as ``json.dumps`` does;
- a string made only of the characters U+0020 to U+007E without a backslash is copied; any other string is
  decoded and encoded again by the standard library;
- a number is copied unless its spelling can differ from Python's; those are decoded and encoded again by the
  standard library. Both writers give the shortest digits that read back to the same float, and both write a fixed
  form up to 16 integer digits; they differ only in exponents (the core writes ``1e16`` and ``1e-7``, Python
  ``1e+16`` and ``1e-07``) and between 1e-5 and 1e-4, where the core writes ``0.00001`` and Python ``1e-05``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence

__all__ = ["Layout", "write_text", "write_texts"]

CHUNK = 1 << 20

_STRING = re.compile(r'("[^"\\]*(?:\\.[^"\\]*)*")')
_NUMBER_RESPELL = re.compile(r"(?<![-.\d])(?:-?\d+(?:\.\d+)?[eE][+-]?\d+|-?0\.0000\d*)")
# How "0.0000" can start a number in compact JSON outside strings (at the start of the text, or after these).
_SMALL_STARTS = (":0.0000", ",0.0000", "[0.0000", "-0.0000")
_STRUCTURE = re.compile(r"(\[\]|\{\}|[\[\]{},:])")
# Marks the place of a string in the text outside strings; it cannot occur there in valid compact JSON.
_MARK = "\x00"


def _respell_number(match: re.Match[str]) -> str:
    return json.dumps(json.loads(match.group(0)))


def _encode_string(content: str) -> str:
    return json.dumps(json.loads(f'"{content}"'))[1:-1]


def _needs_encoding(text: str) -> bool:
    """Whether string content (or several joined by the mark) holds a backslash or a character outside U+0020 to
    U+007E. Raw control characters cannot occur in valid JSON strings, so only DEL needs a look of its own."""
    return not text.isascii() or "\\" in text or "\x7f" in text


class Layout:
    """Where the writer is: the indent unit (``None``: one line) and the current nesting depth."""

    __slots__ = ("depth", "unit")

    def __init__(self, indent: int | None, depth: int = 0) -> None:
        self.unit = None if indent is None else " " * indent
        self.depth = depth

    def outside(self, text: str) -> str:
        """Lay out text that lies outside strings (strings replaced by the mark)."""
        # Outside strings an "e" is part of true, false or an exponent; "E" only of an exponent. A number starts
        # the text or follows ":", ",", "[" or "-": only those spellings of "0.0000" can start one, never the
        # digits of 100.00000000000003, which would send every piece of a lattice through the search.
        if (
            "E" in text
            or text.count("e") > text.count("true") + text.count("false")
            or text.startswith("0.0000")
            or ("0.0000" in text and any(start in text for start in _SMALL_STARTS))
        ):
            text = _NUMBER_RESPELL.sub(_respell_number, text)
        if self.unit is None:
            return text.replace(",", ", ").replace(":", ": ")
        pieces = _STRUCTURE.split(text)
        for i in range(1, len(pieces), 2):
            p = pieces[i]
            if p == ",":
                pieces[i] = ",\n" + self.unit * self.depth
            elif p == ":":
                pieces[i] = ": "
            elif p in ("[", "{"):
                self.depth += 1
                pieces[i] = p + "\n" + self.unit * self.depth
            elif p in ("]", "}"):
                self.depth -= 1
                pieces[i] = "\n" + self.unit * self.depth + p
        return "".join(pieces)


def _split(window: str, final: bool) -> tuple[list[str], int] | None:
    """Split ``window`` into alternating outside / string-content pieces, ending at a safe place.

    Returns the pieces and how many characters of ``window`` they cover, or ``None`` when the window holds no
    safe place to stop (the caller widens it). A safe place is after a ``,`` or a closing quote outside strings:
    never inside a string, a number or a literal, and never between the brackets of an empty ``[]`` or ``{}``.
    """
    dropped = 0
    if "\\" in window:
        parts = _STRING.split(window)
        for i in range(1, len(parts), 2):
            parts[i] = parts[i][1:-1]
        quote = parts[-1].find('"')
        if quote >= 0:  # the window ends inside a string
            dropped = len(parts[-1]) - quote
            parts[-1] = parts[-1][:quote]
    else:
        parts = window.split('"')
        if len(parts) % 2 == 0:  # the window ends inside a string
            dropped = len(parts.pop()) + 1
    if not final:
        last = parts[-1]
        comma = last.rfind(",")
        if comma >= 0:
            dropped += len(last) - comma - 1
            parts[-1] = last[: comma + 1]
        elif len(parts) > 1:
            dropped += len(last)
            parts[-1] = ""
        else:
            return None
    return parts, len(window) - dropped


def _lay_out(parts: list[str], layout: Layout) -> str:
    strings = parts[1::2]
    if strings and _needs_encoding(_MARK.join(strings)):
        strings = [_encode_string(s) if _needs_encoding(s) else s for s in strings]
    outside = layout.outside(_MARK.join(parts[0::2])).split(_MARK)
    parts[0::2] = outside
    parts[1::2] = strings
    return '"'.join(parts)


def write_text(
    text: str,
    write: Callable[[str], object],
    layout: Layout,
    start: int = 0,
    end: int | None = None,
    chunk: int = CHUNK,
) -> None:
    """Write ``text[start:end]`` (one compact JSON value) through ``write``, laid out by ``layout``."""
    end = len(text) if end is None else end
    pos = start
    while pos < end:
        size = chunk
        while True:
            stop = min(pos + size, end)
            split = _split(text[pos:stop], stop == end)
            if split is not None:
                break
            size *= 2
        parts, used = split
        write(_lay_out(parts, layout))
        pos += used


def write_texts(
    texts: Sequence[str],
    write: Callable[[str], object],
    layout: Layout,
    chunk: int = CHUNK,
) -> None:
    """Write the JSON array ``"[" + ",".join(texts) + "]"``, laid out by ``layout``. Each text is one compact JSON
    value or several joined by commas."""
    if not texts:
        write(layout.outside("[]"))
        return
    write(layout.outside("["))
    for i, text in enumerate(texts):
        if i:
            write(layout.outside(","))
        write_text(text, write, layout, chunk=chunk)
    write(layout.outside("]"))
