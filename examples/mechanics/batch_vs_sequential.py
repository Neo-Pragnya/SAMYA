"""Two strands equally weak: break them together (batch) or one at a time (sequential)?

Limits 3, 3 and 8 N, stiffness 10 N/m each, a load of 9.6 N held constant. The batch protocol removes every
overloaded strand at once; the sequential protocol removes only the most overloaded one (ties go to the
smallest ID) and re-solves before looking again. Both end with nothing left, by different histories.

    python batch_vs_sequential.py
"""

import samya

rope = samya.ElasticModel.parallel(
    "three-cables-weak",
    (
        samya.Member(id="A", stiffness=10, strength=3),
        samya.Member(id="B", stiffness=10, strength=3),
        samya.Member(id="C", stiffness=10, strength=8),
    ),
)

for protocol in (samya.Protocol.BATCH, samya.Protocol.SEQUENTIAL_LARGEST_OVERLOAD):
    scenario = samya.LoadScenario(
        scenario_id="force-9.6", control=samya.Control.force("9.6"), protocol=protocol
    )
    result = samya.solve_fracture(rope, scenario)
    print(f"{protocol.value}: {result.state.value} after {len(result.rounds)} rounds")
    for rnd in result.rounds:
        forces = ", ".join(f"{m.id} {m.force_n}" for m in rnd.members)
        print(f"  round {rnd.round}: {forces} (N) -> removed {list(rnd.removed)}")
    print(f"  removed_batches: {[list(b) for b in result.removed_batches]}")
    print(f"  equilibrium solves: {result.diagnostics['equilibrium_solves']}")
