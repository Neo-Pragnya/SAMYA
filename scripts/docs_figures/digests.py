"""Digests written in the docs' prose: keep them true, and carry changes into them on regeneration.

Pages quote digests outside checked blocks too: in image descriptions, in tables that explain an output line,
in sentences. Two functions keep those honest:

- ``unbacked_digests()`` (run by ``make examples-check``) lists every hex digest in ``docs/**/*.md`` and
  ``README.md`` that does not appear in a file the kit writes or checks (expected outputs, example inputs,
  figures, walkthrough specs, explainer data). A digest typed from an old run fails the check.
- ``pairs_from(old_text, new_text)`` and ``refresh_prose(pairs)`` (used by ``make examples-update`` and
  ``build.py --update-flows``) take the old and new text of a regenerated output, pair up the digests whose
  lines otherwise read the same, and replace each old digest in the prose by the new one, in every written form:
  the whole digest, a prefix (``2c89ef1791e70947...``) or a prefix and suffix (``2c89ef17…78f1``).

A digest is a run of at least 8 lowercase hex characters with a letter and a digit in it, not part of a longer
word or number. Shortened forms end in ``…`` or ``...``, or put one between a head of 4 or more digits and a
4-digit tail (``5568…24bc``).
"""

from __future__ import annotations

import re
from pathlib import Path

from samya_run import REPO

__all__ = ["pairs_from", "refresh_prose", "unbacked_digests"]

# What the kit writes or checks: a digest in prose must appear in one of these.
BACKING = (
    "examples/**/expected/*.txt",
    "examples/**/*.json",
    "docs/assets/**/*.svg",
    "website/src/data/**/*.json",
    "scripts/docs_figures/flows/*.py",
)
PROSE = ("docs/**/*.md", "README.md")

# A head of 4 to 7 hex digits counts only with an ellipsis and a tail (``5568…24bc``); see _written.
TOKEN = re.compile(r"(?<![0-9A-Za-z.\-+])([0-9a-f]{4,64})(…|\.\.\.)?([0-9a-f]{4})?(?![0-9A-Za-z])")
FULL = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
HEXRUN = re.compile(r"[0-9a-f]{8,}")


def _is_digest(text: str) -> bool:
    return bool(re.search("[a-f]", text) and re.search("[0-9]", text))


def _written(head: str, tail: str | None) -> bool:
    """Whether a TOKEN match is a written digest: 8+ digits, or a shorter head with an ellipsis and a tail."""
    if len(head) < 8 and not tail:
        return False
    return _is_digest(head + (tail or ""))


def _prose_files() -> list[Path]:
    files = []
    for pattern in PROSE:
        files += sorted(REPO.glob(pattern))
    return files


def _backing_text() -> str:
    parts = []
    for pattern in BACKING:
        for path in sorted(REPO.glob(pattern)):
            parts.append(path.read_text(encoding="utf-8"))
    return "\n".join(parts)


def unbacked_digests() -> list[str]:
    """``path:line: digest`` for each digest in the prose that no generated or checked file contains."""
    backing = _backing_text()
    fulls = set(FULL.findall(backing))
    problems: list[str] = []
    for path in _prose_files():
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for m in TOKEN.finditer(line):
                head, _, tail = m.groups()
                if not _written(head, tail):
                    continue
                if tail:
                    ok = any(h.startswith(head) and h.endswith(tail) for h in fulls)
                else:
                    ok = head in backing
                if not ok:
                    problems.append(
                        f"{path.relative_to(REPO).as_posix()}:{n}: digest {m.group(0)} is not in any "
                        "generated or checked file (typed from an old run?)"
                    )
    return problems


def _skeleton(line: str) -> str:
    return HEXRUN.sub("#", line)


def pairs_from(old_text: str, new_text: str) -> dict[str, str]:
    """Old digest -> new digest, from lines that read the same apart from their digests, in order."""
    pairs: dict[str, str] = {}
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    if len(old_lines) != len(new_lines):
        return pairs
    for a, b in zip(old_lines, new_lines, strict=True):
        if a == b or _skeleton(a) != _skeleton(b):
            continue
        for x, y in zip(HEXRUN.findall(a), HEXRUN.findall(b), strict=True):
            if x != y and len(x) == len(y) and _is_digest(x):
                pairs[x] = y
    return pairs


def _replacement(head: str, tail: str | None, pairs: dict[str, str]) -> tuple[str, str] | None:
    """The new (head, tail) for a written digest, or None when no pair covers it."""
    for old, new in pairs.items():
        if len(old) < len(head) or not old.startswith(head):
            continue  # a pair must know at least the digits the prose shows
        if tail:
            if len(old) != 64 or not old.endswith(tail):
                continue
            return new[: len(head)], new[-len(tail) :]
        return new[: len(head)], ""
    return None


def refresh_prose(pairs: dict[str, str]) -> list[str]:
    """Replace old digests by new ones in the prose; return the files changed."""
    if not pairs:
        return []
    changed: list[str] = []
    for path in _prose_files():
        text = path.read_text(encoding="utf-8")

        def swap(m: re.Match[str]) -> str:
            head, ell, tail = m.groups()
            if not _written(head, tail):
                return m.group(0)
            new = _replacement(head, tail, pairs)
            if new is None:
                return m.group(0)
            return f"{new[0]}{ell or ''}{new[1]}"

        updated = TOKEN.sub(swap, text)
        if updated != text:
            with path.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(updated)
            changed.append(path.relative_to(REPO).as_posix())
    return changed
