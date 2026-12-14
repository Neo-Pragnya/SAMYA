"""Three common mistakes with mechanics inputs, and the error SAMYA raises for each.

A wrong input never produces a result: it raises samya.ValidationError with a stable code (safe to test for)
and the path of the field that is wrong.

    python mechanics_mistakes.py
"""

import samya


def attempt(label: str, call) -> None:
    try:
        call()
    except samya.ValidationError as err:
        print(label)
        print(f"  code:    {err.code}")
        print(f"  path:    {err.path}")
        print(f"  message: {err.message}")


def float_strength() -> None:
    rope = samya.ElasticModel.parallel("rope", (samya.Member(id="A", stiffness=10, strength=3.5),))
    samya.solve_fracture(rope, samya.LoadScenario("s", control=samya.Control.force("1")))


def no_rest_length() -> None:
    bar = samya.ElasticModel(
        model_id="bar",
        topology=samya.Topology.NETWORK,
        dimension=1,
        nodes=(samya.Node("P", (0.0,)), samya.Node("Q", (1.0,))),
        supports=("P",),
        members=(samya.Member("m", stiffness=100.0, from_node="P", to_node="Q"),),
    )
    tol = samya.Tolerance(1e-9, 1e-9, 1.0)
    samya.solve_equilibrium(bar, samya.NetworkScenario("s", tol, (samya.NetworkLoad("Q", (1.0,)),)))


def zero_tolerance() -> None:
    bar = samya.ElasticModel(
        model_id="bar",
        topology=samya.Topology.NETWORK,
        dimension=1,
        nodes=(samya.Node("P", (0.0,)), samya.Node("Q", (1.0,))),
        supports=("P",),
        members=(samya.Member("m", stiffness=100.0, from_node="P", to_node="Q", rest_length=1.0),),
    )
    tol = samya.Tolerance(0.0, 0.0, 1.0)
    samya.solve_equilibrium(bar, samya.NetworkScenario("s", tol, (samya.NetworkLoad("Q", (1.0,)),)))


attempt("a binary float as an exact strength", float_strength)
attempt("a network member without a rest length", no_rest_length)
attempt("a convergence rule of zero", zero_tolerance)
