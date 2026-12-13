//! Documents for network solves: `samya.equilibrium-result/1` and `samya.network-fracture-result/1`.
//!
//! Large per-node and per-member data are written column by column (one array per quantity, in sorted ID
//! order), straight into canonical JSON, and sealed once.
//!
//! The network fracture cascade follows the Stage A protocol on the iterative solver: freeze the present
//! members, solve equilibrium (warm-started from the previous round), and only when equilibrium was
//! established (`converged` or `underdetermined`), measure every member against that one state, persist the
//! round, then remove members by the protocol. A solve that stops on its budget or stalls ends the run as
//! `resource_limited` with no fracture asserted from the unsolved state; a load that no longer has a load path
//! ends it as `no_load_path`.
//!
//! Strength is the limit on the member's working force: tension for cables, compression magnitude for struts,
//! and the absolute force for springs. Because forces are floating point, a member whose working force is
//! within the declared band of its strength is at threshold: it survives under the strict rule and breaks
//! under the inclusive rule, and the round marks it `at_threshold`. Sequential removal takes the largest
//! overload, treating overloads within the band as tied, and breaks ties by the smallest ID.

use super::equilibrium::{self, MemberEval, Outcome, Problem, Status};
use super::fracture::{OverloadRule, Protocol, Record};
use super::network::{parse_net, parse_net_scenario, Net, NetFracture, NetScenario};
use super::{MemberLaw, EQUILIBRIUM_RESULT, NETWORK_FRACTURE_RESULT};
use crate::canon::{self, f64_array, seal_fields, str_array, vec_rows};
use crate::error::Result;
use crate::schema;
use serde_json::{json, Value};
use std::collections::BTreeMap;

type Fields = BTreeMap<String, Vec<u8>>;

fn put(f: &mut Fields, k: &str, v: Vec<u8>) {
    f.insert(k.to_owned(), v);
}

fn putv(f: &mut Fields, k: &str, v: &Value) {
    f.insert(k.to_owned(), canon::bytes(v));
}

fn ids<'a>(net: &'a Net, nodes: impl Iterator<Item = u32> + 'a) -> Vec<&'a str> {
    nodes
        .map(move |i| net.node_ids[i as usize].as_str())
        .collect()
}

/// State word of a member at force `t` with a zero band.
pub fn member_state(law: MemberLaw, t: f64, band: f64) -> &'static str {
    match law {
        MemberLaw::Cable if t > band => "taut",
        MemberLaw::Cable => "slack",
        MemberLaw::Strut if t < -band => "compressed",
        MemberLaw::Strut => "inactive",
        MemberLaw::Spring if t > band => "tension",
        MemberLaw::Spring if t < -band => "compression",
        MemberLaw::Spring => "neutral",
    }
}

/// Whether the member's law is engaged: a taut cable, a compressed strut, or any spring.
pub fn engaged(law: MemberLaw, t: f64, band: f64) -> bool {
    match law {
        MemberLaw::Cable => t > band,
        MemberLaw::Strut => t < -band,
        MemberLaw::Spring => true,
    }
}

fn tolerance_value(s: &NetScenario) -> Value {
    json!({
        "absolute_N": s.tolerance.absolute_n,
        "relative": s.tolerance.relative,
        "reference_force_N": s.tolerance.reference_force_n,
        "threshold_N": s.tolerance.threshold(),
        "rule": "max_abs_free_residual <= absolute_N + relative * reference_force_N",
    })
}

fn common(f: &mut Fields, net: &Net, s: &NetScenario, solver: &str) {
    putv(f, "model_id", &json!(net.model_id));
    putv(f, "scenario_id", &json!(s.scenario_id));
    putv(f, "model_sha256", &json!(net.sha256));
    putv(f, "scenario_sha256", &json!(s.sha256));
    putv(
        f,
        "input_sha256",
        &json!(canon::digest(
            &json!({"model": net.sha256, "scenario": s.sha256})
        )),
    );
    putv(
        f,
        "solver",
        &json!({"name": solver, "version": crate::VERSION}),
    );
    putv(
        f,
        "units",
        &json!({"force": "N", "length": "m", "energy": "J", "stiffness": "N/m"}),
    );
}

fn outcome_diagnostics(net: &Net, o: &Outcome) -> Value {
    json!({
        "stop_reason": o.stop_reason,
        "newton_iterations": o.newton,
        "linear_iterations": o.linear,
        "line_search_halvings": o.backtracks,
        "regularization": equilibrium::REGULARIZATION,
        "max_displacement_m": finite(o.max_displacement),
        "divergence_limit_m": o.divergence_limit,
        "floating_parts": o.floating.iter().map(|c| ids(net, c.iter().copied())).collect::<Vec<_>>(),
        "mechanism_nodes": ids(net, o.mechanism_nodes.iter().copied()),
        "unsupported_loaded_nodes": ids(net, o.unsupported_loaded.iter().copied()),
        "unbounded_nodes": ids(net, o.unbounded_nodes.iter().copied()),
    })
}

fn finite(v: f64) -> Value {
    if v.is_finite() {
        json!(v)
    } else {
        Value::Null
    }
}

/// Validated documents for a network solve.
pub fn parse(model: &Value, scenario: &Value, fracture: bool) -> Result<(Net, NetScenario)> {
    let net = match super::lattice::load_net(model) {
        Some(built) => built?,
        None => parse_net(model)?,
    };
    let s = parse_net_scenario(scenario, &net, fracture)?;
    Ok((net, s))
}

/// Solve equilibrium and render the sealed `samya.equilibrium-result/1` as canonical JSON bytes.
pub fn equilibrium_documents(model: &Value, scenario: &Value) -> Result<Vec<u8>> {
    let (net, s) = parse(model, scenario, false)?;
    Ok(equilibrium_result(&net, &s).0)
}

/// Solve and render; also returns the outcome (used by the experiment protocol).
pub fn equilibrium_result(net: &Net, s: &NetScenario) -> (Vec<u8>, Outcome) {
    let present = vec![true; net.members()];
    let constrained = s.constrained(net);
    let targets = s.targets(net);
    let problem = Problem::new(net, s, &present, &constrained);
    let outcome = equilibrium::solve(&problem, &net.x0, &targets);
    (
        render_equilibrium(net, s, &present, &constrained, &outcome),
        outcome,
    )
}

fn render_equilibrium(
    net: &Net,
    s: &NetScenario,
    present: &[bool],
    constrained: &[bool],
    o: &Outcome,
) -> Vec<u8> {
    let dim = net.dim;
    let band = s.tolerance.threshold();
    let evals = equilibrium::eval_all(net, present, &o.x);
    let r = equilibrium::residual(net, present, &s.loads, &evals);
    let mut f = Fields::new();
    putv(&mut f, "schema", &json!(schema::tag(EQUILIBRIUM_RESULT)));
    putv(&mut f, "status", &json!(o.status.as_str()));
    putv(&mut f, "dimension", &json!(dim));
    // Nodes, column by column.
    let mut nodes = Fields::new();
    put(
        &mut nodes,
        "id",
        str_array(net.node_ids.iter().map(String::as_str)),
    );
    let mut c = Vec::with_capacity(net.nodes() * 6);
    c.push(b'[');
    for (i, &k) in constrained.iter().enumerate() {
        if i > 0 {
            c.push(b',');
        }
        c.extend_from_slice(if k { b"true" } else { b"false" });
    }
    c.push(b']');
    put(&mut nodes, "constrained", c);
    put(&mut nodes, "position_m", vec_rows(&o.x, dim, |_| true));
    let disp: Vec<f64> = o.x.iter().zip(&net.x0).map(|(a, b)| a - b).collect();
    put(&mut nodes, "displacement_m", vec_rows(&disp, dim, |_| true));
    put(
        &mut nodes,
        "residual_N",
        vec_rows(&r, dim, |i| !constrained[i]),
    );
    let reaction: Vec<f64> = r.iter().map(|v| -v).collect();
    put(
        &mut nodes,
        "reaction_N",
        vec_rows(&reaction, dim, |i| constrained[i]),
    );
    put(&mut f, "nodes", canon::object(&nodes));
    // Members.
    let mut members = Fields::new();
    put(
        &mut members,
        "id",
        str_array(net.member_ids.iter().map(String::as_str)),
    );
    put(
        &mut members,
        "law",
        str_array(net.law.iter().map(|l| l.as_str())),
    );
    put(
        &mut members,
        "length_m",
        f64_array(evals.iter().map(|e| e.d)),
    );
    put(
        &mut members,
        "extension_m",
        f64_array(evals.iter().map(|e| e.e)),
    );
    put(
        &mut members,
        "signed_force_N",
        f64_array(evals.iter().map(|e| e.t)),
    );
    put(
        &mut members,
        "energy_J",
        f64_array(evals.iter().map(|e| e.u)),
    );
    put(
        &mut members,
        "state",
        str_array((0..net.members()).map(|m| member_state(net.law[m], evals[m].t, band))),
    );
    put(&mut f, "members", canon::object(&members));
    put(
        &mut f,
        "active_set",
        str_array(
            (0..net.members())
                .filter(|&m| engaged(net.law[m], evals[m].t, band))
                .map(|m| net.member_ids[m].as_str()),
        ),
    );
    let elastic: f64 = evals.iter().map(|e| e.u).sum();
    let work: f64 = s.loads.iter().zip(&disp).map(|(a, b)| a * b).sum();
    putv(&mut f, "total_energy_J", &finite(elastic));
    putv(&mut f, "potential_energy_J", &finite(elastic - work));
    putv(&mut f, "free_residual_inf_N", &finite(o.residual_inf));
    let mut rsum = vec![0.0; dim];
    let mut esum = vec![0.0; dim];
    for i in 0..net.nodes() {
        for a in 0..dim {
            esum[a] += s.loads[i * dim + a];
            if constrained[i] {
                rsum[a] += reaction[i * dim + a];
            }
        }
    }
    put(&mut f, "reaction_sum_N", f64_array(rsum.into_iter()));
    put(&mut f, "external_sum_N", f64_array(esum.into_iter()));
    putv(&mut f, "tolerance", &tolerance_value(s));
    putv(&mut f, "diagnostics", &outcome_diagnostics(net, o));
    putv(
        &mut f,
        "arithmetic",
        &json!({"kind": "binary64", "tolerance_N": s.tolerance.threshold()}),
    );
    putv(
        &mut f,
        "assumptions",
        &json!([
            "static equilibrium of a pin-jointed network; large displacements, small strains",
            "linear elastic member laws: tension-only cables, compression-only struts, bilateral springs",
            "constrained nodes (supports, prescribed displacements) are held in every axis",
            "a member is engaged when its working force exceeds the convergence threshold",
        ]),
    );
    common(&mut f, net, s, "samya.equilibrium.newton_cg");
    seal_fields(f).0
}

/// Working force of a member (the force its strength limits).
fn working(law: MemberLaw, t: f64) -> f64 {
    match law {
        MemberLaw::Cable => t,
        MemberLaw::Strut => -t,
        MemberLaw::Spring => t.abs(),
    }
}

struct NetRound {
    active: Vec<u32>,
    rows: Vec<(u32, f64, bool, bool)>,
    removed: Vec<u32>,
    overloaded: usize,
    status: Status,
    newton: u64,
    linear: u64,
    residual: f64,
    reactions: Vec<(u32, Vec<f64>)>,
}

fn reactions(
    net: &Net,
    s: &NetScenario,
    present: &[bool],
    constrained: &[bool],
    x: &[f64],
) -> Vec<(u32, Vec<f64>)> {
    let dim = net.dim;
    let evals: Vec<MemberEval> = equilibrium::eval_all(net, present, x);
    let r = equilibrium::residual(net, present, &s.loads, &evals);
    (0..net.nodes())
        .filter(|&i| constrained[i])
        .map(|i| (i as u32, (0..dim).map(|a| -r[i * dim + a]).collect()))
        .collect()
}

/// Run the network fracture cascade and render the sealed `samya.network-fracture-result/1`.
pub fn fracture_documents(model: &Value, scenario: &Value) -> Result<Vec<u8>> {
    let (net, s) = parse(model, scenario, true)?;
    Ok(fracture_result(&net, &s))
}

/// The outcome of a network cascade, before rendering.
pub struct Cascade {
    /// Terminal state: `equilibrium`, `no_load_path` or `resource_limited`.
    pub state: &'static str,
    /// Per-round records.
    rounds: Vec<NetRound>,
    /// Members still present at the end.
    pub present: Vec<bool>,
    /// Positions of the last converged solve (model positions when none converged).
    pub x: Vec<f64>,
    /// The solve that stopped the cascade, when one did.
    pub stop: Option<Outcome>,
    /// Whether the equilibrium-solve budget stopped the cascade.
    pub budget_stop: bool,
    /// Equilibrium solves made.
    pub solves: u64,
    /// Newton iterations over all solves.
    pub newton: u64,
    /// Linear iterations over all solves.
    pub linear: u64,
}

impl Cascade {
    /// Members removed, in removal order.
    pub fn removed(&self) -> Vec<u32> {
        self.rounds
            .iter()
            .flat_map(|r| r.removed.iter().copied())
            .collect()
    }
    /// Number of rounds.
    pub fn round_count(&self) -> usize {
        self.rounds.len()
    }
    /// Free residual of the last round's solve.
    pub fn last_residual(&self) -> Option<f64> {
        self.rounds.last().map(|r| r.residual)
    }
}

/// Run the network cascade for a scenario that carries fracture settings.
pub fn cascade(net: &Net, s: &NetScenario) -> Cascade {
    let fr: &NetFracture = match &s.fracture {
        Some(f) => f,
        None => unreachable_fracture(),
    };
    let band = fr.band_n;
    let constrained = s.constrained(net);
    let targets = s.targets(net);
    let mut present = vec![true; net.members()];
    let mut x = net.x0.clone();
    let mut rounds: Vec<NetRound> = Vec::new();
    let mut solves = 0u64;
    let (mut newton, mut linear) = (0u64, 0u64);
    let mut stop: Option<Outcome> = None;
    let mut budget_stop = false;
    let state: &str = loop {
        if !present.iter().any(|&p| p) {
            break "no_load_path";
        }
        if fr
            .max_equilibrium_solves
            .is_some_and(|limit| solves >= limit)
        {
            budget_stop = true;
            break "resource_limited";
        }
        solves += 1;
        let problem = Problem::new(net, s, &present, &constrained);
        let o = equilibrium::solve(&problem, &x, &targets);
        newton += o.newton;
        linear += o.linear;
        match o.status {
            Status::ResourceLimited => {
                stop = Some(o);
                break "resource_limited";
            }
            Status::NoLoadPath => {
                stop = Some(o);
                break "no_load_path";
            }
            Status::Converged | Status::Underdetermined => {}
        }
        let evals = equilibrium::eval_all(net, &present, &o.x);
        let active: Vec<u32> = (0..net.members() as u32)
            .filter(|&m| present[m as usize])
            .collect();
        let mut rows = Vec::with_capacity(active.len());
        let mut over: Vec<(u32, f64)> = Vec::new();
        for &m in &active {
            let mi = m as usize;
            let t = evals[mi].t;
            let (is_over, at) = match net.strength[mi] {
                None => (false, false),
                Some(cap) => {
                    let w = working(net.law[mi], t);
                    let at = (w - cap).abs() <= band;
                    let o = match fr.overload_rule {
                        OverloadRule::Strict => w > cap + band,
                        OverloadRule::Inclusive => w >= cap - band,
                    };
                    if o {
                        over.push((m, w - cap));
                    }
                    (o, at)
                }
            };
            rows.push((m, t, is_over, at));
        }
        let removed: Vec<u32> = match fr.protocol {
            Protocol::Batch => over.iter().map(|&(m, _)| m).collect(),
            Protocol::SequentialLargestOverload => {
                let top = over
                    .iter()
                    .map(|&(_, v)| v)
                    .fold(f64::NEG_INFINITY, f64::max);
                over.iter()
                    .filter(|&&(_, v)| v >= top - band)
                    .map(|&(m, _)| m)
                    .min()
                    .into_iter()
                    .collect()
            }
        };
        let rx = reactions(net, s, &present, &constrained, &o.x);
        rounds.push(NetRound {
            active,
            rows,
            removed: removed.clone(),
            overloaded: over.len(),
            status: o.status,
            newton: o.newton,
            linear: o.linear,
            residual: o.residual_inf,
            reactions: rx,
        });
        x = o.x;
        if removed.is_empty() {
            break "equilibrium";
        }
        for m in removed {
            present[m as usize] = false;
        }
    };
    Cascade {
        state,
        rounds,
        present,
        x,
        stop,
        budget_stop,
        solves,
        newton,
        linear,
    }
}

/// Run and render.
pub fn fracture_result(net: &Net, s: &NetScenario) -> Vec<u8> {
    let fr: &NetFracture = match &s.fracture {
        Some(f) => f,
        None => unreachable_fracture(),
    };
    let dim = net.dim;
    let band = fr.band_n;
    let Cascade {
        state,
        rounds,
        present,
        stop,
        budget_stop,
        solves,
        newton,
        linear,
        ..
    } = cascade(net, s);
    let mid = |m: u32| net.member_ids[m as usize].as_str();
    let mut f = Fields::new();
    putv(
        &mut f,
        "schema",
        &json!(schema::tag(NETWORK_FRACTURE_RESULT)),
    );
    putv(&mut f, "state", &json!(state));
    let batches: Vec<Vec<&str>> = rounds
        .iter()
        .filter(|r| !r.removed.is_empty())
        .map(|r| r.removed.iter().map(|&m| mid(m)).collect())
        .collect();
    putv(&mut f, "removed_batches", &json!(batches));
    let surviving: Value = if state == "resource_limited" {
        Value::Null
    } else {
        json!((0..net.members() as u32)
            .filter(|&m| present[m as usize])
            .map(mid)
            .collect::<Vec<_>>())
    };
    putv(&mut f, "surviving", &surviving);
    putv(&mut f, "protocol", &json!(fr.protocol.as_str()));
    putv(&mut f, "overload_rule", &json!(fr.overload_rule.as_str()));
    putv(&mut f, "record", &json!(fr.record.as_str()));
    let mut rbytes = vec![b'['];
    for (ri, r) in rounds.iter().enumerate() {
        if ri > 0 {
            rbytes.push(b',');
        }
        let mut rf = Fields::new();
        putv(&mut rf, "round", &json!(ri + 1));
        if fr.record != Record::Events {
            put(
                &mut rf,
                "active",
                str_array(r.active.iter().map(|&m| mid(m))),
            );
        } else {
            putv(&mut rf, "overloaded_count", &json!(r.overloaded));
        }
        let keep = |row: &&(u32, f64, bool, bool)| match fr.record {
            Record::Full => true,
            Record::Summary => row.2,
            Record::Events => r.removed.contains(&row.0),
        };
        let mut mrows = vec![b'['];
        for (k, row) in r.rows.iter().filter(keep).enumerate() {
            if k > 0 {
                mrows.push(b',');
            }
            let mut mf = Fields::new();
            putv(&mut mf, "id", &json!(mid(row.0)));
            let mut fv = Vec::new();
            canon::write_f64(&mut fv, row.1);
            put(&mut mf, "force_N", fv);
            putv(&mut mf, "strength_N", &json!(net.strength[row.0 as usize]));
            putv(&mut mf, "overloaded", &json!(row.2));
            putv(&mut mf, "at_threshold", &json!(row.3));
            mrows.extend_from_slice(&canon::object(&mf));
        }
        mrows.push(b']');
        put(&mut rf, "members", mrows);
        put(
            &mut rf,
            "removed",
            str_array(r.removed.iter().map(|&m| mid(m))),
        );
        putv(
            &mut rf,
            "equilibrium",
            &json!({"status": r.status.as_str(), "newton_iterations": r.newton,
                    "linear_iterations": r.linear, "free_residual_inf_N": finite(r.residual)}),
        );
        let mut rxf = Fields::new();
        for (node, v) in &r.reactions {
            put(
                &mut rxf,
                &net.node_ids[*node as usize],
                f64_array(v.iter().copied()),
            );
        }
        put(&mut rf, "reactions_N", canon::object(&rxf));
        rbytes.extend_from_slice(&canon::object(&rf));
    }
    rbytes.push(b']');
    put(&mut f, "rounds", rbytes);
    // Final reactions and the load ledger.
    let applied: Vec<f64> = (0..dim)
        .map(|a| (0..net.nodes()).map(|i| s.loads[i * dim + a]).sum())
        .collect();
    let final_rx: Option<Vec<(u32, Vec<f64>)>> = match state {
        "equilibrium" => rounds.last().map(|r| r.reactions.clone()),
        "no_load_path" => Some(Vec::new()),
        _ => None,
    };
    let final_sum: Option<Vec<f64>> = final_rx.as_ref().map(|rx| {
        (0..dim)
            .map(|a| rx.iter().map(|(_, v)| v[a]).sum())
            .collect()
    });
    let mut rxf = Fields::new();
    if let Some(rx) = &final_rx {
        for (node, v) in rx {
            put(
                &mut rxf,
                &net.node_ids[*node as usize],
                f64_array(v.iter().copied()),
            );
        }
    }
    put(
        &mut f,
        "reactions_N",
        if final_rx.is_some() {
            canon::object(&rxf)
        } else {
            b"null".to_vec()
        },
    );
    let unmet: Option<Vec<f64>> = match state {
        "no_load_path" => Some(applied.clone()),
        "equilibrium" => Some(vec![0.0; dim]),
        _ => None,
    };
    let balance = rounds.iter().all(|r| {
        (0..dim).all(|a| {
            let rs: f64 = r.reactions.iter().map(|(_, v)| v[a]).sum();
            (rs + applied[a]).abs() <= s.tolerance.threshold() * (net.nodes().max(1) as f64)
        })
    });
    putv(
        &mut f,
        "ledger",
        &json!({
            "applied_load_sum_N": applied,
            "final_reaction_sum_N": final_sum,
            "unmet_load_N": unmet,
            "prescribed_nodes": s.prescribed.iter().filter(|p| p.is_some()).count(),
            "rounds_balance_load": balance,
        }),
    );
    let mut diag = json!({
        "backend": "newton_cg",
        "equilibrium_solves": solves,
        "max_equilibrium_solves": fr.max_equilibrium_solves,
        "newton_iterations": newton,
        "linear_iterations": linear,
        "threshold_band_N": band,
    });
    let pending = || -> Vec<&str> {
        (0..net.members() as u32)
            .filter(|&m| present[m as usize])
            .map(mid)
            .collect()
    };
    if budget_stop {
        diag["reason"] = json!("equilibrium solve budget exhausted before equilibrium was established for the active set");
        diag["pending_active"] = json!(pending());
    }
    if let Some(o) = &stop {
        diag["last_solve"] = outcome_diagnostics(net, o);
        if o.status == Status::ResourceLimited {
            diag["reason"] = json!("equilibrium solver stopped before convergence; overloads of the unconverged state are not asserted");
            diag["pending_active"] = json!(pending());
            diag["backend_iterations"] = json!(o.newton);
            diag["last_residual_N"] = finite(o.residual_inf);
        }
    }
    putv(&mut f, "diagnostics", &diag);
    putv(
        &mut f,
        "arithmetic",
        &json!({"kind": "binary64", "tolerance_N": s.tolerance.threshold(), "threshold_band_N": band}),
    );
    putv(
        &mut f,
        "assumptions",
        &json!([
            "quasi-static: no mass, damping or recoil dynamics",
            "each round re-solves static equilibrium of the present members, warm-started from the previous round",
            "brittle rupture: a removed member carries nothing afterwards",
            "a working force within the threshold band of its strength is treated as equal to it",
        ]),
    );
    common(&mut f, net, s, "samya.fracture.network");
    seal_fields(f).0
}

#[cold]
fn unreachable_fracture() -> ! {
    // parse(.., fracture = true) always sets the fracture settings.
    panic!("network fracture scenario without fracture settings")
}
