# Open questions and assumptions (0.1.0)

Each item is a decision 0.1 makes where the specification leaves room, or a gap that is known.

## Assumptions

1. **"Largest overload" is absolute.** `sequential_largest_overload` removes the member with the largest
   `force − strength`, not the largest `force / strength`. Ties go to the smallest member ID. A ratio rule
   would change which member fails first when strengths differ.
2. **Conformance profile is stricter than the reference oracle** on inputs where the oracle crashes or
   gives non-exact answers:
   - an omitted route `capacity` or `used` is read as unknown (the oracle raises `KeyError`);
   - JSON floats for stiffness or strength are refused (the oracle silently computes in floats);
   - whitespace inside decimal text is refused;
   - integers above 2^64 − 1 are refused in counts;
   - IDs must be strings.
   None of these appear in the specification's vectors; the differential tests in `tests/test_oracle.py`
   generate only inputs the oracle handles.
3. **`resource_limited` comes from an equilibrium-solve budget.** The exact backend solves in one step, so it
   has no iteration count to exhaust. `budget.max_equilibrium_solves` caps the rounds instead. Exhaustion of an
   iterative backend is tested only in Rust, with a stub backend.
4. **Zero spare capacity gives `partial`, not `infeasible`.** The vectors fix this. The `infeasible` and
   `underdetermined` statuses named in the specification's outline are not produced in 0.1.
5. **One fallback route.** `fallback_routes` must hold exactly one route; more is `unsupported.feature`.

## Not in 0.1

- `solve_equilibrium`: finding the equilibrium configuration of a network. `evaluate_members` checks a
  configuration you supply.
- An iterative equilibrium backend (the trait and diagnostics are in place).
- `compare` for member reports.
- The `website/` docs site (a later stage).

## Questions for the specification owner

- Should "largest overload" be absolute or relative to strength?
- Should a fallback route with zero spare capacity be `partial` (as the vectors say) or `infeasible`?
- Is multi-route reallocation (splitting demand across several fallbacks) wanted, and with what priority rule?
