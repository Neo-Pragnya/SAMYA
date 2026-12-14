"""Where generators register themselves.

    from registry import figure, data

    @figure("capacity-fill")            # writes docs/assets/figures/capacity-fill.svg
    def capacity_fill() -> str: ...     # returns the SVG text (usually Figure(...).render())

    @data("capacity-explainer")         # writes website/src/data/capacity-explainer.json
    def capacity_explainer() -> dict: ...   # returns JSON-serialisable data recorded from real runs

build.py imports every module named ``fig_*.py``, ``mech_*.py`` or ``data_*.py`` in this folder (sorted by
name), so a new module registers its generators just by existing. Names are lowercase kebab-case; a data name
may contain one ``/`` for a sub-folder (``mech/bundle-cascade``). Registering a name twice is an error.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

__all__ = ["DATA", "FIGURES", "data", "figure"]

FIGURES: dict[str, Callable[[], str]] = {}
DATA: dict[str, Callable[[], Any]] = {}

_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_DATA_NAME = re.compile(r"^(?:[a-z0-9]+(?:-[a-z0-9]+)*/)?[a-z0-9]+(?:-[a-z0-9]+)*$")


def figure(name: str) -> Callable[[Callable[[], str]], Callable[[], str]]:
    """Register a function that returns one figure's SVG text, written to docs/assets/figures/<name>.svg."""
    if not _NAME.match(name):
        raise ValueError(f"figure name {name!r} is not lowercase kebab-case")

    def wrap(fn: Callable[[], str]) -> Callable[[], str]:
        if name in FIGURES:
            raise ValueError(f"figure {name!r} is registered twice")
        FIGURES[name] = fn
        return fn

    return wrap


def data(name: str) -> Callable[[Callable[[], Any]], Callable[[], Any]]:
    """Register a function that returns explainer data, written to website/src/data/<name>.json."""
    if not _DATA_NAME.match(name):
        raise ValueError(
            f"data name {name!r} is not lowercase kebab-case (one optional sub-folder)"
        )

    def wrap(fn: Callable[[], Any]) -> Callable[[], Any]:
        if name in DATA:
            raise ValueError(f"data {name!r} is registered twice")
        DATA[name] = fn
        return fn

    return wrap
