@cap_sam_capacity
Feature: Capacity allocation after an outage
  A guide service loses 30 reads/min. Its approved mirror can serve 50 and already serves 35.

  Scenario: The mirror recovers 15 and leaves 15 unmet
    Given a fresh project
    When I run "samya capacity --model mirror.json --scenario outage.json"
    Then it succeeds
    And the JSON output at "status" equals "partial"
    And the JSON output at "recovered" equals 15
    And the JSON output at "unmet" equals 15
    And the JSON output at "limiting[0].kind" equals "route_capacity"

  Scenario: A shared index with 6 spare limits recovery to 6
    Given a fresh project
    When I run "samya capacity --model shared-index.json --scenario outage.json"
    Then it succeeds
    And the JSON output at "recovered" equals 6
    And the JSON output at "unmet" equals 24
    And the JSON output at "limiting[0].id" equals "index"

  Scenario: An ineligible mirror recovers a known zero
    Given a fresh project
    When I run "samya capacity --model stale.json --scenario ineligible.json"
    Then it succeeds
    And the JSON output at "recovered" equals 0
    And the JSON output at "unmet" equals 30

  Scenario: An expired capacity reading gives unknown, names the input and keeps its age
    Given a fresh project
    When I run "samya capacity --model stale.json --scenario outage.json"
    Then it succeeds
    And the JSON output at "status" equals "unknown"
    And the JSON output at "recovered" equals null
    And the JSON output at "missing_inputs[0].input" equals "routes/mirror/capacity"
    And the JSON output at "missing_inputs[0].age_s" equals 300

  Scenario: Zero demand is complete without any measurement
    Given a fresh project
    When I run "samya capacity --model stale.json --scenario zero-demand.json"
    Then it succeeds
    And the JSON output at "status" equals "complete"

  Scenario: Comparing the shared-index result with the baseline shows the drop
    Given a fresh project
    And I have run "samya capacity --model mirror.json --scenario outage.json > base.json"
    And I have run "samya capacity --model shared-index.json --scenario outage.json > shared.json"
    When I run "samya compare --baseline base.json --candidate shared.json"
    Then it succeeds
    And the JSON output at "deltas.recovered" equals -9

  @adversarial
  Scenario: A negative capacity is a validation error, not a result
    Given a fresh project
    When I run "samya capacity --model negative.json --scenario outage.json"
    Then the exit code is 2
    And the output contains "validation.negative_quantity"

  @adversarial
  Scenario: A future schema major is refused before anything is read
    Given a fresh project
    When I run "samya capacity --model future-major.json --scenario outage.json"
    Then the exit code is 2
    And the output contains "unsupported.schema_version"
