"""Walkthrough: the elastic experiment from a manifest file (docs/mechanics/06-elastic-experiment.md)."""

SPECS = [
    {
        "id": "mech-elastic-cli",
        "title": "Run the elastic experiment",
        "subtitle": "Real commands and their real output. The files are in examples/mechanics/.",
        "rows": 17,
        "steps": [
            {
                "title": "Run the manifest",
                "text": "samya elastic: one frozen manifest in, one sealed run out.",
            },
            {
                "title": "Read the run",
                "text": "9 bonds broke; status valid; the run_id names the manifest.",
            },
            {
                "title": "Controls and display",
                "text": "Zero crowding and no fracture break nothing.",
            },
        ],
        "session": [
            {"cmd": "cd examples/mechanics", "step": 0},
            {
                "cmd": "samya elastic --manifest crowding-50.json --indent 2",
                "step": 0,
                "out": [
                    "{",
                    "…",
                    '  "broken_bonds": [',
                    '    "a00004_00004",',
                    "…",
                    '  "connected_components": 1,',
                    "…",
                    {
                        "text": '  "run_id": "260a0445febf3e107fca83909bfe1c00e8154b758e8ef3c884e4c1cfe35520e4",',
                        "tone": "accent",
                    },
                    '  "schema": "samya.elastic-run/1",',
                    "…",
                    {"text": '  "status": "valid",', "tone": "ok"},
                    "…",
                    "}",
                ],
                "pause": 1.4,
            },
            {
                "cmd": "",
                "step": 1,
                "note": "valid: equilibrium was reached and no triangle turned inside out",
                "pause": 0.9,
            },
            {
                "cmd": "python elastic_experiment.py",
                "step": 2,
                "out": [
                    {"text": "treatment: valid", "tone": "ok"},
                    "  run_id:               260a0445febf3e10...",
                    {"text": "  broken_bonds:         9", "tone": "err"},
                    "…",
                    "zero crowding: valid",
                    "…",
                    "  broken_bonds:         0",
                    "…",
                    "display of 260a0445febf3e10... (display_sensitivity)",
                    "  bandwidth 0.15 m: 22 mode(s)",
                    "  bandwidth 0.6 m: 1 mode(s)",
                    "  bandwidth 2.0 m: 1 mode(s)",
                    {"text": "  mode_count_varies: True", "tone": "warn"},
                ],
                "pause": 1.8,
            },
        ],
    },
]
