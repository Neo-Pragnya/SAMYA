@cap_sam_elastic
Feature: Elastic data-space experiment
  Seeded Gaussian samples ride on a 9 x 9 triangulated lattice held on its perimeter.

  Scenario: SAM-ELASTIC-AC02 zero crowding breaks nothing and keeps the geometry
    Given a fresh project
    When I run "samya elastic --manifest elastic-zero-crowding.json"
    Then it succeeds
    And the JSON output at "status" equals "valid"
    And the JSON output at "broken_bonds" equals []
    And the JSON output at "geometry.within_tolerance" equals true

  Scenario: SAM-ELASTIC-AC03 bandwidths on a saved run are display sensitivity under its run ID
    Given a fresh project
    And I have run "samya elastic --manifest elastic-crowded.json > run.json"
    When I run "samya elastic-display --run run.json --display display-three-bandwidths.json"
    Then it succeeds
    And the JSON output at "result_kind" equals "display_sensitivity"
    And the JSON output at "estimates" has at least 3 items
