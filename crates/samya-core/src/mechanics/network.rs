//! General pin-jointed networks in compact (index) form, and the scenarios that load them.
//!
//! The document is the Stage A `samya.elastic-model/1` network topology: nodes with 1-3 coordinates, fully
//! fixed supports, and two-node members with a law, rest length, stiffness and an optional strength. This
//! reader keeps everything in flat arrays indexed by sorted node and member order, so a large model is read
//! once and solved without string lookups. Validation follows the Stage A reader: SI units only, unique IDs,
//! known references, positive rest length and stiffness, and members whose endpoints coincide are rejected
//! before any force is computed.
//!
//! The scenario (`samya.load-scenario/1`) carries nodal loads, prescribed displacements (the node is held at
//! its model position plus the displacement), the convergence rule `‖r_free‖∞ ≤ a + r·F_ref`, solver limits,
//! and, for fracture, the rupture protocol, overload rule, threshold band and solve budget.

use super::fracture::{OverloadRule, Protocol, Record};
use super::member::{check_pin, Tolerance};
use super::{check_quantity_unit, check_units, topology, MemberLaw, Topology};
use super::{FORCE_UNIT, LENGTH_UNIT};
use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{
    as_array, as_object, check_keys, check_sources, child, finite_f64, index, nonneg_int, req_str,
    required,
};
use crate::schema;
use serde_json::{json, Map, Value};
use std::collections::HashMap;

/// A network model in index form. Nodes and members are sorted by ID.
#[derive(Debug, Clone, PartialEq)]
pub struct Net {
    /// Stable model ID.
    pub model_id: String,
    /// Model digest (of the document, or of the lattice specification it was generated from).
    pub sha256: String,
    /// Spatial dimension (1, 2 or 3).
    pub dim: usize,
    /// Node IDs, sorted.
    pub node_ids: Vec<String>,
    /// Model positions, `dim` per node (m).
    pub x0: Vec<f64>,
    /// Fully fixed nodes.
    pub supported: Vec<bool>,
    /// Member IDs, sorted.
    pub member_ids: Vec<String>,
    /// Start node index per member.
    pub from: Vec<u32>,
    /// End node index per member.
    pub to: Vec<u32>,
    /// Law per member.
    pub law: Vec<MemberLaw>,
    /// Rest length per member (m).
    pub rest: Vec<f64>,
    /// Stiffness per member (N/m).
    pub k: Vec<f64>,
    /// Tensile strength (cables, springs) or compressive strength magnitude (struts), N; `None` never breaks.
    pub strength: Vec<Option<f64>>,
}

impl Net {
    /// Number of nodes.
    pub fn nodes(&self) -> usize {
        self.node_ids.len()
    }
    /// Number of members.
    pub fn members(&self) -> usize {
        self.member_ids.len()
    }
    /// Model position of node `i`.
    pub fn pos(&self, i: usize) -> &[f64] {
        &self.x0[i * self.dim..(i + 1) * self.dim]
    }
    /// A characteristic length: the larger of the bounding-box diagonal and the longest rest length.
    pub fn scale(&self) -> f64 {
        let mut diag = 0.0f64;
        for a in 0..self.dim {
            let (mut lo, mut hi) = (f64::INFINITY, f64::NEG_INFINITY);
            for i in 0..self.nodes() {
                lo = lo.min(self.x0[i * self.dim + a]);
                hi = hi.max(self.x0[i * self.dim + a]);
            }
            if hi >= lo {
                diag += (hi - lo) * (hi - lo);
            }
        }
        diag.sqrt()
            .max(self.rest.iter().copied().fold(0.0, f64::max))
            .max(f64::MIN_POSITIVE)
    }
}

fn positive(v: &Value, path: &str) -> Result<f64> {
    let x = finite_f64(v, path)?;
    if x < 0.0 {
        return Err(SamyaError::new(
            ErrorCode::NegativeQuantity,
            path,
            format!("must be positive, found {x}"),
        ));
    }
    if x == 0.0 {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            path,
            "must be positive, found 0",
        ));
    }
    Ok(x)
}

fn vector(v: &Value, dim: usize, path: &str) -> Result<Vec<f64>> {
    let arr = as_array(v, path)?;
    if arr.len() != dim {
        return Err(SamyaError::new(
            ErrorCode::Field,
            path,
            format!("expected {dim} coordinates, found {}", arr.len()),
        ));
    }
    arr.iter()
        .enumerate()
        .map(|(i, x)| finite_f64(x, &index(path, i)))
        .collect()
}

/// Read a network model document. `topology` must be `network`.
pub fn parse_net(doc: &Value) -> Result<Net> {
    let path = "/model";
    schema::check(doc, schema::ELASTIC_MODEL, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema",
            "model_id",
            "units",
            "topology",
            "dimension",
            "nodes",
            "supports",
            "members",
            "sources",
        ],
        path,
    )?;
    let model_id = req_str(o, "model_id", path)?.to_owned();
    check_units(o, path)?;
    if topology(o, path)? != Topology::Network {
        return Err(SamyaError::new(
            ErrorCode::UnsupportedFeature,
            child(path, "topology"),
            "this operation needs a network model (nodes and two-node members)",
        ));
    }
    check_sources(o, path)?;
    let dp = child(path, "dimension");
    let dim = match required(o, "dimension", path)?.as_u64() {
        Some(d @ 1..=3) => d as usize,
        _ => {
            return Err(SamyaError::new(
                ErrorCode::Domain,
                dp,
                "dimension must be 1, 2 or 3",
            ))
        }
    };

    let np = child(path, "nodes");
    let mut raw_nodes: Vec<(&str, Vec<f64>)> = Vec::new();
    let mut node_seen: HashMap<&str, ()> = HashMap::new();
    for (i, item) in as_array(required(o, "nodes", path)?, &np)?
        .iter()
        .enumerate()
    {
        let ip = index(&np, i);
        let no = as_object(item, &ip)?;
        check_keys(no, &["id", "position"], &ip)?;
        let id = req_str(no, "id", &ip)?;
        let position = vector(required(no, "position", &ip)?, dim, &child(&ip, "position"))?;
        if node_seen.insert(id, ()).is_some() {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&ip, "id"),
                format!("node `{id}` is listed twice"),
            ));
        }
        raw_nodes.push((id, position));
    }
    raw_nodes.sort_unstable_by(|a, b| a.0.cmp(b.0));
    let node_index: HashMap<&str, u32> = raw_nodes
        .iter()
        .enumerate()
        .map(|(i, (id, _))| (*id, i as u32))
        .collect();
    let mut x0 = Vec::with_capacity(raw_nodes.len() * dim);
    for (_, p) in &raw_nodes {
        x0.extend_from_slice(p);
    }
    let node_ids: Vec<String> = raw_nodes.iter().map(|(id, _)| (*id).to_owned()).collect();

    let sp = child(path, "supports");
    let mut supported = vec![false; node_ids.len()];
    if let Some(sv) = o.get("supports") {
        for (i, item) in as_array(sv, &sp)?.iter().enumerate() {
            let ip = index(&sp, i);
            let so = as_object(item, &ip)?;
            check_keys(so, &["node"], &ip)?;
            let node = req_str(so, "node", &ip)?;
            let Some(&ni) = node_index.get(node) else {
                return Err(SamyaError::new(
                    ErrorCode::UnknownReference,
                    child(&ip, "node"),
                    format!("support at unknown node `{node}`"),
                ));
            };
            if supported[ni as usize] {
                return Err(SamyaError::new(
                    ErrorCode::DuplicateId,
                    child(&ip, "node"),
                    format!("node `{node}` is supported twice"),
                ));
            }
            supported[ni as usize] = true;
        }
    }

    let mp = child(path, "members");
    struct Raw<'a> {
        id: &'a str,
        law: MemberLaw,
        from: u32,
        to: u32,
        rest: f64,
        k: f64,
        strength: Option<f64>,
    }
    let mut raw: Vec<Raw<'_>> = Vec::new();
    let mut member_seen: HashMap<&str, ()> = HashMap::new();
    let mut coincident: Vec<String> = Vec::new();
    for (i, item) in as_array(required(o, "members", path)?, &mp)?
        .iter()
        .enumerate()
    {
        let ip = index(&mp, i);
        let mo = as_object(item, &ip)?;
        check_keys(
            mo,
            &[
                "id",
                "law",
                "from",
                "to",
                "rest_length",
                "stiffness",
                "strength",
            ],
            &ip,
        )?;
        let id = req_str(mo, "id", &ip)?;
        if member_seen.insert(id, ()).is_some() {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&ip, "id"),
                format!("member `{id}` is listed twice"),
            ));
        }
        let law = MemberLaw::parse(mo, &ip)?;
        let mut ends = [0u32; 2];
        for (slot, key) in ["from", "to"].iter().enumerate() {
            let n = req_str(mo, key, &ip)?;
            ends[slot] = *node_index.get(n).ok_or_else(|| {
                SamyaError::new(
                    ErrorCode::UnknownReference,
                    child(&ip, key),
                    format!("member `{id}` refers to unknown node `{n}`"),
                )
            })?;
        }
        let rest = positive(
            required(mo, "rest_length", &ip)?,
            &child(&ip, "rest_length"),
        )?;
        let k = positive(required(mo, "stiffness", &ip)?, &child(&ip, "stiffness"))?;
        let strength = match mo.get("strength") {
            None | Some(Value::Null) => None,
            Some(s) => Some(positive(s, &child(&ip, "strength"))?),
        };
        let (a, b) = (ends[0] as usize, ends[1] as usize);
        let same = (0..dim).all(|c| x0[a * dim + c] == x0[b * dim + c]);
        if a == b || same {
            coincident.push(id.to_owned());
        }
        raw.push(Raw {
            id,
            law,
            from: ends[0],
            to: ends[1],
            rest,
            k,
            strength,
        });
    }
    if !coincident.is_empty() {
        coincident.sort();
        return Err(SamyaError::new(
            ErrorCode::CoincidentNodes,
            mp,
            format!(
                "member(s) {} join nodes at the same position; their direction is undefined",
                coincident.join(", ")
            ),
        )
        .with_details(json!({"members": coincident})));
    }
    raw.sort_unstable_by(|a, b| a.id.cmp(b.id));
    Ok(Net {
        model_id,
        sha256: crate::canon::digest(doc),
        dim,
        node_ids,
        x0,
        supported,
        member_ids: raw.iter().map(|m| m.id.to_owned()).collect(),
        from: raw.iter().map(|m| m.from).collect(),
        to: raw.iter().map(|m| m.to).collect(),
        law: raw.iter().map(|m| m.law).collect(),
        rest: raw.iter().map(|m| m.rest).collect(),
        k: raw.iter().map(|m| m.k).collect(),
        strength: raw.iter().map(|m| m.strength).collect(),
    })
}

/// Solver limits.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SolverLimits {
    /// Newton iterations per equilibrium solve.
    pub max_iterations: u64,
    /// Conjugate-gradient iterations per Newton step.
    pub max_linear_iterations: u64,
}

impl Default for SolverLimits {
    fn default() -> Self {
        SolverLimits {
            max_iterations: 200,
            max_linear_iterations: 20_000,
        }
    }
}

/// Fracture settings of a network scenario.
#[derive(Debug, Clone, PartialEq)]
pub struct NetFracture {
    /// Rupture protocol.
    pub protocol: Protocol,
    /// Threshold convention.
    pub overload_rule: OverloadRule,
    /// Round record detail.
    pub record: Record,
    /// Equilibrium solves allowed (one per round).
    pub max_equilibrium_solves: Option<u64>,
    /// Force band (N) within which a member is treated as exactly at its strength.
    pub band_n: f64,
}

/// A validated network scenario.
#[derive(Debug, Clone, PartialEq)]
pub struct NetScenario {
    /// Stable scenario ID.
    pub scenario_id: String,
    /// Scenario digest.
    pub sha256: String,
    /// Load per node, `dim` per node (N).
    pub loads: Vec<f64>,
    /// Prescribed displacement per node, when the node is held by the scenario.
    pub prescribed: Vec<Option<Vec<f64>>>,
    /// Convergence rule.
    pub tolerance: Tolerance,
    /// Solver limits.
    pub limits: SolverLimits,
    /// Fracture settings (fracture requests only).
    pub fracture: Option<NetFracture>,
}

impl NetScenario {
    /// Constrained nodes: supports and prescribed nodes.
    pub fn constrained(&self, net: &Net) -> Vec<bool> {
        (0..net.nodes())
            .map(|i| net.supported[i] || self.prescribed[i].is_some())
            .collect()
    }
    /// Target position of every node: model position, plus the prescribed displacement where given.
    pub fn targets(&self, net: &Net) -> Vec<f64> {
        let mut x = net.x0.clone();
        for (i, p) in self.prescribed.iter().enumerate() {
            if let Some(u) = p {
                for a in 0..net.dim {
                    x[i * net.dim + a] += u[a];
                }
            }
        }
        x
    }
}

fn node_ref(net_index: &HashMap<&str, u32>, o: &Map<String, Value>, ip: &str) -> Result<u32> {
    let node = req_str(o, "node", ip)?;
    net_index.get(node).copied().ok_or_else(|| {
        SamyaError::new(
            ErrorCode::UnknownReference,
            child(ip, "node"),
            format!("unknown node `{node}`"),
        )
    })
}

/// Read a network scenario. `fracture` admits (and requires knowledge of) the fracture fields.
pub fn parse_net_scenario(doc: &Value, net: &Net, fracture: bool) -> Result<NetScenario> {
    let path = "/scenario";
    schema::check(doc, schema::LOAD_SCENARIO, path)?;
    let o = as_object(doc, path)?;
    let mut keys = vec![
        "schema",
        "scenario_id",
        "model_sha256",
        "loads",
        "prescribed",
        "tolerance",
        "solver",
    ];
    if fracture {
        keys.extend([
            "protocol",
            "overload_rule",
            "budget",
            "record",
            "threshold_band_N",
        ]);
    }
    check_keys(o, &keys, path)?;
    let scenario_id = req_str(o, "scenario_id", path)?.to_owned();
    check_pin(o, &net.sha256, path)?;
    let index_of: HashMap<&str, u32> = net
        .node_ids
        .iter()
        .enumerate()
        .map(|(i, id)| (id.as_str(), i as u32))
        .collect();
    let dim = net.dim;
    let mut loads = vec![0.0; net.nodes() * dim];
    let mut loaded = vec![false; net.nodes()];
    if let Some(lv) = o.get("loads") {
        let lp = child(path, "loads");
        for (i, item) in as_array(lv, &lp)?.iter().enumerate() {
            let ip = index(&lp, i);
            let lo = as_object(item, &ip)?;
            check_keys(lo, &["node", "force", "unit"], &ip)?;
            check_quantity_unit(lo, FORCE_UNIT, &ip)?;
            let ni = node_ref(&index_of, lo, &ip)? as usize;
            let f = vector(required(lo, "force", &ip)?, dim, &child(&ip, "force"))?;
            if loaded[ni] {
                return Err(SamyaError::new(
                    ErrorCode::DuplicateId,
                    child(&ip, "node"),
                    format!(
                        "node `{}` is loaded twice; give one resultant load per node",
                        net.node_ids[ni]
                    ),
                ));
            }
            loaded[ni] = true;
            loads[ni * dim..(ni + 1) * dim].copy_from_slice(&f);
        }
    }
    let mut prescribed: Vec<Option<Vec<f64>>> = vec![None; net.nodes()];
    if let Some(pv) = o.get("prescribed") {
        let pp = child(path, "prescribed");
        for (i, item) in as_array(pv, &pp)?.iter().enumerate() {
            let ip = index(&pp, i);
            let po = as_object(item, &ip)?;
            check_keys(po, &["node", "displacement", "unit"], &ip)?;
            check_quantity_unit(po, LENGTH_UNIT, &ip)?;
            let ni = node_ref(&index_of, po, &ip)? as usize;
            let u = vector(
                required(po, "displacement", &ip)?,
                dim,
                &child(&ip, "displacement"),
            )?;
            if prescribed[ni].is_some() {
                return Err(SamyaError::new(
                    ErrorCode::DuplicateId,
                    child(&ip, "node"),
                    format!("node `{}` is prescribed twice", net.node_ids[ni]),
                ));
            }
            prescribed[ni] = Some(u);
        }
    }
    let tp = child(path, "tolerance");
    let to = as_object(required(o, "tolerance", path)?, &tp)?;
    check_keys(to, &["absolute_N", "relative", "reference_force_N"], &tp)?;
    let nonneg = |key: &str| -> Result<f64> {
        let p = child(&tp, key);
        let x = finite_f64(required(to, key, &tp)?, &p)?;
        if x < 0.0 {
            return Err(SamyaError::new(
                ErrorCode::NegativeQuantity,
                p,
                "must be nonnegative",
            ));
        }
        Ok(x)
    };
    let tolerance = Tolerance {
        absolute_n: nonneg("absolute_N")?,
        relative: nonneg("relative")?,
        reference_force_n: positive(
            required(to, "reference_force_N", &tp)?,
            &child(&tp, "reference_force_N"),
        )?,
    };
    if tolerance.threshold() <= 0.0 {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            tp,
            "absolute_N + relative * reference_force_N must be positive for a floating-point solve",
        ));
    }
    let mut limits = SolverLimits::default();
    if let Some(sv) = o.get("solver") {
        let sp = child(path, "solver");
        let so = as_object(sv, &sp)?;
        check_keys(
            so,
            &["method", "max_iterations", "max_linear_iterations"],
            &sp,
        )?;
        if let Some(m) = so.get("method") {
            if m.as_str() != Some("newton_cg") {
                return Err(SamyaError::new(
                    ErrorCode::UnsupportedFeature,
                    child(&sp, "method"),
                    "the network solver method is \"newton_cg\"",
                ));
            }
        }
        for (key, slot) in [
            ("max_iterations", &mut limits.max_iterations),
            ("max_linear_iterations", &mut limits.max_linear_iterations),
        ] {
            if let Some(v) = so.get(key) {
                let p = child(&sp, key);
                let n = nonneg_int(v, &p)?;
                if n == 0 {
                    return Err(SamyaError::new(
                        ErrorCode::Domain,
                        p,
                        "must allow at least one iteration",
                    ));
                }
                *slot = n;
            }
        }
    }
    let fracture = if fracture {
        let protocol = match o.get("protocol").and_then(Value::as_str) {
            None if o.get("protocol").is_none() => Protocol::Batch,
            Some("batch") => Protocol::Batch,
            Some("sequential_largest_overload") => Protocol::SequentialLargestOverload,
            _ => {
                return Err(SamyaError::new(
                    ErrorCode::Field,
                    child(path, "protocol"),
                    "protocol must be \"batch\" or \"sequential_largest_overload\"",
                ))
            }
        };
        let overload_rule = match o.get("overload_rule").and_then(Value::as_str) {
            None if o.get("overload_rule").is_none() => OverloadRule::Strict,
            Some("strict") => OverloadRule::Strict,
            Some("inclusive") => OverloadRule::Inclusive,
            _ => {
                return Err(SamyaError::new(
                    ErrorCode::Field,
                    child(path, "overload_rule"),
                    "overload_rule must be \"strict\" or \"inclusive\"",
                ))
            }
        };
        let record = match o.get("record").and_then(Value::as_str) {
            None if o.get("record").is_none() => Record::Full,
            Some("full") => Record::Full,
            Some("summary") => Record::Summary,
            Some("events") => Record::Events,
            _ => {
                return Err(SamyaError::new(
                    ErrorCode::Field,
                    child(path, "record"),
                    "record must be \"full\", \"summary\" or \"events\"",
                ))
            }
        };
        let max_equilibrium_solves = match o.get("budget") {
            None | Some(Value::Null) => None,
            Some(b) => {
                let bp = child(path, "budget");
                let bo = as_object(b, &bp)?;
                check_keys(bo, &["max_equilibrium_solves"], &bp)?;
                let mp = child(&bp, "max_equilibrium_solves");
                let n = nonneg_int(required(bo, "max_equilibrium_solves", &bp)?, &mp)?;
                if n == 0 {
                    return Err(SamyaError::new(
                        ErrorCode::Domain,
                        mp,
                        "the budget must allow at least one equilibrium solve",
                    ));
                }
                Some(n)
            }
        };
        let band_n = match o.get("threshold_band_N") {
            None | Some(Value::Null) => tolerance.threshold(),
            Some(v) => {
                let p = child(path, "threshold_band_N");
                let x = finite_f64(v, &p)?;
                if x < 0.0 {
                    return Err(SamyaError::new(
                        ErrorCode::NegativeQuantity,
                        p,
                        "must be nonnegative",
                    ));
                }
                x
            }
        };
        Some(NetFracture {
            protocol,
            overload_rule,
            record,
            max_equilibrium_solves,
            band_n,
        })
    } else {
        None
    };
    Ok(NetScenario {
        scenario_id,
        sha256: crate::canon::digest(doc),
        loads,
        prescribed,
        tolerance,
        limits,
        fracture,
    })
}
