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
