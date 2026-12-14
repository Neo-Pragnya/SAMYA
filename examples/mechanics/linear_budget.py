"""The inner linear budget of a network solve: a small max_linear_iterations does not stop the solve, it makes
each Newton step rougher, so more Newton steps are needed.

A 20 by 20 triangulated lattice held on its edge, pushed down at its middle node with 5 N.

    python linear_budget.py
"""

import samya

mesh = samya.build_lattice(
    samya.Lattice(
        "mesh-20", samya.LatticeKind.TRIANGULATED, 20, 20, stiffness=100.0, supports="perimeter"
    )
)
push = (samya.NetworkLoad("n00010_00010", (0.0, -5.0)),)
for limit in (1, 3, 20000):
    scenario = samya.NetworkScenario(
        "push",
        samya.Tolerance(1e-9, 1e-9, 1.0),
        loads=push,
        solver=samya.SolverSettings(max_linear_iterations=limit),
    )
    e = samya.solve_equilibrium(mesh, scenario)
    d = e.diagnostics
    print(
        f"max_linear_iterations={limit}: {e.status.value} ({d['stop_reason']}),"
        f" {d['newton_iterations']} Newton steps, {d['linear_iterations']} linear steps"
    )
