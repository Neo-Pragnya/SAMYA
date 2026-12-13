# Command line

```
samya [--version] {capacity,fracture,members,compare,conformance-adapter} ...
```

| Command | Inputs | Output |
|---|---|---|
| `samya capacity` | `--request FILE` holding `{model, scenario}`, or `--model FILE --scenario FILE` | `samya.allocation-result/1` |
| `samya fracture` | as above | `samya.fracture-result/1` |
| `samya members` | as above | `samya.member-report/1` |
| `samya compare` | `--request FILE` holding `{baseline, candidate}`, or `--baseline FILE --candidate FILE` | `samya.comparison/1` |
| `samya conformance-adapter` | one `{operation, input}` object on stdin | the specification's projection |

`FILE` may be `-` for stdin. `--indent N` pretty-prints; the default is compact JSON.

Exit codes: 0 on success; 2 on a SAMYA error (validation, unsupported version or feature, invalid JSON), with
`{"code", "message", "path", "details"}` printed on stderr. `python -m samya` is the same program.

<!-- discrete (Stage B) -->
## Discrete solvers (Stage B)

| Command | Inputs | Output |
|---|---|---|
| `samya capacity-many` | `--columns FILE` (`{"demand": [...], "capacity": [...], "used": [...], "eligible": [...], "shared_headroom"?, "shared_modeled"?}`) and `--options FILE` (`{"unit"?, "model_id"?, "scenario_prefix"?, "seal"?}`), or `--request FILE` holding `{columns, options}` | `samya.allocation-batch/1` |
| `samya logistics` | `--model FILE --scenario FILE`, or `--request FILE` | `samya.logistics-result/1` |
| `samya components` | `--graph FILE --query FILE`, or `--request FILE` | `samya.component-result/1` |
| `samya benchmark` | `--manifest FILE --observations FILE`, or `--request FILE` | `samya.benchmark-report/1` |

Details: [discrete solvers reference](discrete.md).

<!-- --- mechanics (Stage B) --- -->
## Mechanics commands (Stage B)

| Command | Inputs | Output |
|---|---|---|
| `samya equilibrium` | `--model FILE --scenario FILE` (or `--request`): a network model or `samya.lattice/1`, and a network load scenario | `samya.equilibrium-result/1` |
| `samya fracture` | a network model or lattice with a network scenario (loads, prescribed, tolerance, protocol) | `samya.network-fracture-result/1` |
| `samya lattice` | `--model FILE`: a `samya.lattice/1` specification | `{model, nodes, members, triangles, specification_sha256}` with the explicit network model |
| `samya elastic` | `--manifest FILE`: a `samya.elastic-experiment/1` manifest | `samya.elastic-run/1` |
| `samya elastic-display` | `--run FILE --display FILE`: a saved run and `{bandwidths_m, grid?, space?, include_density?}` | `samya.elastic-display/1` |
