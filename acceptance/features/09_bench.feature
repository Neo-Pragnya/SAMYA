@cap_sam_bench
Feature: Paired comparison against a declared baseline
  Ten frozen incidents. The candidate improves nine by one and loses twenty on the tenth.

  Scenario: SAM-BENCH-AC01 SAM-BENCH-AC04 nine wins, aggregate -11, and the loss is kept
    Given a fresh project
    When I run "samya benchmark --manifest bench-manifest.json --observations bench-observations.json"
    Then it succeeds
    And the JSON output at "win_rate.fraction" equals "9/10"
    And the JSON output at "aggregate_change" equals "-11"
    And the JSON output at "negative_results[0].unit" equals "i10"
    And the JSON output at "adoption.verdict" equals "retain_baseline"

  Scenario: SAM-BENCH-AC03 a late feature is excluded under the exclude policy
    Given a fresh project
    When I run "samya benchmark --manifest bench-manifest-exclude.json --observations bench-leaked.json"
    Then it succeeds
    And the JSON output at "excluded_features[0].feature" equals "queue_depth"
    And the JSON output at "units[0].outcome" equals "abstained"

  @adversarial
  Scenario: SAM-BENCH-AC03 a late feature rejects the run under the reject policy
    Given a fresh project
    When I run "samya benchmark --manifest bench-manifest.json --observations bench-leaked.json"
    Then the exit code is 2
    And the output contains "validation.temporal_leakage"
