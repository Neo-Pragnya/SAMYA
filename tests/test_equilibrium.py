"""Network equilibrium and the network cascade through the public API (packets SAM-MEMBER, SAM-CASCADE)."""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence

import pytest

import samya
from conftest import load
from samya import Member, MemberLaw, NetworkLoad, NetworkScenario, Node, Prescribed, Tolerance

TOL = Tolerance(1e-9, 1e-12, 1.0)


def net(
    nodes: Mapping[str, tuple[float, ...]],
    members: Sequence[tuple[str, str, str, MemberLaw, float, float, float | None]],
    supports: tuple[str, ...],
) -> samya.ElasticModel:
    dim = len(next(iter(nodes.values())))
    return samya.ElasticModel(
        model_id="net",
        topology=samya.Topology.NETWORK,
        dimension=dim,
        nodes=tuple(Node(k, v) for k, v in nodes.items()),
        supports=supports,
        members=tuple(
            Member(id=i, law=law, from_node=a, to_node=b, rest_length=rest, stiffness=k, strength=s)
            for i, a, b, law, rest, k, s in members
        ),
    )


def two_bar(law: MemberLaw = MemberLaw.SPRING) -> samya.ElasticModel:
    h = 1.0
    return net(
        {"L": (-1.0, 0.0), "R": (1.0, 0.0), "T": (0.0, h)},
        [
            ("a", "L", "T", law, math.sqrt(2), 1e6, None),
            ("b", "R", "T", law, math.sqrt(2), 1e6, None),
        ],
        ("L", "R"),
    )


def test_two_bar_truss_matches_hand_statics() -> None:
    """A symmetric two-bar truss under a downward load: each bar carries P / (2 sin 45°) in compression."""
    p = 100.0
    r = samya.solve_equilibrium(
        two_bar(), NetworkScenario("down", TOL, (NetworkLoad("T", (0.0, -p)),))
    )
    assert r.status is samya.EquilibriumStatus.CONVERGED
    # Stiff bars: small rotation, so the hand value holds to the displacement's order.
    expect = -p / (2 * math.sin(math.pi / 4))
    for m in ("a", "b"):
        f = r.force(m)
        assert f is not None and abs(f - expect) < 1e-3 * p
    rl, rr = r.reaction("L"), r.reaction("R")
    assert rl is not None and rr is not None
    assert abs(rl[1] + rr[1] - p) < 1e-6
    assert r.free_residual_inf_N is not None and r.free_residual_inf_N <= 1e-9 + 1e-12
    assert r.reaction("T") is None


def test_parallel_bundle_shares_load_by_stiffness() -> None:
    """Three springs in parallel between a support and one free node share a 1D load in proportion to k."""
    ks = (1.0, 2.0, 5.0)
    model = net(
        {"S": (0.0,), "P": (1.0,)},
        [(f"m{i}", "S", "P", MemberLaw.SPRING, 1.0, k, None) for i, k in enumerate(ks)],
        ("S",),
    )
    r = samya.solve_equilibrium(model, NetworkScenario("pull", TOL, (NetworkLoad("P", (8.0,)),)))
    for i, k in enumerate(ks):
        f = r.force(f"m{i}")
        assert f is not None and abs(f - 8.0 * k / sum(ks)) < 1e-9


def test_prestressed_cable_net_and_slack_active_set() -> None:
    """A cable cross pre-stretched by a prescribed displacement keeps all cables taut; pulled further sideways,
    the opposite cable goes slack and leaves the active set."""
    nodes = {"C": (0.0, 0.0), "E": (1.0, 0.0), "W": (-1.0, 0.0), "N": (0.0, 1.0), "S": (0.0, -1.0)}
    cables = [(f"c{d}", "C", d, MemberLaw.CABLE, 0.9, 100.0, None) for d in ("E", "W", "N", "S")]
    model = net(nodes, cables, ("E", "W", "N", "S"))
    taut = samya.solve_equilibrium(model, NetworkScenario("pre", TOL))
    assert taut.status is samya.EquilibriumStatus.CONVERGED
    assert set(taut.active_set) == {"cE", "cW", "cN", "cS"}
    for c in ("cE", "cW", "cN", "cS"):
        f = taut.force(c)
        assert f is not None and abs(f - 10.0) < 1e-6
    pulled = samya.solve_equilibrium(
        model, NetworkScenario("east", TOL, (NetworkLoad("C", (50.0, 0.0)),))
    )
    assert pulled.status is samya.EquilibriumStatus.CONVERGED
    assert "cE" not in pulled.active_set
    assert pulled.force("cE") == 0.0


def test_statuses_without_a_valid_equilibrium() -> None:
    """A loaded part with no support has no load path; an unloaded one is underdetermined; one Newton
    iteration is resource-limited and still returns the partial state and residuals."""
    model = net(
        {"S": (0.0, 0.0), "A": (1.0, 0.0), "X": (5.0, 0.0), "Y": (6.0, 0.0)},
        [
            ("sa", "S", "A", MemberLaw.SPRING, 1.0, 10.0, None),
            ("xy", "X", "Y", MemberLaw.SPRING, 1.0, 10.0, None),
        ],
        ("S",),
    )
    loaded = samya.solve_equilibrium(
        model, NetworkScenario("x", TOL, (NetworkLoad("Y", (1.0, 0.0)),))
    )
    assert loaded.status is samya.EquilibriumStatus.NO_LOAD_PATH
    free = samya.solve_equilibrium(model, NetworkScenario("none", TOL))
    assert free.status is samya.EquilibriumStatus.UNDERDETERMINED
    tight = samya.solve_equilibrium(
        two_bar(),
        NetworkScenario(
            "one",
            Tolerance(1e-12, 0.0, 1.0),
            (NetworkLoad("T", (30.0, -5000.0)),),
            solver=samya.SolverSettings(max_iterations=1),
        ),
    )
    assert tight.status is samya.EquilibriumStatus.RESOURCE_LIMITED
    assert tight.free_residual_inf_N is not None and tight.free_residual_inf_N > 1e-12
    assert len(tight.residuals_N) == 3


def test_prescribed_displacement_in_3d_and_lattice_build() -> None:
    """A 3D tripod with a prescribed apex displacement balances its reaction; a lattice expands in the core."""
    model = net(
        {
            "A": (1.0, 0.0, 0.0),
            "B": (-0.5, 0.8660254037844386, 0.0),
            "C": (-0.5, -0.8660254037844386, 0.0),
            "T": (0.0, 0.0, 1.0),
        },
        [(f"l{x}", x, "T", MemberLaw.SPRING, math.sqrt(2), 50.0, None) for x in "ABC"],
        ("A", "B", "C"),
    )
    r = samya.solve_equilibrium(
        model, NetworkScenario("up", TOL, prescribed=(Prescribed("T", (0, 0, 0.1)),))
    )
    assert r.status is samya.EquilibriumStatus.CONVERGED
    rt = r.reaction("T")
    assert rt is not None
    total = [sum(v[a] for v in r.reactions_N if v is not None) for a in range(3)]
    assert all(abs(t) < 1e-9 for t in total)
    lat = samya.Lattice("L", samya.LatticeKind.GRID, 4, 3)
    explicit = samya.build_lattice(lat)
    assert len(explicit.nodes) == 12
    assert len(explicit.members) == 3 * 3 + 4 * 2 + 2 * 3 * 2


def test_equilibrium_invariances() -> None:
    """Translating the model, reversing member ends, reordering members and relabeling nodes leave forces
    unchanged."""
    base = two_bar()
    load = NetworkScenario("load", TOL, (NetworkLoad("T", (20.0, -70.0)),))
    ref = samya.solve_equilibrium(base, load)
    pos = {"L": (-1.0, 0.0), "R": (1.0, 0.0), "T": (0.0, 1.0)}
    bars = [("a", "L", "T"), ("b", "R", "T")]
    r2 = math.sqrt(2)
    shifted = net(
        {k: (x + 123.0, y - 45.0) for k, (x, y) in pos.items()},
        [(i, b, a, MemberLaw.SPRING, r2, 1e6, None) for i, a, b in reversed(bars)],
        ("L", "R"),
    )
    moved = samya.solve_equilibrium(shifted, load)
    for m in ("a", "b"):
        a, b = ref.force(m), moved.force(m)
        assert a is not None and b is not None and abs(a - b) < 1e-6
    rename = {"L": "n1", "R": "n2", "T": "n3"}
    relabeled = net(
        {rename[k]: v for k, v in pos.items()},
        [(i, rename[a], rename[b], MemberLaw.SPRING, r2, 1e6, None) for i, a, b in bars],
        ("n1", "n2"),
    )
    again = samya.solve_equilibrium(
        relabeled, NetworkScenario("load", TOL, (NetworkLoad("n3", (20.0, -70.0)),))
    )
    for m in ("a", "b"):
        a, b = ref.force(m), again.force(m)
        assert a is not None and b is not None and abs(a - b) < 1e-9


def test_network_cascade_reproduces_the_exact_parallel_oracle() -> None:
    """Parallel members written as a 1D network fail in the same batches as the exact engine (F05 limits)."""
    limits = (3.0, 3.0, 8.0)
    model = net(
        {"S": (0.0,), "P": (1.0,)},
        [(m, "S", "P", MemberLaw.CABLE, 1.0, 1.0, s) for m, s in zip("ABC", limits, strict=True)],
        ("S",),
    )
    r = samya.solve_fracture(
        model, NetworkScenario("f05", TOL, (NetworkLoad("P", (9.6,)),), record=samya.Record.SUMMARY)
    )
    assert isinstance(r, samya.NetworkFractureResult)
    assert r.removed_batches == (("A", "B"), ("C",))
    assert r.state == "no_load_path"
    seq = samya.solve_fracture(
        model,
        NetworkScenario(
            "f05s",
            TOL,
            (NetworkLoad("P", (9.6,)),),
            protocol=samya.Protocol.SEQUENTIAL_LARGEST_OVERLOAD,
        ),
    )
    assert seq.removed_batches == (("A",), ("B",), ("C",))


def test_cascade_prunes_members_that_can_carry_no_force() -> None:
    """When the weak member w breaks, c hangs from P with nothing at its far end: pruned, not fractured."""
    spring = MemberLaw.SPRING
    model = net(
        {"S1": (0.0,), "P": (1.0,), "Q": (2.0,), "S2": (3.0,)},
        [
            ("a", "S1", "P", spring, 1.0, 100.0, 20.0),
            ("c", "P", "Q", spring, 1.0, 100.0, 20.0),
            ("w", "Q", "S2", spring, 1.0, 100.0, 2.0),
        ],
        ("S1", "S2"),
    )
    r = samya.solve_fracture(model, NetworkScenario("pull", TOL, (NetworkLoad("P", (10.0,)),)))
    assert isinstance(r, samya.NetworkFractureResult)
    assert r.state == "equilibrium"
    assert r.removed_batches == (("w",),)
    assert r.rounds[0].pruned == ({"id": "c", "reason": "dangling"},)
    assert r.rounds[1].pruned == ()
    assert r.surviving == ("a",)


def test_cascade_ac04_network_iteration_limit_is_resource_limited_without_new_fracture() -> None:
    """SAM-CASCADE-AC04: the network solver's own iteration limit, reached through the public API, gives a
    resource-limited result with diagnostics, the partial residual and no newly asserted fracture.

    Not proven: behaviour when the limit is hit in a later round of a long cascade on a large lattice (the
    test stops in the first round of a small network).
    """
    model = two_bar()
    strong = dataclasses_replace_strength(model, 1e9)
    r = samya.solve_fracture(
        strong,
        NetworkScenario(
            "limit",
            Tolerance(1e-12, 0.0, 1.0),
            (NetworkLoad("T", (30.0, -5000.0)),),
            solver=samya.SolverSettings(max_iterations=1),
        ),
    )
    assert isinstance(r, samya.NetworkFractureResult)
    assert r.state == "resource_limited"
    assert r.removed_batches == ()
    assert r.surviving is None
    assert r.diagnostics["reason"].startswith("equilibrium solver stopped")
    assert r.diagnostics["backend_iterations"] == 1


def dataclasses_replace_strength(model: samya.ElasticModel, strength: float) -> samya.ElasticModel:
    import dataclasses

    return dataclasses.replace(
        model, members=tuple(dataclasses.replace(m, strength=strength) for m in model.members)
    )


def test_load_scenario_on_a_network_model_is_refused() -> None:
    """The exact engine's LoadScenario is not silently applied to a network."""
    with pytest.raises(samya.ValidationError):
        samya.solve_fracture(two_bar(), load(samya.Control.force(9)))


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_lattice_cascade_is_deterministic(seed: int) -> None:
    """The same seeded lattice and load give byte-identical cascade results."""
    rng = random.Random(seed)
    lat = samya.Lattice("L", samya.LatticeKind.TRIANGULATED, 8, 8, strength=(5.0, 9.0, seed))
    loads = tuple(NetworkLoad(lat.node(7, c), (rng.uniform(-1, 1), 4.0)) for c in range(8))
    sc = NetworkScenario("s", Tolerance(1e-8, 1e-10, 10.0), loads, record=samya.Record.EVENTS)
    a, b = samya.solve_fracture(lat, sc), samya.solve_fracture(lat, sc)
    assert a.result_sha256 == b.result_sha256


def test_float_results_verify_after_a_python_round_trip() -> None:
    """The seal of a float-valued result recomputes exactly after the result passes through Python JSON."""
    lat = samya.Lattice("L", samya.LatticeKind.TRIANGULATED, 6, 6)
    loads = tuple(NetworkLoad(lat.node(5, c), (0.3, 1.7)) for c in range(6))
    r = samya.solve_equilibrium(lat, NetworkScenario("s", Tolerance(1e-9, 1e-12, 1.0), loads))
    doc = r.to_dict()
    sealed = doc.pop("result_sha256")
    assert samya.digest(doc) == sealed


@pytest.mark.parametrize("disp", [0.1, 1e9, 1e15])
def test_seal_recomputes_for_floats_of_every_magnitude(disp: float) -> None:
    """The seal is over the canonical bytes `digest` writes, also for floats of 1e16 and more (``5e+29``)."""
    model = samya.ElasticModel(
        model_id="o",
        topology=samya.Topology.NETWORK,
        dimension=1,
        nodes=(Node("S", (0.0,)), Node("P", (1.0,))),
        supports=("S",),
        members=(
            Member(
                id="a",
                law=MemberLaw.SPRING,
                from_node="S",
                to_node="P",
                rest_length=1.0,
                stiffness=1.0,
            ),
        ),
    )
    scenario = NetworkScenario(
        "s", Tolerance(1e-9, 1e-12, 1.0), prescribed=(Prescribed("P", (disp,)),)
    )
    doc = samya.solve_equilibrium(model, scenario).to_dict()
    seal = doc.pop("result_sha256")
    assert samya.digest(doc) == seal


@pytest.mark.parametrize(("stiffness", "disp"), [(1.0, 1e155), (1e308, 10.0), (1.0, 1e300)])
def test_non_finite_numbers_are_never_reported_as_converged(stiffness: float, disp: float) -> None:
    """A solve whose forces or energies overflow binary64 is `resource_limited` (stop reason
    `non_finite_values`), never `converged` with null numbers."""
    model = samya.ElasticModel(
        model_id="o",
        topology=samya.Topology.NETWORK,
        dimension=1,
        nodes=(Node("S", (0.0,)), Node("P", (1.0,))),
        supports=("S",),
        members=(
            Member(
                id="a",
                law=MemberLaw.SPRING,
                from_node="S",
                to_node="P",
                rest_length=1.0,
                stiffness=stiffness,
            ),
        ),
    )
    scenario = NetworkScenario(
        "s", Tolerance(1e-9, 1e-12, 1.0), prescribed=(Prescribed("P", (disp,)),)
    )
    r = samya.solve_equilibrium(model, scenario)
    assert r.status == samya.EquilibriumStatus.RESOURCE_LIMITED
    assert r.diagnostics["stop_reason"] == "non_finite_values"


@pytest.mark.parametrize(
    ("stiffnesses", "load"), [((2.0,), 25.0), ((2.0, 5.0, 4.0, 1.0, 3.0), 11.0), ((15.0,), 11.0)]
)
@pytest.mark.parametrize("law", [MemberLaw.CABLE, MemberLaw.SPRING])
def test_parallel_springs_converge_near_the_floating_point_floor(
    stiffnesses: tuple[float, ...], load: float, law: MemberLaw
) -> None:
    """A tolerance close to the rounding floor of the energy must not stall the line search: these trivial
    bundles used to end `resource_limited` after 200 Newton iterations."""
    model = samya.ElasticModel(
        model_id="b",
        topology=samya.Topology.NETWORK,
        dimension=1,
        nodes=(Node("S", (0.0,)), Node("P", (1.0,))),
        supports=("S",),
        members=tuple(
            Member(id=f"m{i}", law=law, from_node="S", to_node="P", rest_length=1.0, stiffness=k)
            for i, k in enumerate(stiffnesses)
        ),
    )
    r = samya.solve_equilibrium(
        model, NetworkScenario("s", Tolerance(1e-9, 1e-12, 1.0), (NetworkLoad("P", (load,)),))
    )
    assert r.status == samya.EquilibriumStatus.CONVERGED
    position = r.position("P")
    assert position is not None
    assert position[0] == pytest.approx(1.0 + load / sum(stiffnesses), rel=1e-12)


def _exact_bundle_cascade(
    ks: list[int], ss: list[int], load: int, protocol: str, inclusive: bool
) -> tuple[str, list[list[int]]]:
    from fractions import Fraction

    active = dict(enumerate(zip(ks, ss, strict=True)))
    batches: list[list[int]] = []
    while active:
        e = Fraction(load, sum(k for k, _ in active.values()))
        over = {
            i: k * e - s for i, (k, s) in active.items() if (k * e >= s if inclusive else k * e > s)
        }
        if not over:
            return "equilibrium", batches
        if protocol == "batch":
            broken = sorted(over)
        else:
            top = max(over.values())
            broken = [min(i for i in over if over[i] == top)]
        batches.append(broken)
        for i in broken:
            del active[i]
    return "no_load_path", batches


def test_bundles_as_networks_agree_with_the_exact_cascade_on_400_cases() -> None:
    """Parallel cable bundles written as 1D networks reach the same terminal state and batches as the exact
    rational cascade (both protocols, both rules, ties, shuffled member order). Before the line-search fix 27
    of these 400 ended `resource_limited`."""
    rng = random.Random(0)
    disagreements = []
    for _ in range(400):
        m = rng.randint(1, 6)
        ks = [rng.randint(1, 5) for _ in range(m)]
        ss = [rng.randint(1, 12) for _ in range(m)]
        load = rng.randint(0, 40)
        protocol = rng.choice(["batch", "sequential_largest_overload"])
        rule = rng.choice(["strict", "inclusive"])
        names = [f"m{i}" for i in range(m)]
        order = list(range(m))
        rng.shuffle(order)
        model = samya.ElasticModel(
            model_id="b",
            topology=samya.Topology.NETWORK,
            dimension=1,
            nodes=(Node("S", (0.0,)), Node("P", (1.0,))),
            supports=("S",),
            members=tuple(
                Member(
                    id=names[i],
                    law=MemberLaw.CABLE,
                    from_node="S",
                    to_node="P",
                    rest_length=1.0,
                    stiffness=float(ks[i]),
                    strength=float(ss[i]),
                )
                for i in order
            ),
        )
        scenario = NetworkScenario(
            "s",
            Tolerance(1e-9, 1e-12, 1.0),
            (NetworkLoad("P", (float(load),)),),
            protocol=samya.Protocol(protocol),
            overload_rule=samya.OverloadRule(rule),
        )
        r = samya.solve_fracture(model, scenario)
        state, batches = _exact_bundle_cascade(ks, ss, load, protocol, rule == "inclusive")
        expected = [[names[i] for i in b] for b in batches]
        if (str(r.state), [list(b) for b in r.removed_batches]) != (state, expected):
            disagreements.append((ks, ss, load, protocol, rule, str(r.state)))
    assert disagreements == []


def test_lattice_size_is_capped_by_a_memory_budget() -> None:
    """A lattice specification of a few bytes cannot expand past about 2 GB of working memory: at the
    measured 3.7 KB per bond (the costliest path, `build_lattice` into Python objects) that is 580,400 bonds."""
    with pytest.raises(samya.ValidationError) as exc:
        samya.build_lattice(samya.Lattice("big", samya.LatticeKind.TRIANGULATED, 450, 450))
    assert exc.value.code == "validation.domain"
