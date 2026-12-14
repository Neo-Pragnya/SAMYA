//! Integer minimum-cost maximum flow by successive shortest paths with Johnson potentials.
//!
//! Why this algorithm: the logistics objective is lexicographic (most on-time units, then least cost, then a
//! declared tie order). Successive shortest paths keeps a minimum-cost flow for every flow value it passes
//! through, so stopping when the sink becomes unreachable gives a minimum-cost maximum flow directly, with no
//! penalty weights to tune. Costs are pairs `(cost, tie)` compared lexicographically; shortest paths and
//! potentials work over any totally ordered abelian group, so the tie order is honoured exactly instead of being
//! folded into one weighted number that could overflow or trade cost for tie rank. All input costs are
//! nonnegative, so the initial potentials are zero and Dijkstra applies from the first round. Network simplex is
//! asymptotically faster on large instances but is far more code to get exactly right; the time-expanded
//! networks here are small to medium and the benchmark reports measured sizes.
//!
//! Capacities and flows are `i64`; [`INF`] stands for an unbounded arc. Determinism: arcs are stored in insertion
//! order and Dijkstra breaks ties by node index, so the same graph gives the same flow.

use std::cmp::Ordering;
use std::collections::BinaryHeap;
use std::ops::{Add, Neg, Sub};

/// Capacity of an unbounded arc.
pub const INF: i64 = i64::MAX / 4;

/// A lexicographic cost: primary cost, then tie rank.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default, Hash)]
pub struct Cost(pub i128, pub i128);

impl Add for Cost {
    type Output = Cost;
    fn add(self, o: Cost) -> Cost {
        Cost(self.0 + o.0, self.1 + o.1)
    }
}

impl Sub for Cost {
    type Output = Cost;
    fn sub(self, o: Cost) -> Cost {
        Cost(self.0 - o.0, self.1 - o.1)
    }
}

impl Neg for Cost {
    type Output = Cost;
    fn neg(self) -> Cost {
        Cost(-self.0, -self.1)
    }
}

impl Cost {
    fn scale(self, k: i64) -> Cost {
        Cost(self.0 * k as i128, self.1 * k as i128)
    }
}

/// A flow network. Arc `2k` is the forward arc of the `k`-th added arc, `2k + 1` its residual reverse.
#[derive(Debug, Clone, Default)]
pub struct Network {
    head: Vec<Vec<usize>>,
    to: Vec<usize>,
    cap: Vec<i64>,
    cost: Vec<Cost>,
    original: Vec<i64>,
}

/// Result of [`Network::min_cost_max_flow`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FlowResult {
    /// Total flow from source to sink.
    pub flow: i64,
    /// Total lexicographic cost.
    pub cost: Cost,
    /// Number of augmenting paths used.
    pub augmentations: usize,
    /// Arcs examined by the shortest-path searches.
    pub work: u64,
    /// True when the work budget ran out before the flow was maximal: `flow` and `cost` are then those of the
    /// last completed augmentation (a minimum-cost flow of that value, not a maximum flow).
    pub limited: bool,
}

#[derive(PartialEq, Eq)]
struct Item(Cost, usize);

impl Ord for Item {
    fn cmp(&self, o: &Self) -> Ordering {
        // Min-heap on (cost, node).
        o.0.cmp(&self.0).then_with(|| o.1.cmp(&self.1))
    }
}

impl PartialOrd for Item {
    fn partial_cmp(&self, o: &Self) -> Option<Ordering> {
        Some(self.cmp(o))
    }
}

impl Network {
    /// A network with `n` nodes and no arcs.
    pub fn new(n: usize) -> Self {
        Network {
            head: vec![Vec::new(); n],
            ..Network::default()
        }
    }

    /// Number of nodes.
    pub fn nodes(&self) -> usize {
        self.head.len()
    }

    /// Add a node and return its index.
    pub fn add_node(&mut self) -> usize {
        self.head.push(Vec::new());
        self.head.len() - 1
    }

    /// Add an arc `u → v` with a capacity and a nonnegative cost; returns the arc handle.
    pub fn add_arc(&mut self, u: usize, v: usize, cap: i64, cost: Cost) -> usize {
        let id = self.to.len();
        self.head[u].push(id);
        self.to.push(v);
        self.cap.push(cap);
        self.cost.push(cost);
        self.original.push(cap);
        self.head[v].push(id + 1);
        self.to.push(u);
        self.cap.push(0);
        self.cost.push(-cost);
        self.original.push(0);
        id
    }

    /// Flow on an arc handle returned by [`Network::add_arc`].
    pub fn flow(&self, arc: usize) -> i64 {
        self.original[arc] - self.cap[arc]
    }

    /// Tail and head of an arc handle.
    pub fn ends(&self, arc: usize) -> (usize, usize) {
        (self.to[arc ^ 1], self.to[arc])
    }

    /// Capacity of an arc handle.
    pub fn capacity(&self, arc: usize) -> i64 {
        self.original[arc]
    }

    /// Nodes reachable from `s` in the residual network (the source side of a minimum cut after a max flow).
    pub fn residual_reachable(&self, s: usize) -> Vec<bool> {
        let mut seen = vec![false; self.nodes()];
        let mut stack = vec![s];
        seen[s] = true;
        while let Some(u) = stack.pop() {
            for &e in &self.head[u] {
                let v = self.to[e];
                if self.cap[e] > 0 && !seen[v] {
                    seen[v] = true;
                    stack.push(v);
                }
            }
        }
        seen
    }

    /// Push the maximum flow from `s` to `t` at minimum lexicographic cost.
    pub fn min_cost_max_flow(&mut self, s: usize, t: usize) -> FlowResult {
        self.min_cost_max_flow_within(s, t, u64::MAX)
    }

    /// [`Network::min_cost_max_flow`] within a work budget: the arcs examined by the shortest-path searches are
    /// counted, and no new search starts once the count exceeds `max_work` (the result is then `limited`).
    pub fn min_cost_max_flow_within(&mut self, s: usize, t: usize, max_work: u64) -> FlowResult {
        let n = self.nodes();
        let mut pot = vec![Cost::default(); n];
        let mut flow = 0i64;
        let mut cost = Cost::default();
        let mut augmentations = 0usize;
        let mut work = 0u64;
        let mut limited = false;
        if s == t {
            return FlowResult {
                flow,
                cost,
                augmentations,
                work,
                limited,
            };
        }
        let mut dist: Vec<Option<Cost>> = vec![None; n];
        let mut prev: Vec<usize> = vec![usize::MAX; n];
        loop {
            if work > max_work {
                limited = true;
                break;
            }
            dist.iter_mut().for_each(|d| *d = None);
            prev.iter_mut().for_each(|p| *p = usize::MAX);
            let mut heap = BinaryHeap::new();
            dist[s] = Some(Cost::default());
            heap.push(Item(Cost::default(), s));
            while let Some(Item(d, u)) = heap.pop() {
                if dist[u].is_some_and(|du| d > du) {
                    continue;
                }
                work = work.saturating_add(self.head[u].len() as u64);
                for &e in &self.head[u] {
                    if self.cap[e] == 0 {
                        continue;
                    }
                    let v = self.to[e];
                    let nd = d + self.cost[e] + pot[u] - pot[v];
                    if dist[v].is_none_or(|dv| nd < dv) {
                        dist[v] = Some(nd);
                        prev[v] = e;
                        heap.push(Item(nd, v));
                    }
                }
            }
            let Some(_) = dist[t] else {
                break;
            };
            for v in 0..n {
                if let Some(d) = dist[v] {
                    pot[v] = pot[v] + d;
                }
            }
            let mut push = INF;
            let mut v = t;
            while v != s {
                let e = prev[v];
                push = push.min(self.cap[e]);
                v = self.to[e ^ 1];
            }
            let mut v = t;
            while v != s {
                let e = prev[v];
                self.cap[e] -= push;
                self.cap[e ^ 1] += push;
                cost = cost + self.cost[e].scale(push);
                v = self.to[e ^ 1];
            }
            flow += push;
            augmentations += 1;
            if push >= INF {
                break;
            }
        }
        FlowResult {
            flow,
            cost,
            augmentations,
            work,
            limited,
        }
    }
}

/// Reference for tests: enumerate every integer flow on a tiny network and return the best
/// `(flow, cost)` with the lexicographic objective. Arcs are `(u, v, cap, cost)`; `s`, `t` are nodes.
pub fn brute_force(
    n: usize,
    arcs: &[(usize, usize, i64, Cost)],
    s: usize,
    t: usize,
) -> (i64, Cost) {
    let m = arcs.len();
    let mut f = vec![0i64; m];
    let mut best = (0i64, Cost::default());
    loop {
        let mut bal = vec![0i64; n];
        for (k, &(u, v, _, _)) in arcs.iter().enumerate() {
            bal[u] -= f[k];
            bal[v] += f[k];
        }
        let conserved = (0..n).all(|x| x == s || x == t || bal[x] == 0);
        if conserved && bal[t] >= 0 {
            let value = bal[t];
            let c = arcs
                .iter()
                .enumerate()
                .fold(Cost::default(), |acc, (k, a)| acc + a.3.scale(f[k]));
            if value > best.0 || (value == best.0 && c < best.1) {
                best = (value, c);
            }
        }
        let mut k = 0;
        loop {
            if k == m {
                return best;
            }
            if f[k] < arcs[k].2 {
                f[k] += 1;
                break;
            }
            f[k] = 0;
            k += 1;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use proptest::prelude::*;

    proptest! {
        /// SAM-LOGISTICS-AC01 SAM-LOGISTICS-AC04
        #[test]
        fn ssp_equals_enumeration(
            arcs in prop::collection::vec((0usize..5, 0usize..5, 0i64..=3, 0i128..=4, 0i128..=3), 1..7)
        ) {
            let arcs: Vec<(usize, usize, i64, Cost)> = arcs
                .into_iter()
                .filter(|a| a.0 != a.1)
                .map(|(u, v, c, p, q)| (u, v, c, Cost(p, q)))
                .collect();
            let mut net = Network::new(5);
            for &(u, v, c, k) in &arcs {
                net.add_arc(u, v, c, k);
            }
            let r = net.min_cost_max_flow(0, 4);
            prop_assert_eq!((r.flow, r.cost), brute_force(5, &arcs, 0, 4));
        }
    }

    #[test]
    fn residual_cut() {
        let mut net = Network::new(3);
        let a = net.add_arc(0, 1, 5, Cost(1, 0));
        net.add_arc(1, 2, 3, Cost(1, 0));
        let r = net.min_cost_max_flow(0, 2);
        assert_eq!((r.flow, r.cost), (3, Cost(6, 0)));
        assert_eq!(net.flow(a), 3);
        assert_eq!(net.residual_reachable(0), vec![true, true, false]);
        assert_eq!(net.ends(a), (0, 1));
        assert_eq!(net.capacity(a), 5);
    }
}
