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
use std::collections::{BTreeMap, HashMap};

/// Distance graph envelope.
pub const DISTANCE_GRAPH: &str = "samya.distance-graph";
/// Threshold query envelope.
pub const THRESHOLD_QUERY: &str = "samya.threshold-query";
/// Component result envelope.
pub const COMPONENT_RESULT: &str = "samya.component-result";
/// Solver identity.
pub const SOLVER: &str = "samya.geometry.union-find";
/// The most vertices a graph given as columns may declare. A vertex count is a bare integer, so without a cap a
/// request of a few bytes could ask the core to allocate names and union-find arrays for 10^12 vertices.
pub const MAX_COLUMN_VERTICES: usize = 1 << 25;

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

/// The vertex index hasher: the standard library's keyed hasher, with fresh random keys per index, so names
/// cannot be chosen to collide (0.1.0 used a fixed, invertible hash; crafted names made lookups quadratic).
/// Only lookups use it; no output depends on hash order.
type VertexHash = std::collections::hash_map::RandomState;

/// Among `keys[i]` (in input order), the first index that repeats an earlier key, with that earlier index.
fn first_repeat<K: Ord + Copy>(keys: impl Iterator<Item = K>) -> Option<(usize, usize)> {
    let mut keyed: Vec<(K, usize)> = keys.enumerate().map(|(i, k)| (k, i)).collect();
    keyed.sort_unstable();
    keyed
        .windows(2)
        .filter(|w| w[0].0 == w[1].0)
        .map(|w| (w[0].1, w[1].1))
        .min_by_key(|&(_, later)| later)
}

fn repeated_pair(
    vertices: &[String],
    a: usize,
    b: usize,
    j: usize,
    i: usize,
    ep: &str,
) -> SamyaError {
    SamyaError::new(
        ErrorCode::DuplicateId,
        index(ep, i),
        format!(
            "edges {j} and {i} join the same pair ({}, {}); give one distance per pair",
            vertices[a], vertices[b]
        ),
    )
}

/// Vertex IDs as listed: strings, nonempty, distinct. Same errors, in the same order, as
/// [`crate::json::string_list`], found with one sort instead of a set insert per vertex.
fn vertex_list(v: &Value, path: &str) -> Result<Vec<String>> {
    let arr = as_array(v, path)?;
    let mut names: Vec<&str> = Vec::with_capacity(arr.len());
    let mut first_bad = None;
    for (i, item) in arr.iter().enumerate() {
        match item.as_str() {
            Some(s) if !s.is_empty() => names.push(s),
            _ => {
                first_bad = Some(i);
                break;
            }
        }
    }
    if let Some((_, i)) = first_repeat(names.iter().copied()) {
        return Err(SamyaError::new(
            ErrorCode::DuplicateId,
            index(path, i),
            format!("`{}` is listed twice", names[i]),
        ));
    }
    if let Some(i) = first_bad {
        // The reference reader reports the exact problem.
        string_list(&Value::Array(arr[..=i].to_vec()), path)?;
    }
    Ok(names.into_iter().map(str::to_owned).collect())
}

/// Digest of the topology projection `{"distance_unit", "edges": [[a, b, d], ...], "vertices"}` (edges by sorted
/// vertex position), written directly as canonical text in parallel chunks: equal to `digest()` of that value.
fn topology_sha256(
    distance_unit: &str,
    vertices: &[String],
    edges: &[(usize, usize, Decimal)],
) -> String {
    use canon::Digest;
    use rayon::prelude::*;
    let mut projection: Vec<(usize, usize, Decimal)> = edges.to_vec();
    projection.par_sort_unstable_by_key(|x| (x.0, x.1));
    let parts: Vec<Vec<u8>> = projection
        .par_chunks(1 << 14)
        .enumerate()
        .map(|(c, chunk)| {
            let mut out = Vec::with_capacity(chunk.len() * 32);
            for (k, (a, b, d)) in chunk.iter().enumerate() {
                if c > 0 || k > 0 {
                    out.push(b',');
                }
                out.push(b'[');
                canon::write_str(&mut out, &vertices[*a]);
                out.push(b',');
                canon::write_str(&mut out, &vertices[*b]);
                // Decimal text needs no escaping.
                out.extend_from_slice(b",\"");
                d.write_text(&mut out);
                out.extend_from_slice(b"\"]");
            }
            out
        })
        .collect();
    let mut h = canon::Sha256::new();
    let mut head = Vec::new();
    head.extend_from_slice(b"{\"distance_unit\":");
    canon::write_str(&mut head, distance_unit);
    head.extend_from_slice(b",\"edges\":[");
    h.update(&head);
    for p in &parts {
        h.update(p);
    }
    let mut tail = Vec::with_capacity(16 * vertices.len() + 16);
    tail.extend_from_slice(b"],\"vertices\":[");
    for (k, v) in vertices.iter().enumerate() {
        if k > 0 {
            tail.push(b',');
        }
        canon::write_str(&mut tail, v);
    }
    tail.extend_from_slice(b"]}");
    h.update(&tail);
    canon::hex(&h.finalize())
}

/// One edge read on its own: what it declares, and the first problem found in it with its stage (1: shape, keys
/// or ID type; 3: endpoints; 5: distance or mechanical fields). Stages 2 (repeated ID) and 4 (repeated pair)
/// need the other edges and are decided by the caller.
struct LocalEdge<'a> {
    id: Option<&'a str>,
    pair: Option<(usize, usize)>,
    distance: Option<Decimal>,
    mech: u8,
    error: Option<(u8, SamyaError)>,
}

fn read_edge<'a>(
    i: usize,
    item: &'a Value,
    ep: &str,
    pos: &HashMap<&str, usize, VertexHash>,
) -> LocalEdge<'a> {
    const EDGE_KEYS: [&str; 6] = ["id", "a", "b", "distance", "stiffness", "strength"];
    let mut l = LocalEdge {
        id: None,
        pair: None,
        distance: None,
        mech: 0,
        error: None,
    };
    // Paths are formatted only when something is wrong: the valid path allocates nothing per edge.
    let ip = || index(ep, i);
    let Some(eo) = item.as_object() else {
        l.error = as_object(item, &ip()).err().map(|e| (1, e));
        return l;
    };
    if eo.keys().any(|k| !EDGE_KEYS.contains(&k.as_str())) {
        if let Err(e) = check_keys(eo, &EDGE_KEYS, &ip()) {
            l.error = Some((1, e));
            return l;
        }
    }
    if let Some(v) = eo.get("id") {
        match v.as_str() {
            Some(id) => l.id = Some(id),
            None => {
                l.error = opt_str(eo, "id", &ip()).err().map(|e| (1, e));
                return l;
            }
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
    let (a, b) = match end("a").and_then(|a| end("b").map(|b| (a, b))) {
        Ok(x) => x,
        Err(e) => {
            l.error = Some((3, e));
            return l;
        }
    };
    if a == b {
        l.error = Some((
            3,
            SamyaError::new(
                ErrorCode::Domain,
                ip(),
                "an edge must join two different vertices",
            ),
        ));
        return l;
    }
    l.pair = Some((a.min(b), a.max(b)));
    let number = |key: &str, v: &Value| -> Result<Decimal> {
        Decimal::parse_nonneg(v, "").or_else(|_| Decimal::parse_nonneg(v, &child(&ip(), key)))
    };
    let Some(dv) = eo.get("distance") else {
        l.error = required(eo, "distance", &ip()).err().map(|e| (5, e));
        return l;
    };
    match number("distance", dv) {
        Ok(d) => l.distance = Some(d),
        Err(e) => {
            l.error = Some((5, e));
            return l;
        }
    }
    for (bit, key) in [(1u8, "stiffness"), (2, "strength")] {
        if let Some(v) = eo.get(key) {
            if let Err(e) = number(key, v) {
                l.error = Some((5, e));
                return l;
            }
            l.mech |= bit;
        }
    }
    l
}

/// For each position, the earliest earlier position holding the same key (`None` keys never repeat).
fn repeats<K: Ord + Copy + Send>(
    len: usize,
    keys: impl Iterator<Item = Option<K>>,
) -> Vec<Option<usize>> {
    use rayon::prelude::*;
    let mut keyed: Vec<(K, usize)> = keys
        .enumerate()
        .filter_map(|(i, k)| k.map(|k| (k, i)))
        .collect();
    keyed.par_sort_unstable();
    let mut out = vec![None; len];
    let mut g = 0;
    while g < keyed.len() {
        let mut h = g + 1;
        while h < keyed.len() && keyed[h].0 == keyed[g].0 {
            out[keyed[h].1] = Some(keyed[g].1);
            h += 1;
        }
        g = h;
    }
    out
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
    let listed = vertex_list(required(o, "vertices", path)?, &vp)?;
    if listed.is_empty() {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            vp,
            "a distance graph needs at least one vertex",
        ));
    }
    let mut vertices = listed;
    vertices.sort_unstable();
    let pos: HashMap<&str, usize, VertexHash> = vertices
        .iter()
        .enumerate()
        .map(|(i, v)| (v.as_str(), i))
        .collect();
    let ep = child(path, "edges");
    let items = as_array(required(o, "edges", path)?, &ep)?;
    // Every edge is read on its own in parallel; the first failure in input order is then reported, with the
    // checks that need the other edges (a repeated ID, a repeated pair) placed exactly where the sequential
    // reader would meet them.
    let local: Vec<LocalEdge<'_>> = {
        use rayon::prelude::*;
        items
            .par_iter()
            .enumerate()
            .map(|(i, item)| read_edge(i, item, &ep, &pos))
            .collect()
    };
    let id_repeat = repeats(local.len(), local.iter().map(|l| l.id));
    let pair_repeat = repeats(local.len(), local.iter().map(|l| l.pair));
    let mut edges: Vec<(usize, usize, Decimal)> = Vec::with_capacity(items.len());
    let mut mech_bits = 0u8;
    for (i, l) in local.iter().enumerate() {
        let fail = |stage: u8| {
            l.error
                .as_ref()
                .filter(|(s, _)| *s == stage)
                .map(|(_, e)| e.clone())
        };
        if let Some(e) = fail(1) {
            return Err(e);
        }
        if let (Some(_), Some(id)) = (id_repeat[i], l.id) {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&index(&ep, i), "id"),
                format!("edge `{id}` is listed twice"),
            ));
        }
        if let Some(e) = fail(3) {
            return Err(e);
        }
        if let (Some(j), Some((a, b))) = (pair_repeat[i], l.pair) {
            return Err(repeated_pair(&vertices, a, b, j, i, &ep));
        }
        if let Some(e) = fail(5) {
            return Err(e);
        }
        if let (Some((a, b)), Some(d)) = (l.pair, l.distance) {
            edges.push((a, b, d));
        }
        mech_bits |= l.mech;
    }
    let mut mech = Vec::new();
    for (bit, key) in [(1u8, "stiffness"), (2, "strength")] {
        if mech_bits & bit != 0 {
            mech.push(key.to_owned());
        }
    }
    let topology_sha256 = topology_sha256(&distance_unit, &vertices, &edges);
    Ok(DistanceGraph {
        graph_id,
        distance_unit,
        topology_sha256,
        vertices,
        edges,
        mechanical_fields: mech,
        sha256: digest(doc),
    })
}

/// The distances of a columnar graph.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DistanceColumn {
    /// Integers `d`, each meaning `d · 10^-scale`. In the equivalent document they are JSON integers when
    /// `scale` is 0 and normalized decimal strings otherwise.
    Scaled {
        /// The scaled values.
        values: Vec<i64>,
        /// Fractional digits (at most 18).
        scale: u32,
    },
    /// Decimal texts such as `"3.99"`, kept as given in the equivalent document.
    Text(Vec<String>),
}

impl DistanceColumn {
    fn len(&self) -> usize {
        match self {
            DistanceColumn::Scaled { values, .. } => values.len(),
            DistanceColumn::Text(t) => t.len(),
        }
    }
}

/// A distance graph given as columns: edge endpoints as vertex indices and one distance column.
///
/// It stands for the `samya.distance-graph/1` document with the same `graph_id` and `distance_unit`, the vertex
/// names in the given order (`"0"`, `"1"`, … when no names are given) and one edge `{"a", "b", "distance"}` per
/// row in row order. [`components_columns_text`] returns exactly the bytes that [`components_documents_text`]
/// returns for that document.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GraphColumns {
    /// Stable graph ID.
    pub graph_id: String,
    /// Unit of distances.
    pub distance_unit: String,
    /// Vertex names in index order; `None` names vertex `i` by its decimal index.
    pub names: Option<Vec<String>>,
    /// Number of vertices (the length of `names` when given).
    pub vertex_count: usize,
    /// First endpoint of each edge (vertex index).
    pub a: Vec<i64>,
    /// Second endpoint of each edge (vertex index).
    pub b: Vec<i64>,
    /// Distance of each edge.
    pub distance: DistanceColumn,
}

/// Decimal indices `0..n` in lexicographic order of their text, without sorting (a preorder walk of the digit
/// trie): the sorted order of the default vertex names.
fn lexicographic_indices(n: usize) -> Vec<usize> {
    let mut out = Vec::with_capacity(n);
    let mut cur = 0usize;
    if n == 0 {
        return out;
    }
    // 0 sorts first ("0" < "1"), then the walk over 1..n.
    out.push(0);
    if n == 1 {
        return out;
    }
    cur = cur.max(1);
    for _ in 1..n {
        out.push(cur);
        if cur * 10 < n {
            cur *= 10;
        } else {
            while cur % 10 == 9 || cur + 1 >= n {
                cur /= 10;
            }
            cur += 1;
        }
    }
    out
}

/// Build and validate a distance graph from columns. Errors name `/columns/<column>/<row>`.
pub fn graph_from_columns(c: &GraphColumns) -> Result<DistanceGraph> {
    use rayon::prelude::*;
    let cp = "/columns";
    let n = c.vertex_count;
    if let Some(names) = &c.names {
        if names.len() != n {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(cp, "vertices"),
                format!("{} names for {n} vertices", names.len()),
            ));
        }
    }
    if n == 0 {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            child(cp, "vertices"),
            "a distance graph needs at least one vertex",
        ));
    }
    if n > MAX_COLUMN_VERTICES {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            child(cp, "vertices"),
            format!("at most {MAX_COLUMN_VERTICES} vertices, found {n}"),
        ));
    }
    let rows = c.a.len();
    for (key, len) in [("b", c.b.len()), ("distance", c.distance.len())] {
        if len != rows {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(cp, key),
                format!("{len} rows where column a has {rows}"),
            ));
        }
    }
    // Sorted order of the names, and each vertex's position in it.
    let names: Vec<String> = match &c.names {
        Some(names) => {
            let listed = Value::Array(names.iter().map(|s| Value::String(s.clone())).collect());
            vertex_list(&listed, &child(cp, "vertices"))?
        }
        None => (0..n).map(|i| i.to_string()).collect(),
    };
    let order: Vec<usize> = match &c.names {
        Some(_) => {
            let mut o: Vec<usize> = (0..n).collect();
            o.par_sort_unstable_by(|&x, &y| names[x].cmp(&names[y]));
            o
        }
        None => lexicographic_indices(n),
    };
    let mut rank = vec![0usize; n];
    for (p, &i) in order.iter().enumerate() {
        rank[i] = p;
    }
    let vertices: Vec<String> = order.iter().map(|&i| names[i].clone()).collect();
    let scale = match &c.distance {
        DistanceColumn::Scaled { scale, .. } if *scale > crate::decimal::MAX_SCALE => {
            return Err(SamyaError::new(
                ErrorCode::InvalidNumber,
                child(cp, "distance_scale"),
                format!(
                    "at most {} fractional digits, found {scale}",
                    crate::decimal::MAX_SCALE
                ),
            ))
        }
        DistanceColumn::Scaled { scale, .. } => *scale,
        DistanceColumn::Text(_) => 0,
    };
    let endpoint = |key: &str, row: usize, v: i64| -> Result<usize> {
        usize::try_from(v).ok().filter(|&i| i < n).ok_or_else(|| {
            SamyaError::new(
                ErrorCode::UnknownReference,
                index(&child(cp, key), row),
                format!("unknown vertex index {v} (the graph has {n} vertices)"),
            )
        })
    };
    let mut edges: Vec<(usize, usize, Decimal)> = Vec::with_capacity(rows);
    for row in 0..rows {
        let (a, b) = (endpoint("a", row, c.a[row])?, endpoint("b", row, c.b[row])?);
        if a == b {
            return Err(SamyaError::new(
                ErrorCode::Domain,
                index(cp, row),
                "an edge must join two different vertices",
            ));
        }
        let (ra, rb) = (rank[a], rank[b]);
        let pair = (ra.min(rb), ra.max(rb));
        let dp = || index(&child(cp, "distance"), row);
        let d = match &c.distance {
            DistanceColumn::Scaled { values, .. } => {
                let v = values[row];
                if v < 0 {
                    // Report a repeated pair first, as the document reader does.
                    if let Some((j, k)) =
                        first_repeat(edges.iter().map(|e| (e.0, e.1)).chain([pair]))
                    {
                        let (a, b) = if k < edges.len() {
                            (edges[k].0, edges[k].1)
                        } else {
                            pair
                        };
                        return Err(repeated_pair(&vertices, a, b, j, k, &child(cp, "rows")));
                    }
                    return Err(SamyaError::new(
                        ErrorCode::NegativeQuantity,
                        dp(),
                        format!("must be nonnegative, found {v}"),
                    ));
                }
                Decimal::from_scaled(i128::from(v), scale)
            }
            DistanceColumn::Text(texts) => {
                match Decimal::parse_str(&texts[row], &dp()).and_then(|d| {
                    if d.is_negative() {
                        Err(SamyaError::new(
                            ErrorCode::NegativeQuantity,
                            dp(),
                            format!("must be nonnegative, found {d}"),
                        ))
                    } else {
                        Ok(d)
                    }
                }) {
                    Ok(d) => d,
                    Err(e) => {
                        if let Some((j, k)) =
                            first_repeat(edges.iter().map(|e| (e.0, e.1)).chain([pair]))
                        {
                            let (a, b) = if k < edges.len() {
                                (edges[k].0, edges[k].1)
                            } else {
                                pair
                            };
                            return Err(repeated_pair(&vertices, a, b, j, k, &child(cp, "rows")));
                        }
                        return Err(e);
                    }
                }
            }
        };
        edges.push((pair.0, pair.1, d));
    }
    if let Some((j, k)) = first_repeat(edges.iter().map(|e| (e.0, e.1))) {
        return Err(repeated_pair(
            &vertices,
            edges[k].0,
            edges[k].1,
            j,
            k,
            &child(cp, "rows"),
        ));
    }
    let (topology, sha256) = rayon::join(
        || topology_sha256(&c.distance_unit, &vertices, &edges),
        || columns_document_sha256(c, &names),
    );
    Ok(DistanceGraph {
        graph_id: c.graph_id.clone(),
        distance_unit: c.distance_unit.clone(),
        vertices,
        edges,
        mechanical_fields: Vec::new(),
        sha256,
        topology_sha256: topology,
    })
}

/// Digest of the equivalent `samya.distance-graph/1` document, written as canonical text in parallel chunks.
fn columns_document_sha256(c: &GraphColumns, names: &[String]) -> String {
    use rayon::prelude::*;
    let rows = c.a.len();
    let chunk = 1 << 14;
    let starts: Vec<usize> = (0..rows).step_by(chunk).collect();
    let parts: Vec<Vec<u8>> = starts
        .par_iter()
        .map(|&s| {
            let mut out = Vec::with_capacity(chunk * 48);
            for row in s..(s + chunk).min(rows) {
                if row > 0 {
                    out.push(b',');
                }
                out.extend_from_slice(b"{\"a\":");
                // Endpoints were validated by the caller.
                canon::write_str(&mut out, &names[c.a[row] as usize]);
                out.extend_from_slice(b",\"b\":");
                canon::write_str(&mut out, &names[c.b[row] as usize]);
                out.extend_from_slice(b",\"distance\":");
                match &c.distance {
                    DistanceColumn::Scaled { values, scale: 0 } => {
                        canon::write_i64(&mut out, values[row])
                    }
                    DistanceColumn::Scaled { values, scale } => canon::write_str(
                        &mut out,
                        &Decimal::from_scaled(i128::from(values[row]), *scale).to_string(),
                    ),
                    DistanceColumn::Text(t) => canon::write_str(&mut out, &t[row]),
                }
                out.push(b'}');
            }
            out
        })
        .collect();
    let mut h = canon::Sha256::new();
    use canon::Digest;
    let mut head = Vec::new();
    head.extend_from_slice(b"{\"distance_unit\":");
    canon::write_str(&mut head, &c.distance_unit);
    head.extend_from_slice(b",\"edges\":[");
    h.update(&head);
    for p in &parts {
        h.update(p);
    }
    let mut tail = Vec::new();
    tail.extend_from_slice(b"],\"graph_id\":");
    canon::write_str(&mut tail, &c.graph_id);
    tail.extend_from_slice(b",\"schema\":");
    canon::write_str(&mut tail, &schema::tag(DISTANCE_GRAPH));
    tail.extend_from_slice(b",\"vertices\":[");
    for (k, v) in names.iter().enumerate() {
        if k > 0 {
            tail.push(b',');
        }
        canon::write_str(&mut tail, v);
    }
    tail.extend_from_slice(b"]}");
    h.update(&tail);
    canon::hex(&h.finalize())
}

/// Component counts of a columnar graph: the sealed result as canonical JSON text, byte-identical to
/// [`components_documents_text`] on the equivalent document (see [`GraphColumns`]).
pub fn components_columns_text(c: &GraphColumns, query: &Value) -> Result<String> {
    let g = graph_from_columns(c)?;
    let q = parse_query(query)?;
    Ok(crate::canon::seal_text(components_body(&g, &q)).0)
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
    {
        use rayon::prelude::*;
        order.par_sort_unstable();
    }

    // Levels and persistence from one sweep over all edges. `marks` keeps the component count after each level.
    let mut uf = UnionFind::new(n);
    let mut levels = vec![json!({"level": "0", "components": n})];
    let mut marks: Vec<(i128, usize)> = Vec::new();
    let mut deaths: Vec<(Decimal, u64)> = Vec::new();
    let mut i = 0;
    while i < order.len() {
        let d = order[i].0;
        let mut j = i;
        let mut merged = 0u64;
        while j < order.len() && order[j].0 == d {
            let (a, b, _) = g.edges[order[j].1];
            if uf.union(a, b) {
                merged += 1;
            }
            j += 1;
        }
        let dist = g.edges[order[i].1].2;
        if merged > 0 {
            deaths.push((dist, merged));
        }
        if d == 0 {
            levels[0] = json!({"level": "0", "components": uf.components});
        } else {
            levels.push(json!({"level": dist.to_string(), "components": uf.components}));
        }
        marks.push((d, uf.components));
        i = j;
    }
    let essential = uf.components;
    let pairs: Vec<Value> = deaths
        .iter()
        .map(|(d, m)| json!({"birth": "0", "death": d.to_string(), "multiplicity": m}))
        .collect();

    // Counts at the requested thresholds. Without partitions they are read from the level marks; with
    // partitions a second sweep stops at each threshold to read the union-find state.
    let count_at = |t: i128| -> usize {
        let k = match q.comparison {
            Comparison::Inclusive => marks.partition_point(|m| m.0 <= t),
            Comparison::Strict => marks.partition_point(|m| m.0 < t),
        };
        if k == 0 {
            n
        } else {
            marks[k - 1].1
        }
    };
    let mut rows: Vec<Value> = vec![Value::Null; q.thresholds.len()];
    if q.partitions {
        let mut tq: Vec<(i128, usize)> = q
            .thresholds
            .iter()
            .enumerate()
            .map(|(i, t)| (t.at_scale(scale), i))
            .collect();
        tq.sort_unstable();
        let mut uf = UnionFind::new(n);
        let mut next = 0;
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
            rows[qi] = json!({"threshold": q.thresholds[qi].to_string(), "components": uf.components,
                              "partition": partition(&mut uf, &g.vertices)});
        }
    } else {
        for (qi, t) in q.thresholds.iter().enumerate() {
            rows[qi] =
                json!({"threshold": t.to_string(), "components": count_at(t.at_scale(scale))});
        }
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
    use std::collections::BTreeSet;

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

    /// The fixed vertex-index hasher of 0.1.0, kept to show that the crafted names collide under it.
    #[derive(Default, Clone, Copy)]
    struct FxHasher(u64);

    impl std::hash::Hasher for FxHasher {
        fn write(&mut self, bytes: &[u8]) {
            const K: u64 = 0x51_7c_c1_b7_27_22_0a_95;
            let mut chunks = bytes.chunks_exact(8);
            for c in &mut chunks {
                let w = u64::from_le_bytes([c[0], c[1], c[2], c[3], c[4], c[5], c[6], c[7]]);
                self.0 = (self.0.rotate_left(5) ^ w).wrapping_mul(K);
            }
            for &b in chunks.remainder() {
                self.0 = (self.0.rotate_left(5) ^ u64::from(b)).wrapping_mul(K);
            }
        }
        fn finish(&self) -> u64 {
            // A final avalanche (MurmurHash3 fmix64): without it the low bits, which pick the bucket, ignore the
            // high bytes of each word, and names that differ only in their last characters collide.
            let mut h = self.0;
            h ^= h >> 33;
            h = h.wrapping_mul(0xff51_afd7_ed55_8ccd);
            h ^= h >> 33;
            h = h.wrapping_mul(0xc4ce_b9fe_1a85_ec53);
            h ^ (h >> 33)
        }
    }

    type FxBuild = std::hash::BuildHasherDefault<FxHasher>;

    /// `n` distinct 16-byte printable names that all reach one state of the fixed word-mixing hasher 0.1.0 used
    /// for the vertex index (the construction of the review script `area7/hash_collide.py`): the first word is
    /// free, the second is solved for so the state after it is a chosen constant.
    fn colliding_names(n: usize) -> Vec<String> {
        const K: u64 = 0x51_7c_c1_b7_27_22_0a_95;
        const TARGET: u64 = 0x0123_4567_89ab_cdef;
        let k_inv = {
            // Newton iteration for the inverse of an odd number modulo 2^64.
            let mut x = K;
            for _ in 0..6 {
                x = x.wrapping_mul(2u64.wrapping_sub(K.wrapping_mul(x)));
            }
            x
        };
        let printable = |w: u64| w.to_le_bytes().iter().all(|b| (0x20..0x7f).contains(b));
        let mut rng = 0x9e37_79b9_7f4a_7c15u64;
        let mut seen = BTreeSet::new();
        let mut out = Vec::with_capacity(n);
        while out.len() < n {
            rng ^= rng << 13;
            rng ^= rng >> 7;
            rng ^= rng << 17;
            let w1 = u64::from_le_bytes(rng.to_le_bytes().map(|b| 0x30 + b % 0x4b));
            let w2 = TARGET.wrapping_mul(k_inv) ^ w1.wrapping_mul(K).rotate_left(5);
            if printable(w2) && seen.insert(w1) {
                let mut name = w1.to_le_bytes().to_vec();
                name.extend_from_slice(&w2.to_le_bytes());
                out.push(String::from_utf8(name).unwrap());
            }
        }
        out
    }

    /// Review #16: crafted names must not share a hash in the vertex index, or every lookup walks one long probe
    /// sequence (quadratic in the number of names).
    #[test]
    fn crafted_vertex_names_do_not_share_a_hash() {
        use std::hash::BuildHasher;
        let names = colliding_names(2000);
        let fixed = FxBuild::default();
        assert_eq!(
            names
                .iter()
                .map(|n| fixed.hash_one(n.as_str()))
                .collect::<BTreeSet<_>>()
                .len(),
            1,
            "the construction collides under the 0.1.0 hasher"
        );
        let index = VertexHash::default();
        let distinct = names
            .iter()
            .map(|n| index.hash_one(n.as_str()))
            .collect::<BTreeSet<_>>();
        assert!(distinct.len() >= names.len() - 2, "{}", distinct.len());
    }

    /// Review #16 through the entry point: a path over crafted names answers like a path over ordinary names,
    /// within a generous time (the fixed hasher took 2.8 s for 40,000 names in a release build).
    #[test]
    fn crafted_vertex_names_answer_quickly_and_correctly() {
        let path = |names: &[String]| {
            let edges: Vec<Value> = names
                .windows(2)
                .map(|w| json!({"a": w[0], "b": w[1], "distance": 1}))
                .collect();
            json!({"schema": "samya.distance-graph/1", "graph_id": "g", "vertices": names, "edges": edges})
        };
        let n = 10_000;
        let crafted = path(&colliding_names(n));
        let ordinary = path(&(0..n).map(|i| format!("v{i:015}")).collect::<Vec<_>>());
        let q = query(&["0", "1"]);
        let timed = |g: &Value| {
            let start = std::time::Instant::now();
            let r = components_documents(g, &q).unwrap();
            (counts(&r), start.elapsed())
        };
        let (ordinary_counts, ordinary_took) = timed(&ordinary);
        let (crafted_counts, crafted_took) = timed(&crafted);
        assert_eq!(ordinary_counts, vec![n as u64, 1]);
        assert_eq!(crafted_counts, ordinary_counts);
        // The fixed hasher made this about 20 times the ordinary time at 10,000 names (debug build).
        assert!(
            crafted_took < ordinary_took * 5 + std::time::Duration::from_millis(250),
            "crafted {crafted_took:?}, ordinary {ordinary_took:?}"
        );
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

    #[test]
    fn lexicographic_walk_matches_sorting_the_names() {
        for n in 1..=321 {
            let mut names: Vec<(String, usize)> = (0..n).map(|i| (i.to_string(), i)).collect();
            names.sort();
            let sorted: Vec<usize> = names.into_iter().map(|x| x.1).collect();
            assert_eq!(lexicographic_indices(n), sorted, "n={n}");
        }
    }

    fn graph_doc(
        names: &[String],
        a: &[i64],
        b: &[i64],
        dist: &DistanceColumn,
        unit: &str,
    ) -> Value {
        let edges: Vec<Value> = (0..a.len())
            .map(|i| {
                let d = match dist {
                    DistanceColumn::Scaled { values, scale: 0 } => json!(values[i]),
                    DistanceColumn::Scaled { values, scale } => {
                        json!(Decimal::from_scaled(i128::from(values[i]), *scale).to_string())
                    }
                    DistanceColumn::Text(t) => json!(t[i]),
                };
                json!({"a": names[a[i] as usize], "b": names[b[i] as usize], "distance": d})
            })
            .collect();
        json!({"schema": "samya.distance-graph/1", "graph_id": "g", "distance_unit": unit,
               "vertices": names, "edges": edges})
    }

    use proptest::prelude::*;

    proptest! {
        #[test]
        fn columns_give_the_document_bytes(
            n in 1usize..40,
            raw in prop::collection::vec((0usize..40, 0usize..40, 0i64..60), 0..80),
            scale in 0u32..3,
            text in any::<bool>(),
            named in any::<bool>(),
            partitions in any::<bool>(),
        ) {
            let mut seen = BTreeSet::new();
            let (mut a, mut b, mut d) = (Vec::new(), Vec::new(), Vec::new());
            for (x, y, v) in raw {
                let (x, y) = (x % n, y % n);
                if x == y || !seen.insert((x.min(y), x.max(y))) {
                    continue;
                }
                a.push(x as i64);
                b.push(y as i64);
                d.push(v);
            }
            let dist = if text {
                DistanceColumn::Text(d.iter().map(|v| format!("{v}.50")).collect())
            } else {
                DistanceColumn::Scaled { values: d, scale }
            };
            let names: Vec<String> = if named {
                (0..n).map(|i| format!("v{}", (i * 7919) % 1009)).collect()
            } else {
                (0..n).map(|i| i.to_string()).collect()
            };
            prop_assume!(names.iter().collect::<BTreeSet<_>>().len() == n);
            let doc = graph_doc(&names, &a, &b, &dist, "m");
            let query = json!({"schema": "samya.threshold-query/1", "thresholds": [0, "10.5", 30, 61],
                               "partitions": partitions});
            let cols = GraphColumns {
                graph_id: "g".into(), distance_unit: "m".into(),
                names: named.then(|| names.clone()), vertex_count: n, a, b, distance: dist,
            };
            prop_assert_eq!(
                components_columns_text(&cols, &query).unwrap(),
                components_documents_text(&doc, &query).unwrap()
            );
        }
    }

    #[test]
    fn column_errors() {
        let q = json!({"schema": "samya.threshold-query/1", "thresholds": [1]});
        let base = GraphColumns {
            graph_id: "g".into(),
            distance_unit: "m".into(),
            names: None,
            vertex_count: 3,
            a: vec![0, 1, 0],
            b: vec![1, 2, 2],
            distance: DistanceColumn::Scaled {
                values: vec![1, 2, 3],
                scale: 0,
            },
        };
        assert!(components_columns_text(&base, &q).is_ok());
        let err = |c: &GraphColumns| components_columns_text(c, &q).unwrap_err();
        let mut c = base.clone();
        c.b[1] = 3;
        let e = err(&c);
        assert_eq!(
            (e.code, e.path.as_str()),
            (ErrorCode::UnknownReference, "/columns/b/1")
        );
        let mut c = base.clone();
        c.b[1] = 1;
        assert_eq!(err(&c).code, ErrorCode::Domain);
        let mut c = base.clone();
        c.a[2] = 2;
        c.b[2] = 1;
        let e = err(&c);
        assert_eq!(
            (e.code, e.path.as_str()),
            (ErrorCode::DuplicateId, "/columns/rows/2")
        );
        let mut c = base.clone();
        c.distance = DistanceColumn::Scaled {
            values: vec![1, -2, 3],
            scale: 0,
        };
        assert_eq!(err(&c).code, ErrorCode::NegativeQuantity);
        let mut c = base.clone();
        c.distance = DistanceColumn::Scaled {
            values: vec![1, 2, 3],
            scale: 19,
        };
        assert_eq!(err(&c).code, ErrorCode::InvalidNumber);
        let mut c = base.clone();
        c.distance = DistanceColumn::Text(vec!["1".into(), "2.5e1".into(), "3".into()]);
        assert_eq!(err(&c).code, ErrorCode::InvalidNumber);
        let mut c = base.clone();
        c.b.pop();
        assert_eq!(err(&c).code, ErrorCode::Field);
        let mut c = base.clone();
        c.names = Some(vec!["x".into(), "y".into(), "x".into()]);
        let e = err(&c);
        assert_eq!(
            (e.code, e.path.as_str()),
            (ErrorCode::DuplicateId, "/columns/vertices/2")
        );
        let mut c = base.clone();
        c.vertex_count = 0;
        c.a.clear();
        c.b.clear();
        c.distance = DistanceColumn::Scaled {
            values: vec![],
            scale: 0,
        };
        assert_eq!(err(&c).code, ErrorCode::Domain);
    }

    #[test]
    fn document_errors_keep_the_reference_order() {
        // A repeated pair is reported before a later edge's bad distance, and before a bad field of the same
        // edge; a bad vertex list reports the first problem in list order.
        let mut g = six("5");
        g["edges"][1] = json!({"a": "B", "b": "A", "distance": "-2"});
        let e = parse_graph(&g).unwrap_err();
        assert_eq!(
            (e.code, e.path.as_str()),
            (ErrorCode::DuplicateId, "/graph/edges/1")
        );
        let mut g = six("5");
        g["edges"][1] = json!({"a": "B", "b": "A", "distance": "2"});
        g["edges"][2]["distance"] = json!("-1");
        let e = parse_graph(&g).unwrap_err();
        assert_eq!(
            (e.code, e.path.as_str()),
            (ErrorCode::DuplicateId, "/graph/edges/1")
        );
        let mut g = six("5");
        g["vertices"] = json!(["A", "B", "A", 7]);
        let e = parse_graph(&g).unwrap_err();
        assert_eq!(
            (e.code, e.path.as_str()),
            (ErrorCode::DuplicateId, "/graph/vertices/2")
        );
        g["vertices"] = json!(["A", 7, "A"]);
        let e = parse_graph(&g).unwrap_err();
        assert_eq!(
            (e.code, e.path.as_str()),
            (ErrorCode::Field, "/graph/vertices/1")
        );
        g["vertices"] = json!(["A", ""]);
        assert_eq!(parse_graph(&g).unwrap_err().code, ErrorCode::Field);
    }
}
