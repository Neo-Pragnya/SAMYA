"""Pure-Python implementations of the same algorithms the discrete solvers in the core use, for benchmarking.

Each function follows the Rust algorithm step for step (same branching order, same bounds, same tie rules), so
the outputs can be checked equal before anything is timed. None of this is used by the package.

- :func:`branch_and_bound`: ``crates/samya-core/src/resource.rs`` (DFS, per-row fractional relaxation bound,
  greedy cost bound, largest value first).
- :func:`time_expanded_flow`: ``crates/samya-core/src/logistics.rs`` network construction and
  ``crates/samya-core/src/flow.rs`` successive shortest paths with Dijkstra and potentials, lexicographic
  ``(cost, tie rank)`` arc costs.
- :func:`component_counts`: ``crates/samya-core/src/geometry.rs`` union-find sweep over sorted edges with
  0-dimensional persistence (merge distances).
"""

from __future__ import annotations

import heapq
from collections.abc import Sequence
from typing import Any

# ── Branch and bound ────────────────────────────────────────────────────────────────────────────────────────


def branch_and_bound(
    demand: int,
    caps: Sequence[int],
    costs: Sequence[int],
    rows: Sequence[tuple[int, Sequence[tuple[int, int]]]],
    budget: int = 1_000_000,
) -> dict[str, Any]:
    """Lexicographic optimum: max total, then min cost, then the largest vector in route order.

    ``rows`` are ``(capacity, [(variable, coefficient), ...])``.
    """
    n = len(caps)
    incid: list[list[tuple[int, int]]] = [[] for _ in range(n)]
    by_coef: list[list[tuple[int, int]]] = []
    for j, (_, terms) in enumerate(rows):
        for v, a in terms:
            incid[v].append((j, a))
        by_coef.append(sorted(terms, key=lambda t: (t[1], t[0])))
    by_cost = sorted(range(n), key=lambda v: (costs[v], v))
    hrem = [cap for cap, _ in rows]
    x = [0] * n
    work = [0] * n
    state = {"best_x": [0] * n, "best_total": 0, "best_cost": 0, "nodes": 0, "exhausted": False}

    def ind_cap(v: int, drem: int) -> int:
        c = min(caps[v], drem)
        for j, a in incid[v]:
            lim = hrem[j] // a
            if lim < c:
                c = lim
        return c

    def fill_caps(k: int, first: int, drem: int) -> None:
        for v in range(k, n):
            work[v] = ind_cap(v, drem)
        if first < work[k]:
            work[k] = first

    def relax_bound(k: int, drem: int) -> int:
        total = sum(work[k:])
        ub = min(total, drem)
        for j, terms in enumerate(by_coef):
            if ub == 0:
                break
            inside = covered = 0
            rem = hrem[j]
            full = True
            for v, a in terms:
                if v < k:
                    continue
                c = work[v]
                covered += c
                if not full:
                    continue
                if c * a <= rem:
                    inside += c
                    rem -= c * a
                else:
                    inside += rem // a
                    full = False
            ub = min(ub, inside + (total - covered))
        return ub

    def cost_bound(k: int, need: int) -> int | None:
        cost = 0
        for v in by_cost:
            if need == 0:
                break
            if v < k:
                continue
            t = min(work[v], need)
            cost += t * costs[v]
            need -= t
        return cost if need == 0 else None

    def leaf(total: int, cost: int) -> None:
        if total > state["best_total"] or (
            total == state["best_total"] and cost < state["best_cost"]
        ):
            state["best_total"] = total
            state["best_cost"] = cost
            state["best_x"] = x.copy()

    def apply(v: int, value: int, sign: int) -> None:
        for j, a in incid[v]:
            hrem[j] -= sign * a * value

    def dfs(k: int, total: int, cost: int) -> None:
        if state["exhausted"]:
            return
        drem = demand - total
        if k == n:
            leaf(total, cost)
            return
        v = ind_cap(k, drem)
        while True:
            state["nodes"] += 1
            if state["nodes"] > budget:
                state["exhausted"] = True
                return
            fill_caps(k, v, drem)
            bound = total + relax_bound(k, drem)
            if bound < state["best_total"]:
                break
            if bound == state["best_total"]:
                lb = cost_bound(k, state["best_total"] - total)
                if lb is None or cost + lb >= state["best_cost"]:
                    break
            c = cost + v * costs[k]
            if k + 1 == n:
                x[k] = v
                leaf(total + v, c)
                x[k] = 0
                break
            x[k] = v
            apply(k, v, 1)
            dfs(k + 1, total + v, c)
            apply(k, v, -1)
            x[k] = 0
            if state["exhausted"] or v == 0:
                break
            v -= 1

    if n:
        dfs(0, 0, 0)
    return {
        "x": state["best_x"],
        "total": state["best_total"],
        "cost": state["best_cost"],
        "nodes": state["nodes"],
        "exhausted": state["exhausted"],
    }


# ── Time-expanded min-cost max-flow ─────────────────────────────────────────────────────────────────────────

INF = 1 << 62
BIG = (
    10**12
)  # lexicographic (cost, rank) packed as cost * BIG + rank; path rank sums stay far below BIG


class _Net:
    def __init__(self) -> None:
        self.head: list[list[int]] = []
        self.to: list[int] = []
        self.cap: list[int] = []
        self.cost: list[int] = []

    def node(self) -> int:
        self.head.append([])
        return len(self.head) - 1

    def arc(self, u: int, v: int, cap: int, cost: int) -> int:
        e = len(self.to)
        self.to += [v, u]
        self.cap += [cap, 0]
        self.cost += [cost, -cost]
        self.head[u].append(e)
        self.head[v].append(e + 1)
        return e

    def min_cost_max_flow(self, s: int, t: int) -> tuple[int, int]:
        n = len(self.head)
        pot = [0] * n
        flow = augmentations = 0
        head, to, cap, cost = self.head, self.to, self.cap, self.cost
        while True:
            dist: list[int | None] = [None] * n
            prev = [-1] * n
            dist[s] = 0
            heap = [(0, s)]
            while heap:
                d, u = heapq.heappop(heap)
                du = dist[u]
                if du is not None and d > du:
                    continue
                pu = pot[u]
                for e in head[u]:
                    if cap[e] == 0:
                        continue
                    v = to[e]
                    nd = d + cost[e] + pu - pot[v]
                    dv = dist[v]
                    if dv is None or nd < dv:
                        dist[v] = nd
                        prev[v] = e
                        heapq.heappush(heap, (nd, v))
            if dist[t] is None:
                break
            for v in range(n):
                dv = dist[v]
                if dv is not None:
                    pot[v] += dv
            push = INF
            v = t
            while v != s:
                e = prev[v]
                push = min(push, cap[e])
                v = to[e ^ 1]
            v = t
            while v != s:
                e = prev[v]
                cap[e] -= push
                cap[e ^ 1] += push
                v = to[e ^ 1]
            flow += push
            augmentations += 1
            if push >= INF:
                break
        return flow, augmentations


def time_expanded_flow(
    arcs: Sequence[dict[str, Any]],
    supply: Sequence[tuple[str, int, int]],
    delivery: tuple[str, int],
) -> dict[str, Any]:
    """Max on-time flow at min cost, ties by sorted arc ID. Times are integer seconds.

    ``arcs``: ``{"id", "from", "depart", "to", "arrive", "capacity", "cost"}``; ``supply``: ``(facility, at,
    quantity)``; ``delivery``: ``(facility, deadline)`` (inclusive). Storage is unlimited.
    """
    times: set[tuple[str, int]] = set()
    for a in arcs:
        times.add((a["from"], a["depart"]))
        times.add((a["to"], a["arrive"]))
    for f, at, _ in supply:
        times.add((f, at))
    vertices = sorted(times)
    net = _Net()
    source, sink = net.node(), net.node()
    nodes = [net.node() for _ in vertices]
    pos = {v: nodes[i] for i, v in enumerate(vertices)}
    rank = {a: i + 1 for i, a in enumerate(sorted(a["id"] for a in arcs))}
    handles = []
    for a in arcs:
        e = net.arc(
            pos[(a["from"], a["depart"])],
            pos[(a["to"], a["arrive"])],
            a["capacity"],
            a["cost"] * BIG + rank[a["id"]],
        )
        handles.append((a, e))
    for i in range(1, len(vertices)):
        if vertices[i - 1][0] == vertices[i][0]:
            net.arc(nodes[i - 1], nodes[i], INF, 0)
    for f, at, q in supply:
        net.arc(source, pos[(f, at)], q, 0)
    hub = net.node()
    for i, (f, t) in enumerate(vertices):
        if f == delivery[0] and t <= delivery[1]:
            net.arc(nodes[i], hub, INF, 0)
    net.arc(hub, sink, INF, 0)
    flow, augmentations = net.min_cost_max_flow(source, sink)
    flows = {a["id"]: net.cap[e ^ 1] for a, e in handles}
    cost = sum(flows[a["id"]] * a["cost"] for a in arcs)
    return {
        "on_time": flow,
        "cost": cost,
        "flows": flows,
        "augmentations": augmentations,
        "vertices": len(vertices),
    }


# ── Union-find component counts ─────────────────────────────────────────────────────────────────────────────


def component_counts(
    n: int, edges: Sequence[tuple[int, int, int]], thresholds: Sequence[int]
) -> dict[str, Any]:
    """Components at each inclusive threshold and the 0-dimensional persistence (merge distance multiset)."""
    parent = list(range(n))
    size = [1] * n

    def find(v: int) -> int:
        while parent[v] != v:
            parent[v] = parent[parent[v]]
            v = parent[v]
        return v

    order = sorted(edges, key=lambda e: e[2])
    deaths: dict[int, int] = {}
    counts = []
    components = n
    i = 0
    for t in sorted(thresholds):
        while i < len(order) and order[i][2] <= t:
            a, b, d = order[i]
            ra, rb = find(a), find(b)
            if ra != rb:
                if size[ra] < size[rb]:
                    ra, rb = rb, ra
                parent[rb] = ra
                size[ra] += size[rb]
                components -= 1
                deaths[d] = deaths.get(d, 0) + 1
            i += 1
        counts.append(components)
    while i < len(order):
        a, b, d = order[i]
        ra, rb = find(a), find(b)
        if ra != rb:
            if size[ra] < size[rb]:
                ra, rb = rb, ra
            parent[rb] = ra
            size[ra] += size[rb]
            components -= 1
            deaths[d] = deaths.get(d, 0) + 1
        i += 1
    return {"counts": counts, "deaths": sorted(deaths.items()), "essential": components}
