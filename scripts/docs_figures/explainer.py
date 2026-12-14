"""Helpers to write explainer data: scenarios of real runs that the site's <Explainer> component steps through.

The JSON shape (website/src/lib/explainer.ts has the same types):

    {"id": "capacity", "title": "...", "intro": "...", "source": "what was run",
     "scenarios": [
        {"id": "too-much", "label": "30 reads/min", "summary": "...",
         "steps": [
            {"title": "...", "text": "...",
             "bars": [{"label": "mirror", "max": 50, "limit_label": "capacity 50",
                       "segments": [{"value": 35, "tone": "graphite", "label": "used 35"}, ...]}],
             "facts": [["status", "partial"], ["recovered", "15 reads/min"]],
             "verdict": {"text": "partial", "tone": "saffron"}},
            ...]}]}

``bars`` are drawn to scale: each segment's width is value / max of the track, so segments that add up to more
than ``max`` run past the limit line (unmet demand). ``tone`` is one of verdigris, carmine, indigo, saffron,
graphite. The browser never computes an answer: every value here comes from a real result.
"""

from __future__ import annotations

from typing import Any

__all__ = ["bar", "fact_rows", "seg", "step"]

TONES = {"verdigris", "carmine", "indigo", "saffron", "graphite"}


def seg(value: int, tone: str, label: str, *, hatched: bool = False) -> dict[str, Any]:
    """One segment of a bar."""
    if tone not in TONES:
        raise ValueError(f"unknown tone {tone!r}")
    out: dict[str, Any] = {"value": value, "tone": tone, "label": label}
    if hatched:
        out["hatched"] = True
    return out


def bar(
    label: str, max_value: int, segments: list[dict[str, Any]], limit_label: str | None = None
) -> dict[str, Any]:
    """A track drawn to scale with a limit line at ``max_value``."""
    out: dict[str, Any] = {"label": label, "max": max_value, "segments": segments}
    if limit_label:
        out["limit_label"] = limit_label
    return out


def step(
    title: str,
    text: str,
    *,
    bars: list[dict[str, Any]] | None = None,
    facts: list[tuple[str, Any]] | None = None,
    verdict: tuple[str, str] | None = None,
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One step of a scenario. ``state`` carries anything a specialised explainer draws itself."""
    out: dict[str, Any] = {"title": title, "text": text}
    if bars:
        out["bars"] = bars
    if facts:
        out["facts"] = fact_rows(facts)
    if verdict:
        if verdict[1] not in TONES:
            raise ValueError(f"unknown tone {verdict[1]!r}")
        out["verdict"] = {"text": verdict[0], "tone": verdict[1]}
    if state:
        out["state"] = state
    return out


def fact_rows(facts: list[tuple[str, Any]]) -> list[list[str]]:
    """[(name, value)] to [[name, text]]: None is shown as null (unknown), lists joined."""
    rows = []
    for name, value in facts:
        if value is None:
            text = "null"
        elif isinstance(value, bool):
            text = "true" if value else "false"
        elif isinstance(value, list | tuple):
            text = ", ".join(str(v) for v in value) if value else "[]"
        else:
            text = str(value)
        rows.append([name, text])
    return rows
