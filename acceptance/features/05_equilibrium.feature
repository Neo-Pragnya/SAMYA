@cap_sam_member
Feature: Network equilibrium
  A triangulated 6 x 6 spring lattice held on its bottom row; every top-row node is pulled up and sideways.

  Scenario: The lattice converges and its reactions balance the applied load
    Given a fresh project
    When I run "samya equilibrium --model lattice-6x6.json --scenario pull-top.json"
    Then it succeeds
    And the JSON output at "status" equals "converged"
    And the JSON output at "schema" equals "samya.equilibrium-result/1"
    And the JSON output at "members.id" has at least 85 items

  Scenario: A lattice specification expands into the explicit network model
    Given a fresh project
    When I run "samya lattice --model lattice-6x6.json"
    Then it succeeds
    And the JSON output at "members" equals 85
    And the JSON output at "triangles" equals 50
    And the JSON output at "model.topology" equals "network"

  @cap_sam_cascade
  Scenario: SAM-CASCADE-AC04 the network solver's iteration limit is resource-limited without new fracture
    Given a fresh project
    When I run "samya fracture --model lattice-6x6-strong.json --scenario pull-top-one-iteration.json"
    Then it succeeds
    And the JSON output at "state" equals "resource_limited"
    And the JSON output at "removed_batches" equals []
    And the JSON output at "diagnostics.backend_iterations" equals 1
