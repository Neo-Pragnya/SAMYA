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

`FILE` may be `-` for stdin. `--indent N` pretty-prints; the default is compact JSON.

Exit codes: 0 on success; 2 on a SAMYA error (validation, unsupported version or feature, invalid JSON, an
unreadable file), with `{"error": {"code", "message", "path"}}` printed on stderr (indented when `--indent` is
given). `message` is the same sentence as the Python exception's `message`, and `path` is the JSON Pointer of the
offending value. An unreadable file has code `io`, a message naming the file and the reason, and an empty `path`.
Input files are parsed as strictly as the core parses: non-UTF-8 bytes, `NaN`/`Infinity`, repeated keys and
nesting deeper than the core's limit are `validation.invalid_json`. `python -m samya` is the same program.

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
