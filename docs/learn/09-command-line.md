# 9. The command line

Everything SAMYA does from Python it also does from the `samya` command: read JSON files, print the result as
JSON. Use it in shell scripts, in CI jobs, or to try a model without writing code. This page asks the capacity
question from two files, shows what a refused input looks like, and compares two results. It takes about fifteen
minutes.

The files used here are in [`examples/cli/`](../../examples/cli/). Run the commands from that folder.

## Ask the capacity question

![A terminal in examples/cli runs samya capacity --model mirror-model.json --scenario outage.json --indent 2. The JSON result shows decided_by capacity_bound, demand 30, limiting route_capacity mirror with 15 available, recovered 15, result_sha256 0a254a7c…833c, status partial, unit reads/min, unmet 15.](../assets/flows/cli-capacity.svg)

The two input files are the model and the scenario from [page 4](04-first-capacity-question.md#the-same-model-as-json).
The command, from [`examples/cli/capacity.cmd`](../../examples/cli/capacity.cmd):

<!-- include: examples/cli/capacity.cmd lines=2-2 -->
```bash
samya capacity --model mirror-model.json --scenario outage.json --indent 2
```

The full output:

<!-- include: examples/cli/expected/capacity.txt -->
```json
{
  "allocations": [
    {
      "recovered": 15,
      "route": "mirror"
    }
  ],
  "assumptions": [
    "one approved fallback route; eligibility supplied by the caller",
    "equal cost per request; every request on the route consumes one unit of each listed shared resource",
    "integer rates in one unit over one frozen window",
    "no observation window declared in the model"
  ],
  "decided_by": "capacity_bound",
  "demand": 30,
  "eligibility_ref": null,
  "input_sha256": "82c8a001772b5c8adbd6ab747074fd2730cba1838ce27bdebca14e48e6e9eeda",
  "limiting": [
    {
      "available": 15,
      "id": "mirror",
      "kind": "route_capacity"
    }
  ],
  "lost_route": "primary",
  "missing_inputs": [],
  "model_id": "guide-mirror",
  "model_sha256": "d5aa7ba6a439a987c698b30e4d24473bd9148efddf1e276c2a0280afa1b3d400",
  "recovered": 15,
  "result_sha256": "0a254a7c27f39d3465b30afe0bcbae6436aebc710a1ae0ccd7281faf96ce833c",
  "scenario_id": "primary-lost",
  "scenario_sha256": "1c5769907e6ee8a708c0adcbfe677b23dd23118ef1ceaa62136a5daa29ac81a7",
  "schema": "samya.allocation-result/1",
  "solver": {
    "name": "samya.capacity.single-route",
    "version": "0.1.2"
  },
  "status": "partial",
  "unit": "reads/min",
  "unmet": 15,
  "window": null
}
```

This is the same result the Python example on page 2 printed, with the same `result_sha256`. The keys are
sorted. Without `--indent` the output is one compact line, which is easier to store or pipe into another
program.

Instead of two files you can give one request file holding `{"model": ..., "scenario": ...}` with
`--request FILE`. A file name of `-` reads from standard input.

## A refused input

![A terminal runs samya capacity --model negative-model.json --scenario outage.json. It prints one JSON error object: code validation.negative_quantity, message must be a nonnegative integer, found -50, path /model/routes/0/capacity. The exit status is 2.](../assets/flows/cli-refused.svg)

[`examples/cli/negative-model.json`](../../examples/cli/negative-model.json) gives the mirror a capacity of -50:

<!-- include: examples/cli/refused.cmd lines=2-2 -->
```bash
samya capacity --model negative-model.json --scenario outage.json
```

<!-- include: examples/cli/expected/refused.txt -->
```text
{"error": {"code": "validation.negative_quantity", "message": "must be a nonnegative integer, found -50", "path": "/model/routes/0/capacity"}}
```

The command writes the error to standard error and exits with status **2**. A script can test for it:

<!-- not-run: a shell recipe; the exit status 2 it relies on is checked by examples/cli/refused.cmd -->
```bash
if ! samya capacity --model negative-model.json --scenario outage.json > result.json 2> error.json; then
  echo "refused: $(python -c 'import json; print(json.load(open("error.json"))["error"]["code"])')"
fi
```

| Exit status | Meaning |
|---|---|
| 0 | A result was printed. Its status may still be `partial`, `unknown` or `resource_limited`: read it. |
| 2 | The input was refused, or a file could not be read (code `io`). One error object is on standard error. |

The error's `message` is the sentence alone, on the command line and in Python (`error.message`); `code` and
`path` are separate fields. A file that cannot be read gives code `io` and a message such as
`cannot read 'no-such-file.json': No such file or directory`
([troubleshooting](troubleshooting.md)). With `--indent N` the error object is indented like a result.

## Compare two results

[`examples/cli/mirror-model-index.json`](../../examples/cli/mirror-model-index.json) is the guide mirror with the
shared index from page 4 (headroom 6). Its result is in `expected/capacity_index.txt`. `samya compare` reads two
saved results, checks both seals, and reports what changed:

![A terminal runs samya compare with the baseline expected/capacity.txt and the candidate expected/capacity_index.txt. The comparison lists changed recovered, unmet and limiting, deltas recovered -9 and unmet 9, same_model false, same_scenario true, same_solver true.](../assets/flows/cli-compare.svg)

<!-- include: examples/cli/compare.cmd lines=2-2 -->
```bash
samya compare --baseline expected/capacity.txt --candidate expected/capacity_index.txt --indent 2
```

<!-- include: examples/cli/expected/compare.txt -->
```json
{
  "baseline_sha256": "0a254a7c27f39d3465b30afe0bcbae6436aebc710a1ae0ccd7281faf96ce833c",
  "candidate_sha256": "e321aee782250bf50a9c92bf4dcfabbaa3575341a7d9539883073a7438deca1b",
  "changed": [
    "recovered",
    "unmet",
    "limiting"
  ],
  "deltas": {
    "recovered": -9,
    "unmet": 9
  },
  "fields": {
    "limiting": {
      "baseline": [
        {
          "available": 15,
          "id": "mirror",
          "kind": "route_capacity"
        }
      ],
      "candidate": [
        {
          "available": 6,
          "id": "index",
          "kind": "shared_resource"
        }
      ],
      "changed": true
    },
    "missing_inputs": {
      "baseline": [],
      "candidate": [],
      "changed": false
    },
    "recovered": {
      "baseline": 15,
      "candidate": 6,
      "changed": true
    },
    "status": {
      "baseline": "partial",
      "candidate": "partial",
      "changed": false
    },
    "unmet": {
      "baseline": 15,
      "candidate": 24,
      "changed": true
    }
  },
  "kind": "allocation-result",
  "note": "deltas are candidate minus baseline; null when either side is unknown",
  "result_sha256": "57d70aa6f27aca41215d503cc347871d5e5c15a23c936fde77149b94a74266ab",
  "same_model": false,
  "same_scenario": true,
  "same_solver": true,
  "schema": "samya.comparison/1"
}
```

- `changed` lists the fields that differ: `recovered`, `unmet` and `limiting`.
- `deltas` are candidate minus baseline: recovered 6 − 15 = −9, unmet 24 − 15 = 9.
- `fields` shows each compared field on both sides. Here the limit moved from the mirror's capacity to the index.
- `same_model` is false and `same_scenario` true: only the model changed.
- The comparison is sealed too (`result_sha256`).

If either input's seal does not verify, `compare` refuses it with `validation.result_digest_mismatch`
([page 8](08-checking-a-seal.md)).

## Other commands

`samya --help` lists every command. The ones covered in this track:

| Command | What it answers |
|---|---|
| `samya capacity` | one capacity question (one or several routes) |
| `samya capacity-many` | many single-route questions given as columns |
| `samya logistics` | on-time delivery over a time-expanded network |
| `samya compare` | what changed between two results |

The [command-line reference](../reference/cli.md) lists the inputs of every command, including the mechanics
solvers.

## What you learned

- `samya capacity --model FILE --scenario FILE` prints the same sealed result as the Python call.
- Exit status 0 means a result was printed; 2 means the input was refused, with one JSON error on standard error.
- `samya compare` verifies two seals and reports changes and deltas.

## Next

[10. From a script or a service](10-scripts-and-services.md): batches, error handling and a service handler.
