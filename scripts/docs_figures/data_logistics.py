"""Explainer data: the cancelled-flight shipment (samya.solve_logistics), stepped through for five real inputs."""

from __future__ import annotations

from typing import Any

from cases import cancelled_flight, require
from explainer import bar, seg, step
from registry import data

import samya

TONE = {"complete": "verdigris", "partial": "saffron", "unknown": "indigo"}


def _clock(stamp: str) -> str:
    return stamp[11:19]


def _arc_bars(d: dict[str, Any], with_flow: bool) -> list[dict[str, Any]]:
    late = {x["arc"]: x for x in d["excluded_late"]}
    bars = []
    for f in d["flows"]:
        name = (
            f"{f['arc']}: {_clock(f['depart'])} to {_clock(f['arrive'])}, "
            f"{f['cost_per_unit']} {d['cost']['unit']} a pallet"
        )
        cap = f["capacity"]
        if cap is None:
            bars.append(
                bar(name, 1, [seg(0, "indigo", "capacity: null (unknown)")], "capacity unknown")
            )
            continue
        segs = []
        if f["arc"] in late:
            segs.append(
                seg(0, "carmine", f"arrives {late[f['arc']]['late_by_s']} s after the deadline")
            )
        elif with_flow and f["flow"] is not None:
            if f["flow"]:
                segs.append(seg(f["flow"], "verdigris", f"carries {f['flow']}"))
            else:
                segs.append(seg(0, "graphite", "not used"))
        elif with_flow:
            segs.append(seg(0, "indigo", "flow: null"))
        bars.append(bar(name, cap, segs, f"capacity {cap}"))
    return bars


def _supply_bar(d: dict[str, Any]) -> dict[str, Any]:
    q, unit = d["supply"], d["quantity_unit"]
    if d["on_time"] is None:
        lo, hi = d["bounds"]["on_time_at_least"], d["bounds"]["on_time_at_most"]
        segs = [seg(lo, "verdigris", f"on time: at least {lo}")]
        if hi > lo:
            segs.append(seg(hi - lo, "indigo", f"open: up to {hi}", hatched=True))
        if q > hi:
            segs.append(seg(q - hi, "carmine", f"cannot arrive: {q - hi}"))
        return bar(f"supply {q} {unit}", q, segs, f"supply {q}")
    segs = []
    if d["on_time"]:
        segs.append(seg(d["on_time"], "verdigris", f"on time {d['on_time']}"))
    if d["unmet_by_cutoff"]:
        segs.append(
            seg(
                d["unmet_by_cutoff"],
                "carmine",
                f"unmet by cutoff {d['unmet_by_cutoff']}",
                hatched=True,
            )
        )
    return bar(f"supply {q} {unit}", q, segs, f"supply {q}")


def _scenario(sid: str, label: str, summary: str, setup: str, d: dict[str, Any]) -> dict[str, Any]:
    status = d["status"]
    unit = d["quantity_unit"]
    late = d["excluded_late"]
    holds = d["holdovers"]
    deadline = _clock(d["deliveries"][0]["deadline"])
    steps = [
        step(
            "The shipment and the network",
            setup,
            bars=_arc_bars(d, False),
            facts=[
                ("supply", f"{d['supply']} {unit} at ORIGIN, 08:00:00"),
                ("deadline", f"DEST by {deadline}"),
            ],
        ),
        step(
            "1. Which trips arrive in time?",
            "A deadline is inclusive to the second: arriving at exactly the deadline is on time. "
            + (
                "Trips that arrive later cannot count: "
                + "; ".join(f"{x['arc']} (late by {x['late_by_s']} s)" for x in late)
                + "."
                if late
                else "Every trip arrives in time."
            ),
            bars=_arc_bars(d, False),
            facts=[("excluded_late", [f"{x['arc']} +{x['late_by_s']} s" for x in late])],
        ),
    ]
    if d["missing_inputs"]:
        lo, hi = d["bounds"]["on_time_at_least"], d["bounds"]["on_time_at_most"]
        steps.append(
            step(
                "2. Is every capacity the answer needs known?",
                f"No: {', '.join(m['input'] for m in d['missing_inputs'])} is null. SAMYA solves with the worst "
                f"and the best value and reports the range: at least {lo}, at most {hi} on time.",
                bars=[*_arc_bars(d, True), _supply_bar(d)],
                facts=[
                    ("missing_inputs", [m["input"] for m in d["missing_inputs"]]),
                    ("bounds.on_time_at_least", lo),
                    ("bounds.on_time_at_most", hi),
                ],
            )
        )
    else:
        unresolved = [m["input"] for m in d["unresolved_inputs"]]
        steps.append(
            step(
                "2. Send as many as possible in time, then at the lowest cost",
                f"On time: {d['on_time']} {unit}, cost {d['cost']['total']} {d['cost']['unit']}."
                + (
                    f" {', '.join(unresolved)} is null, but the plan uses only arcs whose capacity is known and "
                    "every pallet arrives in time, so the result lists it under unresolved_inputs, not "
                    "missing_inputs."
                    if unresolved
                    else ""
                ),
                bars=[*_arc_bars(d, True), _supply_bar(d)],
                facts=[
                    ("on_time", d["on_time"]),
                    ("cost", f"{d['cost']['total']} {d['cost']['unit']}"),
                    ("unresolved_inputs", unresolved),
                ],
            )
        )
        if holds:
            steps.append(
                step(
                    "3. Goods wait where they are",
                    "Pallets bound for a later departure wait at the facility (a holdover): "
                    + "; ".join(
                        f"{h['flow']} at {h['facility']} from {_clock(h['from'])} to {_clock(h['to'])}"
                        for h in holds
                    )
                    + ".",
                    bars=[*_arc_bars(d, True), _supply_bar(d)],
                    facts=[("holdovers", [f"{h['flow']} at {h['facility']}" for h in holds])],
                )
            )
    steps.append(
        step(
            f"Answer: {status}",
            "The result carries the status, the on-time count, what is left at the cutoff, the cost, the arcs "
            "that limit the answer and two SHA-256 digests.",
            bars=[_supply_bar(d)],
            facts=[
                ("status", status),
                ("decided_by", d["decided_by"]),
                ("on_time", d["on_time"]),
                ("unmet_by_cutoff", d["unmet_by_cutoff"]),
                ("cost", f"{d['cost']['total']} {d['cost']['unit']}"),
                (
                    "limiting",
                    [f"arc '{x['id']}' (capacity {x['capacity']})" for x in d["limiting"]],
                ),
                ("missing_inputs", [m["input"] for m in d["missing_inputs"]]),
                ("result_sha256", d["result_sha256"]),
            ],
            verdict=(status, TONE[status]),
        )
    )
    return {"id": sid, "label": label, "summary": summary, "steps": steps}


@data("logistics-explainer")
def logistics_explainer() -> dict[str, Any]:
    base = "Three ways from ORIGIN to DEST: the early flight (12 pallets), ground (8) and the late flight (20)."
    runs = [
        (
            "thirty",
            "30 pallets",
            "More than can arrive by noon: partial.",
            f"30 pallets are stranded. {base}",
            cancelled_flight(30),
        ),
        (
            "eighteen",
            "18 pallets",
            "Everything arrives in time: complete.",
            f"18 pallets are stranded. {base}",
            cancelled_flight(18),
        ),
        (
            "one-second-late",
            "Ground at 12:00:01",
            "One second late does not count.",
            f"30 pallets; the ground trip now arrives at 12:00:01. {base}",
            cancelled_flight(30, ground_arrives="12:00:01"),
        ),
        (
            "ground-unknown",
            "Ground capacity unknown",
            "A null capacity the answer needs: unknown.",
            f"30 pallets; nobody knows how many pallets the ground trip can carry. {base}",
            cancelled_flight(30, ground_capacity=None),
        ),
        (
            "unknown-not-needed",
            "Unknown, not needed",
            "A null capacity the answer does not need.",
            f"10 pallets; the ground capacity is still null. {base}",
            cancelled_flight(10, ground_capacity=None),
        ),
    ]
    docs = [r.result.to_dict() for *_, r in runs]
    require(
        [(d["status"], d["on_time"]) for d in docs]
        == [
            ("partial", 20),
            ("complete", 18),
            ("partial", 12),
            ("unknown", None),
            ("complete", 10),
        ],
        "logistics explainer runs changed",
    )
    return {
        "id": "logistics",
        "title": "Step through an on-time shipment",
        "intro": "Pick an input, then step through how SAMYA decides what arrives by the deadline. Every number "
        f"is from a real run of samya.solve_logistics ({samya.__version__}) on the cancelled-flight model.",
        "source": "scripts/docs_figures/data_logistics.py",
        "scenarios": [
            _scenario(sid, label, summary, setup, d)
            for (sid, label, summary, setup, _), d in zip(runs, docs, strict=True)
        ],
    }
