"""Give the record mode as text or as samya.Record: both give the same result.

Since 0.1.1 the enum fields of the exact-engine inputs (control, protocol, overload rule, record) also accept
their text value. A text that is not one of the values raises samya.ValidationError.

    python record_as_text.py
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


def scenario(record: object) -> samya.LoadScenario:
    return samya.LoadScenario(
        scenario_id="force-10.5",
        control=samya.Control.force("10.5"),
        protocol=samya.Protocol.BATCH,
        overload_rule=samya.OverloadRule.STRICT,
        record=record,  # type: ignore[arg-type]
    )


as_enum = samya.solve_fracture(rope, scenario(samya.Record.EVENTS))
as_text = samya.solve_fracture(rope, scenario("events"))
print(f"Record.EVENTS: state {as_enum.state.value}, result {as_enum.result_sha256[:12]}")
print(f'"events":      state {as_text.state.value}, result {as_text.result_sha256[:12]}')
print(f"same result:   {as_enum.result_sha256 == as_text.result_sha256}")
try:
    samya.solve_fracture(rope, scenario("event"))
except samya.ValidationError as err:
    print(f'"event":       {err.code} at {err.path}: {err.message}')
