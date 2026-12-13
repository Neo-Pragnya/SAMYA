# Getting started

## Install

```bash
pip install samya          # Python 3.11 or later; wheels for Linux, macOS and Windows
```

From a checkout (needs a Rust toolchain and [uv](https://docs.astral.sh/uv/)):

```bash
make install               # uv sync: builds the extension into .venv
make verify                # every quality gate
```

## Capacity: can the mirror absorb a lost route?

```python
import samya

model = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=(samya.Route(id="mirror", capacity=50, used=35),),
)
outage = samya.OutageScenario(
    scenario_id="primary-lost",
    lost_route="primary",
    demand=30,
    unit="reads/min",
    fallback_routes=("mirror",),
    eligibility={"mirror": True},
)
r = samya.allocate_capacity(model, outage)
print(r.status.value, r.recovered, r.unmet)   # partial 15 15
print(r.limiting[0].kind, r.limiting[0].id)   # route_capacity mirror
```

Change `used=35` to `used=None` and the status becomes `unknown`, with `missing_inputs` naming
`routes/mirror/used`. `examples/guide_mirror.py` runs this and a shared-resource variant.

## Fracture: three cables sharing a load

```python
import samya

model = samya.ElasticModel.parallel(
    "three-cables",
    (
        samya.Member(id="A", law=samya.MemberLaw.CABLE, stiffness=10, strength=3),
        samya.Member(id="B", law=samya.MemberLaw.CABLE, stiffness=10, strength=5),
        samya.Member(id="C", law=samya.MemberLaw.CABLE, stiffness=10, strength=8),
    ),
)
scenario = samya.LoadScenario(scenario_id="f", control=samya.Control.force("10.5"))
r = samya.solve_fracture(model, scenario)
print(r.state.value, r.removed_batches)   # no_load_path (('A',), ('B',), ('C',))
```

At 10.5 N each cable first carries 3.5 N; A (strength 3) fails, the other two carry 5.25 N each, B fails, and C
alone cannot hold 10.5 N. At 9 N each cable carries exactly 3 N: under the default `strict` rule a force equal to
strength holds, so all three survive; with `overload_rule=samya.OverloadRule.INCLUSIVE`, A fails and B and C
hold 4.5 N each.

## Command line

```bash
samya fracture --model three-cables.json --scenario force-10.5.json --indent 2
samya capacity --request request.json
samya compare --baseline before.json --candidate after.json
```

Exit code 0 on success, 2 on a validation or unsupported-input error (the error is printed as JSON on
stderr). See [the CLI reference](../reference/cli.md).
