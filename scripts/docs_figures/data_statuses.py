"""Explainer data: the four statuses, one real run each (two for unknown), and what a caller reads next."""

from __future__ import annotations

from typing import Any

from cases import guide, mirrors, require, route_pool
from explainer import bar, seg, step
from registry import data

import samya

TONE = {
    "complete": "verdigris",
    "partial": "saffron",
    "unknown": "indigo",
    "resource_limited": "carmine",
}


def _outcome_bar(r: Any, unit: str) -> dict[str, Any]:
    """Demand drawn to scale: what is recovered, what is not, and (when the answer is a range) what is open."""
    d = r.demand
    b = getattr(r, "bounds", None)
    if r.recovered is None:
        if b is None:
            return bar(
                f"demand {d} {unit}",
                d,
                [seg(0, "indigo", "recovered: null (unknown)")],
                f"demand {d}",
            )
        lo, hi = b.recovered_at_least, b.recovered_at_most
        segs = []
        if lo:
            segs.append(seg(lo, "verdigris", f"at least {lo}"))
        segs.append(seg(hi - lo, "indigo", f"open: {lo} to {hi}", hatched=True))
        segs.append(seg(d - hi, "carmine", f"above the most possible: {d - hi}"))
        return bar(f"demand {d} {unit}", d, segs, f"demand {d}")
    segs = []
    if r.recovered:
        segs.append(seg(r.recovered, "verdigris", f"recovered {r.recovered}"))
    if b is not None and b.recovered_at_most > b.recovered_at_least:
        gap = b.recovered_at_most - b.recovered_at_least
        segs.append(
            seg(gap, "indigo", f"maybe {gap} more (up to {b.recovered_at_most})", hatched=True)
        )
        segs.append(
            seg(d - b.recovered_at_most, "carmine", f"not possible {d - b.recovered_at_most}")
        )
    elif r.unmet:
        segs.append(seg(r.unmet, "carmine", f"unmet {r.unmet}", hatched=True))
    return bar(f"demand {d} {unit}", d, segs, f"demand {d}")


def _scenario(
    sid: str,
    label: str,
    summary: str,
    unit: str,
    r: Any,
    setup: str,
    read_next: str,
    extra: list[tuple[str, Any]],
    action: str,
) -> dict[str, Any]:
    status = r.status.value
    numbers = [
        ("status", status),
        ("decided_by", r.decided_by),
        ("demand", f"{r.demand} {unit}"),
        ("recovered", None if r.recovered is None else f"{r.recovered} {unit}"),
        ("unmet", None if r.unmet is None else f"{r.unmet} {unit}"),
    ]
    return {
        "id": sid,
        "label": label,
        "summary": summary,
        "steps": [
            step("The input", setup, facts=[("demand", f"{r.demand} {unit}")]),
            step(
                f"The status: {status}",
                f"status says how far to trust the numbers; decided_by ({r.decided_by}) says which check "
                "settled it.",
                facts=numbers[:2],
                verdict=(status, TONE[status]),
            ),
            step(
                "The numbers",
                "recovered + unmet = demand whenever both are known. A null is unknown, never zero.",
                bars=[_outcome_bar(r, unit)],
                facts=numbers[2:],
            ),
            step("What to read next", read_next, bars=[_outcome_bar(r, unit)], facts=extra),
            step(
                "What your code can do",
                action,
                bars=[_outcome_bar(r, unit)],
                facts=[*numbers[:2], ("result_sha256", r.result_sha256)],
                verdict=(status, TONE[status]),
            ),
        ],
    }


def _limits(r: Any) -> list[str]:
    return [f"{c.kind} '{c.id}' ({c.available} available)" for c in r.limiting]


def _missing(r: Any) -> list[str]:
    return [f"{m.input} ({m.reason})" for m in r.missing_inputs]


@data("statuses-explainer")
def statuses_explainer() -> dict[str, Any]:
    fits = guide(10).result
    short = guide(30).result
    blind = guide(30, used=None).result
    ranged = mirrors(30, headroom=None).result
    stopped = route_pool(5).result
    finished = route_pool(1000).result
    require(
        [x.status.value for x in (fits, short, blind, ranged, stopped, finished)]
        == ["complete", "partial", "unknown", "unknown", "resource_limited", "partial"],
        "statuses explainer runs changed",
    )
    require(ranged.bounds is not None and stopped.bounds is not None, "bounds present")
    require(stopped.search is not None and finished.search is not None, "search stats present")
    rb, sb, ss, fs = ranged.bounds, stopped.bounds, stopped.search, finished.search
    scenarios = [
        _scenario(
            "complete",
            "complete",
            "All demand fits.",
            "reads/min",
            fits,
            "The guide mirror (capacity 50, used 35, so 15 spare) takes 10 reads/min from the lost route.",
            "limiting is empty: no constraint stopped the allocation. allocations shows where the demand went.",
            [
                ("limiting", _limits(fits)),
                ("allocations", [f"{a.route}: {a.recovered}" for a in fits.allocations]),
            ],
            "Act on it. Every unit of demand has a place, and the result is sealed, so you can store it as the "
            "record of the decision.",
        ),
        _scenario(
            "partial",
            "partial",
            "Some demand fits; the rest is unmet.",
            "reads/min",
            short,
            "The same mirror takes 30 reads/min. It has 15 spare.",
            "limiting names what stopped the allocation and how much it had left. Raise that limit, or shed the "
            "unmet demand.",
            [("limiting", _limits(short))],
            f"Move the {short.recovered} that fit and plan for the {short.unmet} that do not. The answer is "
            "exact: no other allocation recovers more.",
        ),
        _scenario(
            "unknown",
            "unknown",
            "An input the answer needs is null.",
            "reads/min",
            blind,
            "The mirror's current load (used) is null: nobody measured it.",
            "missing_inputs names each null input that the answer depends on, with the reason (unknown, or "
            "expired for a stale measurement).",
            [("missing_inputs", _missing(blind))],
            "Do not treat the numbers as zero. Measure the missing input and run again, or fall back to your "
            "own safe default.",
        ),
        _scenario(
            "unknown-range",
            "unknown, with bounds",
            "The answer is a range.",
            "reads/min",
            ranged,
            "Two mirrors, B and C (10 spare each), share an index whose headroom is null.",
            f"bounds gives the range the true answer lies in: at least {rb.recovered_at_least}, at most "
            f"{rb.recovered_at_most}. SAMYA solved once with the worst and once with the best value of the "
            "unknown input.",
            [
                ("missing_inputs", _missing(ranged)),
                ("bounds.recovered_at_least", rb.recovered_at_least),
                ("bounds.recovered_at_most", rb.recovered_at_most),
            ],
            f"Plan for {rb.recovered_at_least} if you must act now; measure the index headroom to get one "
            "number.",
        ),
        _scenario(
            "resource-limited",
            "resource_limited",
            "The search stopped at its budget.",
            "jobs/min",
            stopped,
            "Eight routes share three resources; 200 jobs/min to place; max_search_nodes is 5.",
            f"search shows the budget was used up ({ss.nodes} nodes counted against a budget of {ss.budget}). "
            f"recovered {stopped.recovered} is the best allocation found; bounds says the best possible is at "
            f"most {sb.recovered_at_most}.",
            [
                ("search.nodes", ss.nodes),
                ("search.budget", ss.budget),
                ("search.exhausted", ss.exhausted),
                ("bounds.recovered_at_least", sb.recovered_at_least),
                ("bounds.recovered_at_most", sb.recovered_at_most),
            ],
            f"The allocation found is valid and can be used. To close the gap, raise max_search_nodes: with "
            f"1000 the same input is {finished.status.value} ({finished.decided_by}), recovered "
            f"{finished.recovered}, after {fs.nodes} nodes.",
        ),
    ]
    return {
        "id": "statuses",
        "title": "Step through each status",
        "intro": "Pick a status, then step from the input to what your code can do with the answer. Every number "
        f"is from a real run of samya.allocate_capacity ({samya.__version__}).",
        "source": "scripts/docs_figures/data_statuses.py",
        "scenarios": scenarios,
    }
