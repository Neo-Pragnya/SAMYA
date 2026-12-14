# Where this applies: SAMYA inside Ananke Plexus

[Ananke Plexus](https://neo-pragnya.github.io/Ananke-Plexus/) is a control plane for building and releasing agents.
From version 0.3.47 it can call SAMYA for you and keep the answer beside the other evidence of a release. You do
not write any Python: Plexus reads the same model and scenario documents that `samya` reads.

This page shows the one command that calls SAMYA, what Plexus does with the result, and what it never does with
it. The output below was produced with `ananke-plexus 0.3.47` and `samya 0.1.1` installed from PyPI. The input
files are synthetic.

## Install

<!-- not-run: installing needs the network -->
```bash
pip install "ananke-plexus[samya]"
```

`[samya]` adds only SAMYA. `pip install "ananke-plexus[tensegrity]"` adds SAMYA and
[Dhrithi](https://neo-pragnya.github.io/Dhrithi/) together, which is what the full worked example needs. To check
what Plexus can see:

<!-- not-run: an Ananke Plexus command; this repository's checks do not install Plexus -->
```bash
ananke tensegrity doctor
```

## Ask the capacity question

The example files are in the Plexus repository, in
[`examples/tensegrity/data/`](https://github.com/Neo-Pragnya/Ananke-Plexus/tree/main/examples/tensegrity/data).
`model.json` is a SAMYA capacity model: a mirror service that can serve 50 reads a minute and already serves 35.
`scenario-r7.json` says the primary fails and 30 reads a minute must move to the mirror.

<!-- not-run: an Ananke Plexus command; this repository's checks do not install Plexus -->
```bash
ananke tensegrity forecast --model data/model.json --scenario data/scenario-r7.json
```

<!-- not-run: output of the Plexus command above, recorded with ananke-plexus 0.3.47 and samya 0.1.1; the example below re-checks its numbers and its seal with SAMYA alone -->
```text
✓ forecast partial
┏━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Field         ┃ Value                                                            ┃
┡━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ availability  │ recorded                                                         │
│ status        │ partial                                                          │
│ decided_by    │ capacity_bound                                                   │
│ recovered     │ 15                                                               │
│ unmet         │ 15                                                               │
│ unit          │ reads/min                                                        │
│ limiting      │ route_capacity:mirror                                            │
│ result_sha256 │ 0284bd7bfa07d6d581bc9b05c4dc5c1dc9a54a55c67e3b8ab104c43b51f2c196 │
└───────────────┴──────────────────────────────────────────────────────────────────┘
```

Every field except `availability` is SAMYA's own result, copied without change:

- **`status` partial, `recovered` 15, `unmet` 15.** The mirror has 15 reads a minute to spare, so 15 of the 30
  are carried.
- **`decided_by` and `limiting`** say why: the mirror's own capacity is the limit. [Reading a
  result](../learn/03-reading-a-result.md) explains these fields.
- **`result_sha256`** is the seal SAMYA puts on its result ([checking a seal](../learn/08-checking-a-seal.md)).
  It includes the SAMYA version, so another SAMYA release gives another value for the same inputs.
- **`availability`** is the one field Plexus adds. `recorded` means SAMYA ran and its sealed result was kept.

## The same question, asked of SAMYA directly

Plexus hands the two documents to SAMYA and copies what comes back. This script holds the same documents and
calls SAMYA itself. [`examples/applications/with_ananke_plexus.py`](../../examples/applications/with_ananke_plexus.py):

<!-- include: examples/applications/with_ananke_plexus.py -->
```python
"""Where this applies: the question Ananke Plexus asks SAMYA, asked directly.

`ananke tensegrity forecast --model data/model.json --scenario data/scenario-r7.json` hands these two documents to
SAMYA and copies the result. This script holds the same two documents and calls SAMYA itself, so you can see that
the numbers and the seal are SAMYA's own. The numbers are synthetic.

    python with_ananke_plexus.py
"""

import samya

# The same documents as data/model.json and data/scenario-r7.json in the Plexus example folder.
model = samya.CapacityModel.from_dict(
    {
        "schema": "samya.capacity-model/1",
        "model_id": "guide-mirror",
        "unit": "reads/min",
        "routes": [{"id": "mirror", "capacity": 50, "used": 35}],
    }
)
scenario = samya.OutageScenario.from_dict(
    {
        "schema": "samya.outage-scenario/1",
        "scenario_id": "primary-timeout",
        "demand": 30,
        "unit": "reads/min",
        "fallback_routes": ["mirror"],
        "eligibility": {"mirror": True},
    }
)

result = samya.allocate_capacity(model, scenario)
print("status:", result.status.value)
print("decided_by:", result.decided_by)
print(f"recovered {result.recovered}, unmet {result.unmet} {result.unit}")
for limit in result.limiting:
    print(f"limiting: {limit.kind}:{limit.id}, {limit.available} available")
print("result_sha256:", result.result_sha256)
```

<!-- include: examples/applications/expected/with_ananke_plexus.txt -->
```text
status: partial
decided_by: capacity_bound
recovered 15, unmet 15 reads/min
limiting: route_capacity:mirror, 15 available
result_sha256: 0284bd7bfa07d6d581bc9b05c4dc5c1dc9a54a55c67e3b8ab104c43b51f2c196
```

The numbers, the limit and the seal are the same as in the Plexus table. That is the point: Plexus stores SAMYA's
answer and never recomputes it.

## What Plexus does with the forecast

`ananke tensegrity record` writes one record for a release. It holds three separate verdicts and never adds them
into one score:

| Verdict | Question | Who answers |
|---|---|---|
| authority | Is the agent allowed to do what the contract needs? | Dhrithi |
| feasibility | If the primary fails, can the remaining capacity carry the load? | **SAMYA** |
| delivered outcome | What did the agent actually deliver in the recorded run? | Plexus's evaluators |

Three rules matter for a SAMYA user:

1. **A forecast is never a gate check.** SAMYA's answer is a simulation of capacity. The release gate reads only
   the observed checks (authority and outcome). A release can pass with a `partial` forecast, and a good forecast
   cannot rescue a run that failed.
2. **Unknown is not zero.** When SAMYA is not installed, or is switched off with
   `ANANKE_TENSEGRITY_DISABLE=samya`, the record still gets written. Its feasibility says `extra_missing`, and
   `recovered` and `unmet` are `null`. They are never written as 0.
3. **The seal is checked again later.** `ananke tensegrity verify` reads the stored forecast back and asks SAMYA
   to check its seal. A forecast whose bytes were changed gives `integrity_conflict`. If SAMYA is not available
   when you verify, the result is `missing_evidence`, not `verified`.

## Next

- The full worked example, from `pip install` to a verified record:
  [Using SAMYA and Dhrithi with Ananke Plexus](https://neo-pragnya.github.io/Ananke-Plexus/docs/guides/samya-dhrithi/).
- Why the three verdicts stay separate:
  [Three verdicts for a release](https://neo-pragnya.github.io/Ananke-Plexus/docs/concepts/tensegrity-verdicts/).
- How to write a capacity model of your own: [your first capacity
  question](../learn/04-first-capacity-question.md).
