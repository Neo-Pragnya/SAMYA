@cap_int_release
Feature: A clean install runs the declared SAMYA suites offline
  The wheel installs into an empty environment and runs the capacity and fracture conformance suites and these
  scenarios with no other package, no network and no credentials.

  Scenario: INT-RELEASE-AC01 the CLI reports the version being released
    When I run "samya --version"
    Then it succeeds
    And the output names the package version

  Scenario: INT-RELEASE-AC01 the package imports nothing outside the standard library
    When I run "python $REPO/examples/guide_mirror.py"
    Then it succeeds
    And the output contains "recovered 6, unmet 24"
    And the output does not contain "non-stdlib module"

  Scenario: INT-RELEASE-AC01 the capacity and fracture golden vectors pass through the adapter
    When I run "python $REPO/conformance/run.py --suite all"
    Then it succeeds
    And the JSON output at "passing_vectors" equals 15
    And the JSON output at "failures" equals []

  Scenario: INT-RELEASE-AC01 the adapter subcommand follows the runner protocol
    When I run "samya conformance-adapter" with input:
      """
      {"operation": "capacity", "input": {"demand": 30, "capacity": 50, "used": 35, "eligible": true, "unit": "reads/min", "shared_headroom": 6}}
      """
    Then it succeeds
    And the JSON output at "recovered" equals 6
    And the JSON output at "unmet" equals 24

  Scenario: INT-RELEASE-AC01 no credential is needed or read
    Given a fresh project
    And the environment variable "UV_PUBLISH_TOKEN" is "must-not-be-needed"
    When I run "env -u UV_PUBLISH_TOKEN samya capacity --model mirror.json --scenario outage.json"
    Then it succeeds
