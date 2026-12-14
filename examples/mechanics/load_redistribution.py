"""When one of several parallel supports fails, where does its load go, and does anything else fail?

A walkway is hung from four hangers H1..H4 that share its weight. The stiffer a hanger, the larger its share:
H1 and H2 stretch 300,000 N per metre, H3 and H4 200,000 N per metre. They are rated to break above 6,000,
7,500, 5,000 and 6,000 N. The numbers are synthetic. Four questions, each answered by a real run:

1. At the normal load of 18,000 N, what does each hanger carry?
2. If H1 is taken away (it failed, or it is out for repair), does the rest hold the same load?
3. How close to a cascade is the full set? Exactly 20,000 N, then half a newton more.
4. The same overload, but the walkway sits on a jack that holds its height instead of hanging freely.

    python load_redistribution.py
"""

from fractions import Fraction

import samya

STIFFNESS = {"H1": 300000, "H2": 300000, "H3": 200000, "H4": 200000}
STRENGTH = {"H1": 6000, "H2": 7500, "H3": 5000, "H4": 6000}


def newtons(value: Fraction) -> str:
    """An exact force as a decimal when it has one (6000.15), otherwise as a fraction (54000/7 ~ 7714.3)."""
    scaled = value * 10**6
    if scaled.denominator == 1:
        whole, part = divmod(int(scaled), 10**6)
        return f"{whole}.{part:06d}".rstrip("0").rstrip(".")
    return f"{value} ~ {float(value):.1f}"


def walkway(names: tuple[str, ...]) -> samya.ElasticModel:
    return samya.ElasticModel.parallel(
        "walkway",
        tuple(samya.Member(id=n, stiffness=STIFFNESS[n], strength=STRENGTH[n]) for n in names),
    )


def report(title: str, model: samya.ElasticModel, control: samya.Control) -> None:
    result = samya.solve_fracture(model, samya.LoadScenario(scenario_id="walkway", control=control))
    print(title)
    for rnd in result.rounds:
        shares = ", ".join(
            f"{m.id} {newtons(m.force_n)}{' (breaks)' if m.overloaded else ''}" for m in rnd.members
        )
        print(f"  round {rnd.round}: {shares}")
    print(
        f"  -> {result.state.value}; surviving {list(result.surviving or ())};"
        f" the supports carry "
        f"{'nothing' if result.reaction_n is None else newtons(result.reaction_n)} N"
    )


ALL = ("H1", "H2", "H3", "H4")
report("1. normal load, 18000 N, all four hangers:", walkway(ALL), samya.Control.force("18000"))
report(
    "2. normal load, 18000 N, H1 missing:",
    walkway(("H2", "H3", "H4")),
    samya.Control.force("18000"),
)
report(
    "   a lighter load, 14000 N, H1 missing:",
    walkway(("H2", "H3", "H4")),
    samya.Control.force("14000"),
)
report("3. exactly 20000 N, all four:", walkway(ALL), samya.Control.force("20000"))
report("   20000.5 N, all four:", walkway(ALL), samya.Control.force("20000.5"))
report(
    "4. on a jack, held at the stretch of 20000.5 N (0.0200005 m):",
    walkway(ALL),
    samya.Control.extension("0.0200005"),
)
