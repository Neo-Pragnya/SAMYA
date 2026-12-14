# 2. Install SAMYA and run your first example

This page takes you from nothing to a real SAMYA answer on your own machine in about five minutes: install the
package, check it works, run a short script, and read every line it prints. At the end you change one number and
watch SAMYA refuse to guess.

You need Python 3.11 or newer and a terminal. If `python --version` prints 3.10 or older, install a newer Python
first.

## The whole page in one picture

![A terminal installs samya with pip, prints the installed version for samya --version, then runs python first_run.py, which prints status partial, decided by capacity_bound, recovered 15 reads/min, unmet 15 reads/min, limited by route_capacity 'mirror' with 15 available, and the input and result digests.](../assets/flows/first-run.svg)

Every command and every line of output in that animation is real. The test suite re-runs the `samya` and
`python` commands and fails if their output ever changes.

## Step 1: install

<!-- not-run: installing needs the network; with --quiet a successful install prints nothing -->
```bash
pip install --quiet samya
```

`pip` downloads one file, a **wheel**: a ready-built package for your platform, with a name such as
`samya-<version>-cp311-abi3-<platform>.whl`. The `cp311-abi3` part means one wheel serves Python 3.11 and every
later version. SAMYA has no other dependencies, so nothing else is installed. With `--quiet`, pip prints nothing
when the install works. (An older pip may add a notice that a newer pip exists; that is about pip, not SAMYA.)
Leave out `--quiet` to see each step pip takes.

If you prefer a virtual environment (a private folder of packages for one project), create one first:

<!-- not-run: creates a folder on your machine; shown as a recipe, not as checked output -->
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install --quiet samya
```

## Step 2: check that it works

The install puts a `samya` command on your PATH.

<!-- include: examples/cli/version.cmd lines=2-2 -->
```bash
samya --version
```

<!-- include: examples/cli/expected/version.txt -->
```text
samya 0.1.1
```

If your shell says `samya: command not found`, the folder where pip puts commands is not on your PATH. Run
`python -m samya --version` instead: it is the same program.

## Step 3: write the first script

Save this as `first_run.py`. It is the guide-mirror case from [page 1](01-what-samya-is.md): a service lost its
primary route, 30 reads per minute must move to a mirror, and the mirror can serve 50 but already serves 35.
The file is also in the repository as [`examples/first_run.py`](../../examples/first_run.py). Later pages use
more files from the repository's `examples/` folder; to have them all, clone it
(`git clone https://github.com/Neo-Pragnya/SAMYA.git`) and run those examples from `SAMYA/examples`.

<!-- include: examples/first_run.py -->
```python
"""Your first SAMYA run: can a mirror absorb the traffic of a lost route?

A service reads from a primary route. The primary is lost, so 30 reads/min must move to the mirror. The mirror
can serve 50 reads/min and already serves 35. The numbers are synthetic.

    python first_run.py
"""

import samya

# The model: what exists and what is measured. One route, "mirror", in reads per minute.
model = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=(samya.Route(id="mirror", capacity=50, used=35),),
)

# The scenario: what happened. 30 reads/min lost their route; the mirror is the approved fallback.
outage = samya.OutageScenario(
    scenario_id="primary-lost",
    lost_route="primary",
    demand=30,
    unit="reads/min",
    fallback_routes=("mirror",),
    eligibility={"mirror": True},
)

result = samya.allocate_capacity(model, outage)

print(f"status:     {result.status.value}")
print(f"decided by: {result.decided_by}")
print(f"recovered:  {result.recovered} {result.unit}")
print(f"unmet:      {result.unmet} {result.unit}")
for limit in result.limiting:
    print(f"limited by: {limit.kind} {limit.id!r}, {limit.available} available")
print(f"input:      {result.input_sha256}")
print(f"result:     {result.result_sha256}")
```

What each part does:

- `samya.CapacityModel(...)` is the **model**: what exists and what was measured. `model_id` is a name you
  choose. `unit` is the one rate unit every number in this model uses. The model has one `Route`, `mirror`,
  with `capacity=50` (the most it can serve) and `used=35` (what it serves already).
- `samya.OutageScenario(...)` is the **scenario**: what happened. `demand=30` reads/min lost their route
  (`lost_route="primary"`). `fallback_routes` lists where that demand may go, and `eligibility` says, for each
  fallback, whether you approve it. SAMYA never decides that for you.
- `samya.allocate_capacity(model, outage)` runs the calculation in SAMYA's Rust core and returns an
  `AllocationResult`.

## Step 4: run it and read every line

<!-- not-run: the same command and output as the walkthrough above, which the test suite re-runs -->
```bash
python first_run.py
```

<!-- include: examples/expected/first_run.txt -->
```text
status:     partial
decided by: capacity_bound
recovered:  15 reads/min
unmet:      15 reads/min
limited by: route_capacity 'mirror', 15 available
input:      82c8a001772b5c8adbd6ab747074fd2730cba1838ce27bdebca14e48e6e9eeda
result:     76e600937e0386fa874739da8c9196f330d0a62e190be9387c24c831f3d2804e
```

| Line | Field | What it tells you |
|---|---|---|
| `status: partial` | `result.status` | Part of the demand fits. Always read this first. |
| `decided by: capacity_bound` | `result.decided_by` | What settled the answer: a capacity limit, not a missing number or an unapproved route. |
| `recovered: 15 reads/min` | `result.recovered` | How much of the 30 the mirror takes. |
| `unmet: 15 reads/min` | `result.unmet` | How much has nowhere to go. `recovered + unmet` is always the demand. |
| `limited by: route_capacity 'mirror', 15 available` | `result.limiting` | The limit that stopped it: the mirror's own capacity, with 15 available. To recover more, this is the number that would have to grow. |
| `input: 82c8…eeda` | `result.input_sha256` | A SHA-256 fingerprint of the model and the scenario. The same inputs give the same fingerprint on every machine. |
| `result: 76e6…804e` | `result.result_sha256` | A fingerprint of the whole result. If anyone edits the result, it no longer matches. |

You will get exactly these two fingerprints. They depend only on the inputs and the SAMYA version, never on
your machine, the time or the thread count.

## Step 5: make it unknown

Now pretend nobody measured how much the mirror already serves. Change `used=35` to `used=None`. The changed
script, [`examples/first_run_unknown.py`](../../examples/first_run_unknown.py), also replaces the `limited by`,
`input` and `result` lines with one that prints `missing_inputs`, and drops the unit after `None`:

<!-- include: examples/first_run_unknown.py lines=29-32 -->
```python
print(f"recovered:  {result.recovered}")
print(f"unmet:      {result.unmet}")
for missing in result.missing_inputs:
    print(f"missing:    {missing.input} ({missing.reason})")
```

It prints:

<!-- include: examples/expected/first_run_unknown.txt -->
```text
status:     unknown
decided by: missing_measurement
recovered:  None
unmet:      None
missing:    routes/mirror/used (unknown)
```

SAMYA does not treat the missing number as zero, which would have claimed 50 reads/min of spare. It does not
guess either. The status is `unknown`, `recovered` and `unmet` are `None`, and `missing_inputs` names the exact
field, `routes/mirror/used`, so you know what to measure. [Page 3](03-reading-a-result.md#unknown-is-not-zero)
explains why **unknown is not zero** in detail.

## Common mistakes

A wrong input never gives a result. It raises `samya.ValidationError`, whose `code` is stable (safe to test for
in your code) and whose `path` points at the field. [`examples/first_run_mistakes.py`](../../examples/first_run_mistakes.py)
makes three common mistakes on purpose:

<!-- include: examples/expected/first_run_mistakes.txt -->
```text
a float where an integer belongs
  code:    validation.invalid_number
  path:    /model/routes/0/capacity
  message: must be an integer that fits in 64 bits, found 50.0
demand in another unit
  code:    validation.units
  path:    /scenario/unit
  message: demand is in `reads/s` but the model is in `reads/min`; convert before allocating
eligibility left out
  code:    validation.field
  path:    /scenario/eligibility
  message: eligibility of fallback route `mirror` must be stated explicitly
```

- **`capacity=50.0`**: capacities and loads are whole numbers. Write `50`.
- **Different units**: SAMYA never converts units for you. Convert the demand to the model's unit first.
- **No eligibility**: every fallback needs an explicit `True` or `False`. An approval is never assumed.

## What you learned

- `pip install samya` installs one wheel with no dependencies; `samya --version` checks it.
- A capacity question is a `CapacityModel` (what exists), an `OutageScenario` (what happened) and one call,
  `samya.allocate_capacity`.
- The result's status, `decided_by`, `recovered`, `unmet` and `limiting` answer the question; the two digests
  identify the inputs and the result.
- A missing measurement gives `unknown` and names the field. A wrong input raises `ValidationError` with a code
  and a path.

## Next

[3. Reading a result](03-reading-a-result.md): every field of the `AllocationResult`, the units, the
assumptions, and why unknown is not zero.
