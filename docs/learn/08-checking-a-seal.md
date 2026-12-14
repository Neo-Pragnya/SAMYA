# 8. Checking a seal

A result you store today may be read next month by someone who needs to know it was not edited, and that it
answers the inputs it claims to. SAMYA **seals** every result: it carries SHA-256 digests of its inputs and of
itself. This page shows how the seal is made, checks one by hand with nothing but Python's standard library, and
shows SAMYA refusing an edited result. It takes about fifteen minutes.

## How a result is sealed

![The guide-mirror result without its result_sha256 field is written as canonical JSON: sorted keys, no spaces, ASCII only, 993 bytes. Its SHA-256 is 0a254a7c27f39d3465b30afe0bcbae6436aebc710a1ae0ccd7281faf96ce833c, exactly the result_sha256 it carries. model_sha256 and scenario_sha256 combine into input_sha256 82c8a001772b5c8adbd6ab747074fd2730cba1838ce27bdebca14e48e6e9eeda. Changing recovered from 15 to 16 makes samya.compare refuse the result with validation.result_digest_mismatch.](../assets/figures/seal.svg)

1. Take the result as a JSON object and leave out the one field `result_sha256`.
2. Write it as **canonical JSON**: keys sorted, no spaces, every non-ASCII character escaped. The same object
   always gives the same bytes.
3. The SHA-256 of those bytes is `result_sha256`.

The inputs are sealed the same way. `model_sha256` and `scenario_sha256` are the digests of the canonical model
and scenario documents, and `input_sha256` is the digest of `{"model": model_sha256, "scenario": scenario_sha256}`.
So two results with the same `input_sha256` answer the same question, and a result whose `result_sha256` does not
recompute has been changed.

## Check one by hand

[`examples/check_seal.py`](../../examples/check_seal.py) reads the result the command line printed on
[page 9](09-command-line.md) (`examples/cli/expected/capacity.txt`) and recomputes its seal. The first half uses
only `hashlib` and `json`, so a reviewer can check a result without installing SAMYA:

<!-- include: examples/check_seal.py -->
```python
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
```

Run it from the `examples` folder of a clone ([page 2](02-first-run.md#step-3-write-the-first-script) says how
to get one). With only `pip install samya`, save a result first, using the model and scenario files from
[page 4](04-first-capacity-question.md): `samya capacity --model mirror-model.json --scenario outage.json
--indent 2 > capacity.txt`, and change the path in the script to `capacity.txt`. From the clone it prints:

<!-- include: examples/expected/check_seal.txt -->
```text
stored:     0a254a7c27f39d3465b30afe0bcbae6436aebc710a1ae0ccd7281faf96ce833c
recomputed: 0a254a7c27f39d3465b30afe0bcbae6436aebc710a1ae0ccd7281faf96ce833c
seal holds: True
after an edit: False
input seal holds: True
compare refused the edited result: validation.result_digest_mismatch
```

- The stored and recomputed digests match: the seal holds.
- After `recovered` is changed from 15 to 16, the digest no longer matches.
- `samya.digest(...)` computes the digest of any JSON value the same way; applied to the two input digests it
  gives `input_sha256`.
- `samya.compare` checks both results' seals before it compares anything, and refuses the edited one with
  `validation.result_digest_mismatch`.

`json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=True)` is canonical for results that hold
only strings, integers, booleans, `null`, lists and objects, which covers capacity and logistics results. Results
with floating-point numbers (the mechanics solvers) need SAMYA's float format; the
[architecture page](../concepts/architecture.md) defines it.

## What a seal does and does not prove

A seal proves that the result is byte-for-byte the one that was sealed, and which inputs it names. It does not
prove who produced it: anyone can compute a SHA-256. To prove that a result came from your system, store the
digest somewhere you control (a database row, a signed log) when the result is produced, or sign it with your own
key.

A seal also does not make the inputs true. If the model says the mirror serves 35 reads/min and it really serves
45, the sealed answer is exactly right about the wrong numbers. Keep the model's sources with it (`sources` in
the model) so a reader can check them.

## Compare two results

`samya.compare(baseline, candidate)` checks both seals, then reports what changed, with `deltas` as candidate
minus baseline. It works on capacity and fracture results. [Page 9](09-command-line.md) shows it on the command
line with two real results.

## What you learned

- `result_sha256` is the SHA-256 of the result's canonical JSON without that field.
- `input_sha256` ties a result to its model and scenario.
- A seal can be checked with the standard library alone; `samya.compare` checks seals before comparing.
- A seal proves the bytes are unchanged, not who made them or whether the inputs were right.

## Next

[9. The command line](09-command-line.md): ask questions and compare results without writing Python.
