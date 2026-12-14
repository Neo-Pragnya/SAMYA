"""A digit-budget stop of the exact engine: long fractions, a deliberately small budget, resource_limited.

The three-strand rope of first_fracture.py at 10.5 N, but each stiffness is written with 40 decimal places
("10.0000000000000000000000000000000000000001" N/m). Exact fractions keep every digit, so the common denominator
has 41 digits, more than 128-bit integers hold. With the default budgets the cascade runs as usual. With
max_denominator_digits=30 SAMYA stops before its first equilibrium solve and says which budget stopped it.

    python digit_budget.py
"""

import samya

PLACES = "0" * 39
rope = samya.ElasticModel.parallel(
    "long-digits",
    (
        samya.Member(id="A", stiffness=f"10.{PLACES}1", strength=3),
        samya.Member(id="B", stiffness=f"10.{PLACES}3", strength=5),
        samya.Member(id="C", stiffness=f"10.{PLACES}7", strength=8),
    ),
)

default = samya.solve_fracture(
    rope, samya.LoadScenario("force-10.5", control=samya.Control.force("10.5"))
)
print(f"default budgets:            {default.state.value}")
print(f"  equilibrium solves:       {default.diagnostics['equilibrium_solves']}")

small = samya.solve_fracture(
    rope,
    samya.LoadScenario(
        "force-10.5", control=samya.Control.force("10.5"), max_denominator_digits=30
    ),
)
diag = small.diagnostics
budget = diag["digit_budget"]
print(f"max_denominator_digits=30:  {small.state.value}")
print(f"  limit:                    {budget['limit']}")
print(f"  denominator digits:       {budget['reached']['denominator_digits']}")
print(f"  equilibrium solves:       {diag['equilibrium_solves']}")
print(f"  pending_active:           {diag['pending_active']}")
print(f"  reason:                   {diag['reason']}")
print(f"  surviving: {small.surviving}, reaction_n: {small.reaction_n}")
