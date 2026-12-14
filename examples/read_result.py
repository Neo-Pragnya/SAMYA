"""Read every part of a capacity result, one field at a time.

The same question as first_run.py: 30 reads/min lose their route, and the mirror (capacity 50, used 35) is the
approved fallback. The numbers are synthetic.

    python read_result.py
"""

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
result = samya.allocate_capacity(model, outage)

# 1. The verdict: how far to trust the numbers, and which check settled it.
print("status:", result.status.value)
print("decided_by:", result.decided_by)

# 2. The numbers. recovered + unmet == demand whenever both are known.
print("demand:", result.demand, result.unit)
print("recovered:", result.recovered)
print("unmet:", result.unmet)
for allocation in result.allocations:
    print(f"  route {allocation.route!r} takes {allocation.recovered}")

# 3. Why it stopped: each binding constraint and what it had left.
for limit in result.limiting:
    print(f"limiting: {limit.kind} {limit.id!r}, {limit.available} available")

# 4. What it could not know: empty here, because every input is measured.
print("missing_inputs:", list(result.missing_inputs))

# 5. What the answer takes for granted.
for assumption in result.assumptions:
    print("assumes:", assumption)

# 6. Who answered, and the seals that tie the answer to its inputs.
print("solver:", result.solver.name, result.solver.version)
print("input_sha256: ", result.input_sha256)
print("result_sha256:", result.result_sha256)

# 7. The same result as JSON, for a log or a file. The keys are sorted.
text = result.to_json()
print("JSON:", len(text), "characters, starts", text[:40])
