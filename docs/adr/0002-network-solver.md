# ADR 0002: Newton with incomplete-Cholesky conjugate gradients for network equilibrium

Status: accepted (0.1.0)

**In plain words.** To find where a network of cables, struts and springs settles, SAMYA uses Newton's method
on the stored energy: guess, measure the leftover force, take a step that lowers the energy, repeat. Each step
needs a large linear system solved; it is solved approximately with conjugate gradients, sped up by an
incomplete Cholesky preconditioner. This takes a handful of steps whatever the size of the network, uses
memory in proportion to the number of members, and reports a status (converged, underdetermined, no load path,
resource limited) rather than a number that might mislead. Its limits: the linear solve slows as lattices grow,
and results are reproducible on one platform but not bit-identical across CPU architectures.

## Context

`solve_equilibrium` must handle cables, struts and springs (piecewise-linear laws whose active set changes
during the solve), large displacements, supports and prescribed displacements, and report `converged`,
`underdetermined`, `no_load_path` or `resource_limited` honestly. It must scale to at least 10^5 members in
seconds and be deterministic. Only small, auditable dependencies are allowed.

## Options considered

- **Dynamic relaxation** (pseudo-time integration with damping). Simple and robust to slack members, but its
  iteration count grows with lattice size and stiffness contrast, and convergence is judged on a damped
  trajectory rather than a merit function.
- **Direct sparse factorisation** of the tangent at each Newton step. Exact steps, but fill-in grows quickly
  in 2D and 3D, an external sparse-direct library would be a large dependency, and an indefinite tangent
  (compressed springs) needs pivoting.
- **Newton on the potential energy with preconditioned conjugate gradients** (chosen). Newton needs a handful of
  iterations independent of size; the energy is a merit function for a backtracking line search, so slack
  cables cannot trap it; CG needs only matrix-vector products over a block-sparse pattern built once per active
  member set; memory is linear in members.

## Decision

Newton's method on `Π`, inexact steps from truncated CG with a zero-fill incomplete Cholesky preconditioner
(block Jacobi as the fallback when a factorisation fails even after raising the diagonal), a tiny diagonal
regularisation `μ = 1e-10 × mean diagonal` that keeps steps defined along mechanism directions, and Armijo
backtracking on `Π`. Convergence is always judged on the true residual. Mechanisms and unsupported parts are
detected separately (per-node tangent block eigenvalues, a union-find over present members) so that a status,
not a number, tells the caller what went wrong.

## Consequences

- Measured on one machine (`benchmarks/mechanics-results.md`): equilibrium of 99,736 members in 3.4 s and of
  996,480 members in 44.0 s through the Python API (36.9 s in Rust alone) (measured before lattice specifications were capped at 580,400 bonds; a network that size must now be passed as an explicit `samya.elastic-model/1`). The incomplete Cholesky sweeps are sequential, so additional cores help
  only the matrix-vector products.
- CG iteration counts still grow roughly with the lattice's linear size; a multigrid preconditioner would remove
  that growth and is the next step if 10^6-member cascades must run in seconds.
- Floating-point results are reproducible on one platform and thread count independent, but not bit-identical
  across CPU architectures; the exact engine remains the reference for parallel models.
