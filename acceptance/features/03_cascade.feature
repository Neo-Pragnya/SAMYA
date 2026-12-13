@cap_sam_cascade
Feature: Rupture protocols
  Three cables of 10 N/m with strengths 3, 3 and 8 N under a 9.6 N load.

  Scenario: Batch removes A and B together, then C
    Given a fresh project
    When I run "samya fracture --model three-cables-weak.json --scenario force-9.6.json"
    Then it succeeds
    And the JSON output at "removed_batches" equals [["A", "B"], ["C"]]

  Scenario: Sequential largest overload removes A, then B, then C
    Given a fresh project
    When I run "samya fracture --model three-cables-weak.json --scenario force-9.6-sequential.json"
    Then it succeeds
    And the JSON output at "removed_batches" equals [["A"], ["B"], ["C"]]

  Scenario: An exhausted solve budget is resource-limited and asserts no new fracture
    Given a fresh project
    When I run "samya fracture --model three-cables.json --scenario force-10.5-budget-2.json"
    Then it succeeds
    And the JSON output at "state" equals "resource_limited"
    And the JSON output at "removed_batches" equals [["A"], ["B"]]
    And the JSON output at "diagnostics.pending_active" equals ["C"]
