"""The figure checker: refuses an SVG that could run code, load something from outside, or break the rules.

    python scripts/docs_figures/check_svg.py docs/assets/figures/*.svg docs/assets/flows/*.svg

Rules (README.md in this folder explains why):
- well-formed XML whose root is <svg> with a viewBox 960-1200 wide, a <title> and a <desc>;
- no <script>, <foreignObject>, <image>, <iframe>, <object>, <embed>, <use>, <a>; no on* event attributes;
- no href or xlink:href, no url(...) other than url(#local-id), no @import, no external fonts;
- a <style> with @media (prefers-reduced-motion: reduce) that switches animation off;
- every font-size at least 13 px;
- animation loops: figures 8-20 s; terminal walkthroughs (kind="flow") at most 60 s.
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET  # parses only files this kit wrote
from pathlib import Path

__all__ = ["check_svg"]

SVG_NS = "{http://www.w3.org/2000/svg}"
FORBIDDEN_TAGS = {
    "script",
    "foreignObject",
    "image",
    "iframe",
    "object",
    "embed",
    "use",
    "a",
    "audio",
    "video",
}
MIN_FONT = 13.0


def _local(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def check_svg(text: str, *, kind: str = "figure") -> list[str]:
    """Problems found in one SVG document (an empty list when it passes)."""
    problems: list[str] = []
    try:
        root = ET.fromstring(text)  # noqa: S314 - our own generated files, not untrusted input
    except ET.ParseError as exc:
        return [f"not well-formed XML: {exc}"]
    if _local(root.tag) != "svg":
        problems.append("root element is not <svg>")
    view = root.get("viewBox", "").split()
    if len(view) != 4:
        problems.append("no viewBox")
    else:
        width = float(view[2])
        if not 960 <= width <= 1200:
            problems.append(f"natural width {width:g} is outside 960-1200")
    tags = {_local(el.tag) for el in root.iter()}
    if root.find(f"{SVG_NS}title") is None or not (root.findtext(f"{SVG_NS}title") or "").strip():
        problems.append("no <title> (the picture in words)")
    if root.find(f"{SVG_NS}desc") is None or not (root.findtext(f"{SVG_NS}desc") or "").strip():
        problems.append("no <desc> (what the picture shows)")
    for bad in sorted(FORBIDDEN_TAGS & tags):
        problems.append(f"forbidden element <{bad}>")
    for el in root.iter():
        for attr, value in el.attrib.items():
            name = _local(attr)
            if name.lower().startswith("on"):
                problems.append(f"event attribute {name} on <{_local(el.tag)}>")
            if name in ("href",):
                problems.append(f"link attribute {name}={value!r}")
            if "url(" in value and not re.fullmatch(r"url\(#[\w-]+\)", value.strip()):
                problems.append(f"external url() in {name}={value!r}")
            if name == "font-size":
                try:
                    size = float(value.replace("px", ""))
                except ValueError:
                    problems.append(f"unreadable font-size {value!r}")
                    continue
                if size < MIN_FONT:
                    problems.append(f"font-size {size:g} px is below {MIN_FONT:g} px")
    styles = "".join(el.text or "" for el in root.iter(f"{SVG_NS}style"))
    if "@import" in styles:
        problems.append("@import in <style>")
    if "@font-face" in styles:
        problems.append("@font-face in <style> (no external fonts)")
    for match in re.finditer(r"url\(([^)]*)\)", styles):
        if not match.group(1).strip().startswith("#"):
            problems.append(f"external url() in <style>: {match.group(0)}")
    for match in re.finditer(r"font-size\s*:\s*([\d.]+)px", styles):
        if float(match.group(1)) < MIN_FONT:
            problems.append(f"font-size {match.group(1)} px in <style> is below {MIN_FONT:g} px")
    if not re.search(
        r"@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{[^}]*animation:\s*none", styles
    ):
        problems.append("no prefers-reduced-motion rule that switches animation off")
    durations = {float(d) for d in re.findall(r"animation:\s*[\w-]+\s+([\d.]+)s", styles)}
    if not durations:
        problems.append("no animation (a static picture belongs in a plain SVG or Mermaid)")
    longest = 60.0 if kind == "flow" else 20.0
    shortest = 8.0
    for d in sorted(durations):
        if not shortest <= d <= longest:
            problems.append(f"animation loop {d:g} s is outside {shortest:g}-{longest:g} s")
    return problems


def main(argv: list[str]) -> int:
    failed = 0
    for name in argv:
        path = Path(name)
        kind = "flow" if path.parent.name == "flows" else "figure"
        problems = check_svg(path.read_text(encoding="utf-8"), kind=kind)
        for p in problems:
            print(f"{path}: {p}")
        failed += bool(problems)
    print(f"checked {len(argv)} SVG files, {failed} with problems")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
