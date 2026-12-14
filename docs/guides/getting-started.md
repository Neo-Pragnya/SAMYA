# Getting started

This page is the short version for readers who know Python. If you are new to SAMYA, the
[learning track](../learn/01-what-samya-is.md) explains the same steps slowly, with every output checked.

![A terminal installs samya with pip, prints the installed version for samya --version, then runs python first_run.py in the examples folder: status partial, decided by capacity_bound, recovered 15 reads/min, unmet 15 reads/min, limited by route_capacity 'mirror' with 15 available, and the input and result digests.](../assets/flows/first-run.svg)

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
`routes/mirror/used`. [`examples/guide_mirror.py`](../../examples/guide_mirror.py) runs this and a
shared-resource variant; its checked output:

<!-- include: examples/expected/guide_mirror.txt -->
```text
guide-mirror: partial, recovered 15, unmet 15 (limited by route_capacity:mirror=15)
guide-mirror-shared-index: partial, recovered 6, unmet 24 (limited by shared_resource:index=6)
```

## Several routes and logistics

- Several fallbacks that share a limit: [`examples/several_routes.py`](../../examples/several_routes.py)
  ([learn 5](../learn/05-several-routes.md)).
- Goods that must arrive by a deadline: [`examples/logistics_flight.py`](../../examples/logistics_flight.py)
  ([learn 6](../learn/06-logistics.md)).
- Many single-route questions at once: [`examples/batch.py`](../../examples/batch.py)
  ([learn 10](../learn/10-scripts-and-services.md)).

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
stderr). See [the CLI reference](../reference/cli.md); runnable files are in
[`examples/cli/`](../../examples/cli/) ([learn 9](../learn/09-command-line.md)).
