"""Digests fingerprint a document as it is written, not what it means.

Three pairs of inputs that ask the same question, written two ways:

1. The three-strand rope at 10.5 N, once with `protocol` and `overload_rule` written out (as in
   first_fracture.py and force-10.5.json) and once with both left to their defaults (the same `batch` and
   `strict`). The cascade is the same; the scenario digest, and with it `input_sha256`, is not.
2. The no-fracture control of the elastic experiment, once built in Python (it writes only
   `"fracture": {"enabled": false}`) and once made by editing crowding-50.json to `"enabled": false` with its
   `protocol` and `overload_rule` left in. Nothing breaks in either; the `run_id`s differ.
3. The smallest case, the one docs/open-questions.md quotes: a load-scenario document with and without the
   default `"protocol": "batch"` written out, hashed with samya.digest.
4. One digest per meaning: write the defaults out before hashing. A small function fills in every scenario
   default the two documents leave out (`protocol` batch, `overload_rule` strict, `record` full), and both
   documents then have the same digest, and the same `input_sha256` when solved.

    python digests_as_written.py
"""

import json
from collections.abc import Mapping
from pathlib import Path

import samya

rope = samya.ElasticModel.parallel(
    "three-cables",
    (
        samya.Member(id="A", stiffness=10, strength=3),
        samya.Member(id="B", stiffness=10, strength=5),
        samya.Member(id="C", stiffness=10, strength=8),
    ),
)
written = samya.LoadScenario(
    scenario_id="force-10.5",
    control=samya.Control.force("10.5"),
    protocol=samya.Protocol.BATCH,
    overload_rule=samya.OverloadRule.STRICT,
)
defaults = samya.LoadScenario(scenario_id="force-10.5", control=samya.Control.force("10.5"))
a = samya.solve_fracture(rope, written)
b = samya.solve_fracture(rope, defaults)
print("fracture, protocol and overload_rule written out")
print(f"  input_sha256: {a.input_sha256[:16]}...")
print("fracture, both left to their defaults")
print(f"  input_sha256: {b.input_sha256[:16]}...")
print(f"  same cascade: {a.removed_batches == b.removed_batches and a.state == b.state}")

lattice = samya.Lattice(
    "mesh-10",
    samya.LatticeKind.TRIANGULATED,
    10,
    10,
    stiffness=100.0,
    strength=(1.0, 8.0, 11),
    supports="perimeter",
)
from_python = samya.run_elastic_experiment(
    samya.ElasticExperiment(
        experiment_id="crowding-50",
        lattice=lattice,
        sample_count=400,
        seed=5,
        mean_m=(4.5, 4.5),
        std_m=(1.2, 1.0),
        tolerance=samya.Tolerance(1e-9, 1e-9, 1.0),
        crowding_pressure_N=50.0,
        fracture=False,
        inverted_triangle_rule="invalidate",
    )
)
edited = json.loads(Path("crowding-50.json").read_text(encoding="utf-8"))
edited["fracture"]["enabled"] = False
from_file = samya.run_elastic_experiment(edited)
print("no-fracture control built in Python")
print(f"  run_id: {from_python.run_id[:16]}...  broken bonds: {len(from_python.broken_bonds)}")
print("no-fracture control edited from crowding-50.json")
print(f"  run_id: {from_file.run_id[:16]}...  broken bonds: {len(from_file.broken_bonds)}")

minimal = {
    "schema": "samya.load-scenario/1",
    "scenario_id": "s",
    "control": {"mode": "force", "value": "9", "unit": "N"},
}
print("smallest load scenario, as written")
print(f"  digest: {samya.digest(minimal)}")
print('the same with "protocol": "batch" written out')
print(f"  digest: {samya.digest({**minimal, 'protocol': 'batch'})}")


DEFAULTS = {"protocol": "batch", "overload_rule": "strict", "record": "full"}


def with_defaults(scenario: Mapping[str, object]) -> dict[str, object]:
    """The scenario with every default it leaves out written in: one document per meaning."""
    return {**DEFAULTS, **scenario}


print("both written out with their defaults")
print(f"  digest: {samya.digest(with_defaults(minimal))}")
print(f"  digest: {samya.digest(with_defaults({**minimal, 'protocol': 'batch'}))}")
solved = [
    samya.solve_fracture(rope, samya.LoadScenario.from_dict(with_defaults(doc)))
    for doc in (minimal, {**minimal, "protocol": "batch"})
]
print(f"  same input_sha256 when solved: {solved[0].input_sha256 == solved[1].input_sha256}")
