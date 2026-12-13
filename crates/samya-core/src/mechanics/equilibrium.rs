//! Static equilibrium of pin-jointed networks: Newton's method on the total potential energy with a truncated,
//! incomplete-Cholesky-preconditioned conjugate-gradient solve of the sparse tangent stiffness and a backtracking line
//! search on the energy.
//!
//! # Problem
//!
//! Free node positions `x` minimize `Π(x) = Σ_m U_m(d_m(x)) − Σ_free f·x`, where `U_m` is the member law's energy
//! (cable `½k·max(0,e)²`, strut `½k·min(0,e)²`, spring `½k·e²`, `e = d − L`). The gradient is `−r` with
//! `r = g + f` the member-level residual (internal plus applied force), so a minimizer is an equilibrium. Constrained
//! nodes (supports and prescribed displacements) are held at their target positions; their residual is
//! returned as the support reaction `R = −r`.
//!
//! # Method and why
//!
//! Each step solves `(K + μD) Δ = r` with `K` the tangent stiffness (`k_t u uᵀ + (T/d)(I − u uᵀ)` per member,
//! assembled in a fixed block-sparse pattern over free nodes), `D` the mean diagonal and `μ = 1e-10`. The
//! solve is conjugate gradients preconditioned by a zero-fill incomplete Cholesky factor of `K + μD` (its
//! diagonal is raised step by step if a pivot is not positive; block Jacobi is the last fallback). On generated
//! lattices it cut conjugate-gradient iterations about five-fold against block Jacobi. CG is stopped early by an inexact-Newton forcing
//! term or on negative curvature (a compressed member can make `K` indefinite; the current iterate, or the
//! preconditioned residual on the first step, is then used). A backtracking Armijo search on `Π` accepts the
//! step; if no step lowers `Π` enough, the step with the smallest residual is accepted when it improves on the
//! current one. Newton converges quadratically near a solution and the sparse pattern is built once per active
//! member set; dynamic relaxation was rejected because its iteration count grows with lattice size and
//! stiffness contrast. The tiny `μ` keeps the step defined along mechanism directions without moving
//! a determinate solution: convergence is always judged on the true residual.
//!
//! # Statuses
//!
//! - `converged`: `‖r_free‖∞ ≤ a + r·F_ref` and no zero-stiffness mode was detected.
//! - `underdetermined`: converged, but a part has no unique position: a connected part with no constrained node
//!   (and no net load), or a free node whose own tangent block is singular (it is held in fewer directions
//!   than the dimension, for example by slack cables only). Collective mechanisms of several nodes are not
//!   detected in general.
//! - `no_load_path`: a loaded part has no constrained node (found before iterating), or a node moved farther
//!   than `10⁶` times the model size (the load is not carried by any bounded configuration).
//! - `resource_limited`: the Newton budget ran out, or the line search stalled, before convergence. The last
//!   state and its residuals are returned; nothing is asserted from it.
//!
//! # Determinism
//!
//! Parallel loops write disjoint outputs; every reduction sums fixed-size chunks in index order, so a run gives
//! the same bits whatever the thread count.

use super::member::Tolerance;
use super::network::{Net, NetScenario, SolverLimits};
use super::MemberLaw;
use rayon::prelude::*;

const NONE: u32 = u32::MAX;
/// Relative regularization of the Newton system.
pub const REGULARIZATION: f64 = 1e-10;
/// A node farther than this many model sizes from its start means the load is not carried.
pub const DIVERGENCE_FACTOR: f64 = 1e6;
/// Rows below which the linear algebra runs on one thread.
const PAR_ROWS: usize = 32_768;
/// Smallest number of rows (or members) one parallel task handles.
const MIN_TASK: usize = 2048;
const CHUNK: usize = 2048;

/// Outcome status of an equilibrium solve.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Status {
    /// Converged to the declared tolerance; no zero-stiffness mode detected.
    Converged,
    /// Converged, but positions are not unique.
    Underdetermined,
    /// The load is not carried.
    NoLoadPath,
    /// The iteration budget ran out (or the line search stalled) before convergence.
    ResourceLimited,
}

impl Status {
    /// Stable string form.
    pub fn as_str(self) -> &'static str {
        match self {
            Status::Converged => "converged",
            Status::Underdetermined => "underdetermined",
            Status::NoLoadPath => "no_load_path",
            Status::ResourceLimited => "resource_limited",
        }
    }
}

/// One equilibrium problem: a network, which members are present, constraints and loads.
pub struct Problem<'a> {
    /// The network.
    pub net: &'a Net,
    /// Member present (not removed) per member.
    pub present: &'a [bool],
    /// Constrained node per node.
    pub constrained: &'a [bool],
    /// Load per node, `dim` per node.
    pub loads: &'a [f64],
    /// Convergence rule.
    pub tol: Tolerance,
    /// Iteration limits.
    pub limits: SolverLimits,
}

impl<'a> Problem<'a> {
    /// A problem from a network and a scenario, with the given members present.
    pub fn new(
        net: &'a Net,
        scenario: &'a NetScenario,
        present: &'a [bool],
        constrained: &'a [bool],
    ) -> Self {
        Problem {
            net,
            present,
            constrained,
            loads: &scenario.loads,
            tol: scenario.tolerance,
            limits: scenario.limits,
        }
    }
}

/// What a solve produced.
#[derive(Debug, Clone)]
pub struct Outcome {
    /// Status.
    pub status: Status,
    /// Final positions, `dim` per node.
    pub x: Vec<f64>,
    /// `‖r_free‖∞` at the final positions.
    pub residual_inf: f64,
    /// Newton iterations.
    pub newton: u64,
    /// Conjugate-gradient iterations (all steps).
    pub linear: u64,
    /// Line-search halvings.
    pub backtracks: u64,
    /// Why the iteration stopped.
    pub stop_reason: &'static str,
    /// Parts with no constrained node (node indices), each sorted.
    pub floating: Vec<Vec<u32>>,
    /// Loaded nodes on parts with no constrained node.
    pub unsupported_loaded: Vec<u32>,
    /// Free nodes whose own tangent block is singular at the end.
    pub mechanism_nodes: Vec<u32>,
    /// Nodes beyond the divergence limit.
    pub unbounded_nodes: Vec<u32>,
    /// The divergence limit used (m).
    pub divergence_limit: f64,
    /// Largest displacement of a free node from its start (m).
    pub max_displacement: f64,
}

/// Per-member evaluation at a configuration.
#[derive(Debug, Clone, Copy, Default)]
pub struct MemberEval {
    /// Length (m).
    pub d: f64,
    /// Extension `d − L` (m).
    pub e: f64,
    /// Signed axial force, tension positive (N).
    pub t: f64,
    /// Stored energy (J).
    pub u: f64,
    /// Unit direction from `from` to `to`.
    pub dir: [f64; 3],
}

/// Signed force and energy of a law at extension `e`, and its tangent stiffness `dT/dd` (right derivative at the
/// law's kink, so a member exactly at rest length is stiff).
pub fn law(l: MemberLaw, k: f64, e: f64) -> (f64, f64, f64) {
    match l {
        MemberLaw::Cable => {
            let a = e.max(0.0);
            (k * a, 0.5 * k * a * a, if e >= 0.0 { k } else { 0.0 })
        }
        MemberLaw::Strut => {
            let a = e.min(0.0);
            (k * a, 0.5 * k * a * a, if e <= 0.0 { k } else { 0.0 })
        }
        MemberLaw::Spring => (k * e, 0.5 * k * e * e, k),
    }
}

/// Euclidean norm computed with scaling, so components above about 1e154 (or below 1e-154) do not overflow
/// (or underflow) when squared. Used only where the plain sum of squares fails, so ordinary results keep their
/// bytes.
pub fn scaled_norm(v: &[f64]) -> f64 {
    let scale = v.iter().fold(0.0f64, |m, x| m.max(x.abs()));
    if scale == 0.0 || !scale.is_finite() {
        return scale;
    }
    scale
        * v.iter()
            .map(|x| (x / scale) * (x / scale))
            .sum::<f64>()
            .sqrt()
}

/// Evaluate one member at positions `x`.
pub fn eval_member(net: &Net, x: &[f64], m: usize) -> MemberEval {
    let dim = net.dim;
    let (i, j) = (net.from[m] as usize, net.to[m] as usize);
    let mut dir = [0.0; 3];
    let mut d2 = 0.0;
    for a in 0..dim {
        let v = x[j * dim + a] - x[i * dim + a];
        dir[a] = v;
        d2 += v * v;
    }
    let d = if d2.is_finite() && d2 >= f64::MIN_POSITIVE {
        d2.sqrt()
    } else {
        scaled_norm(&dir[..dim])
    };
    if d > 0.0 {
        for v in dir.iter_mut().take(dim) {
            *v /= d;
        }
    }
    let e = d - net.rest[m];
    let (t, u, _) = law(net.law[m], net.k[m], e);
    MemberEval { d, e, t, u, dir }
}

/// Deterministic parallel sum: fixed chunks, summed in order.
fn psum(n: usize, f: impl Fn(usize) -> f64 + Sync) -> f64 {
    if n < PAR_ROWS {
        return (0..n).map(&f).sum();
    }
    let parts: Vec<f64> = (0..n.div_ceil(CHUNK))
        .into_par_iter()
        .map(|c| (c * CHUNK..((c + 1) * CHUNK).min(n)).map(&f).sum())
        .collect();
    parts.iter().sum()
}

fn dot(a: &[f64], b: &[f64]) -> f64 {
    psum(a.len(), |i| a[i] * b[i])
}

/// Node-to-member incidence (CSR) of the present members.
struct Incidence {
    ptr: Vec<usize>,
    /// Member index and whether the node is the member's `from` end.
    list: Vec<(u32, bool)>,
}

fn incidence(net: &Net, present: &[bool]) -> Incidence {
    let n = net.nodes();
    let mut count = vec![0usize; n + 1];
    for m in 0..net.members() {
        if present[m] {
            count[net.from[m] as usize + 1] += 1;
            count[net.to[m] as usize + 1] += 1;
        }
    }
    for i in 0..n {
        count[i + 1] += count[i];
    }
    let mut fill = count.clone();
    let mut list = vec![(0u32, false); count[n]];
    for m in 0..net.members() {
        if present[m] {
            let (i, j) = (net.from[m] as usize, net.to[m] as usize);
            list[fill[i]] = (m as u32, true);
            fill[i] += 1;
            list[fill[j]] = (m as u32, false);
            fill[j] += 1;
        }
    }
    Incidence { ptr: count, list }
}

/// Block-sparse symmetric matrix over free nodes (`dim × dim` blocks).
struct Blocks {
    dim: usize,
    row_ptr: Vec<usize>,
    col: Vec<u32>,
    val: Vec<f64>,
    /// Block index of each row's diagonal.
    diag: Vec<usize>,
    /// Per present member: block indices (ii, jj, ij, ji), `NONE` where an end is constrained.
    pos: Vec<[u32; 4]>,
}

fn pattern(net: &Net, present: &[bool], row_of: &[u32], rows: usize, inc: &Incidence) -> Blocks {
    let dim = net.dim;
    let mut row_ptr = Vec::with_capacity(rows + 1);
    let mut col: Vec<u32> = Vec::new();
    let mut diag = Vec::with_capacity(rows);
    row_ptr.push(0);
    // Rows are free nodes in node order; columns are sorted free-neighbor rows (and the row itself).
    let mut free_nodes: Vec<usize> = Vec::with_capacity(rows);
    for (node, &r) in row_of.iter().enumerate() {
        if r != NONE {
            free_nodes.push(node);
        }
    }
    let mut cols: Vec<u32> = Vec::new();
    for (r, &node) in free_nodes.iter().enumerate() {
        cols.clear();
        cols.push(r as u32);
        for &(m, is_from) in &inc.list[inc.ptr[node]..inc.ptr[node + 1]] {
            let other = if is_from {
                net.to[m as usize]
            } else {
                net.from[m as usize]
            } as usize;
            let c = row_of[other];
            if c != NONE {
                cols.push(c);
            }
        }
        cols.sort_unstable();
        cols.dedup();
        let start = col.len();
        col.extend_from_slice(&cols);
        diag.push(start + cols.binary_search(&(r as u32)).unwrap_or(0));
        row_ptr.push(col.len());
    }
    let find = |r: u32, c: u32| -> u32 {
        let (a, b) = (row_ptr[r as usize], row_ptr[r as usize + 1]);
        (a + col[a..b].binary_search(&c).unwrap_or(0)) as u32
    };
    let pos = (0..net.members())
        .map(|m| {
            if !present[m] {
                return [NONE; 4];
            }
            let (ri, rj) = (row_of[net.from[m] as usize], row_of[net.to[m] as usize]);
            [
                if ri != NONE { find(ri, ri) } else { NONE },
                if rj != NONE { find(rj, rj) } else { NONE },
                if ri != NONE && rj != NONE {
                    find(ri, rj)
                } else {
                    NONE
                },
                if ri != NONE && rj != NONE {
                    find(rj, ri)
                } else {
                    NONE
                },
            ]
        })
        .collect();
    let nb = col.len();
    Blocks {
        dim,
        row_ptr,
        col,
        val: vec![0.0; nb * dim * dim],
        diag,
        pos,
    }
}

/// Member tangent block `k_t u uᵀ + (T/d)(I − u uᵀ)`.
fn member_block(dim: usize, ev: &MemberEval, kt: f64) -> [f64; 9] {
    let mut b = [0.0; 9];
    let g = if ev.d > 0.0 { ev.t / ev.d } else { 0.0 };
    for a in 0..dim {
        for c in 0..dim {
            let uu = ev.dir[a] * ev.dir[c];
            let id = if a == c { 1.0 } else { 0.0 };
            b[a * dim + c] = kt * uu + g * (id - uu);
        }
    }
    b
}

impl Blocks {
    fn assemble(&mut self, net: &Net, present: &[bool], evals: &[MemberEval]) {
        let dd = self.dim * self.dim;
        self.val.iter_mut().for_each(|v| *v = 0.0);
        for m in 0..net.members() {
            if !present[m] {
                continue;
            }
            let ev = &evals[m];
            let (_, _, kt) = law(net.law[m], net.k[m], ev.e);
            let b = member_block(self.dim, ev, kt);
            let [ii, jj, ij, ji] = self.pos[m];
            for (slot, sign) in [(ii, 1.0), (jj, 1.0), (ij, -1.0), (ji, -1.0)] {
                if slot != NONE {
                    let base = slot as usize * dd;
                    for q in 0..dd {
                        self.val[base + q] += sign * b[q];
                    }
                }
            }
        }
    }

    fn rows(&self) -> usize {
        self.diag.len()
    }

    /// Mean diagonal entry (positive part), used to scale the regularization.
    fn diag_scale(&self) -> f64 {
        let dd = self.dim * self.dim;
        let n = self.rows();
        if n == 0 {
            return 1.0;
        }
        let s = psum(n, |r| {
            let base = self.diag[r] * dd;
            (0..self.dim)
                .map(|a| self.val[base + a * self.dim + a].max(0.0))
                .sum::<f64>()
        });
        let mean = s / (n * self.dim) as f64;
        if mean > 0.0 {
            mean
        } else {
            1.0
        }
    }

    /// `y = (K + shift·I) x`.
    fn matvec(&self, x: &[f64], y: &mut [f64], shift: f64) {
        let dim = self.dim;
        let dd = dim * dim;
        let row = |r: usize, out: &mut [f64]| {
            for v in out.iter_mut() {
                *v = 0.0;
            }
            for b in self.row_ptr[r]..self.row_ptr[r + 1] {
                let c = self.col[b] as usize;
                let base = b * dd;
                for a in 0..dim {
                    let mut s = 0.0;
                    for q in 0..dim {
                        s += self.val[base + a * dim + q] * x[c * dim + q];
                    }
                    out[a] += s;
                }
            }
            for a in 0..dim {
                out[a] += shift * x[r * dim + a];
            }
        };
        if self.rows() < PAR_ROWS {
            for (r, out) in y.chunks_mut(dim).enumerate() {
                row(r, out);
            }
        } else {
            y.par_chunks_mut(dim)
                .enumerate()
                .with_min_len(MIN_TASK)
                .for_each(|(r, out)| row(r, out));
        }
    }
}

/// Inverse of a symmetric positive-definite block (`dim ≤ 3`), or `None`.
fn spd_inverse(dim: usize, b: &[f64]) -> Option<[f64; 9]> {
    let mut inv = [0.0; 9];
    match dim {
        1 => {
            if b[0] <= 0.0 {
                return None;
            }
            inv[0] = 1.0 / b[0];
        }
        2 => {
            let det = b[0] * b[3] - b[1] * b[2];
            if b[0] <= 0.0 || det <= 0.0 {
                return None;
            }
            inv[0] = b[3] / det;
            inv[1] = -b[1] / det;
            inv[2] = -b[2] / det;
            inv[3] = b[0] / det;
        }
        _ => {
            let m = |r: usize, c: usize| b[r * 3 + c];
            let c00 = m(1, 1) * m(2, 2) - m(1, 2) * m(2, 1);
            let c01 = m(1, 2) * m(2, 0) - m(1, 0) * m(2, 2);
            let c02 = m(1, 0) * m(2, 1) - m(1, 1) * m(2, 0);
            let det = m(0, 0) * c00 + m(0, 1) * c01 + m(0, 2) * c02;
            let minor2 = m(0, 0) * m(1, 1) - m(0, 1) * m(1, 0);
            if m(0, 0) <= 0.0 || minor2 <= 0.0 || det <= 0.0 {
                return None;
            }
            inv[0] = c00 / det;
            inv[1] = (m(0, 2) * m(2, 1) - m(0, 1) * m(2, 2)) / det;
            inv[2] = (m(0, 1) * m(1, 2) - m(0, 2) * m(1, 1)) / det;
            inv[3] = c01 / det;
            inv[4] = (m(0, 0) * m(2, 2) - m(0, 2) * m(2, 0)) / det;
            inv[5] = (m(0, 2) * m(1, 0) - m(0, 0) * m(1, 2)) / det;
            inv[6] = c02 / det;
            inv[7] = (m(0, 1) * m(2, 0) - m(0, 0) * m(2, 1)) / det;
            inv[8] = (m(0, 0) * m(1, 1) - m(0, 1) * m(1, 0)) / det;
        }
    }
    Some(inv)
}

/// Smallest eigenvalue of a symmetric block (`dim ≤ 3`).
pub fn min_eigen(dim: usize, b: &[f64]) -> f64 {
    match dim {
        1 => b[0],
        2 => {
            let (a, c, d) = (b[0], 0.5 * (b[1] + b[2]), b[3]);
            let mean = 0.5 * (a + d);
            let r = (0.25 * (a - d) * (a - d) + c * c).sqrt();
            mean - r
        }
        _ => {
            // Symmetric 3x3: trigonometric solution of the characteristic cubic.
            let s = |r: usize, c: usize| 0.5 * (b[r * 3 + c] + b[c * 3 + r]);
            let p1 = s(0, 1).powi(2) + s(0, 2).powi(2) + s(1, 2).powi(2);
            let q = (s(0, 0) + s(1, 1) + s(2, 2)) / 3.0;
            if p1 == 0.0 {
                return s(0, 0).min(s(1, 1)).min(s(2, 2));
            }
            let p2 =
                (s(0, 0) - q).powi(2) + (s(1, 1) - q).powi(2) + (s(2, 2) - q).powi(2) + 2.0 * p1;
            let p = (p2 / 6.0).sqrt();
            let bm = |r: usize, c: usize| (s(r, c) - if r == c { q } else { 0.0 }) / p;
            let det = bm(0, 0) * (bm(1, 1) * bm(2, 2) - bm(1, 2) * bm(2, 1))
                - bm(0, 1) * (bm(1, 0) * bm(2, 2) - bm(1, 2) * bm(2, 0))
                + bm(0, 2) * (bm(1, 0) * bm(2, 1) - bm(1, 1) * bm(2, 0));
            let r = (det / 2.0).clamp(-1.0, 1.0);
            let phi = r.acos() / 3.0;
            q + 2.0 * p * (phi + 2.0 * std::f64::consts::PI / 3.0).cos()
        }
    }
}

/// Block-Jacobi preconditioner: the inverse diagonal block where it is positive definite, a scalar inverse of
/// the absolute diagonal otherwise.
fn preconditioner(k: &Blocks, shift: f64) -> Vec<[f64; 9]> {
    let dim = k.dim;
    let dd = dim * dim;
    let build = |r: usize| {
        let base = k.diag[r] * dd;
        let mut b = [0.0; 9];
        b[..dd].copy_from_slice(&k.val[base..base + dd]);
        for a in 0..dim {
            b[a * dim + a] += shift;
        }
        spd_inverse(dim, &b).unwrap_or_else(|| {
            let mut inv = [0.0; 9];
            for a in 0..dim {
                let v = b[a * dim + a].abs().max(shift).max(f64::MIN_POSITIVE);
                inv[a * dim + a] = 1.0 / v;
            }
            inv
        })
    };
    if k.rows() < PAR_ROWS {
        (0..k.rows()).map(build).collect()
    } else {
        (0..k.rows())
            .into_par_iter()
            .with_min_len(MIN_TASK)
            .map(build)
            .collect()
    }
}

fn apply_pre(pre: &[[f64; 9]], dim: usize, r: &[f64], z: &mut [f64]) {
    let f = |(row, out): (usize, &mut [f64])| {
        let m = &pre[row];
        for a in 0..dim {
            let mut s = 0.0;
            for q in 0..dim {
                s += m[a * dim + q] * r[row * dim + q];
            }
            out[a] = s;
        }
    };
    if pre.len() < PAR_ROWS {
        z.chunks_mut(dim).enumerate().for_each(f);
    } else {
        z.par_chunks_mut(dim)
            .enumerate()
            .with_min_len(MIN_TASK)
            .for_each(f);
    }
}

/// Incomplete Cholesky factor `L` (zero fill-in) of the scalar form of `K + shift·I`, stored by rows of the
/// lower triangle with the diagonal entry last in each row.
struct Ic {
    ptr: Vec<usize>,
    col: Vec<u32>,
    val: Vec<f64>,
}

/// Build the incomplete Cholesky factor. When a pivot is not positive, the diagonal is raised by a growing
/// multiple of its mean and the factorization restarted; `None` after the last attempt (the caller falls back to
/// block Jacobi). Rows follow the block order, which for generated lattices is row-major and banded.
fn ic0(k: &Blocks, shift: f64) -> Option<Ic> {
    let dim = k.dim;
    let dd = dim * dim;
    let n = k.rows() * dim;
    let mut ptr = Vec::with_capacity(n + 1);
    let mut col: Vec<u32> = Vec::new();
    let mut a: Vec<f64> = Vec::new();
    ptr.push(0);
    for r in 0..k.rows() {
        for p in 0..dim {
            let i = r * dim + p;
            for b in k.row_ptr[r]..k.row_ptr[r + 1] {
                let c = k.col[b] as usize;
                if c > r {
                    break;
                }
                for q in 0..dim {
                    let j = c * dim + q;
                    if j > i {
                        break;
                    }
                    let mut v = k.val[b * dd + p * dim + q];
                    if j == i {
                        v += shift;
                    }
                    col.push(j as u32);
                    a.push(v);
                }
            }
            ptr.push(col.len());
        }
    }
    let mean_diag = (0..n).map(|i| a[ptr[i + 1] - 1].abs()).sum::<f64>() / n.max(1) as f64;
    let mut l = vec![0.0; a.len()];
    'attempt: for boost in [0.0, 1e-4, 1e-3, 1e-2, 1e-1] {
        let extra = boost * mean_diag;
        for i in 0..n {
            let (lo, hi) = (ptr[i], ptr[i + 1]);
            for e in lo..hi - 1 {
                let j = col[e] as usize;
                // s = a_ij − Σ_{m<j} L_im L_jm over the shared pattern.
                let (mut x, mut y) = (lo, ptr[j]);
                let (xe, ye) = (e, ptr[j + 1] - 1);
                let mut s = a[e];
                while x < xe && y < ye {
                    match col[x].cmp(&col[y]) {
                        std::cmp::Ordering::Less => x += 1,
                        std::cmp::Ordering::Greater => y += 1,
                        std::cmp::Ordering::Equal => {
                            s -= l[x] * l[y];
                            x += 1;
                            y += 1;
                        }
                    }
                }
                l[e] = s / l[ptr[j + 1] - 1];
            }
            let d = a[hi - 1] + extra - l[lo..hi - 1].iter().map(|v| v * v).sum::<f64>();
            if d.is_nan() || d <= 1e-12 * (a[hi - 1].abs() + extra) || !d.is_finite() {
                continue 'attempt;
            }
            l[hi - 1] = d.sqrt();
        }
        return Some(Ic { ptr, col, val: l });
    }
    None
}

impl Ic {
    /// `z = (L Lᵀ)⁻¹ r`.
    fn apply(&self, r: &[f64], z: &mut [f64]) {
        let n = r.len();
        z.copy_from_slice(r);
        for i in 0..n {
            let (lo, hi) = (self.ptr[i], self.ptr[i + 1]);
            let mut s = z[i];
            for e in lo..hi - 1 {
                s -= self.val[e] * z[self.col[e] as usize];
            }
            z[i] = s / self.val[hi - 1];
        }
        for i in (0..n).rev() {
            let (lo, hi) = (self.ptr[i], self.ptr[i + 1]);
            let zi = z[i] / self.val[hi - 1];
            z[i] = zi;
            for e in lo..hi - 1 {
                z[self.col[e] as usize] -= self.val[e] * zi;
            }
        }
    }
}

/// The preconditioner of one linear solve.
enum Pre {
    Ic(Ic),
    Jacobi(Vec<[f64; 9]>),
}

impl Pre {
    fn new(k: &Blocks, shift: f64) -> Pre {
        match ic0(k, shift) {
            Some(f) => Pre::Ic(f),
            None => Pre::Jacobi(preconditioner(k, shift)),
        }
    }
    fn apply(&self, dim: usize, r: &[f64], z: &mut [f64]) {
        match self {
            Pre::Ic(f) => f.apply(r, z),
            Pre::Jacobi(p) => apply_pre(p, dim, r, z),
        }
    }
}

/// Truncated preconditioned CG for `(K + shift I) Δ = b`. Returns `(Δ, iterations)`.
fn pcg(k: &Blocks, shift: f64, b: &[f64], tol: f64, max_it: u64) -> (Vec<f64>, u64) {
    let n = b.len();
    let dim = k.dim;
    let pre = Pre::new(k, shift);
    let mut x = vec![0.0; n];
    let mut r = b.to_vec();
    let mut z = vec![0.0; n];
    pre.apply(dim, &r, &mut z);
    let mut p = z.clone();
    let mut rz = dot(&r, &z);
    let mut q = vec![0.0; n];
    let mut it = 0;
    while it < max_it {
        k.matvec(&p, &mut q, shift);
        let pq = dot(&p, &q);
        if pq <= 0.0 || !pq.is_finite() {
            // Negative or zero curvature: stop with what we have (the preconditioned residual if nothing yet).
            if it == 0 {
                return (z, 1);
            }
            break;
        }
        let alpha = rz / pq;
        x.iter_mut().zip(&p).for_each(|(xi, pi)| *xi += alpha * pi);
        r.iter_mut().zip(&q).for_each(|(ri, qi)| *ri -= alpha * qi);
        it += 1;
        if dot(&r, &r).sqrt() <= tol {
            break;
        }
        pre.apply(dim, &r, &mut z);
        let rz_new = dot(&r, &z);
        let beta = rz_new / rz;
        rz = rz_new;
        p.iter_mut()
            .zip(&z)
            .for_each(|(pi, zi)| *pi = zi + beta * *pi);
    }
    (x, it)
}

/// Evaluate all present members.
pub fn eval_all(net: &Net, present: &[bool], x: &[f64]) -> Vec<MemberEval> {
    let f = |m: usize| {
        if present[m] {
            eval_member(net, x, m)
        } else {
            MemberEval::default()
        }
    };
    if net.members() < PAR_ROWS {
        (0..net.members()).map(f).collect()
    } else {
        (0..net.members())
            .into_par_iter()
            .with_min_len(MIN_TASK)
            .map(f)
            .collect()
    }
}

/// Residual `r = g + f` at every node (`dim` per node).
pub fn residual(net: &Net, present: &[bool], loads: &[f64], evals: &[MemberEval]) -> Vec<f64> {
    let inc = incidence(net, present);
    residual_with(net, &inc, loads, evals)
}

fn residual_with(net: &Net, inc: &Incidence, loads: &[f64], evals: &[MemberEval]) -> Vec<f64> {
    let dim = net.dim;
    let mut r = loads.to_vec();
    let f = |(node, out): (usize, &mut [f64])| {
        for &(m, is_from) in &inc.list[inc.ptr[node]..inc.ptr[node + 1]] {
            let ev = &evals[m as usize];
            let s = if is_from { ev.t } else { -ev.t };
            for a in 0..dim {
                out[a] += s * ev.dir[a];
            }
        }
    };
    if net.nodes() < PAR_ROWS {
        r.chunks_mut(dim).enumerate().for_each(f);
    } else {
        r.par_chunks_mut(dim)
            .enumerate()
            .with_min_len(MIN_TASK)
            .for_each(f);
    }
    r
}

struct Work<'a> {
    p: &'a Problem<'a>,
    inc: Incidence,
    row_of: Vec<u32>,
    free: Vec<usize>,
}

impl Work<'_> {
    /// Energy, member evaluations, residual, free residual's max norm, and the energy's magnitude scale (the
    /// sum of the magnitudes of its two terms, which bounds its rounding error).
    fn energy_and_residual(&self, x: &[f64]) -> (f64, Vec<MemberEval>, Vec<f64>, f64, f64) {
        let net = self.p.net;
        let dim = net.dim;
        let evals = eval_all(net, self.p.present, x);
        let elastic = psum(net.members(), |m| evals[m].u);
        // Work measured from the model positions, so the energy does not depend on where the model sits.
        let x0 = &net.x0;
        let work = psum(self.free.len(), |k| {
            let i = self.free[k];
            (0..dim)
                .map(|a| self.p.loads[i * dim + a] * (x[i * dim + a] - x0[i * dim + a]))
                .sum::<f64>()
        });
        let r = residual_with(net, &self.inc, self.p.loads, &evals);
        let rinf = self.free_inf(&r);
        (elastic - work, evals, r, rinf, elastic.abs() + work.abs())
    }

    fn free_inf(&self, r: &[f64]) -> f64 {
        let dim = self.p.net.dim;
        let mut m = 0.0f64;
        for &i in &self.free {
            for a in 0..dim {
                let v = r[i * dim + a].abs();
                if v > m || v.is_nan() {
                    m = if v.is_nan() { f64::INFINITY } else { v };
                }
            }
        }
        m
    }

    fn gather_free(&self, v: &[f64]) -> Vec<f64> {
        let dim = self.p.net.dim;
        let mut out = Vec::with_capacity(self.free.len() * dim);
        for &i in &self.free {
            out.extend_from_slice(&v[i * dim..(i + 1) * dim]);
        }
        out
    }
}

/// Connected parts of the present members (union-find), as sorted node lists in order of their smallest node.
pub fn components(net: &Net, present: &[bool]) -> Vec<Vec<u32>> {
    let n = net.nodes();
    let mut parent: Vec<u32> = (0..n as u32).collect();
    fn find(p: &mut [u32], mut a: u32) -> u32 {
        while p[a as usize] != a {
            p[a as usize] = p[p[a as usize] as usize];
            a = p[a as usize];
        }
        a
    }
    for m in 0..net.members() {
        if present[m] {
            let (a, b) = (find(&mut parent, net.from[m]), find(&mut parent, net.to[m]));
            if a != b {
                let (lo, hi) = if a < b { (a, b) } else { (b, a) };
                parent[hi as usize] = lo;
            }
        }
    }
    let mut groups: std::collections::BTreeMap<u32, Vec<u32>> = std::collections::BTreeMap::new();
    for i in 0..n as u32 {
        let r = find(&mut parent, i);
        groups.entry(r).or_default().push(i);
    }
    groups.into_values().collect()
}

/// A line-search trial: positions, energy, member evaluations, residual and its max norm.
type Trial = (Vec<f64>, f64, Vec<MemberEval>, Vec<f64>, f64, f64);

/// Solve for equilibrium starting from `x_start` (constrained nodes are moved to `targets` first).
pub fn solve(p: &Problem<'_>, x_start: &[f64], targets: &[f64]) -> Outcome {
    let net = p.net;
    let dim = net.dim;
    let threshold = p.tol.threshold();
    let mut x = x_start.to_vec();
    for i in 0..net.nodes() {
        if p.constrained[i] {
            x[i * dim..(i + 1) * dim].copy_from_slice(&targets[i * dim..(i + 1) * dim]);
        }
    }
    let divergence_limit = DIVERGENCE_FACTOR * net.scale();

    // Parts with no constrained node.
    let mut floating = Vec::new();
    let mut unsupported_loaded = Vec::new();
    for comp in components(net, p.present) {
        if comp.iter().any(|&i| p.constrained[i as usize]) {
            continue;
        }
        let mut net_load = [0.0f64; 3];
        for &i in &comp {
            for (a, v) in net_load.iter_mut().enumerate().take(dim) {
                *v += p.loads[i as usize * dim + a];
            }
        }
        let carried_nowhere = net_load.iter().any(|v| v.abs() > threshold);
        if carried_nowhere {
            unsupported_loaded.extend(
                comp.iter()
                    .copied()
                    .filter(|&i| (0..dim).any(|a| p.loads[i as usize * dim + a] != 0.0)),
            );
        }
        floating.push(comp);
    }
    let mut row_of = vec![NONE; net.nodes()];
    let mut free = Vec::new();
    for i in 0..net.nodes() {
        if !p.constrained[i] {
            row_of[i] = free.len() as u32;
            free.push(i);
        }
    }
    let inc = incidence(net, p.present);
    let w = Work {
        p,
        inc,
        row_of,
        free,
    };
    let (mut energy, mut evals, mut r, mut rinf, mut energy_scale) = w.energy_and_residual(&x);
    let mut out = Outcome {
        status: Status::ResourceLimited,
        x: Vec::new(),
        residual_inf: rinf,
        newton: 0,
        linear: 0,
        backtracks: 0,
        stop_reason: "",
        floating,
        unsupported_loaded,
        mechanism_nodes: Vec::new(),
        unbounded_nodes: Vec::new(),
        divergence_limit,
        max_displacement: 0.0,
    };
    if !out.unsupported_loaded.is_empty() {
        out.unsupported_loaded.sort_unstable();
        out.status = Status::NoLoadPath;
        out.stop_reason = "load_on_unsupported_part";
        out.x = x;
        return out;
    }
    let mut k = pattern(net, p.present, &w.row_of, w.free.len(), &w.inc);
    let r0 = rinf.max(threshold);
    loop {
        if rinf <= threshold {
            out.status = Status::Converged;
            out.stop_reason = "residual_within_tolerance";
            break;
        }
        if out.newton >= p.limits.max_iterations {
            out.status = Status::ResourceLimited;
            out.stop_reason = "iteration_budget_exhausted";
            break;
        }
        out.newton += 1;
        k.assemble(net, p.present, &evals);
        let shift = REGULARIZATION * k.diag_scale();
        let b = w.gather_free(&r);
        // Inexact Newton: solve only as accurately as the current residual warrants.
        let bnorm = dot(&b, &b).sqrt();
        let eta = (rinf / r0).sqrt().clamp(1e-10, 0.5);
        let cg_tol = (eta * bnorm).max(0.01 * threshold);
        let (mut step, its) = pcg(&k, shift, &b, cg_tol, p.limits.max_linear_iterations);
        out.linear += its;
        let mut slope = dot(&b, &step);
        if slope <= 0.0 || !slope.is_finite() {
            let pre = preconditioner(&k, shift);
            apply_pre(&pre, dim, &b, &mut step);
            slope = dot(&b, &step);
        }
        // Backtracking line search on the potential energy.
        let mut alpha = 1.0;
        let mut accepted = None;
        let mut best: Option<(f64, Trial)> = None;
        for _ in 0..40 {
            let mut xt = x.clone();
            for (row, &i) in w.free.iter().enumerate() {
                for a in 0..dim {
                    xt[i * dim + a] += alpha * step[row * dim + a];
                }
            }
            let (et, evt, rt, rinft, scalet) = w.energy_and_residual(&xt);
            // The Armijo test compares energies, which carry a rounding error of order eps * scale. Once the
            // decrease it asks for is below that, the comparison is decided by rounding: a step of any size can
            // pass or fail by chance, and accepting a tiny one stalls Newton just above the tolerance. There the
            // step is judged by the free residual instead, which Newton drives to zero: the largest step (first
            // alpha tried) that lowers it is taken.
            let resolution = 64.0 * f64::EPSILON * energy_scale.max(scalet);
            let armijo_decides = 1e-4 * alpha * slope > resolution;
            let accept = if armijo_decides {
                et.is_finite() && et <= energy - 1e-4 * alpha * slope
            } else {
                rinft.is_finite() && rinft < rinf
            };
            if accept {
                accepted = Some((xt, et, evt, rt, rinft, scalet));
                break;
            }
            if rinft.is_finite() && best.as_ref().is_none_or(|bst| rinft < bst.0) {
                best = Some((rinft, (xt, et, evt, rt, rinft, scalet)));
            }
            alpha *= 0.5;
            out.backtracks += 1;
        }
        let next = match accepted {
            Some(a) => Some(a),
            None => best.filter(|bst| bst.0 < rinf).map(|(_, trial)| trial),
        };
        let Some((xn, en, evn, rn, rinfn, scalen)) = next else {
            out.status = Status::ResourceLimited;
            out.stop_reason = "line_search_stalled";
            break;
        };
        x = xn;
        energy = en;
        evals = evn;
        r = rn;
        rinf = rinfn;
        energy_scale = scalen;
        // Divergence: the load drives some node beyond any bounded configuration.
        let far: Vec<u32> = w
            .free
            .iter()
            .copied()
            .filter(|&i| {
                (0..dim)
                    .map(|a| (x[i * dim + a] - net.x0[i * dim + a]).powi(2))
                    .sum::<f64>()
                    .sqrt()
                    > divergence_limit
            })
            .map(|i| i as u32)
            .collect();
        if !far.is_empty() {
            out.status = Status::NoLoadPath;
            out.stop_reason = "unbounded_displacement";
            out.unbounded_nodes = far;
            break;
        }
    }
    // A solve is never reported as converged (or underdetermined) unless every number it reports is finite:
    // positions, member length, extension, force and energy, and the residual and reactions at every node.
    if matches!(out.status, Status::Converged) {
        let members_finite = (0..net.members()).all(|m| {
            !p.present[m] || {
                let ev = &evals[m];
                ev.d.is_finite() && ev.e.is_finite() && ev.t.is_finite() && ev.u.is_finite()
            }
        });
        if !members_finite
            || !energy.is_finite()
            || !x.iter().all(|v| v.is_finite())
            || !r.iter().all(|v| v.is_finite())
        {
            out.status = Status::ResourceLimited;
            out.stop_reason = "non_finite_values";
        }
    }
    // Local mechanisms at a converged state: a free node whose own tangent block is singular.
    if out.status == Status::Converged {
        let mut mech = Vec::new();
        for (row, &i) in w.free.iter().enumerate() {
            let mut b = [0.0; 9];
            let mut kscale = 0.0f64;
            for &(m, _) in &w.inc.list[w.inc.ptr[i]..w.inc.ptr[i + 1]] {
                let m = m as usize;
                let ev = &evals[m];
                let (_, _, kt) = law(net.law[m], net.k[m], ev.e);
                let mb = member_block(dim, ev, kt);
                for q in 0..dim * dim {
                    b[q] += mb[q];
                }
                kscale = kscale.max(net.k[m]);
            }
            let _ = row;
            if kscale == 0.0 || min_eigen(dim, &b) <= 1e-9 * kscale {
                mech.push(i as u32);
            }
        }
        // Nodes of floating parts are reported there, not twice.
        let floating_nodes: std::collections::BTreeSet<u32> =
            out.floating.iter().flatten().copied().collect();
        mech.retain(|i| !floating_nodes.contains(i));
        out.mechanism_nodes = mech;
        if !out.floating.is_empty() || !out.mechanism_nodes.is_empty() {
            out.status = Status::Underdetermined;
            out.stop_reason = "residual_within_tolerance_with_zero_stiffness_modes";
        }
    }
    out.max_displacement = w
        .free
        .iter()
        .map(|&i| {
            (0..dim)
                .map(|a| (x[i * dim + a] - net.x0[i * dim + a]).powi(2))
                .sum::<f64>()
                .sqrt()
        })
        .fold(0.0, f64::max);
    out.residual_inf = rinf;
    out.x = x;
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn eigen_and_inverse() {
        assert!((min_eigen(2, &[2.0, 1.0, 1.0, 2.0]) - 1.0).abs() < 1e-12);
        let b = [4.0, 1.0, 0.0, 1.0, 3.0, 0.5, 0.0, 0.5, 2.0];
        let inv = spd_inverse(3, &b).unwrap();
        for r in 0..3 {
            for c in 0..3 {
                let v: f64 = (0..3).map(|q| b[r * 3 + q] * inv[q * 3 + c]).sum();
                assert!((v - if r == c { 1.0 } else { 0.0 }).abs() < 1e-12);
            }
        }
        // Smallest eigenvalue of b by bisection on det(b - λI).
        let det = |l: f64| {
            let m = |r: usize, c: usize| b[r * 3 + c] - if r == c { l } else { 0.0 };
            m(0, 0) * (m(1, 1) * m(2, 2) - m(1, 2) * m(2, 1))
                - m(0, 1) * (m(1, 0) * m(2, 2) - m(1, 2) * m(2, 0))
                + m(0, 2) * (m(1, 0) * m(2, 1) - m(1, 1) * m(2, 0))
        };
        let (mut lo, mut hi) = (0.0, 2.0);
        for _ in 0..200 {
            let mid = 0.5 * (lo + hi);
            if det(lo) * det(mid) <= 0.0 {
                hi = mid;
            } else {
                lo = mid;
            }
        }
        assert!((min_eigen(3, &b) - lo).abs() < 1e-9);
        assert!(spd_inverse(2, &[1.0, 2.0, 2.0, 1.0]).is_none());
    }
}
