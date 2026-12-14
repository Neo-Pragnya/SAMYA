"""Every field of the elastic treatment run, as quoted in the field table of mechanics page 6.

The run is the treatment of elastic_experiment.py (crowding-50.json). The page's table shortens each digest to
its first 8 and last 4 hex digits. Floating-point values are rounded as stated on each line, because network
solves are not promised bit-identical across processor types; the mass sums are compared with 1 instead of
printed. The result digest covers those floats too, so only its length is printed.

    python elastic_fields.py
"""

import json
from pathlib import Path

import samya

run = samya.run_elastic_experiment(json.loads(Path("crowding-50.json").read_text(encoding="utf-8")))
doc = run.to_dict()
print(f"schema:            {doc['schema']}")
print(f"run_id:            {doc['run_id']}")
print(f"experiment_id:     {doc['experiment_id']}")
print(f"manifest_sha256:   {doc['manifest_sha256']}")
print(f"lattice_sha256:    {doc['lattice_sha256']}")
print(f"status:            {doc['status']}")
print(f"broken_bonds:      {len(doc['broken_bonds'])}")
print(f"pruned_bonds:      {len(doc['pruned_bonds'])}")
print(
    f"duplicated:        {len(doc['duplicated_vertices'])}, copies {doc['duplicated_vertices'][0]}"
)
print(f"components:        {doc['connected_components']}")
print(f"inverted:          {len(doc['inverted_triangles'])}")
rec = doc["recovery"]
print(
    f"recovery:          applied {rec['applied']}, excluded_tracers {rec['excluded_tracers']}, "
    f"excluded_mass {rec['excluded_mass']!r}"
)
mass = doc["mass"]
print(
    f"mass:              initial {mass['initial']}, assigned == 1: {mass['assigned'] == 1.0}, "
    f"retained == 1: {mass['retained'] == 1.0}, within 1e-12 of 1: {abs(mass['retained'] - 1) < 1e-12}"
)
geo = doc["geometry"]
print(
    f"geometry:          max_node_displacement_m {geo['max_node_displacement_m']:.4f} (4 decimals), "
    f"within_tolerance {geo['within_tolerance']}"
)
eq = doc["equilibrium"]
print(
    f"equilibrium:       {eq['state']}, free residual below tolerance: "
    f"{eq['free_residual_inf_N'] <= eq['tolerance_N']}, tolerance_N {eq['tolerance_N']}"
)
# The result digest covers every float of the run, so like them it can differ between processor types.
print(f"result_sha256:     {len(doc['result_sha256'])} hex digits")
