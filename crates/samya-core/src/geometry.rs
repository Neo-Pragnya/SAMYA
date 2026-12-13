//! SAM-GEOMETRY: connected components of a distance graph across thresholds.
//!
//! A distance graph has named vertices and undirected edges with exact, nonnegative decimal distances. Under the
//! **inclusive** convention a threshold `t` connects every edge with `distance ≤ t`; under the strict convention,
//! `distance < t`. The component count at `t` is the number of connected components of that subgraph. Using
//! shortest-path distances for unlisted pairs gives the same counts: a shortest path of length at most `t` uses
//! only edges of length at most `t`, so it adds no connection the listed edges do not already make.
//!
//! The 0-dimensional persistence summary records the nested family: every vertex is born at 0 and a component
//! dies at the distance where it merges into another. Edges with equal distances form one filtration level, so
//! the reported counts never show transient values that depend on the order of tied edges. The summary is a
//! multiset of `(birth, death)` pairs plus the components that never die, which does not depend on labels.
//!
//! An edge may also carry mechanical fields (`stiffness`, `strength`). They are validated and kept out of the
//! topology projection: the counts, partitions, persistence and `topology_sha256` are computed from vertices and
//! distances only, so a strength-only change leaves them unchanged.

use crate::canon::{self, digest};
use crate::decimal::Decimal;
use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{
    as_array, as_object, check_keys, check_sources, child, index, opt_str, req_str, required,
    string_list,
};
use crate::schema;
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, BTreeSet, HashMap};

/// Distance graph envelope.
pub const DISTANCE_GRAPH: &str = "samya.distance-graph";
/// Threshold query envelope.
pub const THRESHOLD_QUERY: &str = "samya.threshold-query";
/// Component result envelope.
pub const COMPONENT_RESULT: &str = "samya.component-result";
/// Solver identity.
pub const SOLVER: &str = "samya.geometry.union-find";

/// A validated distance graph.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DistanceGraph {
    /// Stable graph ID.
    pub graph_id: String,
    /// Unit of distances (`dimensionless` when not declared).
    pub distance_unit: String,
    /// Vertex IDs in sorted order.
    pub vertices: Vec<String>,
    /// Edges as `(a, b, distance)` with vertex indices into `vertices`, `a < b`.
    pub edges: Vec<(usize, usize, Decimal)>,
    /// Names of mechanical fields present on any edge (kept out of the topology projection).
    pub mechanical_fields: Vec<String>,
    /// Digest of the whole graph document.
    pub sha256: String,
    /// Digest of the distance projection only.
    pub topology_sha256: String,
}

/// Threshold comparison convention.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Comparison {
    /// `distance ≤ threshold` connects.
    Inclusive,
    /// `distance < threshold` connects.
    Strict,
}

/// A validated query.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ThresholdQuery {
    /// Stable query ID.
    pub query_id: String,
    /// Thresholds in the order given.
    pub thresholds: Vec<Decimal>,
    /// Comparison convention.
    pub comparison: Comparison,
    /// Report the partition at each threshold.
    pub partitions: bool,
    /// Digest of the query document.
    pub sha256: String,
}

/// Parse and validate a distance graph.
pub fn parse_graph(doc: &Value) -> Result<DistanceGraph> {
    let path = "/graph";
    schema::check(doc, DISTANCE_GRAPH, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema",
            "graph_id",
            "distance_unit",
            "vertices",
            "edges",
            "sources",
        ],
        path,
    )?;
    check_sources(o, path)?;
    let graph_id = req_str(o, "graph_id", path)?.to_owned();
    let distance_unit = opt_str(o, "distance_unit", path)?
        .unwrap_or("dimensionless")
        .to_owned();
    let vp = child(path, "vertices");
    let listed = string_list(required(o, "vertices", path)?, &vp)?;
    if listed.is_empty() {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            vp,
            "a distance graph needs at least one vertex",
        ));
    }
    let mut vertices = listed;
    vertices.sort();
    let pos: HashMap<&str, usize> = vertices
        .iter()
        .enumerate()
        .map(|(i, v)| (v.as_str(), i))
        .collect();
    let ep = child(path, "edges");
    let items = as_array(required(o, "edges", path)?, &ep)?;
    let mut edges = Vec::with_capacity(items.len());
    let mut pairs: HashMap<(usize, usize), usize> = HashMap::with_capacity(items.len());
    let mut ids = BTreeSet::new();
    let mut mech = BTreeSet::new();
    const EDGE_KEYS: [&str; 6] = ["id", "a", "b", "distance", "stiffness", "strength"];
    for (i, item) in items.iter().enumerate() {
        // Paths are formatted only when something is wrong: the valid path allocates nothing per edge.
        let ip = || index(&ep, i);
        let Some(eo) = item.as_object() else {
            as_object(item, &ip())?;
            unreachable!("as_object accepts every object");
        };
        if eo.keys().any(|k| !EDGE_KEYS.contains(&k.as_str())) {
            check_keys(eo, &EDGE_KEYS, &ip())?;
        }
        if let Some(v) = eo.get("id") {
            let Some(id) = v.as_str() else {
                opt_str(eo, "id", &ip())?;
                unreachable!("opt_str accepts strings");
            };
            if !ids.insert(id.to_owned()) {
                return Err(SamyaError::new(
                    ErrorCode::DuplicateId,
                    child(&ip(), "id"),
                    format!("edge `{id}` is listed twice"),
                ));
            }
        }
        let end = |key: &str| -> Result<usize> {
            if let Some(&p) = eo.get(key).and_then(Value::as_str).and_then(|v| pos.get(v)) {
                return Ok(p);
            }
            let ip = ip();
            let v = req_str(eo, key, &ip)?;
            Err(SamyaError::new(
                ErrorCode::UnknownReference,
                child(&ip, key),
                format!("unknown vertex `{v}`"),
            ))
        };
        let (a, b) = (end("a")?, end("b")?);
        if a == b {
            return Err(SamyaError::new(
                ErrorCode::Domain,
                ip(),
                "an edge must join two different vertices",
            ));
        }
        let (a, b) = (a.min(b), a.max(b));
        if let Some(j) = pairs.insert((a, b), i) {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                ip(),
                format!(
                    "edges {j} and {i} join the same pair ({}, {}); give one distance per pair",
                    vertices[a], vertices[b]
                ),
            ));
        }
        let number = |key: &str, v: &Value| -> Result<Decimal> {
            Decimal::parse_nonneg(v, "").or_else(|_| Decimal::parse_nonneg(v, &child(&ip(), key)))
        };
        let Some(dv) = eo.get("distance") else {
            required(eo, "distance", &ip())?;
            unreachable!("required accepts present keys");
        };
        let d = number("distance", dv)?;
        for key in ["stiffness", "strength"] {
            if let Some(v) = eo.get(key) {
                number(key, v)?;
                if !mech.contains(key) {
                    mech.insert(key.to_owned());
                }
            }
        }
        edges.push((a, b, d));
    }
    let mut projection: Vec<(usize, usize, Decimal)> = edges.clone();
    projection.sort_unstable_by_key(|x| (x.0, x.1));
    // Canonical text of {"distance_unit", "edges": [[a, b, d], ...], "vertices"} written directly (keys in
    // sorted order), equal to digest() of the same JSON value without building it.
    let mut text: Vec<u8> = Vec::with_capacity(32 * (projection.len() + vertices.len()) + 64);
    text.extend_from_slice(b"{\"distance_unit\":");
    canon::write_str(&mut text, &distance_unit);
    text.extend_from_slice(b",\"edges\":[");
    for (k, (a, b, d)) in projection.iter().enumerate() {
        if k > 0 {
            text.push(b',');
        }
        text.push(b'[');
        canon::write_str(&mut text, &vertices[*a]);
        text.push(b',');
        canon::write_str(&mut text, &vertices[*b]);
        text.push(b',');
        canon::write_str(&mut text, &d.to_string());
        text.push(b']');
    }
    text.extend_from_slice(b"],\"vertices\":[");
    for (k, v) in vertices.iter().enumerate() {
        if k > 0 {
            text.push(b',');
        }
        canon::write_str(&mut text, v);
    }
    text.extend_from_slice(b"]}");
    let topology_sha256 = canon::sha256_hex(&text);
    Ok(DistanceGraph {
        graph_id,
        distance_unit,
        topology_sha256,
        vertices,
        edges,
        mechanical_fields: mech.into_iter().collect(),
        sha256: digest(doc),
    })
}

/// Parse and validate a threshold query.
pub fn parse_query(doc: &Value) -> Result<ThresholdQuery> {
    let path = "/query";
    schema::check(doc, THRESHOLD_QUERY, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema",
            "query_id",
            "thresholds",
            "comparison",
            "partitions",
        ],
        path,
    )?;
    let tp = child(path, "thresholds");
    let thresholds = as_array(required(o, "thresholds", path)?, &tp)?
        .iter()
        .enumerate()
        .map(|(i, v)| Decimal::parse_nonneg(v, &index(&tp, i)))
        .collect::<Result<Vec<_>>>()?;
    let comparison = match opt_str(o, "comparison", path)? {
        None | Some("inclusive") => Comparison::Inclusive,
        Some("strict") => Comparison::Strict,
        Some(other) => {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(path, "comparison"),
                format!("comparison must be \"inclusive\" or \"strict\", found `{other}`"),
            ))
        }
    };
    let partitions = match o.get("partitions") {
        None => true,
        Some(v) => v.as_bool().ok_or_else(|| {
            SamyaError::new(
                ErrorCode::Field,
                child(path, "partitions"),
                "expected true or false",
            )
        })?,
    };
    Ok(ThresholdQuery {
        query_id: opt_str(o, "query_id", path)?.unwrap_or("query").to_owned(),
        thresholds,
        comparison,
        partitions,
        sha256: digest(doc),
    })
}

/// Union-find with union by size and path halving.
#[derive(Debug, Clone)]
pub struct UnionFind {
    parent: Vec<usize>,
    size: Vec<usize>,
    /// Number of components.
    pub components: usize,
}

impl UnionFind {
    /// `n` singletons.
    pub fn new(n: usize) -> Self {
        UnionFind {
            parent: (0..n).collect(),
            size: vec![1; n],
            components: n,
        }
    }

    /// Representative of `x`.
    pub fn find(&mut self, mut x: usize) -> usize {
        while self.parent[x] != x {
            self.parent[x] = self.parent[self.parent[x]];
            x = self.parent[x];
        }
        x
    }

    /// Merge the sets of `a` and `b`; true when they were separate.
    pub fn union(&mut self, a: usize, b: usize) -> bool {
        let (mut ra, mut rb) = (self.find(a), self.find(b));
        if ra == rb {
            return false;
        }
        if self.size[ra] < self.size[rb] {
            std::mem::swap(&mut ra, &mut rb);
        }
        self.parent[rb] = ra;
        self.size[ra] += self.size[rb];
        self.components -= 1;
        true
    }
}

fn partition(uf: &mut UnionFind, vertices: &[String]) -> Vec<Vec<String>> {
    let mut groups: BTreeMap<usize, Vec<String>> = BTreeMap::new();
    for (i, v) in vertices.iter().enumerate() {
        let r = uf.find(i);
        groups.entry(r).or_default().push(v.clone());
    }
    // Vertices are sorted, so each group is sorted; order groups by their first member.
    let mut out: Vec<Vec<String>> = groups.into_values().collect();
    out.sort();
    out
}

/// Component summary as the unsealed `samya.component-result/1` object.
pub fn components_body(g: &DistanceGraph, q: &ThresholdQuery) -> Map<String, Value> {
    let n = g.vertices.len();
    let scale = g
        .edges
        .iter()
        .map(|e| e.2.scale())
        .chain(q.thresholds.iter().map(|t| t.scale()))
        .max()
        .unwrap_or(0);
    let mut order: Vec<(i128, usize)> = g
        .edges
        .iter()
        .enumerate()
        .map(|(i, e)| (e.2.at_scale(scale), i))
        .collect();
    order.sort_unstable();

    // Levels and persistence from one sweep over all edges.
    let mut uf = UnionFind::new(n);
    let mut levels = vec![json!({"level": "0", "components": n})];
    let mut deaths: BTreeMap<i128, (Decimal, u64)> = BTreeMap::new();
    let mut i = 0;
    while i < order.len() {
        let d = order[i].0;
        let mut j = i;
        while j < order.len() && order[j].0 == d {
            let (a, b, dist) = g.edges[order[j].1];
            if uf.union(a, b) {
                deaths.entry(d).or_insert((dist, 0)).1 += 1;
            }
            j += 1;
        }
        let dist = g.edges[order[i].1].2;
        if d == 0 {
            levels[0] = json!({"level": "0", "components": uf.components});
        } else {
            levels.push(json!({"level": dist.to_string(), "components": uf.components}));
        }
        i = j;
    }
    let essential = uf.components;
    let pairs: Vec<Value> = deaths
        .values()
        .map(|(d, m)| json!({"birth": "0", "death": d.to_string(), "multiplicity": m}))
        .collect();

    // Counts at the requested thresholds: sweep thresholds in ascending order.
    let mut tq: Vec<(i128, usize)> = q
        .thresholds
        .iter()
        .enumerate()
        .map(|(i, t)| (t.at_scale(scale), i))
        .collect();
    tq.sort_unstable();
    let mut uf = UnionFind::new(n);
    let mut next = 0;
    let mut rows: Vec<Value> = vec![Value::Null; q.thresholds.len()];
    for (t, qi) in tq {
        while next < order.len()
            && match q.comparison {
                Comparison::Inclusive => order[next].0 <= t,
                Comparison::Strict => order[next].0 < t,
            }
        {
            let (a, b, _) = g.edges[order[next].1];
            uf.union(a, b);
            next += 1;
        }
        let mut row =
            json!({"threshold": q.thresholds[qi].to_string(), "components": uf.components});
        if q.partitions {
            row["partition"] = json!(partition(&mut uf, &g.vertices));
        }
        rows[qi] = row;
    }

    let input_sha256 = digest(&json!({"graph": g.sha256, "query": q.sha256}));
    let mut r = Map::new();
    r.insert("schema".into(), json!(schema::tag(COMPONENT_RESULT)));
    r.insert("status".into(), json!("complete"));
    r.insert(
        "comparison".into(),
        json!(match q.comparison {
            Comparison::Inclusive => "inclusive",
            Comparison::Strict => "strict",
        }),
    );
    r.insert("distance_unit".into(), json!(g.distance_unit));
    r.insert("thresholds".into(), Value::Array(rows));
    r.insert("levels".into(), Value::Array(levels));
    r.insert(
        "persistence".into(),
        json!({"dimension": 0, "pairs": pairs, "essential": essential}),
    );
    r.insert(
        "graph".into(),
        json!({"vertices": n, "edges": g.edges.len()}),
    );
    r.insert(
        "mechanical_fields_ignored".into(),
        json!(g.mechanical_fields),
    );
    r.insert(
        "assumptions".into(),
        json!([
            "distances are exact decimals; thresholds compare exactly (no binary floating point)",
            "tied distances form one filtration level",
            "unlisted pairs would take shortest-path distances, which leave every count unchanged",
            "mechanical fields (stiffness, strength) are not part of the topology projection",
        ]),
    );
    r.insert("graph_id".into(), json!(g.graph_id));
    r.insert("query_id".into(), json!(q.query_id));
    r.insert(
        "solver".into(),
        json!({"name": SOLVER, "version": crate::VERSION}),
    );
    r.insert("topology_sha256".into(), json!(g.topology_sha256));
    r.insert("graph_sha256".into(), json!(g.sha256));
    r.insert("query_sha256".into(), json!(q.sha256));
    r.insert("input_sha256".into(), json!(input_sha256));
    r
}

/// Validate both documents and summarize; the sealed result as canonical JSON text.
pub fn components_documents_text(graph: &Value, query: &Value) -> Result<String> {
    let g = parse_graph(graph)?;
    let q = parse_query(query)?;
    Ok(crate::canon::seal_text(components_body(&g, &q)).0)
}

/// Validate both documents and summarize; the sealed result as a value.
pub fn components_documents(graph: &Value, query: &Value) -> Result<Value> {
    let g = parse_graph(graph)?;
    let q = parse_query(query)?;
    Ok(crate::canon::seal(components_body(&g, &q)))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn topology_digest_equals_the_value_digest() {
        let doc = json!({"schema": "samya.distance-graph/1", "graph_id": "g", "distance_unit": "m\u{00e9}tre \"q\"",
            "vertices": ["z\u{00fc}", "a\\b", "m"],
            "edges": [{"a": "m", "b": "z\u{00fc}", "distance": "2.50"}, {"a": "a\\b", "b": "m", "distance": 3}]});
        let g = parse_graph(&doc).unwrap();
        // The value the digest used to be computed from, built the slow way.
        let mut proj = g.edges.clone();
        proj.sort_by_key(|x| (x.0, x.1));
        let expected = digest(&json!({
            "vertices": g.vertices,
            "distance_unit": g.distance_unit,
            "edges": proj.iter().map(|(a, b, d)| json!([g.vertices[*a], g.vertices[*b], d.to_string()])).collect::<Vec<_>>(),
        }));
        assert_eq!(g.vertices, ["a\\b", "m", "z\u{00fc}"]);
        assert_eq!(g.topology_sha256, expected);
    }

    fn six(bridge_strength: &str) -> Value {
        let e = |a: &str, b: &str, d: &str| json!({"a": a, "b": b, "distance": d, "stiffness": "10", "strength": "5"});
        let mut edges = vec![
            e("A", "B", "1"),
            e("B", "C", "1"),
            e("C", "A", "1"),
            e("D", "E", "1"),
            e("E", "F", "1"),
            e("F", "D", "1"),
        ];
        edges.push(json!({"a": "C", "b": "D", "distance": "4", "stiffness": "10", "strength": bridge_strength}));
        json!({"schema": "samya.distance-graph/1", "graph_id": "six", "vertices": ["A", "B", "C", "D", "E", "F"], "edges": edges})
    }

    fn query(ts: &[&str]) -> Value {
        json!({"schema": "samya.threshold-query/1", "thresholds": ts})
    }

    fn counts(r: &Value) -> Vec<u64> {
        r["thresholds"]
            .as_array()
            .unwrap()
            .iter()
            .map(|t| t["components"].as_u64().unwrap())
            .collect()
    }

    /// SAM-GEOMETRY-AC01
    #[test]
    fn ac01_six_two_one() {
        let r = components_documents(&six("5"), &query(&["0", "1", "4"])).unwrap();
        assert_eq!(counts(&r), vec![6, 2, 1]);
        assert_eq!(
            r["persistence"]["pairs"],
            json!([{"birth": "0", "death": "1", "multiplicity": 4}, {"birth": "0", "death": "4", "multiplicity": 1}])
        );
        assert_eq!(r["persistence"]["essential"], 1);
    }

    /// SAM-GEOMETRY-AC02
    #[test]
    fn ac02_just_below_the_bridge() {
        let r = components_documents(&six("5"), &query(&["3.99", "3.999999999999999999"])).unwrap();
        assert_eq!(counts(&r), vec![2, 2]);
        let mut q = query(&["4"]);
        q["comparison"] = json!("strict");
        assert_eq!(
            counts(&components_documents(&six("5"), &q).unwrap()),
            vec![2]
        );
        assert_eq!(
            components_documents(
                &six("5"),
                &json!({"schema": "samya.threshold-query/1", "thresholds": [3.99]})
            )
            .unwrap_err()
            .code,
            ErrorCode::InvalidNumber
        );
    }

    /// SAM-GEOMETRY-AC03
    #[test]
    fn ac03_strength_only_change() {
        let a = components_documents(&six("5"), &query(&["0", "1", "4"])).unwrap();
        let b = components_documents(&six("500"), &query(&["0", "1", "4"])).unwrap();
        assert_eq!(a["thresholds"], b["thresholds"]);
        assert_eq!(a["topology_sha256"], b["topology_sha256"]);
        assert_ne!(a["graph_sha256"], b["graph_sha256"]);
    }

    /// SAM-GEOMETRY-AC04
    #[test]
    fn ac04_relabeling() {
        let map: BTreeMap<&str, &str> = [
            ("A", "u5"),
            ("B", "u3"),
            ("C", "u0"),
            ("D", "u4"),
            ("E", "u1"),
            ("F", "u2"),
        ]
        .into();
        let mut g = six("5");
        g["vertices"] = json!(["u5", "u3", "u0", "u4", "u1", "u2"]);
        for e in g["edges"].as_array_mut().unwrap() {
            for k in ["a", "b"] {
                e[k] = json!(map[e[k].as_str().unwrap()]);
            }
        }
        let a = components_documents(&six("5"), &query(&["0", "1", "4"])).unwrap();
        let b = components_documents(&g, &query(&["0", "1", "4"])).unwrap();
        assert_eq!(counts(&a), counts(&b));
        assert_eq!(a["persistence"], b["persistence"]);
        for (ra, rb) in a["thresholds"]
            .as_array()
            .unwrap()
            .iter()
            .zip(b["thresholds"].as_array().unwrap())
        {
            let mut mapped: Vec<Vec<String>> = ra["partition"]
                .as_array()
                .unwrap()
                .iter()
                .map(|grp| {
                    let mut v: Vec<String> = grp
                        .as_array()
                        .unwrap()
                        .iter()
                        .map(|x| map[x.as_str().unwrap()].to_owned())
                        .collect();
                    v.sort();
                    v
                })
                .collect();
            mapped.sort();
            assert_eq!(json!(mapped), rb["partition"]);
        }
    }

    #[test]
    fn validation() {
        let mut g = six("5");
        g["edges"][0]["b"] = json!("A");
        assert_eq!(parse_graph(&g).unwrap_err().code, ErrorCode::Domain);
        let mut g = six("5");
        g["edges"][1] = json!({"a": "B", "b": "A", "distance": "2"});
        assert_eq!(parse_graph(&g).unwrap_err().code, ErrorCode::DuplicateId);
        let mut g = six("5");
        g["edges"][0]["distance"] = json!("-1");
        assert_eq!(
            parse_graph(&g).unwrap_err().code,
            ErrorCode::NegativeQuantity
        );
    }
}
