"""Break a small network: one cable snaps, a second is pruned (it can no longer carry anything), and the rest
either holds or follows.

A weight hangs from the joint A. Cables a and b run up to the supports S1 and S2; a third path runs from A up
through the joint X (cable d) to the support S3 (cable c). Cable c is the weakest (25 N). Each cable
stretches 5,000 N per metre. Forces are floating-point and printed to two decimals.

    python network_fracture.py
"""

import math

import samya

positions = {
    "S1": (0.0, 3.0),
    "S2": (4.0, 3.0),
    "S3": (2.0, 3.0),
    "X": (2.0, 1.5),
    "A": (2.0, 0.0),
}
cables = (
    ("a", "S1", "A", 65.0),
    ("b", "S2", "A", 65.0),
    ("c", "S3", "X", 25.0),
    ("d", "X", "A", 200.0),
)
hanger = samya.ElasticModel(
    model_id="hanger",
    topology=samya.Topology.NETWORK,
    dimension=2,
    nodes=tuple(samya.Node(name, xy) for name, xy in positions.items()),
    supports=("S1", "S2", "S3"),
    members=tuple(
        samya.Member(
            name,
            stiffness=5000.0,
            strength=strength,
            law=samya.MemberLaw.CABLE,
            from_node=start,
            to_node=end,
            rest_length=math.dist(positions[start], positions[end]),
        )
        for name, start, end, strength in cables
    ),
)
tolerance = samya.Tolerance(absolute_n=1e-9, relative=1e-9, reference_force_n=100.0)

for weight in (90.0, 100.0, 115.0):
    scenario = samya.NetworkScenario(
        f"hang-{weight:g}", tolerance, loads=(samya.NetworkLoad("A", (0.0, -weight)),)
    )
    r = samya.solve_fracture(hanger, scenario)
    print(f"weight {weight:g} N: {r.state}")
    for rnd in r.rounds:
        forces = ", ".join(
            f"{m['id']} {m['force_N']:.2f}{'!' if m['overloaded'] else ''}" for m in rnd.members
        )
        print(f"  round {rnd.round} ({rnd.equilibrium['status']}): {forces}")
        print(
            f"    removed: {list(rnd.removed)}  pruned: {[(p['id'], p['reason']) for p in rnd.pruned]}"
        )
    print(f"  removed_batches: {[list(b) for b in r.removed_batches]}")
    print(f"  surviving: {list(r.surviving or ())}")
    print(f"  unmet load: {r.ledger['unmet_load_N']} N")
