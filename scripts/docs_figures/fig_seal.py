"""A result being sealed: canonical JSON, SHA-256, and the two digests."""

from __future__ import annotations

import hashlib

from cases import guide, require
from registry import figure
from samya_run import canonical, seal_ok
from svgkit import PALETTE as P
from svgkit import Figure

import samya


def tamper_code() -> str:
    """Edit a sealed result and let the package check it: samya.compare refuses a broken seal."""
    run = guide(30)
    doc = run.result.to_dict()
    doc["recovered"] = 16
    edited = samya.AllocationResult.from_dict(doc)
    try:
        samya.compare(run.result, edited)
    except samya.ValidationError as error:
        return error.code
    raise SystemExit("compare accepted an edited result")


@figure("seal")
def seal() -> str:
    run = guide(30)
    r = run.result
    doc = r.to_dict()
    body = {k: v for k, v in doc.items() if k != "result_sha256"}
    text = canonical(body)
    digest = hashlib.sha256(text.encode("ascii")).hexdigest()
    require(digest == r.result_sha256 and seal_ok(doc), "the seal recomputes")
    require(samya.digest(run.model.to_dict()) == r.model_sha256, "model digest")
    require(samya.digest(run.scenario.to_dict()) == r.scenario_sha256, "scenario digest")
    require(
        samya.digest({"model": r.model_sha256, "scenario": r.scenario_sha256}) == r.input_sha256,
        "input digest",
    )
    code = tamper_code()
    require(code == "validation.result_digest_mismatch", f"tamper code {code}")

    fig = Figure(
        "seal",
        "How a result is sealed",
        f"The guide-mirror result (status partial, recovered 15, unmet 15) without its result_sha256 field is "
        f"written as canonical JSON: keys sorted, no spaces, ASCII only, {len(text)} bytes, starting "
        f"{text[:40]}. Its SHA-256 is {r.result_sha256}, exactly the result_sha256 the result carries. The "
        f"inputs are sealed the same way: model_sha256 {r.model_sha256[:12]}… and scenario_sha256 "
        f"{r.scenario_sha256[:12]}… combine into input_sha256 {r.input_sha256}. Change recovered from 15 to 16 "
        f"and samya.compare refuses the result with {code}.",
        width=1120,
        height=560,
        total=16.0,
        hold=4.0,
    )
    fig.heading(
        "How a result is sealed", "The guide-mirror result from the first run, sealed and checked."
    )
    # 1. the result
    bx, by, bw, bh = 32.0, 104.0, 300.0, 222.0
    fig.rect(bx, by, bw, bh, fill=P["surface"], stroke=P["line"], stroke_width=1.2, rx=10)
    fig.text(bx + 16, by + 28, "1  the result", size=16, weight=700)
    lines = [
        '"status": "partial",',
        '"recovered": 15,',
        '"unmet": 15,',
        '"limiting": [ … ],',
        '"assumptions": [ … ],',
        "…",
        f'"result_sha256": "{r.result_sha256[:8]}…"',
    ]
    for n, line in enumerate(lines):
        cls = "rsha" if line.startswith('"result_sha256"') else None
        fig.text(bx + 16, by + 60 + n * 22, line, size=14, mono=True, fill=P["ink"], cls=cls)
    fig.fade_out("rsha", 1.6, 0.4, to=0.25)
    fig.style(".rsha{opacity:.25}")
    fig.text(
        bx + 16, by + bh + 22, "the seal field is set aside", size=14, fill=P["muted"], cls="aside"
    )
    fig.fade_in("aside", 1.6)
    # 2. canonical text
    cx, cw = 372.0, 380.0
    fig.rect(cx, by, cw, bh, fill=P["surface"], stroke=P["line"], stroke_width=1.2, rx=10)
    fig.text(cx + 16, by + 28, "2  canonical JSON", size=16, weight=700)
    fig.text(cx + 16, by + 50, "sorted keys · no spaces · ASCII", size=14, fill=P["muted"])
    chunk = 38
    for n in range(5):
        part = text[n * chunk : (n + 1) * chunk]
        k = f"can{n}"
        fig.text(
            cx + 16,
            by + 82 + n * 21,
            part + ("…" if n == 4 else ""),
            size=13,
            mono=True,
            fill=P["indigo_ink"],
            cls=k,
        )
        fig.fade_in(k, 2.4 + n * 0.35, 0.3)
    fig.text(
        cx + 16, by + bh - 14, f"{len(text)} bytes in all", size=14, fill=P["muted"], cls="bytes"
    )
    fig.fade_in("bytes", 4.2)
    # 3. SHA-256
    dx, dw = 792.0, 296.0
    fig.rect(dx, by, dw, bh, fill=P["surface"], stroke=P["line"], stroke_width=1.2, rx=10)
    fig.text(dx + 16, by + 28, "3  SHA-256", size=16, weight=700)
    for n in range(4):
        k = f"hex{n}"
        fig.text(
            dx + 16,
            by + 70 + n * 24,
            digest[n * 16 : (n + 1) * 16],
            size=17,
            mono=True,
            weight=600,
            fill=P["verdigris_ink"],
            cls=k,
        )
        fig.fade_in(k, 5.0 + n * 0.3, 0.25)
    with fig.group("match"):
        fig.circle(dx + 28, by + 186, 11, fill=P["verdigris"])
        fig.path(f"M{dx + 22} {by + 186} l4 4.5 l8 -9", stroke=P["surface"], width=2.6)
        fig.text(dx + 48, by + 191, "= result_sha256", size=16, weight=700, fill=P["verdigris_ink"])
    fig.fade_in("match", 6.6)
    # arrows with a travelling packet
    for n, (xa, xb) in enumerate(((bx + bw, cx), (cx + cw, dx))):
        y = by + bh / 2
        fig.line(xa + 6, y, xb - 10, y, stroke=P["graphite"], width=2)
        fig.path(
            f"M{xb - 14} {y - 6} L{xb - 6} {y} L{xb - 14} {y + 6}", stroke=P["graphite"], width=2
        )
        k = f"pk{n}"
        fig.rect(xb - 22, y - 8, 14, 16, fill=P["indigo"], rx=2, cls=k)
        t0 = 1.9 if n == 0 else 4.4
        start = f"translate({-(xb - xa - 30):.1f}px,0px)"
        fig.tl.anim(
            k,
            [
                (0, f"opacity:0;transform:{start}"),
                (t0, f"opacity:0;transform:{start}"),
                (t0 + 0.05, f"opacity:1;transform:{start}"),
                (t0 + 0.5, "opacity:1;transform:translate(0px,0px)"),
                (t0 + 0.8, "opacity:0;transform:translate(0px,0px)"),
                (fig.tl.total, "opacity:0;transform:translate(0px,0px)"),
            ],
        )
    fig.style(".pk0,.pk1{opacity:0}")
    # inputs row
    iy = 388.0
    with fig.group("inputs"):
        fig.text(32, iy, "The inputs are sealed the same way:", size=16, weight=700)
        for n, (label, value) in enumerate(
            (("model_sha256", r.model_sha256), ("scenario_sha256", r.scenario_sha256))
        ):
            fig.text(32, iy + 34 + n * 24, label, size=14, mono=True, fill=P["muted"])
            fig.text(186, iy + 34 + n * 24, f"{value[:28]}…", size=14, mono=True, fill=P["ink"])
        fig.line(470, iy + 40, 520, iy + 40, stroke=P["graphite"], width=2)
        fig.path(f"M512 {iy + 34} L520 {iy + 40} L512 {iy + 46}", stroke=P["graphite"], width=2)
        fig.text(536, iy + 34, "SHA-256 of", size=14, fill=P["muted"])
        fig.text(536, iy + 58, '{"model": …, "scenario": …}', size=14, mono=True, fill=P["muted"])
        fig.line(790, iy + 40, 840, iy + 40, stroke=P["graphite"], width=2)
        fig.path(f"M832 {iy + 34} L840 {iy + 40} L832 {iy + 46}", stroke=P["graphite"], width=2)
        fig.text(856, iy + 34, "input_sha256", size=14, mono=True, weight=700, fill=P["indigo_ink"])
        fig.text(856, iy + 58, f"{r.input_sha256[:24]}…", size=14, mono=True, fill=P["indigo_ink"])
    fig.fade_in("inputs", 7.6)
    with fig.group("tamper"):
        fig.rect(
            32, 470, 1056, 56, fill=P["carmine_soft"], stroke=P["carmine"], stroke_width=1.2, rx=10
        )
        fig.text(
            52,
            504,
            'Edit one value ("recovered": 15 → 16) and the seal breaks: samya.compare refuses it with',
            size=15,
            fill=P["carmine_ink"],
            weight=600,
        )
        fig.text(
            1068, 504, code, size=15, mono=True, weight=700, fill=P["carmine_ink"], anchor="end"
        )
    fig.fade_in("tamper", 9.4)
    return fig.render()
