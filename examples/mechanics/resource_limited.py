"""Run out of budget on purpose: what resource_limited looks like in the exact engine and in a network solve.

resource_limited is a status, not an error: SAMYA stopped because a budget you set (or its default) ran out
before it could finish, and it says so instead of claiming an answer. Nothing after the stop is asserted.

    python resource_limited.py
"""

import samya

rope = samya.ElasticModel.parallel(
    "three-cables",
    (
        samya.Member(id="A", stiffness=10, strength=3),
        samya.Member(id="B", stiffness=10, strength=5),
        samya.Member(id="C", stiffness=10, strength=8),
    ),
)

# 1. The exact engine: allow only two equilibrium solves for a cascade that needs three.
capped = samya.LoadScenario(
    scenario_id="force-10.5-budget-2", control=samya.Control.force("10.5"), max_equilibrium_solves=2
)
r = samya.solve_fracture(rope, capped)
print(f"exact cascade, budget 2 solves: {r.state.value}")
print(f"  rounds recorded:  {len(r.rounds)}")
print(f"  removed_batches:  {[list(b) for b in r.removed_batches]}")
print(f"  surviving:        {r.surviving}")
print(f"  reaction_n:       {r.reaction_n}")
print(f"  diagnostics:      {dict(sorted(r.diagnostics.items()))}")

# 2. A network solve: the two-bar truss with Newton's method allowed one iteration.
truss = samya.ElasticModel(
    model_id="two-bar",
    topology=samya.Topology.NETWORK,
    dimension=2,
    nodes=(samya.Node("L", (0.0, 0.0)), samya.Node("R", (4.0, 0.0)), samya.Node("T", (2.0, 1.5))),
    supports=("L", "R"),
    members=(
        samya.Member(
            "a",
            stiffness=20000.0,
            law=samya.MemberLaw.SPRING,
            from_node="L",
            to_node="T",
            rest_length=2.5,
        ),
        samya.Member(
            "b",
            stiffness=20000.0,
            law=samya.MemberLaw.SPRING,
            from_node="R",
            to_node="T",
            rest_length=2.5,
        ),
    ),
)
tolerance = samya.Tolerance(1e-9, 1e-9, 100.0)
press = (samya.NetworkLoad("T", (0.0, -120.0)),)
for budget in (1, 2, 3):
    scenario = samya.NetworkScenario(
        "press-down", tolerance, loads=press, solver=samya.SolverSettings(max_iterations=budget)
    )
    e = samya.solve_equilibrium(truss, scenario)
    print(
        f"truss, max_iterations={budget}: {e.status.value}"
        f" ({e.diagnostics['stop_reason']}), leftover force {e.free_residual_inf_N:.1e} N"
    )

# 3. Cables cannot push: pressed down, two cables would have to snap through to hang below the supports.
cables = samya.ElasticModel(
    model_id="two-cables",
    topology=truss.topology,
    dimension=2,
    nodes=truss.nodes,
    supports=truss.supports,
    members=tuple(
        samya.Member(
            m.id,
            stiffness=m.stiffness,
            law=samya.MemberLaw.CABLE,
            from_node=m.from_node,
            to_node=m.to_node,
            rest_length=m.rest_length,
        )
        for m in truss.members
    ),
)
e = samya.solve_equilibrium(cables, samya.NetworkScenario("press-down", tolerance, loads=press))
print(
    f"two cables pressed down: {e.status.value} ({e.diagnostics['stop_reason']}),"
    f" leftover force {e.free_residual_inf_N:.1e} N, cable forces {e.forces_N}"
)
