"""Walkthrough: the paired benchmark comparison from the command line (docs/concepts/benchmark-protocol.md)."""

SPECS = [
    {
        "id": "mech-benchmark-cli",
        "title": "Compare a candidate with a baseline",
        "subtitle": "Real commands and their real output. The files are in examples/mechanics/.",
        "rows": 21,
        "steps": [
            {
                "title": "Evaluate",
                "text": "A frozen manifest and the observed outcomes in, a report out.",
            },
            {
                "title": "Read the verdict",
                "text": "9 wins, 1 loss of 20: the sum is -11, so retain_baseline.",
            },
            {
                "title": "What-ifs",
                "text": "An abstention adds an implied coverage check; a late feature is excluded.",
            },
        ],
        "session": [
            {"cmd": "cd examples/mechanics", "step": 0},
            {
                "cmd": "samya benchmark --manifest incidents-manifest.json --observations incidents-observations.json --indent 2",
                "step": 0,
                "out": [
                    "{",
                    '  "adoption": {',
                    '    "checks": [',
                    "      {",
                    {"text": '        "met": false,', "tone": "err"},
                    '        "observed": "-11",',
                    '        "required": "0",',
                    '        "rule": "min_aggregate_change"',
                    "      }",
                    "    ],",
                    {"text": '    "verdict": "retain_baseline"', "tone": "warn"},
                    "  },",
                    '  "aggregate_change": "-11",',
                    "…",
                    "}",
                ],
                "pause": 1.4,
            },
            {
                "cmd": "",
                "step": 1,
                "note": "the loss is kept: negative_results lists i10 with improvement -20",
                "pause": 0.9,
            },
            {
                "cmd": "python benchmark_compare.py",
                "step": 2,
                "out": [
                    {"text": "1. all known: verdict retain_baseline", "tone": "warn"},
                    "…",
                    {"text": "2. i10 abstains: verdict retain_baseline", "tone": "warn"},
                    "  wins 9, losses 0, ties 0, abstained 1, missing 0 (population 10)",
                    "  win_rate 1/1, coverage 9/10, aggregate_change 9",
                    "  negative_results: []",
                    "  check: {'met': True, 'observed': '9', 'required': '0', 'rule': 'min_aggregate_change'}",
                    {
                        "text": "  check: {'declared': False, 'met': False, 'observed': '9/10', 'required': '1/1', 'rule': 'min_coverage'}",
                        "tone": "accent",
                    },
                    "3. i09 saw the future: verdict retain_baseline",
                    "…",
                    {
                        "text": "  excluded feature: queue_depth on i09, late by 300 s",
                        "tone": "accent",
                    },
                    "…",
                ],
                "pause": 1.8,
            },
        ],
    },
]
