"""Walkthrough: solve the two-bar truss from the command line and from Python (docs/mechanics/04-solve-a-truss.md)."""

SPECS = [
    {
        "id": "mech-network-solve",
        "title": "Solve a two-bar truss",
        "subtitle": "Real commands and their real output. The files are in examples/mechanics/.",
        "rows": 17,
        "steps": [
            {"title": "Solve", "text": "samya equilibrium: a network model and a load scenario."},
            {
                "title": "Read the status",
                "text": "converged in 3 Newton iterations; both bars in compression.",
            },
            {
                "title": "Three loads in Python",
                "text": "Forces, reactions, energy, printed to fixed decimals.",
            },
            {"title": "A bad rule", "text": "A tolerance of zero is refused with exit status 2."},
        ],
        "session": [
            {"cmd": "cd examples/mechanics", "step": 0},
            {
                "cmd": "samya equilibrium --model two-bar.json --scenario press-down.json --indent 2",
                "step": 0,
                "out": [
                    "{",
                    "…",
                    '    "newton_iterations": 3,',
                    "…",
                    '    "stop_reason": "residual_within_tolerance",',
                    "…",
                    '    "state": [',
                    {"text": '      "compression",', "tone": "err"},
                    {"text": '      "compression"', "tone": "err"},
                    "…",
                    {"text": '  "status": "converged",', "tone": "ok"},
                    "…",
                    "}",
                ],
                "pause": 1.4,
            },
            {
                "cmd": "",
                "step": 1,
                "note": "status first: converged means the leftover force is below the threshold",
                "pause": 0.9,
            },
            {
                "cmd": "python two_bar_truss.py",
                "step": 2,
                "out": [
                    {"text": "load down (0.0, -120.0) N: converged", "tone": "ok"},
                    "  member a:  -100.36 N  compression length 2.4950 m  energy 0.2518 J",
                    "  member b:  -100.36 N  compression length 2.4950 m  energy 0.2518 J",
                    "  support L pushes back (+80.45, +60.00) N",
                    "  support R pushes back (-80.45, +60.00) N",
                    "…",
                    {"text": "load up (0.0, 120.0) N: converged", "tone": "ok"},
                    "  member a:   +99.65 N  tension     length 2.5050 m  energy 0.2482 J",
                    "…",
                ],
                "pause": 1.4,
            },
            {
                "cmd": "samya equilibrium --model two-bar.json --scenario zero-tolerance.json",
                "step": 3,
                "expect_exit": 2,
                "out": [
                    {
                        "text": '{"error": {"code": "validation.domain", "message": "validation.domain: absolute_N + relative * reference_force_N must be positive for a floating-point solve (at /scenario/tolerance)", "path": "/scenario/tolerance"}}',
                        "tone": "err",
                    }
                ],
                "pause": 1.4,
            },
        ],
    },
]
