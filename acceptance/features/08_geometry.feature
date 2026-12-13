@cap_sam_geometry
Feature: Component counts of a distance graph
  Two triangles with unit edges are joined by one bridge of length 4.

  Scenario: SAM-GEOMETRY-AC01 SAM-GEOMETRY-AC02 counts are 6, 2, 2 and 1 at thresholds 0, 1, 3.99 and 4
    Given a fresh project
    When I run "samya components --graph geometry-six.json --query geometry-thresholds.json"
    Then it succeeds
    And the JSON output at "thresholds[0].components" equals 6
    And the JSON output at "thresholds[1].components" equals 2
    And the JSON output at "thresholds[2].threshold" equals "3.99"
    And the JSON output at "thresholds[2].components" equals 2
    And the JSON output at "thresholds[3].components" equals 1
