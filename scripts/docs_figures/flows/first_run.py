"""Walkthrough: install SAMYA and run the first example (docs/learn/02-first-run.md, README)."""

SPECS = [
    {
        "id": "first-run",
        "title": "Install SAMYA and run a first capacity question",
        "subtitle": "Real commands and their real output. examples/first_run.py is in the repository.",
        "rows": 24,
        "steps": [
            {
                "title": "Install",
                "text": "One wheel per platform serves Python 3.11 and later (abi3).",
            },
            {
                "title": "Check the version",
                "text": "The samya command is on your PATH after the install.",
            },
            {
                "title": "Run the example",
                "text": "30 reads/min lose their route; the mirror has 15 spare.",
            },
            {
                "title": "Read the answer",
                "text": "partial: 15 recovered, 15 unmet, the mirror's capacity binds.",
            },
        ],
        "session": [
            {
                "cmd": "pip install samya",
                "step": 0,
                "out": [
                    "Collecting samya",
                    "…",
                    "Downloading samya-0.1.0-cp311-abi3-macosx_11_0_arm64.whl (1.1 MB)",
                    "…",
                    "Installing collected packages: samya",
                    {"text": "Successfully installed samya-0.1.0", "tone": "ok"},
                ],
                "check": False,
                "captured": "a clean pip install in a new venv on macOS arm64, Python 3.13, 2026-12-13; it needs "
                "the network, so the check does not re-run it",
            },
            {"cmd": "samya --version", "step": 1, "out": ["samya 0.1.0"]},
            {"cmd": "cd examples", "step": 2},
            {
                "cmd": "python first_run.py",
                "step": 2,
                "out": [
                    {"text": "status:     partial", "tone": "warn"},
                    "decided by: capacity_bound",
                    "recovered:  15 reads/min",
                    "unmet:      15 reads/min",
                    {"text": "limited by: route_capacity 'mirror', 15 available", "tone": "accent"},
                    "input:      82c8a001772b5c8adbd6ab747074fd2730cba1838ce27bdebca14e48e6e9eeda",
                    "result:     5568ea7294032fd79accf37e1a71e45c00b40ac6f7f2e6f5233843997dd324bc",
                ],
                "pause": 1.6,
            },
            {
                "cmd": "",
                "step": 3,
                "note": "recovered + unmet = demand: 15 + 15 = 30",
                "pause": 1.2,
            },
        ],
    },
]
