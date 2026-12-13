@cap_sam_fracture
Feature: Exact parallel fracture
  Three cables of 10 N/m with strengths 3, 5 and 8 N.

  Scenario: At 9 N a force equal to strength survives
    Given a fresh project
    When I run "samya fracture --model three-cables.json --scenario force-9.json"
    Then it succeeds
    And the JSON output at "state" equals "equilibrium"
    And the JSON output at "removed_batches" equals []

  Scenario: At 9.6 N only A breaks and the reaction is 48/5
    Given a fresh project
    When I run "samya fracture --model three-cables.json --scenario force-9.6.json"
    Then it succeeds
    And the JSON output at "reaction_N" equals "48/5"

  Scenario: At 10.5 N the cables fail in order and no load path remains
    Given a fresh project
    When I run "samya fracture --model three-cables.json --scenario force-10.5.json"
    Then it succeeds
    And the JSON output at "state" equals "no_load_path"
    And the JSON output at "removed_batches" equals [["A"], ["B"], ["C"]]

  Scenario: Holding the extension at 0.35 m breaks only A and leaves a 7 N reaction
    Given a fresh project
    When I run "samya fracture --model three-cables.json --scenario extension-0.35.json"
    Then it succeeds
    And the JSON output at "reaction_N" equals "7"
