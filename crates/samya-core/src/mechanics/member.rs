//! SAM-MEMBER: member laws, signed axial force, energy, force assembly, free residual and support reactions.
//!
//! Sign convention: axial force is positive in tension. For a member from node `i` to node `j` with unit
//! direction `u = (x_j - x_i) / d`, the member adds `T u` to the force on `i` and `-T u` to the force on `j`.
//! At every node the residual is `r = g + f_ext` (internal plus applied). At free nodes equilibrium needs
//! `r ≈ 0`; at a supported node the support supplies the reaction `R = -r`. The configuration is balanced when
//! `‖r_free‖∞ ≤ a + r_rel · F_ref`, with `a` (N), `r_rel` (dimensionless) and `F_ref > 0` (N) declared in the
//! scenario.
//!
//! This module evaluates a given configuration; it does not move nodes. The iterative equilibrium solve on
//! networks (`mechanics::equilibrium`) reuses this assembly.

use super::{check_quantity_unit, check_units, topology, MemberLaw, Topology, FORCE_UNIT};
use crate::canonical::{digest, seal};
use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{
    as_array, as_object, check_keys, check_sources, child, finite_f64, index, opt_str, req_str,
    required,
};
use crate::schema;
use serde_json::{json, Map, Value};
use std::collections::BTreeMap;

/// A node of a network model.
#[derive(Debug, Clone, PartialEq)]
pub struct Node {
    /// Stable node ID.
    pub id: String,
    /// Position in metres, one coordinate per dimension.
    pub position: Vec<f64>,
}

/// A two-node member of a network model.
#[derive(Debug, Clone, PartialEq)]
pub struct NetMember {
    /// Stable member ID.
    pub id: String,
    /// Constitutive law.
    pub law: MemberLaw,
    /// Start node ID.
    pub from: String,
    /// End node ID.
    pub to: String,
    /// Rest length `L > 0` in metres.
    pub rest_length: f64,
    /// Stiffness `k > 0` in N/m.
    pub stiffness: f64,
}

/// A validated network model.
#[derive(Debug, Clone, PartialEq)]
pub struct NetworkModel {
    /// Stable model ID.
    pub model_id: String,
    /// Spatial dimension (1, 2 or 3).
    pub dimension: usize,
    /// Nodes by ID.
    pub nodes: BTreeMap<String, Node>,
    /// Supported (fully fixed) node IDs.
    pub supports: Vec<String>,
    /// Members sorted by ID.
    pub members: Vec<NetMember>,
    /// Model digest.
    pub sha256: String,
}

/// Declared convergence tolerance.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Tolerance {
    /// Absolute part `a`, in N.
    pub absolute_n: f64,
    /// Relative part `r`, dimensionless.
    pub relative: f64,
    /// Reference force `F_ref > 0`, in N.
    pub reference_force_n: f64,
}

impl Tolerance {
    /// `a + r · F_ref`.
    pub fn threshold(&self) -> f64 {
        self.absolute_n + self.relative * self.reference_force_n
    }
}

/// A validated member-evaluation scenario.
#[derive(Debug, Clone, PartialEq)]
pub struct MemberScenario {
    /// Stable scenario ID.
    pub scenario_id: String,
    /// External loads by node ID (summed if a node is listed twice is rejected instead).
    pub loads: BTreeMap<String, Vec<f64>>,
    /// Convergence tolerance.
    pub tolerance: Tolerance,
    /// Scenario digest.
    pub sha256: String,
}

fn distance(a: &[f64], b: &[f64]) -> f64 {
    let d2 = a.iter().zip(b).map(|(x, y)| (y - x) * (y - x)).sum::<f64>();
    if d2.is_finite() && d2 >= f64::MIN_POSITIVE {
        d2.sqrt()
    } else {
        let diff: Vec<f64> = a.iter().zip(b).map(|(x, y)| y - x).collect();
        crate::mechanics::equilibrium::scaled_norm(&diff)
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

/// Parse a network model. Rejects coincident member endpoints before any force is computed.
pub fn parse_network(doc: &Value) -> Result<NetworkModel> {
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
            "member evaluation needs a network model (nodes and two-node members)",
        ));
    }
    check_sources(o, path)?;
    let dp = child(path, "dimension");
    let dimension = match required(o, "dimension", path)?.as_u64() {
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
    let mut nodes = BTreeMap::new();
    for (i, item) in as_array(required(o, "nodes", path)?, &np)?
        .iter()
        .enumerate()
    {
        let ip = index(&np, i);
        let no = as_object(item, &ip)?;
        check_keys(no, &["id", "position"], &ip)?;
        let id = req_str(no, "id", &ip)?.to_owned();
        let position = vector(
            required(no, "position", &ip)?,
            dimension,
            &child(&ip, "position"),
        )?;
        if nodes.contains_key(&id) {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&ip, "id"),
                format!("node `{id}` is listed twice"),
            ));
        }
        nodes.insert(id.clone(), Node { id, position });
    }

    let sp = child(path, "supports");
    let mut supports = Vec::new();
    if let Some(sv) = o.get("supports") {
        for (i, item) in as_array(sv, &sp)?.iter().enumerate() {
            let ip = index(&sp, i);
            let so = as_object(item, &ip)?;
            check_keys(so, &["node"], &ip)?;
            let node = req_str(so, "node", &ip)?.to_owned();
            if !nodes.contains_key(&node) {
                return Err(SamyaError::new(
                    ErrorCode::UnknownReference,
                    child(&ip, "node"),
                    format!("support at unknown node `{node}`"),
                ));
            }
            if supports.contains(&node) {
                return Err(SamyaError::new(
                    ErrorCode::DuplicateId,
                    child(&ip, "node"),
                    format!("node `{node}` is supported twice"),
                ));
            }
            supports.push(node);
        }
    }
    supports.sort();

    let mp = child(path, "members");
    let mut members: Vec<NetMember> = Vec::new();
    let mut coincident: Vec<String> = Vec::new();
    let mut ids = std::collections::BTreeSet::new();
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
        let id = req_str(mo, "id", &ip)?.to_owned();
        if !ids.insert(id.clone()) {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&ip, "id"),
                format!("member `{id}` is listed twice"),
            ));
        }
        let law = MemberLaw::parse(mo, &ip)?;
        let from = req_str(mo, "from", &ip)?.to_owned();
        let to = req_str(mo, "to", &ip)?.to_owned();
        for (key, n) in [("from", &from), ("to", &to)] {
            if !nodes.contains_key(n) {
                return Err(SamyaError::new(
                    ErrorCode::UnknownReference,
                    child(&ip, key),
                    format!("member `{id}` refers to unknown node `{n}`"),
                ));
            }
        }
        let rest_length = positive(
            required(mo, "rest_length", &ip)?,
            &child(&ip, "rest_length"),
        )?;
        let stiffness = positive(required(mo, "stiffness", &ip)?, &child(&ip, "stiffness"))?;
        if let Some(s) = mo.get("strength") {
            if !s.is_null() {
                positive(s, &child(&ip, "strength"))?;
            }
        }
        if from == to || distance(&nodes[&from].position, &nodes[&to].position) == 0.0 {
            coincident.push(id.clone());
        }
        members.push(NetMember {
            id,
            law,
            from,
            to,
            rest_length,
            stiffness,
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
    members.sort_by(|a, b| a.id.cmp(&b.id));
    Ok(NetworkModel {
        model_id,
        dimension,
        nodes,
        supports,
        members,
        sha256: digest(doc),
    })
}

/// Parse a load scenario for member evaluation.
pub fn parse_scenario(doc: &Value, model: &NetworkModel) -> Result<MemberScenario> {
    let path = "/scenario";
    schema::check(doc, schema::LOAD_SCENARIO, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema",
            "scenario_id",
            "model_sha256",
            "loads",
            "tolerance",
        ],
        path,
    )?;
    let scenario_id = req_str(o, "scenario_id", path)?.to_owned();
    check_pin(o, &model.sha256, path)?;
    let mut loads = BTreeMap::new();
    if let Some(lv) = o.get("loads") {
        let lp = child(path, "loads");
        for (i, item) in as_array(lv, &lp)?.iter().enumerate() {
            let ip = index(&lp, i);
            let lo = as_object(item, &ip)?;
            check_keys(lo, &["node", "force", "unit"], &ip)?;
            check_quantity_unit(lo, FORCE_UNIT, &ip)?;
            let node = req_str(lo, "node", &ip)?.to_owned();
            if !model.nodes.contains_key(&node) {
                return Err(SamyaError::new(
                    ErrorCode::UnknownReference,
                    child(&ip, "node"),
                    format!("load at unknown node `{node}`"),
                ));
            }
            let f = vector(
                required(lo, "force", &ip)?,
                model.dimension,
                &child(&ip, "force"),
            )?;
            if loads.insert(node.clone(), f).is_some() {
                return Err(SamyaError::new(
                    ErrorCode::DuplicateId,
                    child(&ip, "node"),
                    format!("node `{node}` is loaded twice; give one resultant load per node"),
                ));
            }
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
    Ok(MemberScenario {
        scenario_id,
        loads,
        tolerance,
        sha256: digest(doc),
    })
}

/// Reject a scenario whose `model_sha256` pin differs from the model.
pub fn check_pin(o: &Map<String, Value>, model_sha256: &str, path: &str) -> Result<()> {
    if let Some(pin) = opt_str(o, "model_sha256", path)? {
        if pin != model_sha256 {
            return Err(SamyaError::new(
                ErrorCode::ModelDigestMismatch,
                child(path, "model_sha256"),
                "the scenario pins a different model digest",
            )
            .with_details(json!({"pinned": pin, "actual": model_sha256})));
        }
    }
    Ok(())
}

/// Signed axial force (tension positive) of a law at extension `e`.
pub fn axial_force(law: MemberLaw, k: f64, e: f64) -> f64 {
    match law {
        MemberLaw::Cable => k * e.max(0.0),
        MemberLaw::Strut => k * e.min(0.0),
        MemberLaw::Spring => k * e,
    }
}

/// Stored elastic energy of a law at extension `e`.
pub fn energy(law: MemberLaw, k: f64, e: f64) -> f64 {
    let active = match law {
        MemberLaw::Cable => e.max(0.0),
        MemberLaw::Strut => e.min(0.0),
        MemberLaw::Spring => e,
    };
    0.5 * k * active * active
}

fn state(law: MemberLaw, e: f64) -> &'static str {
    match law {
        MemberLaw::Cable if e > 0.0 => "taut",
        MemberLaw::Cable => "slack",
        MemberLaw::Strut if e < 0.0 => "compressed",
        MemberLaw::Strut => "inactive",
        MemberLaw::Spring if e > 0.0 => "tension",
        MemberLaw::Spring if e < 0.0 => "compression",
        MemberLaw::Spring => "neutral",
    }
}

/// Evaluate member forces, energy, residuals and reactions. Returns the sealed `samya.member-report/1`.
pub fn evaluate(model: &NetworkModel, scenario: &MemberScenario) -> Result<Value> {
    let dim = model.dimension;
    let mut internal: BTreeMap<&str, Vec<f64>> = model
        .nodes
        .keys()
        .map(|k| (k.as_str(), vec![0.0; dim]))
        .collect();
    let mut members_out = Vec::with_capacity(model.members.len());
    let mut total_energy = 0.0;
    for m in &model.members {
        let xi = &model.nodes[&m.from].position;
        let xj = &model.nodes[&m.to].position;
        let d = distance(xi, xj);
        let e = d - m.rest_length;
        let t = axial_force(m.law, m.stiffness, e);
        let u_energy = energy(m.law, m.stiffness, e);
        if ![d, e, t, u_energy].iter().all(|v| v.is_finite()) {
            return Err(non_finite(&m.id));
        }
        total_energy += u_energy;
        for a in 0..dim {
            let u = (xj[a] - xi[a]) / d;
            if let Some(v) = internal.get_mut(m.from.as_str()) {
                v[a] += t * u;
            }
            if let Some(v) = internal.get_mut(m.to.as_str()) {
                v[a] -= t * u;
            }
        }
        members_out.push(json!({
            "id": m.id,
            "law": m.law.as_str(),
            "from": m.from,
            "to": m.to,
            "length_m": d,
            "extension_m": e,
            "signed_force_N": t,
            "energy_J": u_energy,
            "active": t != 0.0,
            "state": state(m.law, e),
        }));
    }
    let zero = vec![0.0; dim];
    let mut nodes_out = Vec::with_capacity(model.nodes.len());
    let mut free_inf: f64 = 0.0;
    let mut reaction_sum = vec![0.0; dim];
    let mut external_sum = vec![0.0; dim];
    for id in model.nodes.keys() {
        let g = &internal[id.as_str()];
        let f = scenario.loads.get(id).unwrap_or(&zero);
        let r: Vec<f64> = g.iter().zip(f).map(|(a, b)| a + b).collect();
        for a in 0..dim {
            external_sum[a] += f[a];
        }
        let supported = model.supports.binary_search(id).is_ok();
        let mut entry = json!({
            "id": id,
            "supported": supported,
            "internal_force_N": g,
            "external_force_N": f,
        });
        if supported {
            let reaction: Vec<f64> = r.iter().map(|x| -x).collect();
            for a in 0..dim {
                reaction_sum[a] += reaction[a];
            }
            entry["reaction_N"] = json!(reaction);
            entry["residual_N"] = Value::Null;
        } else {
            free_inf = r.iter().fold(free_inf, |acc, x| acc.max(x.abs()));
            entry["residual_N"] = json!(r);
            entry["reaction_N"] = Value::Null;
        }
        nodes_out.push(entry);
    }
    if !total_energy.is_finite()
        || !free_inf.is_finite()
        || !reaction_sum
            .iter()
            .chain(&external_sum)
            .all(|v| v.is_finite())
    {
        return Err(non_finite("total"));
    }
    let threshold = scenario.tolerance.threshold();
    let balanced = free_inf <= threshold;
    let input_sha256 = digest(&json!({"model": model.sha256, "scenario": scenario.sha256}));
    let mut out = Map::new();
    out.insert("schema".into(), json!(schema::tag(schema::MEMBER_REPORT)));
    out.insert(
        "status".into(),
        json!(if balanced { "balanced" } else { "unbalanced" }),
    );
    out.insert("dimension".into(), json!(dim));
    out.insert("members".into(), Value::Array(members_out));
    out.insert("nodes".into(), Value::Array(nodes_out));
    out.insert("free_residual_inf_N".into(), json!(free_inf));
    out.insert("total_energy_J".into(), json!(total_energy));
    out.insert("reaction_sum_N".into(), json!(reaction_sum));
    out.insert("external_sum_N".into(), json!(external_sum));
    out.insert(
        "tolerance".into(),
        json!({
            "absolute_N": scenario.tolerance.absolute_n,
            "relative": scenario.tolerance.relative,
            "reference_force_N": scenario.tolerance.reference_force_n,
            "threshold_N": threshold,
            "rule": "max_abs_free_residual <= absolute_N + relative * reference_force_N",
        }),
    );
    out.insert(
        "units".into(),
        json!({"force": "N", "length": "m", "energy": "J", "stiffness": "N/m"}),
    );
    out.insert(
        "assumptions".into(),
        json!([
            "linear elastic member laws; axial force positive in tension",
            "configuration evaluated as given: nodes are not moved",
            "supported nodes are fixed in every axis",
        ]),
    );
    out.insert("model_id".into(), json!(model.model_id));
    out.insert("scenario_id".into(), json!(scenario.scenario_id));
    out.insert(
        "solver".into(),
        json!({"name": "samya.member.evaluate", "version": crate::VERSION}),
    );
    out.insert("model_sha256".into(), json!(model.sha256));
    out.insert("scenario_sha256".into(), json!(scenario.sha256));
    out.insert("input_sha256".into(), json!(input_sha256));
    Ok(seal(Value::Object(out)))
}

fn non_finite(what: &str) -> SamyaError {
    SamyaError::new(
        ErrorCode::Domain,
        "/model",
        format!(
            "the values of `{what}` exceed the binary64 range (force, energy or length overflows)"
        ),
    )
}

/// Validate both documents and evaluate.
pub fn evaluate_documents(model: &Value, scenario: &Value) -> Result<Value> {
    let m = parse_network(model)?;
    let s = parse_scenario(scenario, &m)?;
    evaluate(&m, &s)
}

#[cfg(test)]
mod tests {
    use super::*;
    use proptest::prelude::*;

    const TOL: f64 = 1e-9;

    fn model(law: &str, x: f64) -> Value {
        json!({
            "schema": "samya.elastic-model/1",
            "model_id": "one-member",
            "units": {"force": "N", "length": "m"},
            "topology": "network",
            "dimension": 1,
            "nodes": [{"id": "S", "position": [0.0]}, {"id": "N", "position": [x]}],
            "supports": [{"node": "S"}],
            "members": [{"id": "m", "law": law, "from": "S", "to": "N", "rest_length": 2.0, "stiffness": 100.0}],
        })
    }

    fn scenario(load: Option<f64>) -> Value {
        let mut s = json!({
            "schema": "samya.load-scenario/1",
            "scenario_id": "s",
            "tolerance": {"absolute_N": 1e-9, "relative": 1e-12, "reference_force_N": 10.0},
        });
        if let Some(f) = load {
            s["loads"] = json!([{"node": "N", "force": [f], "unit": "N"}]);
        }
        s
    }

    fn f(v: &Value) -> f64 {
        v.as_f64().unwrap()
    }

    /// SAM-MEMBER-AC01

    #[test]
    fn ac01_cable_at_two_point_one() {
        let r = evaluate_documents(&model("cable", 2.1), &scenario(None)).unwrap();
        assert!((f(&r["members"][0]["signed_force_N"]) - 10.0).abs() < TOL);
        assert!((f(&r["members"][0]["energy_J"]) - 0.5).abs() < TOL);
    }

    /// SAM-MEMBER-AC02

    #[test]
    fn ac02_cable_slack_strut_compressed() {
        let c = evaluate_documents(&model("cable", 1.9), &scenario(None)).unwrap();
        assert_eq!(f(&c["members"][0]["signed_force_N"]), 0.0);
        assert_eq!(c["members"][0]["state"], "slack");
        let s = evaluate_documents(&model("strut", 1.9), &scenario(None)).unwrap();
        assert!((f(&s["members"][0]["signed_force_N"]) + 10.0).abs() < TOL);
    }

    /// SAM-MEMBER-AC03

    #[test]
    fn ac03_coincident_nodes_named() {
        let mut m = model("cable", 0.0);
        m["members"] = json!([
            {"id": "z", "from": "S", "to": "N", "rest_length": 2.0, "stiffness": 100.0},
            {"id": "a", "from": "N", "to": "S", "rest_length": 2.0, "stiffness": 100.0}
        ]);
        let e = parse_network(&m).unwrap_err();
        assert_eq!(e.code, ErrorCode::CoincidentNodes);
        assert_eq!(e.details["members"], json!(["a", "z"]));
    }

    /// SAM-MEMBER-AC04

    #[test]
    fn ac04_free_residual_zero_support_reaction_minus_ten() {
        let r = evaluate_documents(&model("cable", 2.1), &scenario(Some(10.0))).unwrap();
        assert_eq!(r["status"], "balanced");
        let n = r["nodes"].as_array().unwrap();
        let free = n.iter().find(|x| x["id"] == "N").unwrap();
        let sup = n.iter().find(|x| x["id"] == "S").unwrap();
        assert!(f(&free["residual_N"][0]).abs() < TOL);
        assert!((f(&sup["reaction_N"][0]) + 10.0).abs() < TOL);
        assert!((f(&free["internal_force_N"][0]) + 10.0).abs() < TOL);
        assert!((f(&sup["internal_force_N"][0]) - 10.0).abs() < TOL);
        let unloaded = evaluate_documents(&model("cable", 2.1), &scenario(None)).unwrap();
        assert_eq!(unloaded["status"], "unbalanced");
    }

    #[test]
    fn units_are_required_and_si() {
        let mut m = model("cable", 2.1);
        m.as_object_mut().unwrap().remove("units");
        assert_eq!(parse_network(&m).unwrap_err().code, ErrorCode::Units);
        let mut m = model("cable", 2.1);
        m["units"]["force"] = json!("kN");
        assert_eq!(parse_network(&m).unwrap_err().code, ErrorCode::Units);
        let mut s = scenario(Some(10.0));
        s["loads"][0]["unit"] = json!("kN");
        let e = evaluate_documents(&model("cable", 2.1), &s).unwrap_err();
        assert_eq!(e.code, ErrorCode::Units);
    }

    fn tri_network(shift: [f64; 2], reverse: bool) -> Value {
        let p = |x: f64, y: f64| json!([x + shift[0], y + shift[1]]);
        let (a, b) = if reverse { ("B", "A") } else { ("A", "B") };
        json!({
            "schema": "samya.elastic-model/1",
            "model_id": "tri",
            "units": {"force": "N", "length": "m"},
            "topology": "network",
            "dimension": 2,
            "nodes": [{"id": "A", "position": p(0.0, 0.0)}, {"id": "B", "position": p(3.0, 0.0)},
                      {"id": "C", "position": p(1.0, 2.0)}],
            "supports": [{"node": "A"}],
            "members": [
                {"id": "ab", "law": "cable", "from": a, "to": b, "rest_length": 2.5, "stiffness": 40.0},
                {"id": "bc", "law": "strut", "from": "B", "to": "C", "rest_length": 3.5, "stiffness": 25.0},
                {"id": "ca", "law": "spring", "from": "C", "to": "A", "rest_length": 2.0, "stiffness": 10.0}
            ],
        })
    }

    fn node_forces(r: &Value) -> Vec<(String, Vec<f64>)> {
        r["nodes"]
            .as_array()
            .unwrap()
            .iter()
            .map(|n| {
                let v = n["internal_force_N"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .map(|x| x.as_f64().unwrap())
                    .collect();
                (n["id"].as_str().unwrap().to_owned(), v)
            })
            .collect()
    }

    proptest! {
        #[test]
        fn translation_and_endpoint_reversal_invariance(dx in -1e3f64..1e3, dy in -1e3f64..1e3, rev: bool) {
            let base = evaluate_documents(&tri_network([0.0, 0.0], false), &scenario(None)).unwrap();
            let moved = evaluate_documents(&tri_network([dx, dy], rev), &scenario(None)).unwrap();
            for ((ia, fa), (ib, fb)) in node_forces(&base).iter().zip(node_forces(&moved).iter()) {
                prop_assert_eq!(ia, ib);
                for (x, y) in fa.iter().zip(fb) {
                    prop_assert!((x - y).abs() < 1e-6, "{} vs {}", x, y);
                }
            }
            prop_assert!((f(&base["total_energy_J"]) - f(&moved["total_energy_J"])).abs() < 1e-6);
            // Internal forces of a free body sum to zero.
            let sum: f64 = node_forces(&moved).iter().map(|(_, v)| v[0]).sum();
            prop_assert!(sum.abs() < 1e-6);
        }

        #[test]
        fn law_signs(k in 0.1f64..1e4, e in -10.0f64..10.0) {
            prop_assert!(axial_force(MemberLaw::Cable, k, e) >= 0.0);
            prop_assert!(axial_force(MemberLaw::Strut, k, e) <= 0.0);
            let spring = axial_force(MemberLaw::Spring, k, e);
            prop_assert!((spring - (axial_force(MemberLaw::Cable, k, e) + axial_force(MemberLaw::Strut, k, e))).abs() < 1e-9 * k.max(1.0));
            prop_assert!(energy(MemberLaw::Spring, k, e) >= energy(MemberLaw::Cable, k, e));
        }
    }
}
