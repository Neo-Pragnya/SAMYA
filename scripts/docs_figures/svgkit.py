"""Drawing helpers for the SAMYA docs figures: a solid card, text, shapes and CSS keyframe animation.

Every figure is one self-contained SVG: no <script>, no event attributes, no external references. The static
attributes of each element are its *final* state; keyframes describe the way there. With
``prefers-reduced-motion: reduce`` the animation is switched off, so a reader sees the finished picture, which
must tell the whole story on its own. Loaded as ``x.svg#static`` (the site does this under ``?motion=static``)
it shows the finished picture too: the empty ``<g id="static">`` becomes the target, and the rule stops every
element after it.

Typical use (see README.md in this folder):

    fig = Figure("capacity-fill", "Demand meets capacity", "In words: what the picture shows.", height=420)
    fig.heading("Demand meets capacity", "guide-mirror · 30 reads/min displaced")
    fig.rect(60, 120, 300, 28, fill=PALETTE["verdigris"], cls="bar")
    fig.grow_x("bar", 1.0, 3.0)                  # the bar grows from its left edge between 1 s and 3 s
    fig.text(60, 180, "partial", cls="label")
    fig.fade_in("label", 3.2)
    svg_text = fig.render()

Numbers come from real runs of the package; ``num`` formats them the same way on every platform.
"""

from __future__ import annotations

import html
import itertools
from collections.abc import Iterator
from contextlib import contextmanager
from fractions import Fraction

#: With ``x.svg#static`` the marker is the :target, and every element after it stops animating (the finished frame).
STATIC_MARK = '<g id="static"/>'
STATIC_RULE = "#static:target~*,#static:target~* *{animation:none!important}"

__all__ = [
    "FONT_MONO",
    "FONT_SANS",
    "PALETTE",
    "TERM_THEME",
    "Figure",
    "Timeline",
    "esc",
    "num",
]

#: Colours from website/src/styles/samya.css (light theme). Figures draw on their own solid card, so the same
#: colours read on GitHub light and dark, PyPI and the docs site.
PALETTE: dict[str, str] = {
    "bg": "#f4f6f5",  # the card
    "bg2": "#e9eeec",
    "surface": "#ffffff",  # panels on the card
    "surface2": "#eef2f0",
    "ink": "#17211f",  # main text
    "muted": "#4b5755",  # secondary text (>= 4.5:1 on bg and surface)
    "line": "#d6dedb",  # hairlines and borders
    "verdigris": "#138a7c",  # recovered / complete / tension
    "verdigris_soft": "#dcefeb",
    "verdigris_ink": "#0b5a50",
    "carmine": "#c23b5e",  # unmet / failure / compression
    "carmine_soft": "#f8e3e9",
    "carmine_ink": "#8f1f3f",
    "indigo": "#4c51bf",  # inputs, routes, digests
    "indigo_soft": "#e5e6f8",
    "indigo_ink": "#34389a",
    "saffron": "#d99a16",  # limits, the binding constraint, focus
    "saffron_soft": "#fbefd2",
    "saffron_ink": "#6e4700",
    "graphite": "#5d6772",  # existing load, neutral marks
    "graphite_soft": "#e6e9ec",
    "graphite_ink": "#343c45",
}

#: The term_flow theme for terminal walkthroughs: a dark terminal on the light SAMYA card.
TERM_THEME: dict[str, str] = {
    "bg": PALETTE["bg"],
    "panel": "#17211f",
    "bar": "#243230",
    "ink": "#e9f1ef",
    "muted": "#a3b2af",
    "accent": "#f0b54a",
    "accent2": "#9fa3f0",
    "ok": "#4cc2b2",
    "warn": "#f0b54a",
    "err": "#ec7b98",
    "card": PALETTE["surface"],
    "card_on": PALETTE["verdigris_soft"],
    "line": PALETTE["line"],
    "title": PALETTE["ink"],
    "rail_muted": PALETTE["muted"],
}

FONT_SANS = "Inter,ui-sans-serif,system-ui,-apple-system,'Segoe UI',sans-serif"
FONT_MONO = "'JetBrains Mono','SFMono-Regular',Menlo,Consolas,monospace"
FONT_DISPLAY = "'IBM Plex Sans Condensed','Arial Narrow',Inter,ui-sans-serif,sans-serif"

#: The smallest text size a figure may use, in px at the SVG's natural width.
MIN_TEXT = 13


def esc(value: object) -> str:
    """Escape text for SVG content or an attribute value."""
    return html.escape(str(value), quote=True)


def num(value: int | float | Fraction | str | None, places: int | None = None) -> str:
    """Format a number the same way on every platform.

    Integers print as digits, ``None`` prints as ``unknown`` (unknown is not zero), a Fraction prints as
    ``p/q`` (or digits when whole), and a float prints with ``places`` decimals (or ``repr`` when
    ``places`` is None). Strings pass through unchanged (the core's exact text, for example ``"48/5"``).
    """
    if value is None:
        return "unknown"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Fraction):
        return (
            str(value.numerator)
            if value.denominator == 1
            else f"{value.numerator}/{value.denominator}"
        )
    if isinstance(value, float):
        return f"{value:.{places}f}" if places is not None else repr(value)
    return str(value)


def _f(x: float) -> str:
    """Coordinates with at most two decimals, no trailing zeros (stable bytes)."""
    text = f"{x:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


class Timeline:
    """Keyframe rules on one shared loop of ``total`` seconds.

    The last ``reset`` seconds of the loop return everything to its starting state, so the loop restarts
    cleanly. Everything a figure shows must be finished by ``total - hold`` (``hold`` >= 3 s by default) so a
    reader has time to read the final state.
    """

    def __init__(self, total: float, hold: float = 3.0, reset: float = 0.6) -> None:
        if not 8.0 <= total <= 20.0:
            raise ValueError(f"loop length {total} s is outside 8-20 s")
        if hold < 3.0:
            raise ValueError("hold the final state for at least 3 s")
        self.total = total
        self.hold = hold
        self.reset = reset
        self.rules: list[str] = []
        self._n = 0

    @property
    def end(self) -> float:
        """The latest time (seconds) at which anything may still be moving."""
        return self.total - self.hold

    @property
    def fade(self) -> float:
        """When the reset to the starting state begins."""
        return self.total - self.reset

    def anim(self, cls: str, frames: list[tuple[float, str]], extra: str = "") -> None:
        """Animate every element with class ``cls`` through ``frames`` = [(seconds, "css;decls"), ...].

        ``extra`` adds declarations to the class rule (for example a transform origin).
        """
        for t, _ in frames:
            if t > self.total + 1e-9 or t < 0:
                raise ValueError(f"{cls}: keyframe at {t} s is outside the {self.total} s loop")
        self._n += 1
        name = f"a{self._n}"
        steps = "".join(f"{100.0 * t / self.total:.3f}%{{{decl}}}" for t, decl in frames)
        self.rules.append(f"@keyframes {name}{{{steps}}}")
        self.rules.append(
            f".{cls}{{{extra}animation:{name} {self.total:.2f}s linear infinite both}}"
        )

    def css(self) -> str:
        return "".join(self.rules)


class Figure:
    """One animated SVG on a solid rounded card.

    ``name`` is the output file stem (``docs/assets/figures/<name>.svg``), lowercase kebab-case. ``title`` and
    ``desc`` become the SVG's ``<title>`` and ``<desc>``: say in words what the finished picture shows, with
    its real numbers. ``width`` must be 960-1200 px.
    """

    def __init__(
        self,
        name: str,
        title: str,
        desc: str,
        *,
        width: int = 1080,
        height: int = 480,
        total: float = 12.0,
        hold: float = 3.5,
    ) -> None:
        if not 960 <= width <= 1200:
            raise ValueError("natural width must be 960-1200 px")
        self.name = name
        self.title = title
        self.desc = desc
        self.width = width
        self.height = height
        self.tl = Timeline(total, hold)
        self._body: list[str] = []
        self._styles: list[str] = []

    # --- raw markup ------------------------------------------------------------------------------------------
    def add(self, markup: str) -> None:
        """Append raw SVG markup (already escaped)."""
        self._body.append(markup)

    def style(self, css: str) -> None:
        """Append CSS rules to the figure's <style> (static rules, not keyframes)."""
        self._styles.append(css)

    @staticmethod
    def _attrs(**attrs: object) -> str:
        parts = []
        for key, value in attrs.items():
            if value is None:
                continue
            name = key.rstrip("_").replace("_", "-")
            if isinstance(value, float):
                value = _f(value)
            parts.append(f' {name}="{esc(value)}"')
        return "".join(parts)

    # --- shapes ----------------------------------------------------------------------------------------------
    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str = "none",
        rx: float = 0,
        stroke: str | None = None,
        stroke_width: float | None = None,
        dash: str | None = None,
        cls: str | None = None,
        opacity: float | None = None,
    ) -> None:
        self._body.append(
            f'<rect x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}"'
            + self._attrs(
                rx=float(rx) if rx else None,
                fill=fill,
                stroke=stroke,
                stroke_width=stroke_width,
                stroke_dasharray=dash,
                class_=cls,
                opacity=opacity,
            )
            + "/>"
        )

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        stroke: str = PALETTE["line"],
        width: float = 2,
        dash: str | None = None,
        cls: str | None = None,
        cap: str | None = "round",
    ) -> None:
        self._body.append(
            f'<line x1="{_f(x1)}" y1="{_f(y1)}" x2="{_f(x2)}" y2="{_f(y2)}"'
            + self._attrs(
                stroke=stroke,
                stroke_width=float(width),
                stroke_dasharray=dash,
                stroke_linecap=cap,
                class_=cls,
            )
            + "/>"
        )

    def path(
        self,
        d: str,
        *,
        stroke: str | None = None,
        fill: str = "none",
        width: float = 2,
        dash: str | None = None,
        cls: str | None = None,
    ) -> None:
        self._body.append(
            f'<path d="{esc(d)}"'
            + self._attrs(
                fill=fill,
                stroke=stroke,
                stroke_width=float(width) if stroke else None,
                stroke_dasharray=dash,
                stroke_linecap="round" if stroke else None,
                stroke_linejoin="round" if stroke else None,
                class_=cls,
            )
            + "/>"
        )

    def circle(
        self,
        cx: float,
        cy: float,
        r: float,
        *,
        fill: str,
        stroke: str | None = None,
        stroke_width: float | None = None,
        cls: str | None = None,
    ) -> None:
        self._body.append(
            f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r)}"'
            + self._attrs(fill=fill, stroke=stroke, stroke_width=stroke_width, class_=cls)
            + "/>"
        )

    def text(
        self,
        x: float,
        y: float,
        content: object,
        *,
        size: float = 15,
        fill: str = PALETTE["ink"],
        weight: int | None = None,
        anchor: str | None = None,
        mono: bool = False,
        display: bool = False,
        cls: str | None = None,
    ) -> None:
        """A line of real text. ``size`` is at least 13 px; ``mono`` for code, ``display`` for headings."""
        if size < MIN_TEXT:
            raise ValueError(f"text size {size} px is below the {MIN_TEXT} px minimum")
        family = FONT_MONO if mono else (FONT_DISPLAY if display else FONT_SANS)
        self._body.append(
            f'<text x="{_f(x)}" y="{_f(y)}"'
            + self._attrs(
                font_family=family,
                font_size=float(size),
                font_weight=weight,
                text_anchor=anchor,
                fill=fill,
                class_=cls,
            )
            + f">{esc(content)}</text>"
        )

    @contextmanager
    def group(self, cls: str | None = None, transform: str | None = None) -> Iterator[None]:
        """``with fig.group("token"):`` wraps what is drawn inside in one <g> (animate it as one)."""
        self._body.append("<g" + self._attrs(class_=cls, transform=transform) + ">")
        try:
            yield
        finally:
            self._body.append("</g>")

    # --- standard parts --------------------------------------------------------------------------------------
    def heading(self, title: str, subtitle: str | None = None) -> None:
        """The figure's heading at the top left of the card."""
        self.text(32, 46, title, size=24, weight=700, display=True)
        if subtitle:
            self.text(32, 72, subtitle, size=15, fill=PALETTE["muted"])

    def caption(self, content: str, y: float | None = None) -> None:
        """One line of explanation at the bottom of the card."""
        self.text(
            32, y if y is not None else self.height - 24, content, size=14, fill=PALETTE["muted"]
        )

    def chip(
        self,
        x: float,
        y: float,
        label: str,
        *,
        tone: str = "indigo",
        cls: str | None = None,
        mono: bool = True,
        size: float = 14,
    ) -> float:
        """A rounded label (a status, a field name). Returns its width. ``tone`` is a PALETTE colour family."""
        w = 18 + len(label) * size * (0.61 if mono else 0.56)
        with self.group(cls):
            self.rect(
                x,
                y,
                w,
                size + 12,
                fill=PALETTE[f"{tone}_soft"],
                rx=(size + 12) / 2,
                stroke=PALETTE[tone],
                stroke_width=1.2,
            )
            self.text(
                x + w / 2,
                y + size + 2.5,
                label,
                size=size,
                fill=PALETTE[f"{tone}_ink"],
                weight=600,
                anchor="middle",
                mono=mono,
            )
        return w

    # --- animation helpers (final state = the static attributes) ---------------------------------------------
    def fade_in(self, cls: str, t0: float, dur: float = 0.4) -> None:
        """Hidden until ``t0``, then fades in over ``dur`` seconds and stays until the loop resets."""
        tl = self.tl
        tl.anim(
            cls,
            [
                (0, "opacity:0"),
                (t0, "opacity:0"),
                (t0 + dur, "opacity:1"),
                (tl.fade, "opacity:1"),
                (tl.total, "opacity:0"),
            ],
        )

    def fade_out(self, cls: str, t0: float, dur: float = 0.4, to: float = 0.0) -> None:
        """Visible from the start, fades to ``to`` at ``t0``. The static state should match ``to``."""
        tl = self.tl
        tl.anim(
            cls,
            [
                (0, "opacity:1"),
                (t0, "opacity:1"),
                (t0 + dur, f"opacity:{to}"),
                (tl.fade, f"opacity:{to}"),
                (tl.total, "opacity:1"),
            ],
        )

    def grow_x(self, cls: str, t0: float, t1: float, origin: str = "0% 50%") -> None:
        """Scale from 0 to full width between ``t0`` and ``t1`` (a bar filling from its left edge)."""
        tl = self.tl
        tl.anim(
            cls,
            [
                (0, "transform:scaleX(0)"),
                (t0, "transform:scaleX(0)"),
                (t1, "transform:scaleX(1)"),
                (tl.fade, "transform:scaleX(1)"),
                (tl.total, "transform:scaleX(0)"),
            ],
            extra=f"transform-box:fill-box;transform-origin:{origin};",
        )

    def grow_y(self, cls: str, t0: float, t1: float, origin: str = "50% 100%") -> None:
        """Scale from 0 to full height between ``t0`` and ``t1`` (a column rising from its base)."""
        tl = self.tl
        tl.anim(
            cls,
            [
                (0, "transform:scaleY(0)"),
                (t0, "transform:scaleY(0)"),
                (t1, "transform:scaleY(1)"),
                (tl.fade, "transform:scaleY(1)"),
                (tl.total, "transform:scaleY(0)"),
            ],
            extra=f"transform-box:fill-box;transform-origin:{origin};",
        )

    def move(
        self, cls: str, t0: float, t1: float, dx: float, dy: float, *, show_at: float | None = None
    ) -> None:
        """Travel from an offset (``dx``, ``dy``) to the element's own position between ``t0`` and ``t1``.

        The element is hidden until ``show_at`` (default ``t0``), so a token appears where its trip starts.
        """
        tl = self.tl
        start = f"translate({_f(dx)}px,{_f(dy)}px)"
        show = t0 if show_at is None else show_at
        tl.anim(
            cls,
            [
                (0, f"opacity:0;transform:{start}"),
                (show, f"opacity:0;transform:{start}"),
                (show + 0.01, f"opacity:1;transform:{start}"),
                (t0, f"opacity:1;transform:{start}"),
                (t1, "opacity:1;transform:translate(0px,0px)"),
                (tl.fade, "opacity:1;transform:translate(0px,0px)"),
                (tl.total, f"opacity:0;transform:{start}"),
            ],
        )

    def route(self, cls: str, points: list[tuple[float, float]], t0: float, t1: float) -> None:
        """Travel along a polyline of absolute ``points``, arriving at the element's own position (the last point)
        at ``t1``. Draw the element at the last point."""
        if len(points) < 2:
            raise ValueError("a route needs at least two points")
        tl = self.tl
        end_x, end_y = points[-1]
        lengths = [
            ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
            for (ax, ay), (bx, by) in itertools.pairwise(points)
        ]
        total_len = sum(lengths) or 1.0
        frames: list[tuple[float, str]] = []
        first = f"translate({_f(points[0][0] - end_x)}px,{_f(points[0][1] - end_y)}px)"
        frames.append((0, f"opacity:0;transform:{first}"))
        frames.append((t0, f"opacity:0;transform:{first}"))
        frames.append((t0 + 0.01, f"opacity:1;transform:{first}"))
        run = 0.0
        for (px, py), seg in zip(points[1:], lengths, strict=False):
            run += seg
            t = t0 + 0.01 + (t1 - t0 - 0.01) * run / total_len
            frames.append(
                (t, f"opacity:1;transform:translate({_f(px - end_x)}px,{_f(py - end_y)}px)")
            )
        frames.append((tl.fade, "opacity:1;transform:translate(0px,0px)"))
        frames.append((tl.total, f"opacity:0;transform:{first}"))
        tl.anim(cls, frames)

    def pulse(self, cls: str, t0: float, dur: float = 0.8) -> None:
        """A brief emphasis (scale up and back) at ``t0``; the element is otherwise static."""
        tl = self.tl
        tl.anim(
            cls,
            [
                (0, "transform:scale(1)"),
                (t0, "transform:scale(1)"),
                (t0 + dur / 2, "transform:scale(1.12)"),
                (t0 + dur, "transform:scale(1)"),
                (tl.total, "transform:scale(1)"),
            ],
            extra="transform-box:fill-box;transform-origin:50% 50%;",
        )

    def draw_line(self, cls: str, t0: float, t1: float, length: float) -> None:
        """Draw a stroked path or line from start to end between ``t0`` and ``t1``. ``length`` is its length."""
        tl = self.tl
        L = _f(length)
        tl.anim(
            cls,
            [
                (0, f"stroke-dashoffset:{L}"),
                (t0, f"stroke-dashoffset:{L}"),
                (t1, "stroke-dashoffset:0"),
                (tl.fade, "stroke-dashoffset:0"),
                (tl.total, f"stroke-dashoffset:{L}"),
            ],
            extra=f"stroke-dasharray:{L};",
        )

    # --- output ----------------------------------------------------------------------------------------------
    def render(self) -> str:
        """The finished SVG text (deterministic bytes)."""
        if not self.desc.strip() or not self.title.strip():
            raise ValueError(f"{self.name}: a figure needs a title and a description")
        css = (
            "".join(self._styles)
            + self.tl.css()
            + "@media (prefers-reduced-motion: reduce){*{animation:none!important}}"
            + STATIC_RULE
        )
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" '
            f'width="{self.width}" height="{self.height}" role="img" aria-labelledby="t d">'
            f'<title id="t">{esc(self.title)}</title><desc id="d">{esc(self.desc)}</desc>'
            f"<style>{css}</style>"
            f"{STATIC_MARK}"
            f'<rect width="{self.width}" height="{self.height}" rx="16" fill="{PALETTE["bg"]}" '
            f'stroke="{PALETTE["line"]}"/>' + "".join(self._body) + "</svg>\n"
        )
