"""An independent consumer of SAMYA: imports only ``samya`` and the standard library.

A guide service loses its primary retrieval path (30 reads/min displaced). The approved mirror can serve 50 and
already serves 35. Then both routes turn out to share an index with 6 spare reads/min. Synthetic numbers.

    python examples/guide_mirror.py
"""

import sys

import samya

mirror_only = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=(samya.Route(id="mirror", capacity=50, used=35),),
)
shared_index = samya.CapacityModel(
    model_id="guide-mirror-shared-index",
    unit="reads/min",
    routes=(samya.Route(id="mirror", capacity=50, used=35, resources=("index",)),),
    resources=(samya.Resource(id="index", headroom=6),),
)
outage = samya.OutageScenario(
    scenario_id="primary-lost",
    lost_route="primary",
    demand=30,
    unit="reads/min",
    fallback_routes=("mirror",),
    eligibility={"mirror": True},
)

for model in (mirror_only, shared_index):
    r = samya.allocate_capacity(model, outage)
    limits = ", ".join(f"{c.kind}:{c.id}={c.available}" for c in r.limiting) or "none"
    print(
        f"{model.model_id}: {r.status.value}, recovered {r.recovered}, unmet {r.unmet} (limited by {limits})"
    )

# Report anything imported from outside the standard library and samya itself.
stdlib = set(sys.stdlib_module_names)
# Interpreter start-up hooks that some environments install; they are not imports made by this example.
site_hooks = {"sitecustomize", "usercustomize"}
for name in sorted(sys.modules):
    root = name.split(".")[0]
    if (
        root not in stdlib
        and root not in {"samya", "__main__", *site_hooks}
        and not root.startswith("_")
    ):
        print(f"non-stdlib module: {name}")
