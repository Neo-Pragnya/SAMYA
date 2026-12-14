//! The elastic data-space experiment (packet SAM-ELASTIC): seeded samples carried by a deforming lattice.
//!
//! This is the project's own replication protocol. A `samya.elastic-experiment/1` manifest freezes every
//! choice of a run: the lattice and its strength field, the seeded Gaussian sample, the crowding load, whether
//! bonds may break, the convergence rule, the geometry tolerance and the rule applied to inverted triangles.
//! The run ID is the digest of that manifest together with the solver version, so it names exactly one
//! computation. Display settings are not part of the manifest: `elastic_display` re-estimates density from a
//! saved run at any bandwidths and reports the outcome as a display-sensitivity result under the same run ID.
//!
//! # Tracers
//!
//! Each sample becomes a tracer with an immutable ID, mass `1/count`, the triangle that contains it in model
//! coordinates and its barycentric weights there. Samples outside the mesh are discarded and counted. After
//! the solve a tracer is rebuilt from its own triangle's vertices with its original weights, so it has exactly
//! one destination.
//!
//! # Tears
//!
//! Around each vertex, incident triangles are grouped: two triangles that share an edge through the vertex stay
//! in one group while the bond along that edge survives. A vertex with several groups is duplicated, one copy
//! per group, and every triangle refers to the copy of its own group. The network solve itself keeps one
//! position per node, so all copies of a vertex start where the node settled; [`reconstruct`] accepts separate
//! copy positions for callers that move the two sides of a tear apart.
//!
//! # Crowding load
//!
//! With pressure `p` (N per unit tracer mass), every free vertex receives `p · m_v · (x_v − c) / ‖x_v − c‖`,
//! where `m_v` is the tracer mass interpolated to the vertex (the sum of mass times weight over tracers whose
//! triangle uses it) and `c` the tracers' centre of mass. Zero pressure applies no load.
//!
//! # Inverted triangles
//!
//! A triangle whose signed area is not positive after the solve is inverted. Under the rule `invalidate` the
//! run is marked invalid. Under the pre-declared rule `exclude_tracers` the run stays usable, the tracers of
//! inverted triangles are left out of the transformed data and the rule's use (triangles, tracers and mass
//! excluded) is recorded.

use super::equilibrium::{self, Problem};
use super::lattice::{self, Mesh, SplitMix64};
use super::net_result;
use super::network::parse_net_scenario;
use crate::canonical::{digest, seal, verify_seal};
use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{
    as_array, as_object, check_keys, child, finite_f64, req_bool, req_str, required,
};
use crate::schema;
use serde_json::{json, Map, Value};
use std::collections::HashMap;

/// Experiment manifest kind.
pub const EXPERIMENT: &str = "samya.elastic-experiment";
/// Run result kind.
pub const RUN: &str = "samya.elastic-run";
/// Display result kind.
pub const DISPLAY: &str = "samya.elastic-display";
/// Most samples one manifest may draw.
pub const MAX_SAMPLES: u64 = 2_000_000;

/// Rule applied when a triangle inverts.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum InversionRule {
    /// Mark the run invalid.
    Invalidate,
    /// Leave the tracers of inverted triangles out and record it.
    ExcludeTracers,
}

impl InversionRule {
    /// Stable string form.
    pub fn as_str(self) -> &'static str {
        match self {
            InversionRule::Invalidate => "invalidate",
            InversionRule::ExcludeTracers => "exclude_tracers",
        }
    }
}

/// One tracer.
#[derive(Debug, Clone, PartialEq)]
pub struct Tracer {
    /// Immutable ID.
    pub id: String,
    /// Mass.
    pub mass: f64,
    /// Containing triangle (index into the mesh's triangles).
    pub triangle: u32,
    /// Barycentric weights in that triangle.
    pub weights: [f64; 3],
    /// Model position.
    pub initial: [f64; 2],
}

fn domain(path: String, msg: impl Into<String>) -> SamyaError {
    SamyaError::new(ErrorCode::Domain, path, msg)
}

fn tri_points(x: &[f64], t: [u32; 3]) -> [[f64; 2]; 3] {
    let p = |i: u32| [x[i as usize * 2], x[i as usize * 2 + 1]];
    [p(t[0]), p(t[1]), p(t[2])]
}

/// Twice the signed area of a triangle (positive when counter-clockwise).
pub fn signed_area2(p: [[f64; 2]; 3]) -> f64 {
    (p[1][0] - p[0][0]) * (p[2][1] - p[0][1]) - (p[1][1] - p[0][1]) * (p[2][0] - p[0][0])
}

/// Barycentric weights of `q` in triangle `p`, or `None` for a degenerate triangle.
pub fn barycentric(p: [[f64; 2]; 3], q: [f64; 2]) -> Option<[f64; 3]> {
    let a = signed_area2(p);
    if a == 0.0 || !a.is_finite() {
        return None;
    }
    let w1 = signed_area2([p[0], q, p[2]]) / a;
    let w2 = signed_area2([p[0], p[1], q]) / a;
    Some([1.0 - w1 - w2, w1, w2])
}

/// Locate the triangle that contains `q` (ties go to the lowest triangle index).
fn locate(mesh: &Mesh, spec: &lattice::Spec, q: [f64; 2]) -> Option<(u32, [f64; 3])> {
    let h = spec.spacing;
    let row_h = match spec.kind {
        lattice::Kind::Grid => h,
        lattice::Kind::Triangulated => h * 3f64.sqrt() / 2.0,
    };
    let (cells_x, cells_y) = (spec.nx.saturating_sub(1), spec.ny.saturating_sub(1));
    if cells_x == 0 || cells_y == 0 || !q[0].is_finite() || !q[1].is_finite() {
        return None;
    }
    let (rf, cf) = ((q[1] / row_h).floor(), (q[0] / h).floor());
    // Only cells r0-1..=r0+1 are searched, so a point whose cell is more than one beyond the grid lies in no
    // triangle. Leaving early also keeps the integer arithmetic below in range for every finite point.
    if !(rf >= -1.0 && rf <= cells_y as f64 && cf >= -1.0 && cf <= cells_x as f64) {
        return None;
    }
    let (r0, c0) = (rf as i64, cf as i64);
    let mut best: Option<(u32, [f64; 3])> = None;
    for r in (r0 - 1)..=(r0 + 1) {
        for c in (c0 - 1)..=(c0 + 1) {
            if r < 0 || c < 0 || r as usize >= cells_y || c as usize >= cells_x {
                continue;
            }
            let cell = r as usize * cells_x + c as usize;
            for t in [2 * cell, 2 * cell + 1] {
                let tri = mesh.triangles[t];
                if let Some(w) = barycentric(tri_points(&mesh.net.x0, tri), q) {
                    if w.iter().all(|&v| v >= -1e-12) && best.is_none_or(|b| (t as u32) < b.0) {
                        best = Some((t as u32, w));
                    }
                }
            }
        }
    }
    best
}

/// Draw `count` seeded Gaussian samples and attach each to its triangle. Returns the tracers and the number of
/// samples that fell outside the mesh.
pub fn assign_tracers(
    mesh: &Mesh,
    spec: &lattice::Spec,
    count: usize,
    seed: u64,
    mean: [f64; 2],
    std: [f64; 2],
) -> (Vec<Tracer>, usize) {
    let mut g = SplitMix64(seed);
    let mass = 1.0 / count.max(1) as f64;
    let mut out = Vec::with_capacity(count);
    let mut discarded = 0;
    for i in 0..count {
        let q = [mean[0] + std[0] * g.normal(), mean[1] + std[1] * g.normal()];
        match locate(mesh, spec, q) {
            Some((triangle, weights)) => out.push(Tracer {
                id: format!("t{i:07}"),
                mass,
                triangle,
                weights,
                initial: q,
            }),
            None => discarded += 1,
        }
    }
    (out, discarded)
}

/// Vertex copies after a tear.
#[derive(Debug, Clone, PartialEq)]
pub struct Split {
    /// For each triangle corner, the copy it uses: `copy_of[t][k]` indexes `copies`.
    pub corner: Vec<[u32; 3]>,
    /// Each copy's original node.
    pub copies: Vec<u32>,
}

/// Duplicate vertices along broken bonds: around each vertex, triangles joined through an intact bond share a
/// copy. `present` says which bonds survive.
pub fn split_vertices(mesh: &Mesh, present: &[bool]) -> Split {
    let nodes = mesh.net.nodes();
    let mut incident: Vec<Vec<(u32, usize)>> = vec![Vec::new(); nodes];
    for (t, tri) in mesh.triangles.iter().enumerate() {
        for (k, &v) in tri.iter().enumerate() {
            incident[v as usize].push((t as u32, k));
        }
    }
    let intact = |a: u32, b: u32| -> bool {
        match mesh.edge_bond.get(&(a.min(b), a.max(b))) {
            Some(&m) => present[m as usize],
            None => true,
        }
    };
    let mut corner = vec![[0u32; 3]; mesh.triangles.len()];
    let mut copies = Vec::with_capacity(nodes);
    for (v, inc) in incident.iter().enumerate() {
        // Union-find over the triangles around v.
        let mut parent: Vec<usize> = (0..inc.len()).collect();
        fn find(p: &mut [usize], mut i: usize) -> usize {
            while p[i] != i {
                p[i] = p[p[i]];
                i = p[i];
            }
            i
        }
        for i in 0..inc.len() {
            for j in (i + 1)..inc.len() {
                let (ti, tj) = (
                    mesh.triangles[inc[i].0 as usize],
                    mesh.triangles[inc[j].0 as usize],
                );
                // A shared edge through v: another vertex w common to both triangles.
                let shared = ti
                    .iter()
                    .copied()
                    .find(|&w| w != v as u32 && tj.contains(&w));
                if let Some(w) = shared {
                    if intact(v as u32, w) {
                        let (a, b) = (find(&mut parent, i), find(&mut parent, j));
                        parent[a.max(b)] = a.min(b);
                    }
                }
            }
        }
        let mut copy_of_root: HashMap<usize, u32> = HashMap::new();
        for i in 0..inc.len() {
            let root = find(&mut parent, i);
            let id = *copy_of_root.entry(root).or_insert_with(|| {
                copies.push(v as u32);
                (copies.len() - 1) as u32
            });
            corner[inc[i].0 as usize][inc[i].1] = id;
        }
        if inc.is_empty() {
            copies.push(v as u32);
        }
    }
    Split { corner, copies }
}

/// Rebuild tracer positions from per-copy vertex positions (`2` per copy).
pub fn reconstruct(tracers: &[Tracer], split: &Split, copy_x: &[f64]) -> Vec<[f64; 2]> {
    tracers
        .iter()
        .map(|t| {
            let c = split.corner[t.triangle as usize];
            let mut p = [0.0; 2];
            for k in 0..3 {
                for a in 0..2 {
                    p[a] += t.weights[k] * copy_x[c[k] as usize * 2 + a];
                }
            }
            p
        })
        .collect()
}

/// Copy positions when every copy sits at its node's position.
pub fn copy_positions(split: &Split, x: &[f64]) -> Vec<f64> {
    split
        .copies
        .iter()
        .flat_map(|&v| [x[v as usize * 2], x[v as usize * 2 + 1]])
        .collect()
}

/// Triangles whose signed area (on copy positions) is not positive.
pub fn inverted_triangles(split: &Split, copy_x: &[f64]) -> Vec<u32> {
    (0..split.corner.len() as u32)
        .filter(|&t| {
            let a = signed_area2(tri_points(copy_x, split.corner[t as usize]));
            a.is_nan() || a <= 0.0
        })
        .collect()
}

/// A parsed manifest.
struct Manifest {
    experiment_id: String,
    spec: lattice::Spec,
    count: usize,
    seed: u64,
    mean: [f64; 2],
    std: [f64; 2],
    pressure: f64,
    fracture: bool,
    rule: InversionRule,
    geometry_tolerance: f64,
    scenario: Map<String, Value>,
    sha256: String,
}

fn pair(v: &Value, path: &str) -> Result<[f64; 2]> {
    let a = as_array(v, path)?;
    if a.len() != 2 {
        return Err(domain(path.to_owned(), "expected two coordinates"));
    }
    Ok([
        finite_f64(&a[0], &format!("{path}/0"))?,
        finite_f64(&a[1], &format!("{path}/1"))?,
    ])
}

fn parse_manifest(doc: &Value) -> Result<Manifest> {
    let path = "/manifest";
    schema::check(doc, EXPERIMENT, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema",
            "experiment_id",
            "lattice",
            "samples",
            "crowding",
            "fracture",
            "prescribed",
            "tolerance",
            "solver",
            "geometry_tolerance_m",
            "inverted_triangle_rule",
            "sources",
        ],
        path,
    )?;
    let experiment_id = req_str(o, "experiment_id", path)?.to_owned();
    let spec = lattice::parse_spec(required(o, "lattice", path)?)?;
    if spec.nx < 2 || spec.ny < 2 {
        return Err(domain(
            child(path, "lattice"),
            "the experiment needs a lattice with at least two rows and two columns of nodes",
        ));
    }
    let sp = child(path, "samples");
    let so = as_object(required(o, "samples", path)?, &sp)?;
    check_keys(so, &["count", "seed", "mean_m", "std_m"], &sp)?;
    let count = match required(so, "count", &sp)?.as_u64() {
        Some(n @ 1..=MAX_SAMPLES) => n as usize,
        _ => {
            return Err(domain(
                child(&sp, "count"),
                format!("count must be an integer from 1 to {MAX_SAMPLES}"),
            ))
        }
    };
    let seed = required(so, "seed", &sp)?
        .as_u64()
        .ok_or_else(|| domain(child(&sp, "seed"), "seed must be a non-negative integer"))?;
    let mean = pair(required(so, "mean_m", &sp)?, &child(&sp, "mean_m"))?;
    let std = pair(required(so, "std_m", &sp)?, &child(&sp, "std_m"))?;
    if std.iter().any(|&s| s < 0.0) {
        return Err(domain(
            child(&sp, "std_m"),
            "standard deviations must be nonnegative",
        ));
    }
    let cp = child(path, "crowding");
    let co = as_object(required(o, "crowding", path)?, &cp)?;
    check_keys(co, &["pressure_N"], &cp)?;
    let pressure = finite_f64(required(co, "pressure_N", &cp)?, &child(&cp, "pressure_N"))?;
    if pressure < 0.0 {
        return Err(domain(
            child(&cp, "pressure_N"),
            "pressure must be nonnegative",
        ));
    }
    let fp = child(path, "fracture");
    let fo = as_object(required(o, "fracture", path)?, &fp)?;
    check_keys(
        fo,
        &[
            "enabled",
            "protocol",
            "overload_rule",
            "max_equilibrium_solves",
        ],
        &fp,
    )?;
    let fracture = req_bool(fo, "enabled", &fp)?;
    let rule = match req_str(o, "inverted_triangle_rule", path)? {
        "invalidate" => InversionRule::Invalidate,
        "exclude_tracers" => InversionRule::ExcludeTracers,
        other => {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(path, "inverted_triangle_rule"),
                format!("unknown rule `{other}`; expected invalidate or exclude_tracers"),
            ))
        }
    };
    let gp = child(path, "geometry_tolerance_m");
    let geometry_tolerance = finite_f64(required(o, "geometry_tolerance_m", path)?, &gp)?;
    if geometry_tolerance < 0.0 {
        return Err(domain(gp, "must be nonnegative"));
    }
    // The equilibrium scenario: the manifest's own settings in load-scenario form (loads are added later).
    let mut scenario = Map::new();
    scenario.insert("schema".into(), json!(schema::tag(schema::LOAD_SCENARIO)));
    scenario.insert(
        "scenario_id".into(),
        json!(format!("{experiment_id}/crowding")),
    );
    for key in ["tolerance", "solver", "prescribed"] {
        if let Some(v) = o.get(key) {
            scenario.insert(key.into(), v.clone());
        }
    }
    if fracture {
        scenario.insert("record".into(), json!("events"));
        for key in ["protocol", "overload_rule"] {
            if let Some(v) = fo.get(key) {
                scenario.insert(key.into(), v.clone());
            }
        }
        if let Some(v) = fo.get("max_equilibrium_solves") {
            scenario.insert("budget".into(), json!({"max_equilibrium_solves": v}));
        }
    }
    Ok(Manifest {
        experiment_id,
        spec,
        count,
        seed,
        mean,
        std,
        pressure,
        fracture,
        rule,
        geometry_tolerance,
        scenario,
        sha256: digest(doc),
    })
}

/// The run ID of a manifest digest: it names the frozen inputs and the solver version, nothing else.
pub fn run_id(manifest_sha256: &str) -> String {
    digest(&json!({"manifest_sha256": manifest_sha256, "solver_version": crate::VERSION}))
}

fn crowding_loads(mesh: &Mesh, tracers: &[Tracer], pressure: f64) -> Vec<Value> {
    if pressure == 0.0 || tracers.is_empty() {
        return Vec::new();
    }
    let net = &mesh.net;
    let mut mass = vec![0.0; net.nodes()];
    let (mut cx, mut cy, mut total) = (0.0, 0.0, 0.0);
    for t in tracers {
        let tri = mesh.triangles[t.triangle as usize];
        for k in 0..3 {
            mass[tri[k] as usize] += t.mass * t.weights[k];
        }
        cx += t.mass * t.initial[0];
        cy += t.mass * t.initial[1];
        total += t.mass;
    }
    let (cx, cy) = (cx / total, cy / total);
    (0..net.nodes())
        .filter(|&v| !net.supported[v] && mass[v] > 0.0)
        .filter_map(|v| {
            let p = net.pos(v);
            let (dx, dy) = (p[0] - cx, p[1] - cy);
            let r = (dx * dx + dy * dy).sqrt();
            (r > 0.0).then(|| {
                let s = pressure * mass[v] / r;
                json!({"node": net.node_ids[v], "force": [s * dx, s * dy], "unit": "N"})
            })
        })
        .collect()
}

/// Run an experiment manifest and return the sealed `samya.elastic-run/1`.
pub fn run(manifest: &Value) -> Result<Value> {
    let m = parse_manifest(manifest)?;
    let mesh = lattice::build(&m.spec);
    let net = &mesh.net;
    let (tracers, discarded) = assign_tracers(&mesh, &m.spec, m.count, m.seed, m.mean, m.std);
    let mut scenario = m.scenario.clone();
    scenario.insert(
        "loads".into(),
        Value::Array(crowding_loads(&mesh, &tracers, m.pressure)),
    );
    let scenario = Value::Object(scenario);
    let s = parse_net_scenario(&scenario, net, m.fracture)?;
    let constrained = s.constrained(net);
    // `present` is what the cascade left carrying load; `intact` adds back the members it pruned (they can carry
    // no force but did not fracture), so only fractured bonds tear the mesh.
    let (x, present, pruned, solve_state, newton, residual) = if m.fracture {
        let c = net_result::cascade(net, &s);
        let res = c.last_residual();
        let pruned: Vec<u32> = c.pruned().into_iter().map(|(b, _)| b).collect();
        (
            c.x.clone(),
            c.present.clone(),
            pruned,
            c.state.to_owned(),
            c.newton,
            res,
        )
    } else {
        let present = vec![true; net.members()];
        let p = Problem::new(net, &s, &present, &constrained);
        let o = equilibrium::solve(&p, &net.x0, &s.targets(net));
        let state = match o.status {
            equilibrium::Status::Converged => "equilibrium".to_owned(),
            other => other.as_str().to_owned(),
        };
        (
            o.x,
            present,
            Vec::new(),
            state,
            o.newton,
            Some(o.residual_inf),
        )
    };
    let mut intact = present.clone();
    for &b in &pruned {
        intact[b as usize] = true;
    }
    let converged = solve_state == "equilibrium";
    let broken: Vec<&str> = (0..net.members())
        .filter(|&b| !intact[b])
        .map(|b| net.member_ids[b].as_str())
        .collect();
    let mut pruned_ids: Vec<&str> = pruned
        .iter()
        .map(|&b| net.member_ids[b as usize].as_str())
        .collect();
    pruned_ids.sort_unstable();
    let split = split_vertices(&mesh, &intact);
    let copy_x = copy_positions(&split, &x);
    let inverted = inverted_triangles(&split, &copy_x);
    let moved = reconstruct(&tracers, &split, &copy_x);
    let max_dev = (0..net.nodes())
        .map(|v| {
            ((x[2 * v] - net.x0[2 * v]).powi(2) + (x[2 * v + 1] - net.x0[2 * v + 1]).powi(2)).sqrt()
        })
        .fold(0.0, f64::max);
    let inverted_set: std::collections::HashSet<u32> = inverted.iter().copied().collect();
    let excluded: Vec<bool> = tracers
        .iter()
        .map(|t| m.rule == InversionRule::ExcludeTracers && inverted_set.contains(&t.triangle))
        .collect();
    let invalid_weights = tracers
        .iter()
        .filter(|t| {
            t.weights
                .iter()
                .any(|&w| !(-1e-12..=1.0 + 1e-12).contains(&w))
                || (t.weights.iter().sum::<f64>() - 1.0).abs() > 1e-12
        })
        .count();
    // Every sample carries mass 1/count, so the drawn sample has unit mass before any is discarded.
    let initial_mass = 1.0;
    let assigned_mass: f64 = tracers.iter().map(|t| t.mass).sum();
    // `+ 0.0` turns the empty sum's `-0.0` (the IEEE neutral element of `Sum`) into `0.0`, so a run that excludes
    // nothing writes a plain zero.
    let excluded_mass: f64 = tracers
        .iter()
        .zip(&excluded)
        .filter(|(_, &e)| e)
        .map(|(t, _)| t.mass)
        .sum::<f64>()
        + 0.0;
    let status = if !converged || (!inverted.is_empty() && m.rule == InversionRule::Invalidate) {
        "invalid"
    } else if !inverted.is_empty() {
        "valid_with_recovery"
    } else {
        "valid"
    };
    let mut reasons = Vec::new();
    if !converged {
        reasons.push(format!("equilibrium did not finish: {solve_state}"));
    }
    if !inverted.is_empty() && m.rule == InversionRule::Invalidate {
        reasons.push(format!("{} inverted triangle(s)", inverted.len()));
    }
    // Union-find over intact bonds: connected components.
    let mut parent: Vec<u32> = (0..net.nodes() as u32).collect();
    fn find(p: &mut [u32], mut i: u32) -> u32 {
        while p[i as usize] != i {
            p[i as usize] = p[p[i as usize] as usize];
            i = p[i as usize];
        }
        i
    }
    for b in (0..net.members()).filter(|&b| intact[b]) {
        let (a, c) = (find(&mut parent, net.from[b]), find(&mut parent, net.to[b]));
        parent[a.max(c) as usize] = a.min(c);
    }
    let components = (0..net.nodes() as u32)
        .filter(|&v| find(&mut parent, v) == v)
        .count();
    let mut duplicated: Vec<Value> = Vec::new();
    let mut per_node: HashMap<u32, usize> = HashMap::new();
    for &v in &split.copies {
        *per_node.entry(v).or_default() += 1;
    }
    let mut dup_nodes: Vec<(u32, usize)> = per_node.into_iter().filter(|&(_, n)| n > 1).collect();
    dup_nodes.sort_unstable();
    for (v, n) in dup_nodes {
        duplicated.push(json!({"node": net.node_ids[v as usize], "copies": n}));
    }
    let kept = |i: usize| !excluded[i];
    let result = json!({
        "schema": schema::tag(RUN),
        "run_id": run_id(&m.sha256),
        "experiment_id": m.experiment_id,
        "manifest_sha256": m.sha256,
        "lattice_sha256": m.spec.sha256,
        "solver": {"name": "samya.elastic.tracer_lattice", "version": crate::VERSION},
        "status": status,
        "invalid_reasons": reasons,
        "controls": {
            "crowding_pressure_N": m.pressure,
            "zero_crowding": m.pressure == 0.0,
            "fracture_enabled": m.fracture,
            "seed": m.seed,
            "nx": m.spec.nx,
            "ny": m.spec.ny,
            "spacing_m": m.spec.spacing,
            "supports": m.spec.supports.as_str(),
        },
        "equilibrium": {
            "state": solve_state,
            "newton_iterations": newton,
            "free_residual_inf_N": residual.filter(|r| r.is_finite()),
            "tolerance_N": s.tolerance.threshold(),
        },
        "broken_bonds": broken,
        "pruned_bonds": pruned_ids,
        "connected_components": components,
        "geometry": {
            "max_node_displacement_m": max_dev,
            "geometry_tolerance_m": m.geometry_tolerance,
            "within_tolerance": max_dev <= m.geometry_tolerance,
        },
        "duplicated_vertices": duplicated,
        "inverted_triangles": inverted,
        "inverted_triangle_rule": m.rule.as_str(),
        "recovery": {
            "rule": m.rule.as_str(),
            "applied": m.rule == InversionRule::ExcludeTracers && !inverted.is_empty(),
            "excluded_tracers": excluded.iter().filter(|&&e| e).count(),
            "excluded_mass": excluded_mass,
        },
        "mass": {
            "sample_count": m.count,
            "initial": initial_mass,
            "assigned": assigned_mass,
            "retained": assigned_mass - excluded_mass,
            "discarded_samples": discarded,
            "discarded_mass": discarded as f64 / m.count as f64,
            "invalid_weights": invalid_weights,
        },
        "tracers": {
            "id": tracers.iter().map(|t| t.id.as_str()).collect::<Vec<_>>(),
            "mass": tracers.iter().map(|t| t.mass).collect::<Vec<_>>(),
            "triangle": tracers.iter().map(|t| t.triangle).collect::<Vec<_>>(),
            "weights": tracers.iter().map(|t| t.weights).collect::<Vec<_>>(),
            "initial_m": tracers.iter().map(|t| t.initial).collect::<Vec<_>>(),
            "transformed_m": moved,
            "retained": (0..tracers.len()).map(kept).collect::<Vec<_>>(),
        },
        "assumptions": [
            "samples are drawn once from a seeded Gaussian and attached to model-coordinate triangles",
            "tracers keep their triangle and barycentric weights; positions are rebuilt from vertex copies",
            "a vertex is duplicated where bonds through it broke; the network solve keeps one position per node",
            "crowding is a static nodal load proportional to interpolated tracer mass, pointing away from the centre of mass",
        ],
    });
    Ok(seal(result))
}

/// `run_elastic_experiment`: `{manifest}` → sealed run.
pub fn run_documents(request: &Value) -> Result<Value> {
    let o = as_object(request, "")?;
    check_keys(o, &["manifest"], "")?;
    run(required(o, "manifest", "")?)
}

/// Gaussian kernel density of retained tracers on a grid; returns `(density, modes)`.
fn density(points: &[([f64; 2], f64)], bw: f64, bbox: [f64; 4], n: usize) -> (Vec<f64>, usize) {
    let [x0, y0, x1, y1] = bbox;
    let (dx, dy) = ((x1 - x0) / (n - 1) as f64, (y1 - y0) / (n - 1) as f64);
    let norm = 1.0 / (std::f64::consts::TAU * bw * bw);
    let mut d = vec![0.0; n * n];
    for (j, row) in d.chunks_mut(n).enumerate() {
        let gy = y0 + j as f64 * dy;
        for (i, cell) in row.iter_mut().enumerate() {
            let gx = x0 + i as f64 * dx;
            *cell = points
                .iter()
                .map(|(p, w)| {
                    let r2 = (p[0] - gx).powi(2) + (p[1] - gy).powi(2);
                    w * (-0.5 * r2 / (bw * bw)).exp()
                })
                .sum::<f64>()
                * norm;
        }
    }
    let peak = d.iter().copied().fold(0.0, f64::max);
    let mut modes = 0;
    for j in 1..n - 1 {
        for i in 1..n - 1 {
            let v = d[j * n + i];
            if v <= 1e-3 * peak {
                continue;
            }
            let is_max = (-1i64..=1).all(|a| {
                (-1i64..=1).all(|b| {
                    (a == 0 && b == 0)
                        || v > d[((j as i64 + a) as usize) * n + (i as i64 + b) as usize]
                })
            });
            if is_max {
                modes += 1;
            }
        }
    }
    (d, modes)
}

/// Most bandwidths one display may request. Each one costs tracers x grid^2 kernel evaluations (about 14 s for
/// 20,000 tracers on a 512 grid), so the list is capped to keep one request bounded.
pub const MAX_BANDWIDTHS: usize = 16;

/// `elastic_display`: re-estimate density of a saved run at several bandwidths. The run is verified against its
/// seal and never re-solved; the result keeps the run's ID and is labelled a display-sensitivity result.
pub fn display_documents(request: &Value) -> Result<Value> {
    let o = as_object(request, "")?;
    check_keys(o, &["run", "display"], "")?;
    let runv = required(o, "run", "")?;
    schema::check(runv, RUN, "/run")?;
    let (_, ok) = verify_seal(runv);
    if !ok {
        return Err(SamyaError::new(
            ErrorCode::ResultDigestMismatch,
            "/run/result_sha256",
            "the run does not match its seal; display only saved, unmodified runs",
        ));
    }
    let dp = "/display";
    let d = as_object(required(o, "display", "")?, dp)?;
    check_keys(d, &["bandwidths_m", "grid", "space", "include_density"], dp)?;
    let bws: Vec<f64> = as_array(required(d, "bandwidths_m", dp)?, &child(dp, "bandwidths_m"))?
        .iter()
        .enumerate()
        .map(|(i, v)| {
            let p = format!("{dp}/bandwidths_m/{i}");
            let x = finite_f64(v, &p)?;
            if x <= 0.0 {
                return Err(domain(p, "bandwidth must be positive"));
            }
            Ok(x)
        })
        .collect::<Result<_>>()?;
    if bws.is_empty() {
        return Err(domain(
            child(dp, "bandwidths_m"),
            "give at least one bandwidth",
        ));
    }
    if bws.len() > MAX_BANDWIDTHS {
        return Err(domain(
            child(dp, "bandwidths_m"),
            format!(
                "at most {MAX_BANDWIDTHS} bandwidths per display (each costs tracers x grid^2), found {}",
                bws.len()
            ),
        ));
    }
    let grid = match d.get("grid").map(Value::as_u64) {
        None => 64,
        Some(Some(n @ 8..=512)) => n as usize,
        Some(_) => {
            return Err(domain(
                child(dp, "grid"),
                "grid must be an integer from 8 to 512",
            ))
        }
    };
    let space = match d.get("space").map(Value::as_str) {
        None | Some(Some("transformed")) => "transformed_m",
        Some(Some("initial")) => "initial_m",
        _ => {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(dp, "space"),
                "space must be \"transformed\" or \"initial\"",
            ))
        }
    };
    let include = d
        .get("include_density")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let t = &runv["tracers"];
    let empty = Vec::new();
    let pts = t[space].as_array().unwrap_or(&empty);
    let masses = t["mass"].as_array().unwrap_or(&empty);
    let retained = t["retained"].as_array().unwrap_or(&empty);
    let points: Vec<([f64; 2], f64)> = pts
        .iter()
        .zip(masses)
        .zip(retained)
        .filter(|(_, r)| r.as_bool() == Some(true))
        .filter_map(|((p, w), _)| Some(([p.get(0)?.as_f64()?, p.get(1)?.as_f64()?], w.as_f64()?)))
        .collect();
    let pad = 3.0 * bws.iter().copied().fold(0.0, f64::max);
    let mut bbox = [
        f64::INFINITY,
        f64::INFINITY,
        f64::NEG_INFINITY,
        f64::NEG_INFINITY,
    ];
    for (p, _) in &points {
        bbox[0] = bbox[0].min(p[0]);
        bbox[1] = bbox[1].min(p[1]);
        bbox[2] = bbox[2].max(p[0]);
        bbox[3] = bbox[3].max(p[1]);
    }
    if points.is_empty() {
        bbox = [0.0, 0.0, 1.0, 1.0];
    }
    let bbox = [bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad];
    let estimates: Vec<Value> = bws
        .iter()
        .map(|&bw| {
            let (dens, modes) = density(&points, bw, bbox, grid);
            let mut e = json!({
                "bandwidth_m": bw,
                "modes": modes,
                "peak_density": dens.iter().copied().fold(0.0, f64::max),
            });
            if include {
                e["density"] = json!(dens);
            }
            e
        })
        .collect();
    let counts: Vec<u64> = estimates
        .iter()
        .filter_map(|e| e["modes"].as_u64())
        .collect();
    let varies = counts.windows(2).any(|w| w[0] != w[1]);
    let display = Value::Object(d.clone());
    Ok(seal(json!({
        "schema": schema::tag(DISPLAY),
        "result_kind": "display_sensitivity",
        "run_id": runv["run_id"],
        "run_result_sha256": runv["result_sha256"],
        "run_status": runv["status"],
        "display_sha256": digest(&display),
        "space": space.trim_end_matches("_m"),
        "grid": {"n": grid, "bbox_m": bbox},
        "tracers_used": points.len(),
        "estimates": estimates,
        "mode_count_varies": varies,
        "interpretation": "every estimate displays the same saved run; differences between bandwidths are display sensitivity, not additional evidence",
        "solver": {"name": "samya.elastic.gaussian_kde", "version": crate::VERSION},
    })))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn lattice_spec(nx: u64, ny: u64) -> Value {
        json!({
            "schema": "samya.lattice/1", "model_id": "L",
            "units": {"force": "N", "length": "m", "stiffness": "N/m"},
            "kind": "triangulated", "nx": nx, "ny": ny, "spacing_m": 1.0, "law": "spring",
            "stiffness": 100.0, "strength": {"min": 2.0, "max": 4.0, "seed": 3}, "supports": "perimeter",
        })
    }

    fn manifest(pressure: f64, fracture: bool) -> Value {
        json!({
            "schema": "samya.elastic-experiment/1", "experiment_id": "E1",
            "lattice": lattice_spec(9, 9),
            "samples": {"count": 400, "seed": 5, "mean_m": [4.0, 3.5], "std_m": [1.2, 1.0]},
            "crowding": {"pressure_N": pressure},
            "fracture": {"enabled": fracture, "protocol": "batch", "overload_rule": "strict"},
            "tolerance": {"absolute_N": 1e-9, "relative": 1e-9, "reference_force_N": 1.0},
            "geometry_tolerance_m": 1e-9,
            "inverted_triangle_rule": "invalidate",
        })
    }

    /// SAM-ELASTIC-AC01
    #[test]
    fn crack_vertex_duplication_conserves_two_tracers() {
        // Two triangles sharing the edge (1, 2); the bond along it breaks, so both shared vertices split.
        let spec = lattice::parse_spec(&json!({
            "schema": "samya.lattice/1", "model_id": "pair",
            "units": {"force": "N", "length": "m", "stiffness": "N/m"},
            "kind": "grid", "nx": 2, "ny": 2, "spacing_m": 1.0, "diagonals": 1, "law": "spring",
            "stiffness": 1.0, "supports": "none",
        }))
        .expect("valid");
        let mesh = lattice::build(&spec);
        assert_eq!(mesh.triangles.len(), 2);
        let tracers: Vec<Tracer> = [(0u32, [0.75, 0.25]), (1u32, [0.25, 0.75])]
            .iter()
            .enumerate()
            .map(|(i, &(t, q))| {
                let tri = mesh.triangles[t as usize];
                let w = barycentric(tri_points(&mesh.net.x0, tri), q).expect("non-degenerate");
                Tracer {
                    id: format!("t{i}"),
                    mass: 0.5,
                    triangle: t,
                    weights: w,
                    initial: q,
                }
            })
            .collect();
        let diag = mesh.edge_bond[&(0, 3)];
        let mut present = vec![true; mesh.net.members()];
        present[diag as usize] = false;
        let split = split_vertices(&mesh, &present);
        // Vertices 0 and 3 lie on the tear and gain a second copy; 1 and 2 do not.
        assert_eq!(split.copies.len(), 6);
        // Move the two sides apart: the lower-right triangle's copies shift by +x.
        let mut copy_x = copy_positions(&split, &mesh.net.x0);
        for &c in &split.corner[0] {
            copy_x[c as usize * 2] += 2.0;
        }
        let moved = reconstruct(&tracers, &split, &copy_x);
        assert_eq!(moved.len(), 2, "exactly two tracer IDs remain");
        let total: f64 = tracers.iter().map(|t| t.mass).sum();
        assert_eq!(total, 1.0);
        assert!((moved[0][0] - 2.75).abs() < 1e-12 && (moved[0][1] - 0.25).abs() < 1e-12);
        assert!((moved[1][0] - 0.25).abs() < 1e-12 && (moved[1][1] - 0.75).abs() < 1e-12);
        assert!(inverted_triangles(&split, &copy_x).is_empty());
    }

    /// SAM-ELASTIC-AC02
    #[test]
    fn zero_crowding_control_keeps_geometry_and_breaks_nothing() {
        let r = run(&manifest(0.0, true)).expect("runs");
        assert_eq!(r["status"], "valid");
        assert_eq!(r["broken_bonds"], json!([]));
        assert_eq!(r["controls"]["zero_crowding"], true);
        assert_eq!(r["geometry"]["within_tolerance"], true);
        assert_eq!(r["connected_components"], 1);
        let retained = r["mass"]["retained"].as_f64().unwrap_or(0.0);
        let discarded = r["mass"]["discarded_mass"].as_f64().unwrap_or(1.0);
        assert!((retained + discarded - 1.0).abs() < 1e-12);
        // Same manifest, same run ID and bytes.
        let again = run(&manifest(0.0, true)).expect("runs");
        assert_eq!(again["result_sha256"], r["result_sha256"]);
        // Crowding moves the mesh; the run ID changes with the manifest.
        let pushed = run(&manifest(0.5, false)).expect("runs");
        assert_ne!(pushed["run_id"], r["run_id"]);
        assert_eq!(pushed["geometry"]["within_tolerance"], false);
    }

    /// Review #20: sample points near the ends of binary64 lie outside the mesh. They are discarded like any
    /// other point outside it, with no integer overflow (0.1.0 panicked here in a debug build).
    #[test]
    fn samples_far_outside_the_mesh_are_discarded_without_overflow() {
        for (mean, std) in [
            ([1e308, 1e308], [1.0, 1.0]),
            ([-1e308, 4.0], [1.0, 1.0]),
            ([4.0, 3.5], [1e308, 1e308]),
            ([1.7e308, -1.7e308], [1e300, 1e300]),
        ] {
            let mut m = manifest(0.0, false);
            m["samples"] = json!({"count": 50, "seed": 5, "mean_m": mean, "std_m": std});
            let r = run(&m).expect("a valid manifest runs");
            assert_eq!(
                r["mass"]["discarded_mass"].as_f64(),
                Some(1.0),
                "{mean:?} {std:?}"
            );
        }
    }

    /// SAM-ELASTIC-AC03
    #[test]
    fn bandwidths_on_saved_samples_are_display_sensitivity_under_one_run_id() {
        let r = run(&manifest(0.5, true)).expect("runs");
        let narrow = display_documents(&json!({"run": r, "display": {"bandwidths_m": [0.2]}}))
            .expect("display");
        let wide = display_documents(
            &json!({"run": r, "display": {"bandwidths_m": [0.2, 0.8, 2.0], "grid": 48}}),
        )
        .expect("display");
        for d in [&narrow, &wide] {
            assert_eq!(d["run_id"], r["run_id"]);
            assert_eq!(d["result_kind"], "display_sensitivity");
        }
        assert_ne!(narrow["display_sha256"], wide["display_sha256"]);
        // A tampered run is refused rather than displayed.
        let mut bad = r.clone();
        bad["status"] = json!("valid_with_recovery");
        assert!(
            display_documents(&json!({"run": bad, "display": {"bandwidths_m": [0.5]}})).is_err()
        );
    }

    /// SAM-ELASTIC-AC04
    #[test]
    fn inverted_triangle_invalidates_or_applies_recorded_recovery() {
        // Two neighbouring interior nodes are made to trade places: the triangles between them turn over.
        let mut m = manifest(0.0, false);
        m["prescribed"] = json!([
            {"node": "n00004_00004", "displacement": [2.0, 0.0], "unit": "m"},
            {"node": "n00004_00005", "displacement": [-2.0, 0.0], "unit": "m"},
        ]);
        let r = run(&m).expect("runs");
        assert_eq!(r["status"], "invalid");
        assert!(r["inverted_triangles"]
            .as_array()
            .is_some_and(|a| !a.is_empty()));
        assert_eq!(r["recovery"]["applied"], false);
        m["inverted_triangle_rule"] = json!("exclude_tracers");
        let rec = run(&m).expect("runs");
        assert_eq!(rec["status"], "valid_with_recovery");
        assert_eq!(rec["recovery"]["applied"], true);
        assert_eq!(rec["recovery"]["rule"], "exclude_tracers");
        let excluded = rec["recovery"]["excluded_tracers"].as_u64().unwrap_or(0);
        assert!(excluded > 0);
        let retained = rec["mass"]["retained"].as_f64().unwrap_or(0.0);
        let assigned = rec["mass"]["assigned"].as_f64().unwrap_or(0.0);
        let em = rec["recovery"]["excluded_mass"].as_f64().unwrap_or(0.0);
        assert!((assigned - retained - em).abs() < 1e-12);
        assert_ne!(rec["run_id"], r["run_id"]);
    }
}
