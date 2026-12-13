@cap_sam_member
Feature: Member laws, residual and reactions
  A cable of rest length 2 m and stiffness 100 N/m runs from a fixed support at 0 m to a node at 2.1 m.

  Scenario: The cable carries 10 N; with 10 N applied the free end balances and the support reacts -10 N
    Given a fresh project
    When I run "samya members --model one-cable.json --scenario ten-newtons.json"
    Then it succeeds
    And the JSON output at "status" equals "balanced"
    And the JSON output at "members[0].state" equals "taut"
    And the JSON output at "nodes[1].supported" equals true
    And the output matches "\"signed_force_N\": 10\.0000000000"
    And the output matches "\"reaction_N\": \[-10\.0000000000"

  @adversarial
  Scenario: Coincident nodes are rejected and the member is named
    Given a fresh project
    When I run "samya members --model coincident.json --scenario ten-newtons.json"
    Then the exit code is 2
    And the output contains "validation.coincident_nodes"
