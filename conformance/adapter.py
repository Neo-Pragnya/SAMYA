"""Conformance adapter for the specification runner: calls only SAMYA's public API.

    python <vault>/Lab/check_specs.py --suite capacity --adapter conformance/adapter.py

The runner starts this file with its own interpreter, so run the runner from an environment where ``samya``
is installed.
"""

import samya.conformance

raise SystemExit(samya.conformance.adapter_main())
