"""Walkthroughs of the samya command line (docs/learn/09-command-line.md, docs/reference/cli.md, README).

Every checked command runs in examples/cli, on the JSON files committed there.
"""

SPECS = [
    {
        "id": "cli-capacity",
        "title": "Ask the capacity question from the command line",
        "subtitle": "samya capacity reads a model and a scenario from JSON files and prints the result as JSON.",
        "rows": 28,
        "steps": [
            {
                "title": "Go to the files",
                "text": "mirror-model.json: one route, capacity 50, used 35. outage.json: 30 reads/min lost.",
            },
            {
                "title": "Run samya capacity",
                "text": "--model and --scenario name the two files; --indent 2 makes the JSON readable.",
            },
            {
                "title": "Read the answer",
                "text": "status partial, recovered 15, unmet 15; the mirror's own capacity is the limit.",
            },
            {
                "title": "Keep the seal",
                "text": "result_sha256 is the same digest the Python example printed.",
            },
        ],
        "session": [
            {"cmd": "cd examples/cli", "step": 0},
            {
                "cmd": "samya capacity --model mirror-model.json --scenario outage.json --indent 2",
                "step": 1,
                "out": [
                    "{",
                    "…",
                    '  "decided_by": "capacity_bound",',
                    '  "demand": 30,',
                    "…",
                    '  "limiting": [',
                    "    {",
                    '      "available": 15,',
                    '      "id": "mirror",',
                    '      "kind": "route_capacity"',
                    "    }",
                    "  ],",
                    "…",
                    '  "recovered": 15,',
                    {
                        "text": '  "result_sha256": "76e600937e0386fa874739da8c9196f330d0a62e190be9387c24c831f3d2804e",',
                        "tone": "accent",
                    },
                    "…",
                    {"text": '  "status": "partial",', "tone": "warn"},
                    '  "unit": "reads/min",',
                    '  "unmet": 15,',
                    '  "window": null',
                    "}",
                ],
                "pause": 1.6,
            },
            {
                "cmd": "",
                "step": 2,
                "note": "recovered 15 + unmet 15 = demand 30; '…' marks lines left out here",
                "pause": 1.0,
            },
            {
                "cmd": "",
                "step": 3,
                "note": "the full output is examples/cli/expected/capacity.txt",
                "pause": 1.2,
            },
        ],
    },
    {
        "id": "cli-refused",
        "title": "A refused input: exit status 2 and one error object",
        "subtitle": "SAMYA checks the input before it solves. A negative capacity is refused, not guessed at.",
        "rows": 12,
        "steps": [
            {
                "title": "A bad model",
                "text": 'negative-model.json says "capacity": -50 for the mirror route.',
            },
            {
                "title": "Run it",
                "text": "The command prints one JSON error object and exits with status 2.",
            },
            {
                "title": "Read the error",
                "text": "code names the rule; path points at the field: /model/routes/0/capacity.",
            },
        ],
        "session": [
            {"cmd": "cd examples/cli", "step": 0},
            {
                "cmd": "samya capacity --model negative-model.json --scenario outage.json",
                "step": 1,
                "expect_exit": 2,
                "out": [
                    {
                        "text": '{"error": {"code": "validation.negative_quantity", "message": '
                        '"validation.negative_quantity: must be a nonnegative integer, found -50 '
                        '(at /model/routes/0/capacity)", "path": "/model/routes/0/capacity"}}',
                        "tone": "err",
                    }
                ],
                "pause": 1.6,
            },
            {
                "cmd": "",
                "step": 2,
                "note": "exit status 2: the input was refused, so there is no result and no seal",
                "pause": 1.4,
            },
        ],
    },
    {
        "id": "cli-compare",
        "title": "Compare two results",
        "subtitle": "The same outage before and after the shared index (headroom 6) was added to the model.",
        "rows": 27,
        "steps": [
            {
                "title": "Two saved results",
                "text": "expected/capacity.txt (route only) and expected/capacity_index.txt (with the index).",
            },
            {
                "title": "Run samya compare",
                "text": "--baseline is the old result, --candidate the new one.",
            },
            {
                "title": "What changed",
                "text": "recovered fell by 9 and unmet rose by 9; the limit moved from the route to the index.",
            },
            {
                "title": "What stayed the same",
                "text": "status is partial in both; same scenario and solver, different model.",
            },
        ],
        "session": [
            {"cmd": "cd examples/cli", "step": 0},
            {
                "cmd": "samya compare --baseline expected/capacity.txt --candidate expected/capacity_index.txt --indent 2",
                "step": 1,
                "out": [
                    "{",
                    '  "baseline_sha256": "76e600937e0386fa874739da8c9196f330d0a62e190be9387c24c831f3d2804e",',
                    '  "candidate_sha256": "aecc19cd5b7375b1bff725a0ab7d16cb78fd6ee4e58b8f008ef61b8844a74cd4",',
                    {"text": '  "changed": [', "tone": "accent"},
                    '    "recovered",',
                    '    "unmet",',
                    '    "limiting"',
                    "  ],",
                    {"text": '  "deltas": {', "tone": "accent"},
                    '    "recovered": -9,',
                    '    "unmet": 9',
                    "  },",
                    "…",
                    '  "same_model": false,',
                    '  "same_scenario": true,',
                    '  "same_solver": true,',
                    '  "schema": "samya.comparison/1"',
                    "}",
                ],
                "pause": 1.6,
            },
            {
                "cmd": "",
                "step": 2,
                "note": "deltas are candidate minus baseline: 6 - 15 = -9 recovered, 24 - 15 = 9 unmet",
                "pause": 1.0,
            },
            {
                "cmd": "",
                "step": 3,
                "note": "same_model false: only the model changed between the two runs",
                "pause": 1.2,
            },
        ],
    },
]
