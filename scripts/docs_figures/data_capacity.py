"""Explainer data: the capacity allocation of the guide-mirror case, step by step, for five real inputs."""

from __future__ import annotations

from typing import Any

from cases import OMIT, GuideRun, guide, require
from explainer import bar, seg, step
from registry import data

import samya

UNIT = "reads/min"


def _index_binds(r: Any) -> bool:
    """The unmet part is drawn on the bar of the constraint that binds."""
    return any(c.kind == "shared_resource" for c in r.limiting)


def _route_bar(run: GuideRun, with_outcome: bool) -> dict[str, Any]:
    route = run.model.routes[0]
    cap, used = route.capacity, route.used
    r = run.result
    cap_n = cap if isinstance(cap, int) else 0
    segs = []
    if isinstance(used, int):
        segs.append(seg(used, "graphite", f"used {used}"))
    else:
        segs.append(seg(0, "graphite", "used: unknown (null)"))
    if with_outcome and r.recovered is not None:
        if r.recovered:
            segs.append(seg(r.recovered, "verdigris", f"recovered {r.recovered}"))
        if r.unmet and not _index_binds(r):
            segs.append(seg(r.unmet, "carmine", f"unmet {r.unmet}", hatched=True))
    return bar("route mirror", cap_n, segs, f"capacity {cap}")


def _index_bar(run: GuideRun, with_outcome: bool) -> dict[str, Any] | None:
    if not run.model.resources:
        return None
    res = run.model.resources[0]
    head = res.headroom
    r = run.result
    if not isinstance(head, int):
        return bar(
            "shared index", 1, [seg(0, "saffron", "headroom: unknown (null)")], "headroom unknown"
        )
    segs = []
    if with_outcome and r.recovered is not None:
        segs.append(seg(r.recovered, "verdigris", f"recovered {r.recovered}"))
        if r.unmet and _index_binds(r):
            segs.append(seg(r.unmet, "carmine", f"unmet {r.unmet}", hatched=True))
    return bar("shared index", max(head, 1), segs, f"headroom {head}")


def _bars(run: GuideRun, with_outcome: bool) -> list[dict[str, Any]]:
    out = [_route_bar(run, with_outcome)]
    idx = _index_bar(run, with_outcome)
    if idx:
        out.append(idx)
    return out


def _answer(run: GuideRun) -> list[tuple[str, Any]]:
    r = run.result
    facts: list[tuple[str, Any]] = [
        ("status", r.status.value),
        ("decided_by", r.decided_by),
        ("demand", f"{r.demand} {UNIT}"),
        ("recovered", None if r.recovered is None else f"{r.recovered} {UNIT}"),
        ("unmet", None if r.unmet is None else f"{r.unmet} {UNIT}"),
        ("limiting", [f"{c.kind} '{c.id}' ({c.available} available)" for c in r.limiting]),
        ("missing_inputs", [f"{m.input} ({m.reason})" for m in r.missing_inputs]),
        ("input_sha256", r.input_sha256),
        ("result_sha256", r.result_sha256),
    ]
    return facts


TONE = {
    "complete": "verdigris",
    "partial": "saffron",
    "unknown": "indigo",
    "resource_limited": "carmine",
}


def _scenario(sid: str, label: str, summary: str, run: GuideRun) -> dict[str, Any]:
    r = run.result
    route = run.model.routes[0]
    eligible = run.scenario.eligibility["mirror"]
    status = r.status.value
    steps = [
        step(
            "The model and the outage",
            f"The mirror can serve {route.capacity} {UNIT} and already serves "
            f"{'an unknown amount' if route.used is None else route.used}. The outage moves {r.demand} {UNIT}."
            + (
                f" The mirror also uses a shared index with "
                f"{'unknown' if run.model.resources[0].headroom is None else run.model.resources[0].headroom}"
                " spare."
                if run.model.resources
                else ""
            ),
            bars=_bars(run, False),
            facts=[("demand", f"{r.demand} {UNIT}"), ("eligibility.mirror", eligible)],
        ),
        step(
            "1. Is there demand to place?",
            "Zero demand is complete at once (decided_by zero_demand)."
            + (
                " Here demand is zero, so the answer is decided."
                if r.decided_by == "zero_demand"
                else f" Here demand is {r.demand}, so the check moves on."
            ),
            bars=_bars(run, False),
        ),
    ]
    if r.decided_by != "zero_demand":
        steps.append(
            step(
                "2. Is the fallback approved?",
                "Eligibility comes from the caller. An ineligible route recovers nothing, whatever its numbers say."
                + (
                    " The mirror is not approved: decided_by ineligible."
                    if r.decided_by == "ineligible"
                    else " The mirror is approved."
                ),
                bars=_bars(run, False),
                facts=[("eligibility.mirror", eligible)],
            )
        )
    if r.decided_by not in ("zero_demand", "ineligible"):
        missing = [m.input for m in r.missing_inputs]
        steps.append(
            step(
                "3. Is every number that matters measured?",
                (
                    f"No: {', '.join(missing)} is null (unknown). SAMYA will not treat it as zero, so the answer is "
                    "unknown and names the missing input."
                )
                if missing
                else "Yes. Every capacity, load and headroom the answer depends on is a known integer.",
                bars=_bars(run, False),
                facts=[("missing_inputs", missing)],
            )
        )
    if r.decided_by == "capacity_bound":
        limits = (
            ", ".join(f"{c.kind} '{c.id}' with {c.available} available" for c in r.limiting)
            or "nothing"
        )
        steps.append(
            step(
                "4. Fill the spare, up to the smallest limit",
                f"Recovered {r.recovered}, unmet {r.unmet}. The binding limit: {limits}."
                if r.limiting
                else f"All {r.recovered} fit, so nothing limits the answer and unmet is {r.unmet}.",
                bars=_bars(run, True),
            )
        )
    steps.append(
        step(
            f"Answer: {status}",
            "The result carries its status, why it was decided, the numbers and two SHA-256 digests.",
            bars=_bars(run, True),
            facts=_answer(run),
            verdict=(status, TONE[status]),
        )
    )
    return {"id": sid, "label": label, "summary": summary, "steps": steps}


@data("capacity-explainer")
def capacity_explainer() -> dict[str, Any]:
    runs = [
        ("fits", "10 reads/min", "Less demand than spare: complete.", guide(10)),
        (
            "too-much",
            "30 reads/min",
            "More demand than spare: partial, the route binds.",
            guide(30),
        ),
        (
            "shared-index",
            "Shared index",
            "A shared index with 6 spare binds first.",
            guide(30, headroom=6),
        ),
        (
            "unknown-load",
            "Load unknown",
            "The mirror's current load is null: unknown.",
            guide(30, used=None),
        ),
        (
            "not-approved",
            "Not approved",
            "The caller did not approve the mirror.",
            guide(30, eligible=False),
        ),
    ]
    expected = ["complete", "partial", "partial", "unknown", "partial"]
    require(
        [r[3].result.status.value for r in runs] == expected, "capacity explainer statuses changed"
    )
    require(guide(30, headroom=OMIT).result.status.value == "partial", "baseline run")
    return {
        "id": "capacity",
        "title": "Step through a capacity allocation",
        "intro": "Pick an input, then step through the checks in the order SAMYA applies them. Every number is "
        f"from a real run of samya.allocate_capacity ({samya.__version__}) on the guide-mirror model.",
        "source": "scripts/docs_figures/data_capacity.py",
        "scenarios": [_scenario(sid, label, summary, run) for sid, label, summary, run in runs],
    }
