# Command line

```
samya [--version] {capacity,fracture,members,compare,capacity-many,logistics,components,benchmark,
                   equilibrium,elastic-display,lattice,elastic,conformance-adapter} ...
```

| Command | Inputs | Output |
|---|---|---|
| `samya capacity` | `--request FILE` holding `{model, scenario}`, or `--model FILE --scenario FILE` | `samya.allocation-result/1` |
| `samya fracture` | as above | `samya.fracture-result/1` |
| `samya members` | as above | `samya.member-report/1` |
| `samya compare` | `--request FILE` holding `{baseline, candidate}`, or `--baseline FILE --candidate FILE` | `samya.comparison/1` |
| `samya conformance-adapter` | one `{operation, input}` object on stdin | the specification's projection |

`FILE` may be `-` for stdin. `--indent N` pretty-prints; the default is compact JSON. Error objects are always
one compact line, whatever `--indent` says.

![A terminal in examples/cli runs samya capacity --model mirror-model.json --scenario outage.json --indent 2; the result shows status partial, recovered 15, unmet 15, limiting route_capacity mirror with 15 available, and result_sha256 5568ea72…24bc.](../assets/flows/cli-capacity.svg)

Every command in [`examples/cli/`](../../examples/cli/) is re-run by `make examples-check` against its saved
output in `examples/cli/expected/`. [Learn 9](../learn/09-command-line.md) walks through them.

Exit codes: 0 on success; 2 on a SAMYA error (validation, unsupported version or feature, invalid JSON, an
unreadable file), with `{"error": {"code", "message", "path"}}` printed on stderr; an unreadable file has code
`io`. The `message` starts with the code and ends with `(at <path>)`, unlike the Python exception's `message`;
an `io` error's message is the operating system's text and its `path` is empty. Real examples:

| Command (in `examples/cli/`) | Output (stderr) |
|---|---|
| `samya capacity --model negative-model.json --scenario outage.json` | `validation.negative_quantity` at `/model/routes/0/capacity` |
| `samya capacity --model mirror-model.json --scenario mirror-model.json` | `validation.schema` at `/scenario/schema` |
| `samya capacity --model future-model.json --scenario outage.json` | `unsupported.schema_version` at `/model/schema` |
| `samya capacity --model no-such-file.json --scenario outage.json` | `io`, empty path |

![A terminal runs samya compare with the baseline expected/capacity.txt and the candidate expected/capacity_index.txt; changed recovered, unmet and limiting; deltas recovered -9 and unmet 9; same_model false.](../assets/flows/cli-compare.svg) Input files are parsed as strictly as the core parses: non-UTF-8 bytes, `NaN`/`Infinity`, repeated keys
and nesting deeper than the core's limit are `validation.invalid_json`. `python -m samya` is the same program.

## Discrete solvers

| Command | Inputs | Output |
|---|---|---|
| `samya capacity-many` | `--columns FILE` (`{"demand": [...], "capacity": [...], "used": [...], "eligible": [...], "shared_headroom"?, "shared_modeled"?}`) and `--options FILE` (`{"unit"?, "model_id"?, "scenario_prefix"?, "seal"?}`), or `--request FILE` holding `{columns, options}` | `samya.allocation-batch/1` |
| `samya logistics` | `--model FILE --scenario FILE`, or `--request FILE` | `samya.logistics-result/1` |
| `samya components` | `--graph FILE --query FILE`, or `--request FILE` | `samya.component-result/1` |
| `samya benchmark` | `--manifest FILE --observations FILE`, or `--request FILE` | `samya.benchmark-report/1` |

Details: [discrete solvers reference](discrete.md).

## Mechanics commands

| Command | Inputs | Output |
|---|---|---|
| `samya equilibrium` | `--model FILE --scenario FILE` (or `--request`): a network model or `samya.lattice/1`, and a network load scenario | `samya.equilibrium-result/1` |
| `samya fracture` | a network model or lattice with a network scenario (loads, prescribed, tolerance, protocol) | `samya.network-fracture-result/1` |
| `samya lattice` | `--model FILE`: a `samya.lattice/1` specification | `{model, nodes, members, triangles, specification_sha256}` with the explicit network model |
| `samya elastic` | `--manifest FILE`: a `samya.elastic-experiment/1` manifest | `samya.elastic-run/1` |
| `samya elastic-display` | `--run FILE --display FILE`: a saved run and `{bandwidths_m, grid?, space?, include_density?}` | `samya.elastic-display/1` |
