"""A rope of three strands under three loads: nothing breaks, one strand breaks, all three break.

Three strands (cables) A, B and C hang side by side from one support and hold one rigid plate. Each stretches
10 N per metre (stiffness 10 N/m); they break above 3 N, 5 N and 8 N. The load hangs from the plate and stays
the same while strands break ("force control"). The numbers are the specification's own small fixture.

    python rope_three_strands.py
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

for load in ("9", "9.6", "10.5"):
    scenario = samya.LoadScenario(scenario_id=f"force-{load}", control=samya.Control.force(load))
    result = samya.solve_fracture(rope, scenario)
    broken = " then ".join("+".join(batch) for batch in result.removed_batches) or "nothing"
    print(f"load {load} N: {result.state.value}")
    print(f"  broke:     {broken}")
    print(f"  surviving: {', '.join(result.surviving or ()) or 'none'}")
    print(f"  carried:   {result.reaction_n} N")
