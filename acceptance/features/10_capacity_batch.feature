@cap_sam_capacity
Feature: Many single-route capacity problems in one call
  Four rows: the mirror case, the shared-index case, an unknown capacity and zero demand.

  Scenario: Each row gets the same answer as the single call
    Given a fresh project
    When I run "samya capacity-many --columns batch-columns.json --options batch-options.json"
    Then it succeeds
    And the JSON output at "count" equals 4
    And the JSON output at "recovered[0]" equals 15
    And the JSON output at "recovered[1]" equals 6
    And the JSON output at "status[2]" equals "unknown"
    And the JSON output at "status[3]" equals "complete"

  @adversarial
  Scenario: A negative demand in any row is a validation error naming the row
    Given a fresh project
    When I run "samya capacity-many --columns batch-columns-negative.json --options batch-options.json"
    Then the exit code is 2
    And the output contains "/columns/demand/1"
