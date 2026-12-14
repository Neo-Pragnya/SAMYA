//! SAM-RESOURCE: multi-route capacity allocation with shared resources.
//!
//! Variables `x_r ≥ 0` (integer) for each approved fallback route that is eligible (and, when a deadline is
//! declared, guaranteed on time). Constraints:
//!
//! - `x_r ≤ spare_r = max(0, capacity_r − used_r)`;
//! - `Σ_r x_r ≤ D` (the displaced demand);
//! - `Σ_r a_jr · x_r ≤ h_j` for every shared resource `j`. A resource is one constraint however many routes use
//!   it; each route that uses it adds one incidence `a_jr`. For a rate resource `a_jr` is the declared amount
//!   and `h_j` the headroom. For a concurrency resource (slots) a request holds `amount` slots for `occupancy_s`
//!   seconds, so `a_jr = amount · occupancy_s` and `h_j = slots · period_s` (slot-seconds per period).
//!
//! Objective, lexicographic: maximize `Σ x_r`; then minimize `Σ cost_r · x_r`; then take the lexicographically
//! largest vector `x` in the declared `fallback_routes` order (earlier routes are filled first).
//!
//! The exact integer optimum comes from a depth-first branch and bound ([`solve`]). Routes are branched in the
//! declared order and values tried from high to low, so the first incumbent with a given (total, cost) is the
//! lexicographically largest one. A branch `x_k ≤ v` is cut when the relaxation bound (per-resource fractional
//! knapsack, demand and route caps) is below the incumbent total, or equal to it while a greedy cost lower bound
//! is no better than the incumbent cost. Both bounds are monotone in `v`, so a cut ends the loop over `v`. Each
//! value tried counts as one search node against the budget of the solve; the search stops before a node past
//! the budget, so `nodes` never exceeds it. An exhausted budget gives `resource_limited` with the best feasible
//! allocation found and an upper bound, unless the search had already reached an allocation that the bounds
//! prove optimal (see [`Solution::proved`]): the status is then decided, with `decided_by: proved_by_bounds`.
//!
//! Unknown measurements: the optimum is monotone in every input (more spare or headroom never lowers it; a larger
//! coefficient never raises it). The solver evaluates a pessimistic instance (unknown capacity and headroom 0,
//! unknown coefficients and on-time checks exclude the route) and an optimistic one (unknown limits removed; an
//! unknown `used` counts as 0, so a route's spare stays within its known capacity).
//! Missing measurements are decided before bounds, as on the single-route path: when the pessimistic allocation
//! meets the whole demand, the unknowns cannot change the answer, the pessimistic allocation is returned (it is
//! feasible whatever the unknown values are) and the unknowns are listed as unresolved. Otherwise the result is
//! `unknown`, with both totals as bounds and the missing inputs named, even when the two totals are equal (zero
//! spare on every route with an unknown shared headroom is `unknown`, not `partial` with 0). Unknowns on an
//! ineligible route are never consulted (eligibility first, as on the single-route path).

use crate::canon::digest;
use crate::capacity::{
    missing_entry, period_seconds, AllocationStatus, CapacityModel, LatencyKind, Measurement,
    OutageScenario, ResourceKind,
};
use crate::schema;
use serde_json::{json, Map, Value};
use std::collections::BTreeSet;

/// Solver identity recorded in multi-route results.
pub const SOLVER: &str = "samya.capacity.multi-route";

/// The LP relaxation is re-solved on entering each depth up to this one; deeper nodes reuse the nearest dual.
/// Measured on random instances (`benchmarks/search_bench.py`): deeper re-solves add time without proving more.
const LP_DEPTH: usize = 10;

/// Search budget when the scenario does not set `max_search_nodes`.
pub const DEFAULT_MAX_SEARCH_NODES: u64 = 1_000_000;

/// One shared-resource row `Σ coef · x ≤ capacity` over variable indices.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Row {
    /// Right-hand side.
    pub capacity: u128,
    /// `(variable, coefficient)`, coefficients at least 1.
    pub terms: Vec<(usize, u128)>,
}

/// An integer allocation problem in solver form.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Problem {
    /// Demand bound on the total.
    pub demand: u64,
    /// Upper bound of each variable.
    pub caps: Vec<u64>,
    /// Cost per unit of each variable.
    pub costs: Vec<u64>,
    /// Shared-resource rows.
    pub rows: Vec<Row>,
    /// Search budget in nodes.
    pub budget: u64,
}

/// Solver output.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Solution {
    /// Best allocation found (the optimum unless `exhausted`).
    pub x: Vec<u64>,
    /// `Σ x`.
    pub total: u64,
    /// `Σ cost · x`.
    pub cost: u128,
    /// Search nodes used.
    pub nodes: u64,
    /// True when the budget ran out before optimality was proved.
    pub exhausted: bool,
    /// Upper bound on the total (equal to `total` when not exhausted).
    pub upper_bound: u64,
    /// True when the budget ran out but the allocation is still proved to be the lexicographic optimum: the
    /// search itself reached it (so every allocation the declared order prefers was examined or cut), its total
    /// equals the root upper bound, and its cost equals the least cost of that total within the routes' own
    /// limits. Always true when not exhausted.
    pub proved: bool,
}

struct Search<'a> {
    p: &'a Problem,
    n: usize,
    /// For each variable, the rows it appears in with its coefficient.
    incid: Vec<Vec<(usize, u128)>>,
    /// For each row, its terms sorted by coefficient (ascending), then variable.
    by_coef: Vec<Vec<(usize, u128)>>,
    /// Variables sorted by cost (ascending), then index.
    by_cost: Vec<usize>,
    hrem: Vec<u128>,
    x: Vec<u64>,
    best_x: Vec<u64>,
    best_total: u64,
    best_cost: u128,
    nodes: u64,
    exhausted: bool,
    caps: Vec<u64>,
    /// LP dual prices of the shared rows, and each variable's priced resource use `Σ_j a_jv y_j`, by depth:
    /// `duals[k]` is computed on entering depth `k` (for `k ≤ LP_DEPTH`); deeper nodes use the nearest one above.
    duals: Vec<Option<(Vec<f64>, Vec<f64>)>>,
    /// For each variable, earlier variables that dominate it (no costlier, no more of any resource).
    dominators: Vec<Vec<usize>>,
    /// A total known to be achievable (from a greedy allocation): branches that cannot reach it are cut.
    floor_total: u64,
    /// The individual caps at the root, kept for the least-cost check of an exhausted search.
    root_caps: Vec<u64>,
}

impl<'a> Search<'a> {
    fn new(p: &'a Problem) -> Self {
        let n = p.caps.len();
        let mut incid = vec![Vec::new(); n];
        let mut by_coef = Vec::with_capacity(p.rows.len());
        for (j, row) in p.rows.iter().enumerate() {
            let mut terms = row.terms.clone();
            for &(v, a) in &terms {
                incid[v].push((j, a));
            }
            terms.sort_by_key(|&(v, a)| (a, v));
            by_coef.push(terms);
        }
        let mut by_cost: Vec<usize> = (0..n).collect();
        by_cost.sort_by_key(|&v| (p.costs[v], v));
        Search {
            p,
            n,
            incid,
            by_coef,
            by_cost,
            hrem: p.rows.iter().map(|r| r.capacity).collect(),
            x: vec![0; n],
            best_x: vec![0; n],
            best_total: 0,
            best_cost: 0,
            nodes: 0,
            exhausted: false,
            caps: vec![0; n],
            duals: vec![None; n + 1],
            dominators: dominators(p),
            floor_total: 0,
            root_caps: Vec::new(),
        }
    }

    /// Upper bound on `Σ_{v ≥ k} x_v` from the root LP dual prices `y` of the shared rows (any `y ≥ 0` gives a
    /// valid bound): `Σ_j hrem_j y_j + drem z + Σ_v caps_v max(0, 1 − z − s_v)`, minimized over `z ≥ 0` (the
    /// demand row's price; each variable's cap price is then chosen optimally). Computed in f64 and rounded up
    /// with a margin, so it never cuts a feasible total.
    fn dual_bound(&self, k: usize, drem: u64) -> Option<u64> {
        let (y, s) = (0..=k.min(LP_DEPTH))
            .rev()
            .find_map(|d| self.duals[d].as_ref())?;
        let base: f64 = self.hrem.iter().zip(y).map(|(&h, &yj)| h as f64 * yj).sum();
        let mut zs: Vec<f64> = vec![0.0];
        zs.extend(
            (k..self.n)
                .map(|v| 1.0 - s[v])
                .filter(|&z| z > 0.0 && z < 1.0),
        );
        zs.push(1.0);
        let mut best = f64::INFINITY;
        for &z in &zs {
            let mut f = base + drem as f64 * z;
            for v in k..self.n {
                let w = 1.0 - z - s[v];
                if w > 0.0 {
                    f += self.caps[v] as f64 * w;
                }
            }
            best = best.min(f);
        }
        if !best.is_finite() || best >= u64::MAX as f64 {
            return None;
        }
        Some((best + 1e-6 + best.abs() * 1e-9).floor() as u64)
    }

    /// The best total any branch must reach to matter: the search incumbent or the greedy floor.
    fn target(&self) -> u64 {
        self.best_total.max(self.floor_total)
    }

    /// Largest value variable `v` can take given remaining resources and demand.
    fn ind_cap(&self, v: usize, drem: u64) -> u64 {
        let mut c = self.p.caps[v].min(drem);
        for &(j, a) in &self.incid[v] {
            let lim = self.hrem[j] / a;
            if lim < c as u128 {
                c = lim as u64;
            }
        }
        c
    }

    /// Fill `self.caps[k..]` with individual caps, `caps[k]` limited to `first`.
    fn fill_caps(&mut self, k: usize, first: u64, drem: u64) {
        for v in k..self.n {
            self.caps[v] = self.ind_cap(v, drem);
        }
        self.caps[k] = self.caps[k].min(first);
    }

    /// Relaxation upper bound on `Σ_{v ≥ k} x_v` using `self.caps`.
    fn relax_bound(&self, k: usize, drem: u64) -> u64 {
        let sum: u128 = self.caps[k..].iter().map(|&c| c as u128).sum();
        let mut ub = sum.min(drem as u128);
        for (j, terms) in self.by_coef.iter().enumerate() {
            if ub == 0 {
                break;
            }
            let mut inside: u128 = 0;
            let mut covered: u128 = 0;
            let mut rem = self.hrem[j];
            let mut full = true;
            for &(v, a) in terms {
                if v < k {
                    continue;
                }
                let c = self.caps[v] as u128;
                covered += c;
                if !full {
                    continue;
                }
                if c.saturating_mul(a) <= rem {
                    inside += c;
                    rem -= c * a;
                } else {
                    inside += rem / a;
                    full = false;
                }
            }
            // Variables outside this row are limited only by their caps.
            let bound = inside + (sum - covered);
            ub = ub.min(bound);
        }
        ub as u64
    }

    /// Greedy lower bound on the cost of adding `need` units from variables `k..` within `self.caps`.
    fn cost_bound(&self, k: usize, need: u64) -> Option<u128> {
        let mut need = need as u128;
        let mut cost: u128 = 0;
        for &v in &self.by_cost {
            if need == 0 {
                break;
            }
            if v < k {
                continue;
            }
            let t = (self.caps[v] as u128).min(need);
            cost += t * self.p.costs[v] as u128;
            need -= t;
        }
        (need == 0).then_some(cost)
    }

    fn apply(&mut self, v: usize, value: u64, sign_add: bool) {
        for i in 0..self.incid[v].len() {
            let (j, a) = self.incid[v][i];
            let used = a * value as u128;
            if sign_add {
                self.hrem[j] -= used;
            } else {
                self.hrem[j] += used;
            }
        }
    }

    fn leaf(&mut self, total: u64, cost: u128) {
        if total > self.best_total || (total == self.best_total && cost < self.best_cost) {
            self.best_total = total;
            self.best_cost = cost;
            self.best_x.clone_from(&self.x);
        }
    }

    fn dfs(&mut self, k: usize, total: u64, cost: u128) {
        if self.exhausted {
            return;
        }
        let drem = self.p.demand - total;
        if k == self.n {
            self.leaf(total, cost);
            return;
        }
        if k > 0 && k <= LP_DEPTH {
            self.fill_caps(k, u64::MAX, drem);
            self.duals[k] = lp_dual(self.p, k, &self.hrem, &self.caps, drem);
        }
        // Dominance: an earlier variable that is no costlier and uses no more of any resource takes units first
        // in the lexicographically largest optimum, so `x_k > 0` needs every such variable at its cap.
        let dominated = self.dominators[k]
            .iter()
            .any(|&u| self.x[u] < self.p.caps[u]);
        let hi = if dominated { 0 } else { self.ind_cap(k, drem) };
        let mut v = hi;
        loop {
            if self.nodes >= self.p.budget {
                self.exhausted = true;
                return;
            }
            self.nodes += 1;
            // Bound for the remaining branches x_k ∈ [0, v].
            self.fill_caps(k, v, drem);
            let mut rest = self.relax_bound(k, drem);
            if let Some(d) = self.dual_bound(k, drem) {
                rest = rest.min(d);
            }
            let bound = total + rest;
            if bound < self.target() {
                break;
            }
            if bound == self.best_total && self.best_total >= self.floor_total {
                match self.cost_bound(k, self.best_total - total) {
                    Some(lb) if cost + lb < self.best_cost => {}
                    _ => break,
                }
            }
            let c = cost + v as u128 * self.p.costs[k] as u128;
            if k + 1 == self.n {
                // Last variable: the largest value is the only candidate (a smaller total is always worse).
                self.x[k] = v;
                self.leaf(total + v, c);
                self.x[k] = 0;
                break;
            }
            self.x[k] = v;
            self.apply(k, v, true);
            self.dfs(k + 1, total + v, c);
            self.apply(k, v, false);
            self.x[k] = 0;
            if self.exhausted || v == 0 {
                break;
            }
            v -= 1;
        }
    }
}

/// Exact lexicographic optimum (total, then cost, then declared order) by branch and bound within the budget.
///
/// Bounds: the per-row fractional knapsack bound and the root LP dual bound (the smaller is used); a greedy
/// allocation's total cuts every branch that cannot reach it; dominated variables are fixed at 0 until their
/// dominators are full. None of these changes which optimum is returned (the lexicographically largest of the
/// best (total, cost) allocations), only how many nodes it takes to prove it.
pub fn solve(p: &Problem) -> Solution {
    let mut s = Search::new(p);
    let n = s.n;
    let greedy = greedy(p);
    let root_ub = if n == 0 {
        0
    } else {
        s.fill_caps(0, u64::MAX, p.demand);
        s.root_caps.clone_from(&s.caps);
        let r = s.relax_bound(0, p.demand);
        s.duals[0] = root_dual(p);
        s.dual_bound(0, p.demand).map_or(r, |d| r.min(d))
    };
    s.floor_total = greedy.1;
    if n > 0 {
        s.dfs(0, 0, 0);
    }
    let exhausted = s.exhausted;
    let mut proved = !exhausted;
    if exhausted && s.best_total == root_ub {
        // The search's own incumbent: every allocation the declared order prefers came earlier in the search and
        // was examined or cut, the total cannot be raised, and no allocation of that total costs less.
        s.caps.clone_from(&s.root_caps);
        proved = s.cost_bound(0, s.best_total) == Some(s.best_cost);
    }
    let (mut x, mut total, mut cost) = (s.best_x, s.best_total, s.best_cost);
    if exhausted && !proved && (greedy.1 > total || (greedy.1 == total && greedy.2 < cost)) {
        (x, total, cost) = greedy;
    }
    Solution {
        total,
        cost,
        nodes: s.nodes,
        exhausted,
        upper_bound: if exhausted { root_ub.max(total) } else { total },
        proved,
        x,
    }
}

/// For each variable `v`, the earlier variables `u < v` with `cost_u ≤ cost_v` and, in every row, a
/// coefficient no larger than `v`'s (a row without `u` counts as 0). Moving a unit from `v` to such a `u` keeps
/// every constraint, never raises the cost and makes the allocation lexicographically larger.
fn dominators(p: &Problem) -> Vec<Vec<usize>> {
    let n = p.caps.len();
    let mut coef = vec![vec![0u128; p.rows.len()]; n];
    for (j, row) in p.rows.iter().enumerate() {
        for &(v, a) in &row.terms {
            coef[v][j] += a;
        }
    }
    (0..n)
        .map(|v| {
            (0..v)
                .filter(|&u| {
                    p.costs[u] <= p.costs[v] && coef[u].iter().zip(&coef[v]).all(|(a, b)| a <= b)
                })
                .collect()
        })
        .collect()
}

/// A feasible allocation from two greedy passes (declared order, and cheapest resource use first); the better
/// one by (total, cost).
fn greedy(p: &Problem) -> (Vec<u64>, u64, u128) {
    let n = p.caps.len();
    let mut use_of = vec![0f64; n];
    for row in &p.rows {
        for &(v, a) in &row.terms {
            use_of[v] += a as f64 / (row.capacity.max(1) as f64);
        }
    }
    let mut by_use: Vec<usize> = (0..n).collect();
    by_use.sort_by(|&a, &b| {
        use_of[a]
            .total_cmp(&use_of[b])
            .then(p.costs[a].cmp(&p.costs[b]))
            .then(a.cmp(&b))
    });
    let mut best: (Vec<u64>, u64, u128) = (vec![0; n], 0, 0);
    for order in [(0..n).collect::<Vec<_>>(), by_use] {
        let mut hrem: Vec<u128> = p.rows.iter().map(|r| r.capacity).collect();
        let mut x = vec![0u64; n];
        let mut left = p.demand;
        for v in order {
            let mut c = p.caps[v].min(left) as u128;
            for (j, row) in p.rows.iter().enumerate() {
                for &(w, a) in &row.terms {
                    if w == v {
                        c = c.min(hrem[j] / a);
                    }
                }
            }
            for (j, row) in p.rows.iter().enumerate() {
                for &(w, a) in &row.terms {
                    if w == v {
                        hrem[j] -= a * c;
                    }
                }
            }
            x[v] = c as u64;
            left -= c as u64;
        }
        let total: u64 = x.iter().sum();
        let cost: u128 = x
            .iter()
            .zip(&p.costs)
            .map(|(&a, &c)| a as u128 * c as u128)
            .sum();
        if total > best.1 || (total == best.1 && cost < best.2) {
            best = (x, total, cost);
        }
    }
    best
}

/// Dual prices of the shared rows at the optimum of the LP relaxation `max Σ x` subject to the rows, the demand
/// and the caps, by a dense primal simplex (Bland's rule) in f64. `None` when it does not finish within its
/// iteration limit; the prices only tighten a bound, so any nonnegative values would still be valid.
fn root_dual(p: &Problem) -> Option<(Vec<f64>, Vec<f64>)> {
    let hrem: Vec<u128> = p.rows.iter().map(|r| r.capacity).collect();
    lp_dual(p, 0, &hrem, &p.caps, p.demand)
}

/// [`root_dual`] for the subproblem of variables `k..` with remaining row capacities `hrem`, variable caps
/// `caps` (entries before `k` are ignored) and remaining demand `drem`.
fn lp_dual(
    p: &Problem,
    k: usize,
    hrem: &[u128],
    caps: &[u64],
    drem: u64,
) -> Option<(Vec<f64>, Vec<f64>)> {
    let n = p.caps.len();
    let m = p.rows.len();
    if n == 0 || m == 0 || k >= n {
        return None;
    }
    let rows = m + 1 + n;
    let cols = n + rows;
    // Tableau rows: constraints, then the objective row (reduced costs, negated).
    let mut tab = vec![vec![0f64; cols + 1]; rows + 1];
    for (j, row) in p.rows.iter().enumerate() {
        for &(v, a) in &row.terms {
            if v >= k {
                tab[j][v] += a as f64;
            }
        }
        tab[j][cols] = hrem[j] as f64;
    }
    for v in 0..n {
        let cap = if v >= k { caps[v] } else { 0 };
        tab[m][v] = 1.0;
        tab[m + 1 + v][v] = 1.0;
        tab[m + 1 + v][cols] = cap as f64;
    }
    tab[m][cols] = drem as f64;
    for (i, r) in tab.iter_mut().enumerate().take(rows) {
        r[n + i] = 1.0;
    }
    for c in tab[rows].iter_mut().take(n) {
        *c = -1.0;
    }
    let mut basis: Vec<usize> = (n..n + rows).collect();
    let eps = 1e-9;
    for _ in 0..(50 * cols) {
        // Bland: the lowest-index column with a negative reduced cost enters.
        let Some(e) = (0..cols).find(|&c| tab[rows][c] < -eps) else {
            let y: Vec<f64> = (0..m).map(|j| tab[rows][n + j].max(0.0)).collect();
            let mut s = vec![0f64; n];
            for (j, row) in p.rows.iter().enumerate() {
                for &(v, a) in &row.terms {
                    s[v] += a as f64 * y[j];
                }
            }
            return Some((y, s));
        };
        // Ratio test, ties by the lowest basic variable index.
        let mut leave: Option<(usize, f64)> = None;
        for (i, r) in tab.iter().enumerate().take(rows) {
            if r[e] > eps {
                let ratio = r[cols] / r[e];
                let better = match leave {
                    None => true,
                    Some((li, lr)) => {
                        ratio < lr - eps || (ratio <= lr + eps && basis[i] < basis[li])
                    }
                };
                if better {
                    leave = Some((i, ratio));
                }
            }
        }
        let (l, _) = leave?;
        let piv = tab[l][e];
        for c in tab[l].iter_mut() {
            *c /= piv;
        }
        let pivot_row = tab[l].clone();
        for (i, r) in tab.iter_mut().enumerate() {
            if i != l && r[e].abs() > 0.0 {
                let f = r[e];
                for (c, pc) in r.iter_mut().zip(&pivot_row) {
                    *c -= f * pc;
                }
            }
        }
        basis[l] = e;
    }
    None
}

/// Reference: enumerate every integer vector within the caps (small problems only).
pub fn brute_force(p: &Problem) -> (Vec<u64>, u64, u128) {
    let n = p.caps.len();
    let mut best: (Vec<u64>, u64, u128) = (vec![0; n], 0, 0);
    let mut x = vec![0u64; n];
    loop {
        let total: u64 = x.iter().sum();
        let feasible = total <= p.demand
            && p.rows.iter().all(|r| {
                r.terms.iter().map(|&(v, a)| a * x[v] as u128).sum::<u128>() <= r.capacity
            });
        if feasible {
            let cost: u128 = x
                .iter()
                .zip(&p.costs)
                .map(|(&a, &c)| a as u128 * c as u128)
                .sum();
            let better = total > best.1
                || (total == best.1 && cost < best.2)
                || (total == best.1 && cost == best.2 && x > best.0);
            if better {
                best = (x.clone(), total, cost);
            }
        }
        // Odometer increment.
        let mut i = 0;
        loop {
            if i == n {
                return best;
            }
            if x[i] < p.caps[i] {
                x[i] += 1;
                break;
            }
            x[i] = 0;
            i += 1;
        }
    }
}

// ── Projection of a capacity model into solver form ─────────────────────────────────────────────────────────

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Mode {
    Pessimistic,
    Optimistic,
}

#[derive(Debug, Clone, PartialEq, Eq)]
enum Timeliness {
    NotAssessed,
    Guaranteed(u64),
    ExceedsDeadline(u64),
    NotBounded,
    Unknown,
}

impl Timeliness {
    fn as_str(&self) -> &'static str {
        match self {
            Timeliness::NotAssessed => "not_assessed",
            Timeliness::Guaranteed(_) => "guaranteed",
            Timeliness::ExceedsDeadline(_) => "exceeds_deadline",
            Timeliness::NotBounded => "not_bounded",
            Timeliness::Unknown => "unknown",
        }
    }
}

struct Incidence {
    resource: String,
    amount: u64,
    occupancy: Option<Option<u64>>,
    coefficient: Option<u128>,
}

struct RouteView {
    id: String,
    eligible: bool,
    timeliness: Timeliness,
    spare: Option<u64>,
    /// The known capacity, kept when `used` is unknown: `used` is a count, so the spare is at most this.
    capacity: Option<u64>,
    cost: Option<u64>,
    incidences: Vec<Incidence>,
    /// Eligible and not excluded by a known deadline check.
    active: bool,
}

struct ResourceView {
    id: String,
    kind: ResourceKind,
    headroom: Option<u64>,
    capacity: Option<u128>,
    unit: String,
}

fn timeliness(model: &CapacityModel, route_id: &str, deadline: Option<u64>) -> Timeliness {
    let Some(deadline) = deadline else {
        return Timeliness::NotAssessed;
    };
    let Some(components) = &model.routes[route_id].latency_ms else {
        return Timeliness::Unknown;
    };
    if components.iter().any(|c| c.kind != LatencyKind::UpperBound) {
        return Timeliness::NotBounded;
    }
    let known: u128 = components
        .iter()
        .filter_map(|c| c.value.value)
        .map(u128::from)
        .sum();
    let sum = u64::try_from(known).unwrap_or(u64::MAX);
    if known > deadline as u128 {
        Timeliness::ExceedsDeadline(sum)
    } else if components.iter().any(|c| c.value.value.is_none()) {
        Timeliness::Unknown
    } else {
        Timeliness::Guaranteed(sum)
    }
}

fn views(model: &CapacityModel, scenario: &OutageScenario) -> (Vec<RouteView>, Vec<ResourceView>) {
    let period = period_seconds(&model.unit);
    let mut used_resources = BTreeSet::new();
    let routes: Vec<RouteView> = scenario
        .fallbacks
        .iter()
        .map(|rid| {
            let route = &model.routes[rid];
            let eligible = scenario.eligibility[rid];
            let timeliness = if eligible {
                timeliness(model, rid, scenario.deadline_ms)
            } else {
                Timeliness::NotAssessed
            };
            let excluded = matches!(
                timeliness,
                Timeliness::ExceedsDeadline(_) | Timeliness::NotBounded
            );
            let spare = match (route.capacity.value, route.used.value) {
                (Some(c), Some(u)) => Some(c.saturating_sub(u)),
                _ => None,
            };
            let mut incidences: Vec<Incidence> = route
                .resources
                .iter()
                .map(|r| Incidence {
                    resource: r.clone(),
                    amount: 1,
                    occupancy: None,
                    coefficient: Some(1),
                })
                .collect();
            for u in &route.uses {
                let occupancy = u.occupancy_s.as_ref().map(|m| m.value);
                let coefficient = match occupancy {
                    None => Some(u.amount as u128),
                    Some(Some(o)) => Some(u.amount as u128 * o as u128),
                    Some(None) => None,
                };
                incidences.push(Incidence {
                    resource: u.resource.clone(),
                    amount: u.amount,
                    occupancy,
                    coefficient,
                });
            }
            incidences.sort_by(|a, b| a.resource.cmp(&b.resource));
            for i in &incidences {
                used_resources.insert(i.resource.clone());
            }
            RouteView {
                id: rid.clone(),
                eligible,
                timeliness,
                spare,
                capacity: route.capacity.value,
                cost: route.cost,
                incidences,
                active: eligible && !excluded,
            }
        })
        .collect();
    let resources = used_resources
        .into_iter()
        .map(|id| {
            let r = &model.resources[&id];
            let (capacity, unit) = match r.kind {
                ResourceKind::Rate => (
                    r.headroom.value.map(u128::from),
                    r.unit.clone().unwrap_or_else(|| model.unit.clone()),
                ),
                ResourceKind::Concurrency => {
                    let p = period.unwrap_or(1);
                    let base = r.unit.clone().unwrap_or_else(|| "slots".to_owned());
                    let per = model.unit.rsplit_once('/').map_or("", |(_, p)| p);
                    (
                        r.headroom.value.map(|h| h as u128 * p as u128),
                        format!("{base}*s per {per}"),
                    )
                }
            };
            ResourceView {
                id,
                kind: r.kind,
                headroom: r.headroom.value,
                capacity,
                unit,
            }
        })
        .collect();
    (routes, resources)
}

/// Build the solver problem for one mode; returns the problem and the route index of each variable.
fn problem(
    routes: &[RouteView],
    resources: &[ResourceView],
    demand: u64,
    budget: u64,
    mode: Mode,
) -> (Problem, Vec<usize>) {
    let mut vars = Vec::new();
    let mut caps = Vec::new();
    let mut costs = Vec::new();
    for (i, r) in routes.iter().enumerate() {
        if !r.active {
            continue;
        }
        let mut cap = match (r.spare, mode) {
            (Some(s), _) => s.min(demand),
            (None, Mode::Pessimistic) => 0,
            (None, Mode::Optimistic) => r.capacity.map_or(demand, |c| c.min(demand)),
        };
        if mode == Mode::Pessimistic
            && (r.timeliness == Timeliness::Unknown
                || r.incidences.iter().any(|i| i.coefficient.is_none()))
        {
            cap = 0;
        }
        vars.push(i);
        caps.push(cap);
        costs.push(r.cost.unwrap_or(0));
    }
    let mut rows = Vec::new();
    for res in resources {
        let capacity = match (res.capacity, mode) {
            (Some(c), _) => c,
            (None, Mode::Pessimistic) => 0,
            (None, Mode::Optimistic) => continue,
        };
        let mut terms = Vec::new();
        for (v, &ri) in vars.iter().enumerate() {
            for inc in &routes[ri].incidences {
                if inc.resource == res.id {
                    // An unknown coefficient: pessimistic caps the variable at 0, optimistic drops the term.
                    // A zero coefficient (`occupancy_s: 0`) consumes nothing, so it adds no term: the search
                    // divides by every coefficient it keeps.
                    if let Some(a) = inc.coefficient.filter(|&a| a > 0) {
                        terms.push((v, a));
                    }
                }
            }
        }
        if !terms.is_empty() {
            rows.push(Row { capacity, terms });
        }
    }
    (
        Problem {
            demand,
            caps,
            costs,
            rows,
            budget,
        },
        vars,
    )
}

fn unknown_inputs(
    model: &CapacityModel,
    scenario: &OutageScenario,
    routes: &[RouteView],
) -> Vec<Value> {
    let as_of = scenario.as_of.as_deref();
    let mut out = Vec::new();
    let mut seen_resources = BTreeSet::new();
    for r in routes {
        let consulted = r.active;
        if !consulted {
            continue;
        }
        let route = &model.routes[&r.id];
        if route.capacity.value.is_none() {
            out.push(missing_entry(
                format!("routes/{}/capacity", r.id),
                &route.capacity,
                as_of,
            ));
        }
        if route.used.value.is_none() {
            out.push(missing_entry(
                format!("routes/{}/used", r.id),
                &route.used,
                as_of,
            ));
        }
        if r.timeliness == Timeliness::Unknown {
            match &route.latency_ms {
                None => out.push(missing_entry(
                    format!("routes/{}/latency_ms", r.id),
                    &Measurement {
                        value: None,
                        observed_at: None,
                        note: Some("no latency declared while a deadline is set".to_owned()),
                    },
                    as_of,
                )),
                Some(list) => {
                    for c in list.iter().filter(|c| c.value.value.is_none()) {
                        out.push(missing_entry(
                            format!("routes/{}/latency_ms/{}", r.id, c.component),
                            &c.value,
                            as_of,
                        ));
                    }
                }
            }
        }
        for u in &route.uses {
            if let Some(m) = &u.occupancy_s {
                if m.value.is_none() {
                    out.push(missing_entry(
                        format!("routes/{}/uses/{}/occupancy_s", r.id, u.resource),
                        m,
                        as_of,
                    ));
                }
            }
        }
        for inc in &r.incidences {
            seen_resources.insert(inc.resource.clone());
        }
    }
    for id in seen_resources {
        let res = &model.resources[&id];
        if res.headroom.value.is_none() {
            out.push(missing_entry(
                format!("resources/{id}/headroom"),
                &res.headroom,
                as_of,
            ));
        }
    }
    out
}

fn slack(capacity: Option<u128>, used: Option<u128>) -> (Value, bool) {
    match (capacity, used) {
        (Some(c), Some(u)) => {
            let s = c.saturating_sub(u);
            (json!(u64::try_from(s).unwrap_or(u64::MAX)), s == 0)
        }
        _ => (Value::Null, false),
    }
}

fn num(v: Option<u128>) -> Value {
    match v {
        Some(x) => match u64::try_from(x) {
            Ok(u) => json!(u),
            // Above 2^64-1 (concurrency capacities can reach it): exact decimal text.
            Err(_) => json!(x.to_string()),
        },
        None => Value::Null,
    }
}

/// Solve a multi-route problem and return the unsealed `samya.allocation-result/1` object.
pub fn solve_body(model: &CapacityModel, scenario: &OutageScenario) -> Map<String, Value> {
    let demand = scenario.demand;
    let budget = scenario
        .max_search_nodes
        .unwrap_or(DEFAULT_MAX_SEARCH_NODES);
    let (routes, resources) = views(model, scenario);

    let mut unknowns = Vec::new();
    let status;
    let decided_by;
    let mut x_route: Vec<Option<u64>> = vec![Some(0); routes.len()];
    let mut bounds = Value::Null;
    let mut search = json!({"nodes": 0, "budget": budget, "exhausted": false});
    let mut cost_total: Option<u128> = Some(0);
    let any_active = routes.iter().any(|r| r.active);

    if demand == 0 {
        status = AllocationStatus::Complete;
        decided_by = "zero_demand";
    } else if !any_active {
        status = AllocationStatus::Partial;
        decided_by = "no_eligible_route";
    } else {
        unknowns = unknown_inputs(model, scenario, &routes);
        let (pp, pvars) = problem(&routes, &resources, demand, budget, Mode::Pessimistic);
        let pess = solve(&pp);
        let (opt, nodes) = if unknowns.is_empty() {
            (pess.clone(), pess.nodes)
        } else {
            let (op, _) = problem(&routes, &resources, demand, budget, Mode::Optimistic);
            let o = solve(&op);
            let n = pess.nodes + o.nodes;
            (o, n)
        };
        let exhausted = pess.exhausted || opt.exhausted;
        // A budget that ran out still decides the answer when the bounds prove it: the reported (pessimistic)
        // allocation must be the proved optimum, and the optimistic solve is used only for its total.
        let settled = pess.proved && (!opt.exhausted || opt.total == opt.upper_bound);
        search = json!({"nodes": nodes, "budget": budget, "exhausted": exhausted});
        for (v, &ri) in pvars.iter().enumerate() {
            x_route[ri] = Some(pess.x[v]);
        }
        cost_total = Some(pess.cost);
        if !settled {
            status = AllocationStatus::ResourceLimited;
            decided_by = "budget_exhausted";
            bounds = json!({
                "recovered_at_least": pess.total,
                "recovered_at_most": if opt.exhausted { opt.upper_bound } else { opt.total },
            });
        } else if pess.total != opt.total || (!unknowns.is_empty() && pess.total < demand) {
            // Missing measurements come before bounds, as on the single-route path: an unknown input is resolved
            // only when the allocation that ignores it already meets the whole demand. A shortfall is never
            // reported while a consulted input is unmeasured, even when the bounds say the input cannot matter
            // (for example zero spare on every route with an unknown shared headroom).
            status = AllocationStatus::Unknown;
            decided_by = "missing_measurement";
            bounds = json!({"recovered_at_least": pess.total, "recovered_at_most": opt.total});
            x_route = vec![None; routes.len()];
            cost_total = None;
        } else {
            status = if pess.total == demand {
                AllocationStatus::Complete
            } else {
                AllocationStatus::Partial
            };
            decided_by = if exhausted {
                "proved_by_bounds"
            } else {
                "optimum"
            };
            bounds = json!({"recovered_at_least": pess.total, "recovered_at_most": pess.total});
        }
    }
    let known = status != AllocationStatus::Unknown;
    let recovered: Option<u64> = if known {
        Some(x_route.iter().map(|x| x.unwrap_or(0)).sum())
    } else {
        None
    };

    // Constraint projection: demand, each route's capacity, each shared resource once with all incidences.
    let mut constraints = Vec::new();
    let (s, b) = slack(Some(demand as u128), recovered.map(u128::from));
    constraints.push(json!({
        "kind": "demand", "id": "demand", "unit": model.unit, "capacity": demand,
        "used": recovered, "slack": s, "binding": b,
    }));
    let mut limiting = Vec::new();
    let short = known && recovered.is_some_and(|r| r < demand);
    let mut route_reports = Vec::new();
    for (i, r) in routes.iter().enumerate() {
        let used = if r.active { x_route[i] } else { Some(0) };
        let (s, b) = slack(r.spare.map(u128::from), used.map(u128::from));
        constraints.push(json!({
            "kind": "route_capacity", "id": r.id, "unit": model.unit, "capacity": r.spare,
            "used": used, "slack": s, "binding": b && r.active, "active": r.active,
        }));
        let excluded_by = if !r.eligible {
            Some("eligibility")
        } else {
            match r.timeliness {
                Timeliness::ExceedsDeadline(_) => Some("deadline"),
                Timeliness::NotBounded => Some("latency_not_bounded"),
                _ => None,
            }
        };
        if short {
            if let Some(kind) = excluded_by {
                limiting.push(json!({"kind": kind, "id": r.id, "available": 0}));
            }
        }
        let latency_upper = match r.timeliness {
            Timeliness::Guaranteed(t) | Timeliness::ExceedsDeadline(t) => json!(t),
            _ => Value::Null,
        };
        route_reports.push(json!({
            "route": r.id,
            "eligible": r.eligible,
            "timeliness": r.timeliness.as_str(),
            "latency_upper_ms": latency_upper,
            "excluded_by": excluded_by,
            "spare": r.spare,
            "cost_per_unit": r.cost,
            "recovered": used,
        }));
    }
    if short {
        for (i, r) in routes.iter().enumerate() {
            if r.active && r.spare.is_some() && x_route[i] == r.spare {
                limiting.push(json!({"kind": "route_capacity", "id": r.id, "available": r.spare}));
            }
        }
    }
    for res in &resources {
        let mut incidences = Vec::new();
        let mut used: Option<u128> = Some(0);
        for (i, r) in routes.iter().enumerate() {
            for inc in r.incidences.iter().filter(|inc| inc.resource == res.id) {
                let mut entry = json!({
                    "route": r.id, "amount": inc.amount, "coefficient": num(inc.coefficient),
                    "active": r.active,
                });
                if let Some(o) = inc.occupancy {
                    entry["occupancy_s"] = json!(o);
                }
                incidences.push(entry);
                if r.active {
                    used = match (used, inc.coefficient, x_route[i]) {
                        (Some(u), Some(a), Some(x)) => Some(u + a * x as u128),
                        (Some(u), _, Some(0)) => Some(u),
                        _ => None,
                    };
                }
            }
        }
        let (s, b) = slack(res.capacity, used);
        constraints.push(json!({
            "kind": "shared_resource", "id": res.id, "resource_kind": res.kind.as_str(),
            "unit": res.unit, "headroom": res.headroom, "capacity": num(res.capacity),
            "incidences": incidences, "used": num(used), "slack": s, "binding": b,
        }));
        if short && b {
            limiting.push(
                json!({"kind": "shared_resource", "id": res.id, "available": num(res.capacity)}),
            );
        }
    }

    let mut assumptions = vec![
        "several approved fallback routes; eligibility supplied by the caller".to_owned(),
        "objective: maximize completed units, then minimize total cost, then fill routes in the declared fallback_routes order".to_owned(),
        "integer allocation; each unit on a route consumes the declared amount of every resource it uses".to_owned(),
        "integer rates in one unit over one frozen window".to_owned(),
    ];
    for res in resources
        .iter()
        .filter(|r| r.kind == ResourceKind::Concurrency)
    {
        assumptions.push(format!(
            "concurrency resource `{}`: a request holds `amount` slots for occupancy_s seconds with no stalls; \
             capacity is slots times the unit period",
            res.id
        ));
    }
    if scenario.deadline_ms.is_some() {
        assumptions.push(
            "guaranteed-on-time projection: a route qualifies only when every declared latency component is an \
             upper bound and their sum is at most the deadline (inclusive)"
                .to_owned(),
        );
    }
    if model.window.is_none() {
        assumptions.push("no observation window declared in the model".to_owned());
    }
    for r in &routes {
        let route = &model.routes[&r.id];
        if let (Some(c), Some(u)) = (route.capacity.value, route.used.value) {
            if u > c {
                assumptions.push(format!(
                    "route `{}` is already over capacity by {}; its spare capacity is taken as 0",
                    r.id,
                    u - c
                ));
            }
        }
    }
    // An unknown is "unresolved" (it cannot change the answer) only when the allocation that ignores it meets the
    // whole demand. A budget-limited incumbent that falls short could still be raised by any consulted unknown,
    // so those stay missing.
    let short_of_demand = recovered.is_some_and(|x| x < demand);
    let (missing, unresolved) = if status == AllocationStatus::Unknown
        || (status == AllocationStatus::ResourceLimited && short_of_demand)
    {
        (unknowns, Vec::new())
    } else {
        if !unknowns.is_empty() && status != AllocationStatus::ResourceLimited {
            assumptions.push(
                "the unresolved inputs cannot change the recovered total; the allocation uses known capacity only"
                    .to_owned(),
            );
        }
        (Vec::new(), unknowns)
    };

    let unmet = recovered.map(|x| demand - x);
    let allocations: Vec<Value> = routes
        .iter()
        .enumerate()
        .map(|(i, r)| {
            json!({"route": r.id, "recovered": if r.active { x_route[i] } else { Some(0) }})
        })
        .collect();
    let input_sha256 = digest(&json!({"model": model.sha256, "scenario": scenario.sha256}));
    let mut result = Map::new();
    result.insert(
        "schema".into(),
        json!(schema::tag(schema::ALLOCATION_RESULT)),
    );
    result.insert("status".into(), json!(status.as_str()));
    result.insert("decided_by".into(), json!(decided_by));
    result.insert("unit".into(), json!(scenario.unit));
    result.insert("demand".into(), json!(demand));
    result.insert("recovered".into(), json!(recovered));
    result.insert("unmet".into(), json!(unmet));
    result.insert("allocations".into(), Value::Array(allocations));
    result.insert("limiting".into(), Value::Array(limiting));
    result.insert("missing_inputs".into(), Value::Array(missing));
    result.insert("unresolved_inputs".into(), Value::Array(unresolved));
    result.insert("assumptions".into(), json!(assumptions));
    result.insert(
        "objective".into(),
        json!({
            "criteria": ["max_completed", "min_cost", "route_order"],
            "route_order": scenario.fallbacks,
        }),
    );
    result.insert(
        "cost".into(),
        json!({"total": num(cost_total), "unit": model.cost_unit}),
    );
    result.insert("constraints".into(), Value::Array(constraints));
    result.insert("routes".into(), Value::Array(route_reports));
    result.insert("bounds".into(), bounds);
    result.insert("search".into(), search);
    result.insert("deadline_ms".into(), json!(scenario.deadline_ms));
    result.insert("model_id".into(), json!(model.model_id));
    result.insert("scenario_id".into(), json!(scenario.scenario_id));
    result.insert("lost_route".into(), json!(scenario.lost_route));
    result.insert("eligibility_ref".into(), json!(scenario.eligibility_ref));
    result.insert(
        "window".into(),
        match &model.window {
            Some((s, e)) => json!({"start": s, "end": e}),
            None => Value::Null,
        },
    );
    result.insert(
        "solver".into(),
        json!({"name": SOLVER, "version": crate::VERSION}),
    );
    result.insert("model_sha256".into(), json!(model.sha256));
    result.insert("scenario_sha256".into(), json!(scenario.sha256));
    result.insert("input_sha256".into(), json!(input_sha256));
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::capacity::allocate_documents;
    use crate::error::ErrorCode;
    use proptest::prelude::*;

    fn bc_model(shared: Value) -> Value {
        json!({
            "schema": "samya.capacity-model/1",
            "model_id": "mirrors",
            "unit": "reads/min",
            "resources": [{"id": "index", "headroom": shared, "unit": "index-calls/min"}],
            "routes": [
                {"id": "B", "capacity": 10, "used": 0, "uses": [{"resource": "index", "amount": 1}]},
                {"id": "C", "capacity": 10, "used": 0, "uses": [{"resource": "index", "amount": 2}]},
            ],
        })
    }

    fn bc_scenario(demand: u64) -> Value {
        json!({
            "schema": "samya.outage-scenario/1",
            "scenario_id": "a-lost",
            "lost_route": "A",
            "demand": demand,
            "unit": "reads/min",
            "fallback_routes": ["B", "C"],
            "eligibility": {"B": true, "C": true},
        })
    }

    /// SAM-RESOURCE-AC01
    #[test]
    fn ac01_b_ten_c_one() {
        let r = allocate_documents(&bc_model(json!(12)), &bc_scenario(30)).unwrap();
        assert_eq!(
            r["allocations"],
            json!([{"route": "B", "recovered": 10}, {"route": "C", "recovered": 1}])
        );
        assert_eq!((&r["recovered"], &r["unmet"]), (&json!(11), &json!(19)));
        assert_eq!(r["status"], "partial");
        assert_eq!(r["solver"]["name"], SOLVER);
    }

    /// SAM-RESOURCE-AC02
    #[test]
    fn ac02_one_constraint_two_incidences() {
        let r = allocate_documents(&bc_model(json!(12)), &bc_scenario(30)).unwrap();
        let shared: Vec<&Value> = r["constraints"]
            .as_array()
            .unwrap()
            .iter()
            .filter(|c| c["kind"] == "shared_resource")
            .collect();
        assert_eq!(shared.len(), 1);
        assert_eq!(shared[0]["incidences"].as_array().unwrap().len(), 2);
        assert_eq!(shared[0]["used"], 12);
        assert_eq!(shared[0]["binding"], true);
    }

    /// SAM-RESOURCE-AC03
    #[test]
    fn ac03_slots_without_occupancy() {
        let mut m = bc_model(json!(12));
        m["resources"] =
            json!([{"id": "pool", "headroom": 20, "unit": "slots", "kind": "concurrency"}]);
        m["routes"][0]["uses"] = json!([{"resource": "pool"}]);
        m["routes"][1]["uses"] = json!([{"resource": "pool"}]);
        let e = allocate_documents(&m, &bc_scenario(30)).unwrap_err();
        assert_eq!(e.code, ErrorCode::Units);
        m["routes"][0]["uses"] = json!([{"resource": "pool", "occupancy_s": null}]);
        m["routes"][1]["uses"] = json!([{"resource": "pool", "occupancy_s": 6}]);
        let r = allocate_documents(&m, &bc_scenario(30)).unwrap();
        assert_eq!(r["status"], "unknown");
        assert_eq!(
            r["missing_inputs"][0]["input"],
            "routes/B/uses/pool/occupancy_s"
        );
        m["routes"][0]["uses"] = json!([{"resource": "pool", "occupancy_s": 6}]);
        // 20 slots * 60 s / 6 s per request = 200 requests/min across both routes; route caps bind first.
        let r = allocate_documents(&m, &bc_scenario(30)).unwrap();
        assert_eq!(r["recovered"], 20);
    }

    /// Zero spare on every route with an unknown shared headroom is `unknown`, as on the single-route path.
    #[test]
    fn zero_spare_with_unknown_headroom_is_unknown_like_the_single_route_path() {
        let mut m = bc_model(Value::Null);
        m["routes"][0]["used"] = json!(10);
        m["routes"][1]["used"] = json!(12);
        let r = allocate_documents(&m, &bc_scenario(30)).unwrap();
        assert_eq!(r["status"], "unknown");
        assert_eq!(r["recovered"], Value::Null);
        assert_eq!(r["missing_inputs"][0]["input"], "resources/index/headroom");
        assert_eq!(
            r["bounds"],
            json!({"recovered_at_least": 0, "recovered_at_most": 0})
        );
        // The single-route path gives the same status for the same situation.
        let single = json!({
            "schema": "samya.capacity-model/1", "model_id": "one", "unit": "reads/min",
            "resources": [{"id": "index", "headroom": null}],
            "routes": [{"id": "B", "capacity": 10, "used": 10, "resources": ["index"]}],
        });
        let mut s = bc_scenario(30);
        s["fallback_routes"] = json!(["B"]);
        s["eligibility"] = json!({"B": true});
        let one = crate::capacity::allocate_documents(&single, &s).unwrap();
        assert_eq!(one["status"], "unknown");
        assert_eq!(
            one["missing_inputs"][0]["input"],
            "resources/index/headroom"
        );
    }

    /// An unknown input that cannot matter because the known routes already meet the demand stays unresolved.
    #[test]
    fn unknown_input_is_resolved_only_when_the_demand_is_met_without_it() {
        let mut m = bc_model(json!(100));
        m["routes"][1]["capacity"] = Value::Null;
        let r = allocate_documents(&m, &bc_scenario(10)).unwrap();
        assert_eq!(r["status"], "complete");
        assert_eq!(r["recovered"], 10);
        assert_eq!(r["unresolved_inputs"][0]["input"], "routes/C/capacity");
        // With a shortfall the same unknown makes the answer unknown.
        let r = allocate_documents(&m, &bc_scenario(30)).unwrap();
        assert_eq!(r["status"], "unknown");
        assert_eq!(r["missing_inputs"][0]["input"], "routes/C/capacity");
    }

    fn arb_problem() -> impl Strategy<Value = Problem> {
        (1usize..=4, 0usize..=2).prop_flat_map(|(n, m)| {
            (
                0u64..=12,
                prop::collection::vec(0u64..=4, n),
                prop::collection::vec(0u64..=3, n),
                prop::collection::vec((0u128..=9, prop::collection::vec(0u128..=3, n)), m),
            )
                .prop_map(|(demand, caps, costs, rows)| Problem {
                    demand,
                    caps,
                    costs,
                    rows: rows
                        .into_iter()
                        .map(|(capacity, coefs)| Row {
                            capacity,
                            terms: coefs
                                .into_iter()
                                .enumerate()
                                .filter(|(_, a)| *a > 0)
                                .collect(),
                        })
                        .collect(),
                    budget: 1_000_000,
                })
        })
    }

    /// Wider problems with frequent cost ties and repeated routes (so dominance and the tie rule both matter).
    fn arb_wide_problem() -> impl Strategy<Value = Problem> {
        (2usize..=6, 1usize..=3).prop_flat_map(|(n, m)| {
            (
                0u64..=20,
                prop::collection::vec(0u64..=3, n),
                prop::collection::vec(0u64..=1, n),
                prop::collection::vec((0u128..=8, prop::collection::vec(0u128..=2, n)), m),
                prop::collection::vec(any::<bool>(), n),
            )
                .prop_map(|(demand, mut caps, mut costs, mut rows, copy)| {
                    // Make some routes exact copies of their predecessor.
                    for v in 1..caps.len() {
                        if copy[v] {
                            caps[v] = caps[v - 1];
                            costs[v] = costs[v - 1];
                            for row in rows.iter_mut() {
                                row.1[v] = row.1[v - 1];
                            }
                        }
                    }
                    Problem {
                        demand,
                        caps,
                        costs,
                        rows: rows
                            .into_iter()
                            .map(|(capacity, coefs)| Row {
                                capacity,
                                terms: coefs
                                    .into_iter()
                                    .enumerate()
                                    .filter(|(_, a)| *a > 0)
                                    .collect(),
                            })
                            .collect(),
                        budget: 1_000_000,
                    }
                })
        })
    }

    proptest! {
        /// SAM-RESOURCE-AC01
        #[test]
        fn branch_and_bound_equals_enumeration(p in arb_problem()) {
            let s = solve(&p);
            let (x, total, cost) = brute_force(&p);
            prop_assert!(!s.exhausted);
            prop_assert_eq!((s.x, s.total, s.cost), (x, total, cost));
        }

        /// SAM-RESOURCE-AC01: the LP dual bound, dominance and the greedy floor keep the brute-force optimum
        /// and its tie rule on wider problems.
        #[test]
        fn stronger_bounds_keep_the_enumerated_optimum(p in arb_wide_problem()) {
            let s = solve(&p);
            let (x, total, cost) = brute_force(&p);
            prop_assert!(!s.exhausted);
            prop_assert_eq!((s.x, s.total, s.cost), (x, total, cost));
            prop_assert!(s.upper_bound >= s.total);
        }

        /// An exhausted search still returns a feasible allocation and a valid upper bound.
        #[test]
        fn exhausted_search_is_feasible_and_bounded(p in arb_wide_problem(), budget in 1u64..6) {
            let s = solve(&Problem { budget, ..p.clone() });
            let (_, best, _) = brute_force(&p);
            prop_assert!(s.total <= best && best <= s.upper_bound.max(s.total) || !s.exhausted);
            prop_assert!(s.x.iter().sum::<u64>() == s.total && s.total <= p.demand);
            for row in &p.rows {
                prop_assert!(row.terms.iter().map(|&(v, a)| a * s.x[v] as u128).sum::<u128>() <= row.capacity);
            }
        }

        /// A search stopped by its budget never counts a node past it, and an answer it claims as proved by its
        /// bounds is the enumerated optimum, ties included (wide problems: cost ties and repeated routes).
        #[test]
        fn proved_answers_under_a_small_budget_equal_enumeration(p in arb_wide_problem(), budget in 1u64..8) {
            let s = solve(&Problem { budget, ..p.clone() });
            prop_assert!(s.nodes <= budget);
            prop_assert!(s.proved || s.exhausted);
            if s.proved {
                prop_assert_eq!((s.x, s.total, s.cost), brute_force(&p));
            }
        }

        /// As above, on problems with distinct costs.
        #[test]
        fn proved_answers_with_costs_equal_enumeration(p in arb_problem(), budget in 1u64..6) {
            let s = solve(&Problem { budget, ..p.clone() });
            prop_assert!(s.nodes <= budget);
            if s.proved {
                prop_assert_eq!((s.x, s.total, s.cost), brute_force(&p));
            }
        }
    }

    #[test]
    fn equal_bounds_reached_by_the_search_are_proved() {
        // Two routes with spare 14 and 10, demand 30, no costs: the second node reaches 14 + 10 = 24, the root
        // bound. A budget of 2 stops before the node that would close the search, but the answer is proved.
        let p = Problem {
            demand: 30,
            caps: vec![14, 10],
            costs: vec![0, 0],
            rows: vec![],
            budget: 2,
        };
        let s = solve(&p);
        assert!(s.exhausted && s.proved);
        assert_eq!(
            (s.x.clone(), s.total, s.nodes, s.upper_bound),
            (vec![14, 10], 24, 2, 24)
        );
        assert_eq!((s.x, s.total, s.cost), brute_force(&p));
        // With costs that the search has not yet minimized, equal totals do not prove the answer.
        let costed = Problem {
            demand: 1000,
            caps: vec![1000, 1000],
            costs: vec![2, 1],
            rows: vec![],
            budget: 10,
        };
        let s = solve(&costed);
        assert!(s.exhausted && !s.proved);
        assert_eq!((s.total, s.upper_bound, s.nodes), (1000, 1000, 10));
    }

    #[test]
    fn root_dual_bound_is_the_lp_value() {
        // Two routes share one row 1·x0 + 2·x1 ≤ 12, caps 10 each, demand 30: the LP optimum is 10 + 1 = 11.
        let p = Problem {
            demand: 30,
            caps: vec![10, 10],
            costs: vec![1, 2],
            rows: vec![Row {
                capacity: 12,
                terms: vec![(0, 1), (1, 2)],
            }],
            budget: 1000,
        };
        let mut s = Search::new(&p);
        s.fill_caps(0, u64::MAX, p.demand);
        s.duals[0] = root_dual(&p);
        assert_eq!(s.dual_bound(0, p.demand), Some(11));
        assert_eq!(dominators(&p), vec![vec![], vec![0]]);
        assert_eq!(greedy(&p).1, 11);
    }

    #[test]
    fn budget_gives_resource_limited_with_a_feasible_incumbent() {
        let p = Problem {
            demand: 1000,
            caps: vec![40; 6],
            costs: vec![0; 6],
            rows: vec![Row {
                capacity: 101,
                terms: (0..6).map(|v| (v, 3 + v as u128)).collect(),
            }],
            budget: 5,
        };
        let s = solve(&p);
        assert!(s.exhausted);
        assert!(s.upper_bound >= s.total);
        let used: u128 =
            s.x.iter()
                .enumerate()
                .map(|(v, &x)| (3 + v as u128) * x as u128)
                .sum();
        assert!(used <= 101);
        let mut s2 = bc_scenario(30);
        s2["max_search_nodes"] = json!(1);
        let r = allocate_documents(&bc_model(json!(12)), &s2).unwrap();
        assert_eq!(r["status"], "resource_limited");
        assert_eq!(r["search"]["exhausted"], true);
    }
}
