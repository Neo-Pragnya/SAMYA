@cap_int_routes
Feature: Route eligibility before ranking, with a shared reader
  B has 15 spare, C has 40 spare but serves the wrong revision, and both read an index with 6 spare calls/min.

  Scenario: INT-ROUTES-AC01 the ineligible mirror gets nothing and B is held to the index
    Given a fresh project
    When I run "samya capacity --model routes-r7.json --scenario routes-r7-request.json"
    Then it succeeds
    And the JSON output at "allocations[0].route" equals "B"
    And the JSON output at "allocations[0].recovered" equals 6
    And the JSON output at "allocations[1].recovered" equals 0
    And the JSON output at "limiting[0].kind" equals "eligibility"
