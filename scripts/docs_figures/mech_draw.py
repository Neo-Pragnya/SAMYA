"""Small drawing parts the mechanics figures share: tags on members, supports, arrows. No figures here.

They only place shapes; every label they draw is text the caller took from a real result.
"""

from __future__ import annotations

import math

from svgkit import PALETTE as P
from svgkit import Figure

__all__ = ["arrow", "pin_support", "tag", "text_width"]


def text_width(label: str, size: float, mono: bool = False) -> float:
    """An estimate of a label's width in px (the same estimate svgkit's chip uses)."""
    return len(label) * size * (0.61 if mono else 0.56)


def tag(
    fig: Figure,
    cx: float,
    cy: float,
    label: str,
    *,
    tone: str = "graphite",
    size: float = 14,
    bold: bool = True,
    solid: bool = False,
) -> None:
    """A small rounded label centred on (cx, cy), drawn over a member so the line does not cross the text."""
    w = text_width(label, size) + 14
    h = size + 9
    fig.rect(
        cx - w / 2,
        cy - h / 2,
        w,
        h,
        fill=P[tone] if solid else P["surface"],
        rx=h / 2,
        stroke=P[tone],
        stroke_width=1.2,
    )
    fig.text(
        cx,
        cy + size * 0.36,
        label,
        size=size,
        fill=P["surface"] if solid else P[f"{tone}_ink"],
        weight=700 if bold else None,
        anchor="middle",
    )


def pin_support(fig: Figure, x: float, y: float, *, size: float = 16) -> None:
    """A pinned support under the point (x, y): a triangle on a hatched ground line."""
    fig.path(
        f"M{x} {y} L{x - size} {y + size * 1.3} L{x + size} {y + size * 1.3} Z",
        fill=P["graphite_soft"],
        stroke=P["graphite"],
        width=2,
    )
    gy = y + size * 1.3
    fig.line(x - size - 6, gy, x + size + 6, gy, stroke=P["graphite"], width=2.5)
    for i in range(5):
        hx = x - size - 2 + i * (2 * size + 4) / 4
        fig.line(hx, gy + 1, hx - 6, gy + 8, stroke=P["graphite"], width=1.5)


def arrow(
    fig: Figure,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    *,
    color: str,
    width: float = 3.5,
    head: float = 11,
    cls: str | None = None,
) -> None:
    """A straight arrow from (x0, y0) to (x1, y1) with a filled head at the end."""
    ang = math.atan2(y1 - y0, x1 - x0)
    bx, by = x1 - head * math.cos(ang), y1 - head * math.sin(ang)
    lx, ly = bx + head * 0.55 * math.sin(ang), by - head * 0.55 * math.cos(ang)
    rx, ry = bx - head * 0.55 * math.sin(ang), by + head * 0.55 * math.cos(ang)
    with fig.group(cls):
        fig.line(x0, y0, bx, by, stroke=color, width=width)
        fig.path(f"M{x1:.2f} {y1:.2f} L{lx:.2f} {ly:.2f} L{rx:.2f} {ry:.2f} Z", fill=color)
