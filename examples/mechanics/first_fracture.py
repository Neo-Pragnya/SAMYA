"""Run one exact fracture cascade and read every round of the record it returns.

The three-strand rope from rope_three_strands.py under a load of 10.5 N held constant (force control). Every
force is an exact fraction: 7/2 means exactly 3.5 N, with no rounding anywhere.

    python first_fracture.py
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
scenario = samya.LoadScenario(
    scenario_id="force-10.5",
    control=samya.Control.force("10.5"),
    protocol=samya.Protocol.BATCH,
    overload_rule=samya.OverloadRule.STRICT,
)

result = samya.solve_fracture(rope, scenario)

for rnd in result.rounds:
    print(f"round {rnd.round}: plate moved {rnd.extension_m} m, support carries {rnd.reaction_n} N")
    for m in rnd.members:
        mark = "BREAKS" if m.overloaded else "holds"
        print(f"  {m.id}: force {m.force_n} N, strength {m.strength_n} N -> {mark}")
    print(f"  removed: {', '.join(rnd.removed) or 'none'}")

print(f"state:           {result.state.value}")
print(f"removed_batches: {result.removed_batches}")
print(f"surviving:       {result.surviving}")
print(f"reaction_n:      {result.reaction_n}")
print(
    f"ledger:          applied {result.ledger['applied_N']} N, carried {result.ledger['carried_N']} N, "
    f"unmet {result.ledger['unmet_N']} N"
)
print(f"input_sha256:    {result.input_sha256}")
print(f"result_sha256:   {result.result_sha256}")
