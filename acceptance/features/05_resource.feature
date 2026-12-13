@cap_sam_resource
Feature: Several fallback routes sharing resources
  Routes B and C each have 10 spare reads/min, but both read one index limited to 12 calls/min. B spends one
  call per read and C spends two.

  Scenario: SAM-RESOURCE-AC01 the shared index gives B=10 and C=1
    Given a fresh project
    When I run "samya capacity --model routes-shared-index.json --scenario routes-a-lost.json"
    Then it succeeds
    And the JSON output at "solver.name" equals "samya.capacity.multi-route"
    And the JSON output at "status" equals "partial"
    And the JSON output at "allocations[0].recovered" equals 10
    And the JSON output at "allocations[1].recovered" equals 1
    And the JSON output at "unmet" equals 19

  Scenario: SAM-RESOURCE-AC02 the shared index is one constraint with two incidences
    Given a fresh project
    When I run "samya capacity --model routes-shared-index.json --scenario routes-a-lost.json"
    Then it succeeds
    And the JSON output at "constraints[3].kind" equals "shared_resource"
    And the JSON output at "constraints[3].incidences[0].route" equals "B"
    And the JSON output at "constraints[3].incidences[1].route" equals "C"
    And the JSON output at "constraints[3].binding" equals true

  Scenario: SAM-RESOURCE-AC03 an unknown occupancy time gives unknown capacity naming the input
    Given a fresh project
    When I run "samya capacity --model pool-unknown-occupancy.json --scenario routes-a-lost.json"
    Then it succeeds
    And the JSON output at "status" equals "unknown"
    And the JSON output at "recovered" equals null
    And the JSON output at "missing_inputs[0].input" equals "routes/B/uses/pool/occupancy_s"

  @adversarial
  Scenario: SAM-RESOURCE-AC03 slots without an occupancy time are a units error
    Given a fresh project
    When I run "samya capacity --model pool-no-occupancy.json --scenario routes-a-lost.json"
    Then the exit code is 2
    And the output contains "validation.units"
