"""Check a sealed result: once without SAMYA, then with it.

cli/expected/capacity.txt is the result the command line printed for the guide-mirror outage. A result is sealed:
result_sha256 is the SHA-256 of the result's canonical JSON with that one field left out. Anyone can recompute it
with Python's standard library alone.

    python check_seal.py
"""

import hashlib
import json
from pathlib import Path


def canonical(value):
    """Canonical JSON: sorted keys, no spaces, ASCII escapes. (Results with floats need more care: see
    docs/concepts/architecture.md.)"""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


result = json.loads(Path("cli/expected/capacity.txt").read_text(encoding="utf-8"))
body = {key: value for key, value in result.items() if key != "result_sha256"}
digest = hashlib.sha256(canonical(body).encode("ascii")).hexdigest()
print("stored:    ", result["result_sha256"])
print("recomputed:", digest)
print("seal holds:", digest == result["result_sha256"])

# Change one number and the seal no longer matches.
body["recovered"] = 16
print(
    "after an edit:",
    hashlib.sha256(canonical(body).encode("ascii")).hexdigest() == result["result_sha256"],
)

# With SAMYA: the input seal is the digest of the two input digests, and compare() checks seals before it compares.
import samya  # noqa: E402

pair = {"model": result["model_sha256"], "scenario": result["scenario_sha256"]}
print("input seal holds:", samya.digest(pair) == result["input_sha256"])

sealed = samya.AllocationResult.from_dict(result)
edited = dict(result, recovered=16)
try:
    samya.compare(sealed, samya.AllocationResult.from_dict(edited))
except samya.ValidationError as error:
    print("compare refused the edited result:", error.code)
