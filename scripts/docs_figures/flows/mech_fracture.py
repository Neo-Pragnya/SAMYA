"""Walkthrough: the exact fracture cascade from the command line (docs/mechanics/02-first-fracture.md)."""

SPECS = [
    {
        "id": "mech-fracture-cli",
        "title": "Break a three-strand rope from the command line",
        "subtitle": "Real commands and their real output. The files are in examples/mechanics/.",
        "rows": 17,
        "steps": [
            {
                "title": "Run the cascade",
                "text": "A model file and a scenario file in, one JSON record out.",
            },
            {
                "title": "Read the record",
                "text": "state, removed_batches, the ledger and two digests.",
            },
            {"title": "Same run in Python", "text": "Every round: forces as exact fractions."},
            {
                "title": "Change the load",
                "text": "9 N holds, 9.6 N breaks one strand, 10.5 N all three.",
            },
        ],
        "session": [
            {"cmd": "cd examples/mechanics", "step": 0},
            {
                "cmd": "samya fracture --model three-cables.json --scenario force-10.5.json --indent 2",
                "step": 0,
                "out": [
                    "{",
                    "…",
                    '  "removed_batches": [',
                    "…",
                    {
                        "text": '  "result_sha256": "7224a230d0d0cb72c1aa92005fe40858186241ad815eea1c42255bf66c515cce",',
                        "tone": "accent",
                    },
                    "…",
                    {"text": '  "state": "no_load_path",', "tone": "err"},
                    '  "surviving": [],',
                    "…",
                    "}",
                ],
                "pause": 1.4,
            },
            {
                "cmd": "",
                "step": 1,
                "note": "no_load_path: all three strands broke; 21/2 N (10.5 N) is unmet",
                "pause": 1.0,
            },
            {
                "cmd": "python first_fracture.py",
                "step": 2,
                "out": [
                    "round 1: plate moved 7/20 m, support carries 21/2 N",
                    {"text": "  A: force 7/2 N, strength 3 N -> BREAKS", "tone": "err"},
                    "  B: force 7/2 N, strength 5 N -> holds",
                    "  C: force 7/2 N, strength 8 N -> holds",
                    "  removed: A",
                    "round 2: plate moved 21/40 m, support carries 21/2 N",
                    {"text": "  B: force 21/4 N, strength 5 N -> BREAKS", "tone": "err"},
                    "…",
                    {"text": "state:           no_load_path", "tone": "err"},
                    "…",
                    {
                        "text": "result_sha256:   7224a230d0d0cb72c1aa92005fe40858186241ad815eea1c42255bf66c515cce",
                        "tone": "accent",
                    },
                ],
                "pause": 1.4,
            },
            {
                "cmd": "",
                "step": 2,
                "note": "the same result_sha256 as the command line: one code path",
                "pause": 0.8,
            },
            {
                "cmd": "python rope_three_strands.py",
                "step": 3,
                "out": [
                    {"text": "load 9 N: equilibrium", "tone": "ok"},
                    "…",
                    {"text": "load 9.6 N: equilibrium", "tone": "ok"},
                    "  broke:     A",
                    "…",
                    {"text": "load 10.5 N: no_load_path", "tone": "err"},
                    "  broke:     A then B then C",
                    "  surviving: none",
                    "  carried:   0 N",
                ],
                "pause": 1.6,
            },
        ],
    },
]
