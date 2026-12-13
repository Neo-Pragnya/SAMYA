//! Lattice models generated inside the core.
//!
//! A `samya.lattice/1` specification describes a regular two-dimensional mesh (a square grid with
//! optional diagonals, or a triangulated mesh of equilateral cells) by a handful of numbers. The core
//! expands it into a [`Net`] directly, so a network of a million members never passes through JSON.
//! The same specification is accepted wherever a network model is: `solve_equilibrium`,
//! `solve_fracture` and the elastic experiment. `to_model_document` writes the equivalent explicit
//! `samya.elastic-model/1` document for inspection or export.
//!
//! IDs are zero-padded so that string order equals row-major order: node `n{row}_{col}`, bonds
//! `h` (horizontal), `v` (vertical, grid), `d`/`e` (grid diagonals), `a`/`b` (triangulated up-left and
//! up-right), each followed by the `{row}_{col}` of their start node.

use super::network::Net;
use super::{check_units, MemberLaw};
use crate::canon;
use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{
    as_object, check_keys, check_sources, child, finite_f64, opt_str, req_str, required,
};
use crate::schema;
use serde_json::{json, Map, Value};
use std::collections::HashMap;

/// Lattice specification schema kind.
pub const LATTICE: &str = "samya.lattice";
/// Working memory one bond costs on the costliest path, measured: expanding a triangulated lattice and building
/// it as Python objects (`samya.build_lattice`) peaks at about 3.7 KB per bond (2.6 KB for the core's JSON
/// expansion alone, 2.0 KB for an equilibrium solve).
pub const BYTES_PER_BOND: usize = 3_700;
/// Working memory a lattice specification (a request of a few bytes) may ask for: 2 GiB.
pub const MEMORY_BUDGET_BYTES: usize = 2 << 30;
/// Largest number of bonds a specification may expand to: the memory budget over the measured bytes per bond
/// (580,400). Larger networks can still be given as an explicit `samya.elastic-model/1`, whose size the caller
/// pays for in input.
pub const MAX_BONDS: usize = MEMORY_BUDGET_BYTES / BYTES_PER_BOND;
/// Largest number of nodes along one axis.
pub const MAX_AXIS: u64 = 100_000;

/// Which nodes are held fixed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Supports {
    /// No supports.
    None,
    /// Every node of row 0.
    Bottom,
    /// Every node of column 0.
    Left,
    /// Every boundary node.
    Perimeter,
    /// The two ends of row 0.
    BottomCorners,
}

impl Supports {
    /// Stable string form.
    pub fn as_str(self) -> &'static str {
        match self {
            Supports::None => "none",
            Supports::Bottom => "bottom",
            Supports::Left => "left",
            Supports::Perimeter => "perimeter",
            Supports::BottomCorners => "bottom_corners",
        }
    }
}

/// Mesh kind.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    /// Square grid with 0, 1 or 2 diagonals per cell.
    Grid,
    /// Equilateral triangles; odd rows shifted by half a spacing.
    Triangulated,
}

/// Bond strength field.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Strength {
    /// Bonds never break.
    Unbreakable,
    /// The same strength for every bond (N).
    Fixed(f64),
    /// Independent uniform draws in `[min, max)` (N), from a seeded generator in sorted bond order.
    Uniform {
        /// Lower bound (N).
        min: f64,
        /// Upper bound (N).
        max: f64,
        /// Generator seed.
        seed: u64,
    },
}

/// A parsed lattice specification.
#[derive(Debug, Clone, PartialEq)]
pub struct Spec {
    /// Model ID.
    pub model_id: String,
    /// Mesh kind.
    pub kind: Kind,
    /// Nodes per row.
    pub nx: usize,
    /// Rows.
    pub ny: usize,
    /// Bond spacing (m).
    pub spacing: f64,
    /// Diagonals per grid cell (0, 1 or 2); 0 for triangulated meshes.
    pub diagonals: u8,
    /// Member law of every bond.
    pub law: MemberLaw,
    /// Axial stiffness of a bond one spacing long (N/m); longer bonds scale as `stiffness * spacing / length`.
    pub stiffness: f64,
    /// Strength field.
    pub strength: Strength,
    /// Rest length is `length * (1 - prestrain)`; positive values pre-tension the mesh.
    pub prestrain: f64,
    /// Supported nodes.
    pub supports: Supports,
    /// Digest of the specification document.
    pub sha256: String,
}

/// A generated mesh: the network plus its counter-clockwise triangles.
#[derive(Debug, Clone)]
pub struct Mesh {
    /// The network.
    pub net: Net,
    /// Triangles as node indices, counter-clockwise in model coordinates.
    pub triangles: Vec<[u32; 3]>,
    /// For each triangle edge `(i, j)` with `i < j`, the bond that spans it, when one exists.
    pub edge_bond: HashMap<(u32, u32), u32>,
}

/// A small, fast, well-mixed deterministic generator (64-bit state).
#[derive(Debug, Clone)]
pub struct SplitMix64(pub u64);

impl SplitMix64 {
    /// Next 64 random bits.
    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
    /// Uniform in `[0, 1)` with 53 random bits.
    pub fn unit(&mut self) -> f64 {
        (self.next_u64() >> 11) as f64 * (1.0 / (1u64 << 53) as f64)
    }
    /// Standard normal draw (Box-Muller, one value per call).
    pub fn normal(&mut self) -> f64 {
        let u1 = 1.0 - self.unit();
        let u2 = self.unit();
        (-2.0 * u1.ln()).sqrt() * (std::f64::consts::TAU * u2).cos()
    }
}

fn domain(path: String, msg: impl Into<String>) -> SamyaError {
    SamyaError::new(ErrorCode::Domain, path, msg)
}

fn axis(o: &Map<String, Value>, key: &str, path: &str) -> Result<usize> {
    let p = child(path, key);
    match required(o, key, path)?.as_u64() {
        Some(n @ 1..=MAX_AXIS) => Ok(n as usize),
        _ => Err(domain(
            p,
            format!("{key} must be an integer from 1 to {MAX_AXIS}"),
        )),
    }
}

fn positive(v: &Value, path: &str) -> Result<f64> {
    let x = finite_f64(v, path)?;
    if x <= 0.0 {
        return Err(domain(
            path.to_owned(),
            format!("must be positive, found {x}"),
        ));
    }
    Ok(x)
}

/// Whether a document claims to be a lattice specification.
pub fn load_net_kind(model: &Value) -> bool {
    model
        .get("schema")
        .and_then(Value::as_str)
        .is_some_and(|s| s.starts_with("samya.lattice/"))
}

/// Read and validate a `samya.lattice/1` specification.
pub fn parse_spec(doc: &Value) -> Result<Spec> {
    let path = "/model";
    schema::check(doc, LATTICE, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema",
            "model_id",
            "units",
            "kind",
            "nx",
            "ny",
            "spacing_m",
            "diagonals",
            "law",
            "stiffness",
            "strength",
            "prestrain",
            "supports",
            "sources",
        ],
        path,
    )?;
    let model_id = req_str(o, "model_id", path)?.to_owned();
    check_units(o, path)?;
    check_sources(o, path)?;
    let kind = match req_str(o, "kind", path)? {
        "grid" => Kind::Grid,
        "triangulated" => Kind::Triangulated,
        other => {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(path, "kind"),
                format!("unknown lattice kind `{other}`; expected grid or triangulated"),
            ))
        }
    };
    let nx = axis(o, "nx", path)?;
    let ny = axis(o, "ny", path)?;
    if nx < 2 && ny < 2 {
        return Err(domain(
            child(path, "nx"),
            "a lattice needs at least two nodes",
        ));
    }
    let spacing = positive(required(o, "spacing_m", path)?, &child(path, "spacing_m"))?;
    let diagonals = match (kind, o.get("diagonals")) {
        (Kind::Grid, None) => 2,
        (Kind::Grid, Some(v)) => match v.as_u64() {
            Some(d @ 0..=2) => d as u8,
            _ => {
                return Err(domain(
                    child(path, "diagonals"),
                    "diagonals must be 0, 1 or 2",
                ))
            }
        },
        (Kind::Triangulated, None) => 0,
        (Kind::Triangulated, Some(_)) => {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(path, "diagonals"),
                "diagonals apply to grid lattices only",
            ))
        }
    };
    let law = MemberLaw::parse(o, path)?;
    let stiffness = positive(required(o, "stiffness", path)?, &child(path, "stiffness"))?;
    let sp = child(path, "strength");
    let strength = match o.get("strength") {
        None | Some(Value::Null) => Strength::Unbreakable,
        Some(Value::Object(so)) => {
            check_keys(so, &["min", "max", "seed"], &sp)?;
            let min = positive(required(so, "min", &sp)?, &child(&sp, "min"))?;
            let max = positive(required(so, "max", &sp)?, &child(&sp, "max"))?;
            if max < min {
                return Err(domain(child(&sp, "max"), "max must not be below min"));
            }
            let seed = required(so, "seed", &sp)?
                .as_u64()
                .ok_or_else(|| domain(child(&sp, "seed"), "seed must be a non-negative integer"))?;
            Strength::Uniform { min, max, seed }
        }
        Some(v) => Strength::Fixed(positive(v, &sp)?),
    };
    let prestrain = match o.get("prestrain") {
        None => 0.0,
        Some(v) => {
            let p = finite_f64(v, &child(path, "prestrain"))?;
            if !(-0.5..0.5).contains(&p) {
                return Err(domain(
                    child(path, "prestrain"),
                    format!("prestrain must lie in [-0.5, 0.5), found {p}"),
                ));
            }
            p
        }
    };
    let supports = match opt_str(o, "supports", path)? {
        None | Some("bottom") => Supports::Bottom,
        Some("none") => Supports::None,
        Some("left") => Supports::Left,
        Some("perimeter") => Supports::Perimeter,
        Some("bottom_corners") => Supports::BottomCorners,
        Some(other) => {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(path, "supports"),
                format!(
                    "unknown supports `{other}`; expected none, bottom, left, perimeter or bottom_corners"
                ),
            ))
        }
    };
    let per_cell = match kind {
        Kind::Grid => 2 + diagonals as usize,
        Kind::Triangulated => 3,
    };
    if nx.saturating_mul(ny).saturating_mul(per_cell) > MAX_BONDS {
        return Err(domain(
            path.to_owned(),
            format!(
                "the lattice would exceed {MAX_BONDS} bonds (about {} GiB of working memory at {BYTES_PER_BOND} \
                 bytes per bond)",
                MEMORY_BUDGET_BYTES >> 30
            ),
        ));
    }
    Ok(Spec {
        model_id,
        kind,
        nx,
        ny,
        spacing,
        diagonals,
        law,
        stiffness,
        strength,
        prestrain,
        supports,
        sha256: canon::digest(doc),
    })
}

/// Expand a specification into a mesh.
pub fn build(spec: &Spec) -> Mesh {
    let (nx, ny, h) = (spec.nx, spec.ny, spec.spacing);
    let row_h = match spec.kind {
        Kind::Grid => h,
        Kind::Triangulated => h * 3f64.sqrt() / 2.0,
    };
    let node = |r: usize, c: usize| (r * nx + c) as u32;
    let mut x0 = Vec::with_capacity(nx * ny * 2);
    let mut node_ids = Vec::with_capacity(nx * ny);
    let mut supported = Vec::with_capacity(nx * ny);
    for r in 0..ny {
        for c in 0..nx {
            let shift = if spec.kind == Kind::Triangulated && r % 2 == 1 {
                h / 2.0
            } else {
                0.0
            };
            x0.push(c as f64 * h + shift);
            x0.push(r as f64 * row_h);
            node_ids.push(format!("n{r:05}_{c:05}"));
            supported.push(match spec.supports {
                Supports::None => false,
                Supports::Bottom => r == 0,
                Supports::Left => c == 0,
                Supports::Perimeter => r == 0 || c == 0 || r + 1 == ny || c + 1 == nx,
                Supports::BottomCorners => r == 0 && (c == 0 || c + 1 == nx),
            });
        }
    }
    // Bonds keyed by (prefix, row, column) of their start node: that is their ID order.
    let mut bonds: Vec<(char, usize, usize, u32, u32)> = Vec::new();
    match spec.kind {
        Kind::Grid => {
            for r in 0..ny {
                for c in 0..nx {
                    if c + 1 < nx {
                        bonds.push(('h', r, c, node(r, c), node(r, c + 1)));
                    }
                    if r + 1 < ny {
                        bonds.push(('v', r, c, node(r, c), node(r + 1, c)));
                    }
                    if r + 1 < ny && c + 1 < nx {
                        if spec.diagonals >= 1 {
                            bonds.push(('d', r, c, node(r, c), node(r + 1, c + 1)));
                        }
                        if spec.diagonals == 2 {
                            // `e` runs from (r, c+1) up-left to (r+1, c); it is named by its start node.
                            bonds.push(('e', r, c + 1, node(r, c + 1), node(r + 1, c)));
                        }
                    }
                }
            }
        }
        Kind::Triangulated => {
            for r in 0..ny {
                for c in 0..nx {
                    if c + 1 < nx {
                        bonds.push(('h', r, c, node(r, c), node(r, c + 1)));
                    }
                    if r + 1 < ny {
                        let (left, right) = if r % 2 == 0 {
                            (c.checked_sub(1), Some(c))
                        } else {
                            (Some(c), (c + 1 < nx).then_some(c + 1))
                        };
                        if let Some(l) = left {
                            bonds.push(('a', r, c, node(r, c), node(r + 1, l)));
                        }
                        if let Some(rt) = right {
                            bonds.push(('b', r, c, node(r, c), node(r + 1, rt)));
                        }
                    }
                }
            }
        }
    }
    bonds.sort_unstable_by_key(|&(p, r, c, _, _)| (p, r, c));
    let m = bonds.len();
    let mut member_ids = Vec::with_capacity(m);
    let (mut from, mut to) = (Vec::with_capacity(m), Vec::with_capacity(m));
    let (mut rest, mut k) = (Vec::with_capacity(m), Vec::with_capacity(m));
    for &(p, r, c, a, b) in &bonds {
        member_ids.push(format!("{p}{r:05}_{c:05}"));
        from.push(a);
        to.push(b);
        let (ai, bi) = (a as usize * 2, b as usize * 2);
        let len = ((x0[bi] - x0[ai]).powi(2) + (x0[bi + 1] - x0[ai + 1]).powi(2)).sqrt();
        rest.push(len * (1.0 - spec.prestrain));
        k.push(spec.stiffness * h / len);
    }
    let strength: Vec<Option<f64>> = match spec.strength {
        Strength::Unbreakable => vec![None; m],
        Strength::Fixed(s) => vec![Some(s); m],
        Strength::Uniform { min, max, seed } => {
            let mut g = SplitMix64(seed);
            (0..m).map(|_| Some(min + (max - min) * g.unit())).collect()
        }
    };
    let net = Net {
        model_id: spec.model_id.clone(),
        sha256: spec.sha256.clone(),
        dim: 2,
        node_ids,
        x0,
        supported,
        member_ids,
        from,
        to,
        law: vec![spec.law; m],
        rest,
        k,
        strength,
    };
    let mut triangles = Vec::new();
    for r in 0..ny.saturating_sub(1) {
        for c in 0..nx.saturating_sub(1) {
            let (a, b, cc, d) = (
                node(r, c),
                node(r, c + 1),
                node(r + 1, c),
                node(r + 1, c + 1),
            );
            match (spec.kind, r % 2) {
                (Kind::Triangulated, 0) => {
                    triangles.push([a, b, cc]);
                    triangles.push([b, d, cc]);
                }
                _ => {
                    triangles.push([a, b, d]);
                    triangles.push([a, d, cc]);
                }
            }
        }
    }
    let mut edge_bond = HashMap::with_capacity(m);
    for (i, (&a, &b)) in net.from.iter().zip(&net.to).enumerate() {
        edge_bond.insert((a.min(b), a.max(b)), i as u32);
    }
    Mesh {
        net,
        triangles,
        edge_bond,
    }
}

/// Expand a lattice specification into a network, when `model` is one.
pub fn load_net(model: &Value) -> Option<Result<Net>> {
    load_net_kind(model).then(|| parse_spec(model).map(|s| build(&s).net))
}

/// Read a lattice specification and build its mesh.
pub fn load_mesh(model: &Value) -> Result<Mesh> {
    parse_spec(model).map(|s| build(&s))
}

/// The explicit `samya.elastic-model/1` document equivalent to a mesh's network.
pub fn to_model_document(net: &Net) -> Value {
    let nodes: Vec<Value> = (0..net.nodes())
        .map(|i| json!({"id": net.node_ids[i], "position": net.pos(i)}))
        .collect();
    let supports: Vec<Value> = (0..net.nodes())
        .filter(|&i| net.supported[i])
        .map(|i| json!({"node": net.node_ids[i]}))
        .collect();
    let members: Vec<Value> = (0..net.members())
        .map(|i| {
            let mut m = json!({
                "id": net.member_ids[i],
                "law": net.law[i].as_str(),
                "from": net.node_ids[net.from[i] as usize],
                "to": net.node_ids[net.to[i] as usize],
                "rest_length": net.rest[i],
                "stiffness": net.k[i],
            });
            if let Some(s) = net.strength[i] {
                m["strength"] = json!(s);
            }
            m
        })
        .collect();
    json!({
        "schema": schema::tag(schema::ELASTIC_MODEL),
        "model_id": net.model_id,
        "units": {"force": "N", "length": "m", "stiffness": "N/m"},
        "topology": "network",
        "dimension": net.dim,
        "nodes": nodes,
        "supports": supports,
        "members": members,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn spec(kind: &str, nx: u64, ny: u64) -> Value {
        json!({
            "schema": "samya.lattice/1", "model_id": "L",
            "units": {"force": "N", "length": "m", "stiffness": "N/m"},
            "kind": kind, "nx": nx, "ny": ny, "spacing_m": 1.0, "law": "spring", "stiffness": 100.0,
            "strength": {"min": 1.0, "max": 2.0, "seed": 7},
        })
    }

    fn area(net: &Net, t: [u32; 3]) -> f64 {
        let p = |i: u32| net.pos(i as usize);
        let (a, b, c) = (p(t[0]), p(t[1]), p(t[2]));
        0.5 * ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
    }

    #[test]
    fn counts_triangles_and_orientation() {
        let (nx, ny) = (6usize, 5usize);
        for kind in ["triangulated", "grid"] {
            let m = load_mesh(&spec(kind, nx as u64, ny as u64)).expect("valid");
            assert_eq!(m.net.nodes(), nx * ny);
            assert_eq!(m.triangles.len(), 2 * (nx - 1) * (ny - 1));
            let expect = match kind {
                "triangulated" => (nx - 1) * ny + (2 * nx - 1) * (ny - 1),
                _ => (nx - 1) * ny + nx * (ny - 1) + 2 * (nx - 1) * (ny - 1),
            };
            assert_eq!(m.net.members(), expect, "{kind}");
            let mut sorted = m.net.member_ids.clone();
            sorted.sort();
            assert_eq!(sorted, m.net.member_ids);
            for &t in &m.triangles {
                assert!(
                    area(&m.net, t) > 0.0,
                    "{kind} triangle {t:?} is not counter-clockwise"
                );
                for (i, j) in [(0, 1), (1, 2), (2, 0)] {
                    let e = (t[i].min(t[j]), t[i].max(t[j]));
                    assert!(
                        m.edge_bond.contains_key(&e),
                        "{kind} edge {e:?} has no bond"
                    );
                }
            }
            for i in 0..m.net.members() {
                let (a, b) = (
                    m.net.pos(m.net.from[i] as usize),
                    m.net.pos(m.net.to[i] as usize),
                );
                let len = ((a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2)).sqrt();
                assert!((len - m.net.rest[i]).abs() < 1e-12);
            }
        }
    }

    #[test]
    fn deterministic_strengths_and_digest() {
        let a = load_mesh(&spec("triangulated", 8, 8)).expect("valid");
        let b = load_mesh(&spec("triangulated", 8, 8)).expect("valid");
        assert_eq!(a.net.strength, b.net.strength);
        assert_eq!(a.net.sha256, b.net.sha256);
        let mut other = spec("triangulated", 8, 8);
        other["strength"]["seed"] = json!(8);
        let c = load_mesh(&other).expect("valid");
        assert_ne!(a.net.strength, c.net.strength);
        assert_ne!(a.net.sha256, c.net.sha256);
        assert!(a
            .net
            .strength
            .iter()
            .all(|s| s.is_some_and(|v| (1.0..2.0).contains(&v))));
        // The explicit document parses back to the same network values.
        let doc = to_model_document(&a.net);
        let back = super::super::network::parse_net(&doc).expect("explicit model parses");
        assert_eq!(back.member_ids, a.net.member_ids);
        assert_eq!(back.x0, a.net.x0);
        assert_eq!(back.k, a.net.k);
    }

    #[test]
    fn rejects_bad_specs() {
        let mut s = spec("grid", 3, 3);
        s["diagonals"] = json!(3);
        assert!(parse_spec(&s).is_err());
        let mut s = spec("triangulated", 3, 3);
        s["diagonals"] = json!(1);
        assert!(parse_spec(&s).is_err());
        let mut s = spec("grid", 3, 3);
        s["prestrain"] = json!(0.5);
        assert!(parse_spec(&s).is_err());
        assert!(parse_spec(&spec("grid", 1, 1)).is_err());
        assert!(parse_spec(&spec("grid", 100_000, 100_000)).is_err());
    }
}
