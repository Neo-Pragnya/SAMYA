@cap_sam_logistics
Feature: On-time delivery on a time-expanded network
  Thirty pallets must reach the hub by noon. An early flight carries 12, a ground route 8, and a later flight
  20 that lands at 12:15.

  Scenario: SAM-LOGISTICS-AC01 twenty arrive on time and ten are unmet by the cutoff
    Given a fresh project
    When I run "samya logistics --model logistics-network.json --scenario logistics-shipment.json"
    Then it succeeds
    And the JSON output at "on_time" equals 20
    And the JSON output at "unmet_by_cutoff" equals 10
    And the JSON output at "excluded_late[0].arc" equals "late-flight"
    And the JSON output at "conservation.balanced" equals true

  Scenario: SAM-LOGISTICS-AC02 a shared dock of 15 limits the on-time total
    Given a fresh project
    When I run "samya logistics --model logistics-dock-15.json --scenario logistics-shipment.json"
    Then it succeeds
    And the JSON output at "on_time" equals 15
    And the JSON output at "unmet_by_cutoff" equals 15
    And the JSON output at "limiting[0].kind" equals "vertex_capacity"

  Scenario: SAM-LOGISTICS-AC03 one second after an inclusive noon deadline is late
    Given a fresh project
    When I run "samya logistics --model logistics-late-ground.json --scenario logistics-shipment.json"
    Then it succeeds
    And the JSON output at "on_time" equals 12
    And the JSON output at "excluded_late[0].arc" equals "ground"
    And the JSON output at "excluded_late[0].late_by_s" equals 1
