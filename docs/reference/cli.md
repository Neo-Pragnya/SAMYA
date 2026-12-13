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
