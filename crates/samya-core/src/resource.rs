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
//! value tried counts as one search node against the budget; an exhausted budget gives `resource_limited` with
//! the best feasible allocation found and an upper bound.
//!
//! Unknown measurements: the optimum is monotone in every input (more spare or headroom never lowers it; a larger
//! coefficient never raises it). The solver evaluates a pessimistic instance (unknown capacity and headroom 0,
//! unknown coefficients and on-time checks exclude the route) and an optimistic one (unknown limits removed).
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
        }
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
        let hi = self.ind_cap(k, drem);
        let mut v = hi;
        loop {
            self.nodes += 1;
            if self.nodes > self.p.budget {
                self.exhausted = true;
                return;
            }
            // Bound for the remaining branches x_k ∈ [0, v].
            self.fill_caps(k, v, drem);
            let bound = total + self.relax_bound(k, drem);
            if bound < self.best_total {
                break;
            }
            if bound == self.best_total {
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
pub fn solve(p: &Problem) -> Solution {
    let mut s = Search::new(p);
    let n = s.n;
    let root_ub = if n == 0 {
        0
    } else {
        s.fill_caps(0, u64::MAX, p.demand);
        s.relax_bound(0, p.demand)
    };
    if n > 0 {
        s.dfs(0, 0, 0);
    }
    let exhausted = s.exhausted;
    Solution {
        total: s.best_total,
        cost: s.best_cost,
        nodes: s.nodes,
        exhausted,
        upper_bound: if exhausted {
            root_ub.max(s.best_total)
        } else {
            s.best_total
        },
        x: s.best_x,
    }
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
            (None, Mode::Optimistic) => demand,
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
                    if let Some(a) = inc.coefficient {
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
        search = json!({"nodes": nodes, "budget": budget, "exhausted": exhausted});
        for (v, &ri) in pvars.iter().enumerate() {
            x_route[ri] = Some(pess.x[v]);
        }
        cost_total = Some(pess.cost);
        if exhausted {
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
            decided_by = "optimum";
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
    let (missing, unresolved) = if status == AllocationStatus::Unknown {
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

    proptest! {
        /// SAM-RESOURCE-AC01
        #[test]
        fn branch_and_bound_equals_enumeration(p in arb_problem()) {
            let s = solve(&p);
            let (x, total, cost) = brute_force(&p);
            prop_assert!(!s.exhausted);
            prop_assert_eq!((s.x, s.total, s.cost), (x, total, cost));
        }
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
