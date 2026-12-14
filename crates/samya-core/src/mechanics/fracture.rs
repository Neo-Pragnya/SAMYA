//! SAM-CASCADE and SAM-FRACTURE: quasi-static brittle fracture of parallel members in exact arithmetic.
//!
//! Each round freezes the active set, establishes equilibrium on it, measures every member against that one
//! equilibrium, records the round, and only then removes members according to the rupture protocol:
//!
//! - `batch`: every overloaded member of the round, sorted by ID.
//! - `sequential_largest_overload`: the single member with the largest overload `T - T_max`; ties go to the
//!   smallest ID (byte order).
//!
//! Overload is strict by default (`T > T_max`: a force equal to strength survives); `inclusive` (`>=`) is
//! available and recorded. Under force control the extension is `F / Σk` on the current set; under
//! extension control it is fixed and the support reaction `Σk · e` drops as members break. A round with no
//! removal is the final equilibrium. Positive demand on an empty set is `no_load_path`.
//!
//! Equilibrium comes from an [`EquilibriumBackend`]. The exact backend for parallel members always converges in
//! one solve. The engine counts solves against an optional budget; when the budget (or an iterative backend)
//! stops before equilibrium is established, the result is `resource_limited` and no fracture is asserted for
//! the unsolved state.

use super::member::check_pin;
use super::{check_quantity_unit, check_units, topology, MemberLaw, Topology};
use crate::canonical::{digest, seal};
use crate::error::{ErrorCode, Result, SamyaError};
use crate::exact::{self, Exact};
use crate::json::{
    as_array, as_object, check_keys, check_sources, child, index, req_str, required,
};
use crate::schema;
use num_traits::{Signed, Zero};
use serde_json::{json, Map, Value};

/// A member of a parallel-member model.
#[derive(Debug, Clone, PartialEq)]
pub struct ParallelMember {
    /// Stable member ID.
    pub id: String,
    /// Stiffness `k > 0` (N/m), exact.
    pub stiffness: Exact,
    /// Tensile strength `T_max > 0` (N), exact.
    pub strength: Exact,
}

/// A validated parallel-member model.
#[derive(Debug, Clone, PartialEq)]
pub struct ParallelModel {
    /// Stable model ID.
    pub model_id: String,
    /// Members sorted by ID.
    pub members: Vec<ParallelMember>,
    /// Model digest.
    pub sha256: String,
}

/// Actuator boundary condition.
#[derive(Debug, Clone, PartialEq)]
pub enum Control {
    /// Total force held constant (N).
    Force(Exact),
    /// Plate extension held constant (m).
    Extension(Exact),
}

/// Rupture protocol.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Protocol {
    /// Remove every overloaded member of a round together.
    Batch,
    /// Remove the single most overloaded member per round; ties by smallest ID.
    SequentialLargestOverload,
}

impl Protocol {
    /// Stable string form.
    pub fn as_str(self) -> &'static str {
        match self {
            Protocol::Batch => "batch",
            Protocol::SequentialLargestOverload => "sequential_largest_overload",
        }
    }
}

/// Threshold convention.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OverloadRule {
    /// `T > T_max` breaks; equality survives.
    Strict,
    /// `T >= T_max` breaks.
    Inclusive,
}

impl OverloadRule {
    /// Stable string form.
    pub fn as_str(self) -> &'static str {
        match self {
            OverloadRule::Strict => "strict",
            OverloadRule::Inclusive => "inclusive",
        }
    }
}

/// How much of each round the result records.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Record {
    /// Every active member's force in every round.
    Full,
    /// Only the overloaded members of each round (the rest of the round record is kept).
    Summary,
    /// Only the removed members of each round, with the count of overloaded members and no active list: the
    /// record grows with the number of removals instead of members times rounds.
    Events,
}

impl Record {
    /// Stable string form.
    pub fn as_str(self) -> &'static str {
        match self {
            Record::Full => "full",
            Record::Summary => "summary",
            Record::Events => "events",
        }
    }
}

/// Final state of a fracture run.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FractureState {
    /// A round ended with no removal: the survivors carry the load.
    Equilibrium,
    /// Every member broke while load was applied.
    NoLoadPath,
    /// The solve budget ran out before equilibrium was established for the current active set.
    ResourceLimited,
}

impl FractureState {
    /// Stable string form.
    pub fn as_str(self) -> &'static str {
        match self {
            FractureState::Equilibrium => "equilibrium",
            FractureState::NoLoadPath => "no_load_path",
            FractureState::ResourceLimited => "resource_limited",
        }
    }
}

/// Most decimal digits of each common denominator when the scenario does not set `max_denominator_digits`.
pub const DEFAULT_MAX_DENOMINATOR_DIGITS: u64 = 20_000;

/// Most `members × (stiffness + strength denominator digits)` when the scenario does not set
/// `max_scaled_digits`.
pub const DEFAULT_MAX_SCALED_DIGITS: u64 = 100_000_000;

/// A validated fracture scenario.
#[derive(Debug, Clone, PartialEq)]
pub struct FractureScenario {
    /// Stable scenario ID.
    pub scenario_id: String,
    /// Boundary condition and its exact value.
    pub control: Control,
    /// Rupture protocol.
    pub protocol: Protocol,
    /// Threshold convention.
    pub overload_rule: OverloadRule,
    /// Maximum number of equilibrium solves, if limited.
    pub max_equilibrium_solves: Option<u64>,
    /// Digit budget of the default engine's big-integer run: the most decimal digits each common denominator
    /// may have (`None`: [`DEFAULT_MAX_DENOMINATOR_DIGITS`]).
    pub max_denominator_digits: Option<u64>,
    /// Digit budget of the default engine's big-integer run: the most `members × (stiffness denominator digits
    /// + strength denominator digits)` (`None`: [`DEFAULT_MAX_SCALED_DIGITS`]).
    pub max_scaled_digits: Option<u64>,
    /// Round detail recorded in the result.
    pub record: Record,
    /// Scenario digest.
    pub sha256: String,
}

/// Outcome of one equilibrium solve.
#[derive(Debug, Clone, PartialEq)]
pub enum Solve {
    /// Equilibrium established at this common extension.
    Converged {
        /// Common plate extension (m).
        extension: Exact,
    },
    /// The backend stopped before establishing equilibrium.
    Exhausted {
        /// Iterations spent.
        iterations: u64,
        /// Last residual, when the backend has one (N, as text).
        residual: Option<String>,
    },
}

/// Something that can establish equilibrium on an active member set.
pub trait EquilibriumBackend {
    /// Solve on `active` (non-empty, sorted by ID) under `control`.
    fn solve(&mut self, active: &[&ParallelMember], control: &Control) -> Solve;
    /// Name recorded in the result.
    fn name(&self) -> &'static str;
}

/// Σk of a member set. Integer stiffnesses are added as integers (no gcd per addition).
pub fn stiffness_sum(members: &[&ParallelMember]) -> Exact {
    let mut integers = num_bigint::BigInt::zero();
    let mut rest = Exact::zero();
    for m in members {
        if num_traits::One::is_one(m.stiffness.denom()) {
            integers += m.stiffness.numer();
        } else {
            rest += &m.stiffness;
        }
    }
    rest + Exact::from_integer(integers)
}

/// Closed-form equilibrium for parallel members: `e = F / Σk` or the prescribed extension.
#[derive(Debug, Default, Clone, Copy)]
pub struct ExactParallel;

impl EquilibriumBackend for ExactParallel {
    fn solve(&mut self, active: &[&ParallelMember], control: &Control) -> Solve {
        let extension = match control {
            Control::Force(f) => f / stiffness_sum(active),
            Control::Extension(e) => e.clone(),
        };
        Solve::Converged { extension }
    }
    fn name(&self) -> &'static str {
        "exact-parallel"
    }
}

fn exact_positive(v: &Value, path: &str) -> Result<Exact> {
    let x = exact::parse_value(v, path)?;
    if x.is_negative() {
        return Err(SamyaError::new(
            ErrorCode::NegativeQuantity,
            path,
            format!("must be positive, found {}", exact::format(&x)),
        ));
    }
    if x.is_zero() {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            path,
            "must be positive, found 0",
        ));
    }
    Ok(x)
}

/// Parse a parallel-member model.
pub fn parse_parallel(doc: &Value) -> Result<ParallelModel> {
    let path = "/model";
    schema::check(doc, schema::ELASTIC_MODEL, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema", "model_id", "units", "topology", "members", "sources",
        ],
        path,
    )?;
    let model_id = req_str(o, "model_id", path)?.to_owned();
    check_units(o, path)?;
    if topology(o, path)? != Topology::Parallel {
        return Err(SamyaError::new(
            ErrorCode::UnsupportedFeature,
            child(path, "topology"),
            "the exact engine solves parallel members; network models use the network cascade",
        ));
    }
    check_sources(o, path)?;
    let mp = child(path, "members");
    let items = as_array(required(o, "members", path)?, &mp)?;
    // Members are read in parallel, then checked in input order so the first error reported is the one the
    // sequential reading would report. The model digest is computed at the same time.
    let (parsed, sha256): (Vec<Result<ParallelMember>>, String) = rayon::join(
        || {
            use rayon::prelude::*;
            items
                .par_iter()
                .enumerate()
                .map(|(i, item)| {
                    quick_member(item).map_or_else(|| member_checked(item, &mp, i), Ok)
                })
                .collect()
        },
        || crate::canon::digest(doc),
    );
    let mut members: Vec<ParallelMember> = Vec::with_capacity(items.len());
    let mut first_index: std::collections::HashMap<&str, usize> =
        std::collections::HashMap::with_capacity(items.len());
    for (i, member) in parsed.into_iter().enumerate() {
        let member = member?;
        let id_ref = items[i]["id"].as_str().unwrap_or_default();
        // Lookup only (never iterated), so a HashMap does not affect output order.
        if first_index.insert(id_ref, i).is_some() {
            let ip = index(&mp, i);
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&ip, "id"),
                format!("member `{}` is listed twice", member.id),
            ));
        }
        members.push(member);
    }
    if members.is_empty() {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            mp,
            "a parallel model needs at least one member",
        ));
    }
    members.sort_unstable_by(|a, b| a.id.cmp(&b.id));
    Ok(ParallelModel {
        model_id,
        members,
        sha256,
    })
}

/// A well-formed member read without building any error path; `None` sends it to [`member_checked`].
fn quick_member(item: &Value) -> Option<ParallelMember> {
    let positive = |v: &Value| -> Option<Exact> {
        let x = match v {
            Value::Number(n) => Exact::from_integer(num_bigint::BigInt::from(n.as_u64()?)),
            Value::String(s) => exact::parse_text(s, "").ok()?,
            _ => return None,
        };
        (x.is_positive()).then_some(x)
    };
    let (mut id, mut stiffness, mut strength) = (None, None, None);
    for (key, v) in item.as_object()? {
        match key.as_str() {
            "id" => id = Some(v.as_str().filter(|s| !s.is_empty())?),
            "law" => {
                if v.as_str()? != "cable" {
                    return None;
                }
            }
            "stiffness" => stiffness = Some(positive(v)?),
            "strength" => strength = Some(positive(v)?),
            _ => return None,
        }
    }
    Some(ParallelMember {
        id: id?.to_owned(),
        stiffness: stiffness?,
        strength: strength?,
    })
}

/// Full validation of one member, with exact error paths (the reference reading).
fn member_checked(item: &Value, mp: &str, i: usize) -> Result<ParallelMember> {
    let ip = index(mp, i);
    let mo = as_object(item, &ip)?;
    check_keys(mo, &["id", "law", "stiffness", "strength"], &ip)?;
    let id = req_str(mo, "id", &ip)?.to_owned();
    if MemberLaw::parse(mo, &ip)? != MemberLaw::Cable {
        return Err(SamyaError::new(
            ErrorCode::UnsupportedFeature,
            child(&ip, "law"),
            "parallel members under tensile load are cables in this release",
        ));
    }
    let stiffness = exact_positive(required(mo, "stiffness", &ip)?, &child(&ip, "stiffness"))?;
    let strength = exact_positive(required(mo, "strength", &ip)?, &child(&ip, "strength"))?;
    Ok(ParallelMember {
        id,
        stiffness,
        strength,
    })
}

/// Parse a fracture scenario.
pub fn parse_scenario(doc: &Value, model: &ParallelModel) -> Result<FractureScenario> {
    let path = "/scenario";
    schema::check(doc, schema::LOAD_SCENARIO, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema",
            "scenario_id",
            "model_sha256",
            "control",
            "protocol",
            "overload_rule",
            "budget",
            "record",
        ],
        path,
    )?;
    let scenario_id = req_str(o, "scenario_id", path)?.to_owned();
    check_pin(o, &model.sha256, path)?;
    let cp = child(path, "control");
    let co = as_object(required(o, "control", path)?, &cp)?;
    check_keys(co, &["mode", "value", "unit"], &cp)?;
    let vp = child(&cp, "value");
    let value = exact::parse_value(required(co, "value", &cp)?, &vp)?;
    if value.is_negative() {
        return Err(SamyaError::new(
            ErrorCode::NegativeQuantity,
            vp,
            "use a nonnegative tensile load or extension",
        ));
    }
    let control = match req_str(co, "mode", &cp)? {
        "force" => {
            check_quantity_unit(co, super::FORCE_UNIT, &cp)?;
            Control::Force(value)
        }
        "extension" => {
            check_quantity_unit(co, super::LENGTH_UNIT, &cp)?;
            Control::Extension(value)
        }
        other => {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(&cp, "mode"),
                format!("unknown control mode `{other}`; expected force or extension"),
            ))
        }
    };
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
    let (max_equilibrium_solves, max_denominator_digits, max_scaled_digits) = match o.get("budget")
    {
        None | Some(Value::Null) => (None, None, None),
        Some(b) => {
            let bp = child(path, "budget");
            let bo = as_object(b, &bp)?;
            check_keys(
                bo,
                &[
                    "max_equilibrium_solves",
                    "max_denominator_digits",
                    "max_scaled_digits",
                ],
                &bp,
            )?;
            let positive = |key: &str, what: &str| -> Result<Option<u64>> {
                let Some(v) = bo.get(key) else {
                    return Ok(None);
                };
                let kp = child(&bp, key);
                let n = crate::json::nonneg_int(v, &kp)?;
                if n == 0 {
                    return Err(SamyaError::new(
                        ErrorCode::Domain,
                        kp,
                        format!("the budget must allow at least one {what}"),
                    ));
                }
                Ok(Some(n))
            };
            let digits = positive("max_denominator_digits", "digit")?;
            let scaled = positive("max_scaled_digits", "digit")?;
            // A budget object names at least one limit; with neither digit budget it must give the solve budget.
            let solves = if digits.is_none() && scaled.is_none() {
                required(bo, "max_equilibrium_solves", &bp)?;
                positive("max_equilibrium_solves", "equilibrium solve")?
            } else {
                positive("max_equilibrium_solves", "equilibrium solve")?
            };
            (solves, digits, scaled)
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
    Ok(FractureScenario {
        scenario_id,
        control,
        protocol,
        overload_rule,
        max_equilibrium_solves,
        max_denominator_digits,
        max_scaled_digits,
        record,
        sha256: digest(doc),
    })
}

fn ids(active: &[&ParallelMember]) -> Vec<String> {
    active.iter().map(|m| m.id.clone()).collect()
}

/// Run the cascade with a given backend. Returns the sealed `samya.fracture-result/1`.
pub fn solve_with(
    model: &ParallelModel,
    scenario: &FractureScenario,
    backend: &mut dyn EquilibriumBackend,
) -> Value {
    // Per member, the integer factors of the overload test (see below), computed once.
    // Lookup only (never iterated), so a HashMap does not affect output order.
    let factors: std::collections::HashMap<&str, (num_bigint::BigInt, num_bigint::BigInt)> = model
        .members
        .iter()
        .map(|m| {
            (
                m.id.as_str(),
                (
                    m.stiffness.numer() * m.strength.denom(),
                    m.strength.numer() * m.stiffness.denom(),
                ),
            )
        })
        .collect();
    let mut active: Vec<&ParallelMember> = model.members.iter().collect();
    // Running Σk of the active set: subtract removed members instead of re-adding N rationals per round.
    let mut total_k: Exact = stiffness_sum(&active);
    let rule = scenario.overload_rule;
    let mut rounds: Vec<Value> = Vec::new();
    let mut batches: Vec<Vec<String>> = Vec::new();
    let mut solves: u64 = 0;
    let mut diagnostics = Map::new();
    let (applied, mode, unit) = match &scenario.control {
        Control::Force(f) => (f.clone(), "force", "N"),
        Control::Extension(e) => (e.clone(), "extension", "m"),
    };

    let (state, reaction, extension): (FractureState, Option<Exact>, Option<Exact>) = loop {
        if active.is_empty() {
            break (FractureState::NoLoadPath, Some(Exact::zero()), None);
        }
        if scenario
            .max_equilibrium_solves
            .is_some_and(|limit| solves >= limit)
        {
            diagnostics.insert(
                "reason".into(),
                json!("equilibrium solve budget exhausted before equilibrium was established for the active set"),
            );
            diagnostics.insert("pending_active".into(), json!(ids(&active)));
            break (FractureState::ResourceLimited, None, None);
        }
        solves += 1;
        let e = match backend.solve(&active, &scenario.control) {
            Solve::Converged { extension } => extension,
            Solve::Exhausted {
                iterations,
                residual,
            } => {
                diagnostics.insert(
                    "reason".into(),
                    json!("equilibrium backend stopped before convergence; overloads of the unconverged state are not asserted"),
                );
                diagnostics.insert("pending_active".into(), json!(ids(&active)));
                diagnostics.insert("backend_iterations".into(), json!(iterations));
                diagnostics.insert("last_residual_N".into(), json!(residual));
                break (FractureState::ResourceLimited, None, None);
            }
        };
        // Every member shares e = p/q (q > 0). With k = kn/kd and T_max = sn/sd, the member force k·e exceeds
        // T_max exactly when kn·p·sd > sn·q·kd: integer products, no gcd and no rational comparison per member.
        let (p, q) = (e.numer(), e.denom());
        // Reaction = Σk · e (equal to the sum of member forces).
        let total: Exact = &total_k * &e;
        let is_over: Vec<bool> = active
            .iter()
            .map(|m| {
                let (a, b) = &factors[m.id.as_str()];
                let lhs = a * p;
                let rhs = b * q;
                match rule {
                    OverloadRule::Strict => lhs > rhs,
                    OverloadRule::Inclusive => lhs >= rhs,
                }
            })
            .collect();
        let overloaded: Vec<usize> = (0..active.len()).filter(|&i| is_over[i]).collect();
        let force = |i: usize| &active[i].stiffness * &e;
        let removed: Vec<usize> = match scenario.protocol {
            Protocol::Batch => overloaded.clone(),
            Protocol::SequentialLargestOverload => {
                // `active` is sorted by ID, so the first maximum is the smallest ID among ties.
                let mut best: Option<(usize, Exact)> = None;
                for &i in &overloaded {
                    let over = force(i) - &active[i].strength;
                    if best.as_ref().is_none_or(|(_, b)| over > *b) {
                        best = Some((i, over));
                    }
                }
                best.map(|(i, _)| vec![i]).unwrap_or_default()
            }
        };
        let row = |i: usize| {
            json!({
                "id": active[i].id,
                "force_N": exact::format(&force(i)),
                "strength_N": exact::format(&active[i].strength),
                "overloaded": is_over[i],
            })
        };
        let member_rows: Vec<Value> = match scenario.record {
            Record::Full => (0..active.len()).map(row).collect(),
            Record::Summary => overloaded.iter().map(|&i| row(i)).collect(),
            Record::Events => removed.iter().map(|&i| row(i)).collect(),
        };
        let removed_ids: Vec<String> = removed.iter().map(|&i| active[i].id.clone()).collect();
        let mut round = json!({
            "round": rounds.len() + 1,
            "extension_m": exact::format(&e),
            "reaction_N": exact::format(&total),
            "members": member_rows,
            "removed": removed_ids,
        });
        if scenario.record == Record::Events {
            round["overloaded_count"] = json!(overloaded.len());
        } else {
            round["active"] = json!(ids(&active));
        }
        rounds.push(round);
        if removed.is_empty() {
            break (FractureState::Equilibrium, Some(total), Some(e));
        }
        batches.push(removed_ids);
        let mut keep = vec![true; active.len()];
        for &i in &removed {
            keep[i] = false;
            total_k -= &active[i].stiffness;
        }
        let mut index = 0;
        active.retain(|_| {
            index += 1;
            keep[index - 1]
        });
    };

    diagnostics.insert("equilibrium_solves".into(), json!(solves));
    diagnostics.insert(
        "max_equilibrium_solves".into(),
        json!(scenario.max_equilibrium_solves),
    );
    diagnostics.insert("backend".into(), json!(backend.name()));

    // Load ledger: under force control every unit of applied load is either carried or unmet.
    let ledger = match &scenario.control {
        Control::Force(f) => {
            let carried = reaction.clone();
            let unmet = carried.as_ref().map(|c| f - c);
            json!({
                "mode": "force",
                "applied_N": exact::format(f),
                "carried_N": carried.as_ref().map(exact::format),
                "unmet_N": unmet.as_ref().map(exact::format),
                "rounds_conserve_load": rounds.iter().all(|r| r["reaction_N"] == json!(exact::format(f))),
            })
        }
        Control::Extension(e) => json!({
            "mode": "extension",
            "prescribed_extension_m": exact::format(e),
            "initial_reaction_N": rounds.first().map(|r| r["reaction_N"].clone()),
            "final_reaction_N": reaction.as_ref().map(exact::format),
        }),
    };
    let surviving: Vec<String> = active.iter().map(|m| m.id.clone()).collect();
    let input_sha256 = digest(&json!({"model": model.sha256, "scenario": scenario.sha256}));
    let mut out = Map::new();
    out.insert("schema".into(), json!(schema::tag(schema::FRACTURE_RESULT)));
    out.insert("state".into(), json!(state.as_str()));
    out.insert("removed_batches".into(), json!(batches));
    out.insert(
        "reaction_N".into(),
        json!(reaction.as_ref().map(exact::format)),
    );
    out.insert(
        "extension_m".into(),
        json!(extension.as_ref().map(exact::format)),
    );
    out.insert(
        "surviving".into(),
        if state == FractureState::ResourceLimited {
            // Not established: the pending set may still break once equilibrium is solved.
            Value::Null
        } else {
            json!(surviving)
        },
    );
    out.insert(
        "control".into(),
        json!({"mode": mode, "value": exact::format(&applied), "unit": unit}),
    );
    out.insert("protocol".into(), json!(scenario.protocol.as_str()));
    out.insert("overload_rule".into(), json!(rule.as_str()));
    out.insert("record".into(), json!(scenario.record.as_str()));
    out.insert("rounds".into(), Value::Array(rounds));
    out.insert("ledger".into(), ledger);
    out.insert("diagnostics".into(), Value::Object(diagnostics));
    out.insert(
        "arithmetic".into(),
        json!({"kind": "exact_rational", "tolerance": null}),
    );
    out.insert(
        "assumptions".into(),
        json!([
            "quasi-static: no mass, damping or recoil dynamics",
            "parallel members share one rigid load plate and one fixed support; equal rest lengths, no slack",
            "linear elastic cables with brittle rupture",
        ]),
    );
    out.insert(
        "units".into(),
        json!({"force": "N", "length": "m", "stiffness": "N/m"}),
    );
    out.insert("model_id".into(), json!(model.model_id));
    out.insert("scenario_id".into(), json!(scenario.scenario_id));
    out.insert(
        "solver".into(),
        json!({"name": "samya.fracture.parallel", "version": crate::VERSION}),
    );
    out.insert("model_sha256".into(), json!(model.sha256));
    out.insert("scenario_sha256".into(), json!(scenario.sha256));
    out.insert("input_sha256".into(), json!(input_sha256));
    seal(Value::Object(out))
}

/// Run the cascade with the exact parallel backend: the default engine in [`super::parallel_fast`] (same
/// history and the same bytes as `solve_with(model, scenario, &mut ExactParallel)`, tested byte for byte).
pub fn solve(model: &ParallelModel, scenario: &FractureScenario) -> Value {
    let (rendered, _) = super::parallel_fast::solve_rendered(model, scenario);
    // The rendered text is canonical JSON written by this crate; parsing it cannot fail.
    serde_json::from_slice(&rendered.document()).unwrap_or(Value::Null)
}

/// Validate both documents and solve. A network model (or a lattice specification) runs the network cascade on
/// the iterative solver ([`super::net_result::fracture_documents`]).
pub fn solve_documents(model: &Value, scenario: &Value) -> Result<Value> {
    if super::ops::is_network(model) {
        let bytes = super::net_result::fracture_documents(model, scenario)?;
        return Ok(serde_json::from_slice(&bytes).unwrap_or(Value::Null));
    }
    let m = parse_parallel(model)?;
    let s = parse_scenario(scenario, &m)?;
    Ok(solve(&m, &s))
}

/// Validate both documents and solve, returning the sealed result as canonical JSON pieces (no `Value` tree).
pub fn solve_documents_rendered(
    model: &Value,
    scenario: &Value,
) -> Result<super::parallel_fast::Rendered> {
    let m = parse_parallel(model)?;
    let s = parse_scenario(scenario, &m)?;
    Ok(super::parallel_fast::solve_rendered(&m, &s).0)
}

#[cfg(test)]
mod tests {
    use super::*;
    use proptest::prelude::*;

    fn model(members: &[(&str, &str, &str)]) -> Value {
        let ms: Vec<Value> = members
            .iter()
            .map(|(id, k, s)| json!({"id": id, "stiffness": k, "strength": s}))
            .collect();
        json!({
            "schema": "samya.elastic-model/1",
            "model_id": "parallel",
            "units": {"force": "N", "length": "m"},
            "topology": "parallel",
            "members": ms,
        })
    }

    fn abc(limits: [&str; 3]) -> Value {
        model(&[
            ("A", "10", limits[0]),
            ("B", "10", limits[1]),
            ("C", "10", limits[2]),
        ])
    }

    fn scenario(mode: &str, value: &str, protocol: &str) -> Value {
        json!({
            "schema": "samya.load-scenario/1",
            "scenario_id": "s",
            "control": {"mode": mode, "value": value, "unit": if mode == "force" {"N"} else {"m"}},
            "protocol": protocol,
        })
    }

    fn run(m: &Value, s: &Value) -> Value {
        solve_documents(m, s).unwrap()
    }

    /// SAM-FRACTURE-AC01

    #[test]
    fn fracture_ac01_equality_survives() {
        let r = run(&abc(["3", "5", "8"]), &scenario("force", "9", "batch"));
        assert_eq!(r["state"], "equilibrium");
        assert_eq!(r["removed_batches"], json!([]));
        assert_eq!(r["reaction_N"], "9");
        assert_eq!(r["rounds"][0]["members"][0]["force_N"], "3");
    }

    /// SAM-FRACTURE-AC02

    #[test]
    fn fracture_ac02_only_a_breaks() {
        let r = run(&abc(["3", "5", "8"]), &scenario("force", "9.6", "batch"));
        assert_eq!(r["removed_batches"], json!([["A"]]));
        assert_eq!(r["reaction_N"], "48/5");
        assert_eq!(r["rounds"][1]["members"][0]["force_N"], "24/5");
        assert_eq!(r["surviving"], json!(["B", "C"]));
    }

    /// SAM-FRACTURE-AC03

    #[test]
    fn fracture_ac03_ordered_batches_no_load_path() {
        let r = run(&abc(["3", "5", "8"]), &scenario("force", "10.5", "batch"));
        assert_eq!(r["state"], "no_load_path");
        assert_eq!(r["removed_batches"], json!([["A"], ["B"], ["C"]]));
        assert_eq!(r["reaction_N"], "0");
        assert_eq!(r["ledger"]["unmet_N"], "21/2");
    }

    /// SAM-FRACTURE-AC04

    #[test]
    fn fracture_ac04_extension_control() {
        let r = run(
            &abc(["3", "5", "8"]),
            &scenario("extension", "0.35", "batch"),
        );
        assert_eq!(r["state"], "equilibrium");
        assert_eq!(r["removed_batches"], json!([["A"]]));
        assert_eq!(r["reaction_N"], "7");
        assert_eq!(r["ledger"]["initial_reaction_N"], "21/2");
    }

    /// SAM-CASCADE-AC01 SAM-CASCADE-AC02

    #[test]
    fn cascade_ac01_batch_vs_ac02_sequential() {
        let m = abc(["3", "3", "8"]);
        let b = run(&m, &scenario("force", "9.6", "batch"));
        assert_eq!(b["removed_batches"], json!([["A", "B"], ["C"]]));
        let s = run(&m, &scenario("force", "9.6", "sequential_largest_overload"));
        assert_eq!(s["removed_batches"], json!([["A"], ["B"], ["C"]]));
        assert_eq!(s["rounds"][1]["members"][0]["force_N"], "24/5");
        assert_eq!(s["state"], "no_load_path");
    }

    /// SAM-CASCADE-AC04

    #[test]
    fn cascade_ac04_budget_gives_resource_limited_without_new_fracture() {
        let mut s = scenario("force", "10.5", "batch");
        s["budget"] = json!({"max_equilibrium_solves": 2});
        let r = run(&abc(["3", "5", "8"]), &s);
        assert_eq!(r["state"], "resource_limited");
        assert_eq!(r["removed_batches"], json!([["A"], ["B"]]));
        assert!(r["reaction_N"].is_null());
        assert!(r["surviving"].is_null());
        assert_eq!(r["diagnostics"]["pending_active"], json!(["C"]));
        assert_eq!(r["diagnostics"]["equilibrium_solves"], 2);
    }

    struct Stubborn;
    impl EquilibriumBackend for Stubborn {
        fn solve(&mut self, _: &[&ParallelMember], _: &Control) -> Solve {
            Solve::Exhausted {
                iterations: 500,
                residual: Some("3/10".into()),
            }
        }
        fn name(&self) -> &'static str {
            "stubborn"
        }
    }

    /// SAM-CASCADE-AC04

    #[test]
    fn iterative_backend_exhaustion_asserts_no_fracture() {
        let m = parse_parallel(&abc(["3", "5", "8"])).unwrap();
        let s = parse_scenario(&scenario("force", "10.5", "batch"), &m).unwrap();
        let r = solve_with(&m, &s, &mut Stubborn);
        assert_eq!(r["state"], "resource_limited");
        assert_eq!(r["removed_batches"], json!([]));
        assert_eq!(r["rounds"], json!([]));
        assert_eq!(r["diagnostics"]["backend_iterations"], 500);
        assert_eq!(r["diagnostics"]["last_residual_N"], "3/10");
    }

    #[test]
    fn summary_record_keeps_history_and_overloaded_rows() {
        let mut s = scenario("force", "10.5", "batch");
        s["record"] = json!("summary");
        let summary = run(&abc(["3", "5", "8"]), &s);
        let full = run(&abc(["3", "5", "8"]), &scenario("force", "10.5", "batch"));
        assert_eq!(summary["removed_batches"], full["removed_batches"]);
        assert_eq!(
            summary["rounds"][1]["members"],
            json!([{"id": "B", "force_N": "21/4", "strength_N": "5", "overloaded": true}])
        );
        assert_eq!(summary["rounds"][1]["active"], json!(["B", "C"]));
        assert_eq!(full["rounds"][1]["members"].as_array().unwrap().len(), 2);
    }

    #[test]
    fn inclusive_rule_breaks_at_equality() {
        let mut s = scenario("force", "9", "batch");
        s["overload_rule"] = json!("inclusive");
        let r = run(&abc(["3", "5", "8"]), &s);
        assert_eq!(r["removed_batches"][0], json!(["A"]));
    }

    #[test]
    fn validation() {
        let e =
            solve_documents(&abc(["3", "-5", "8"]), &scenario("force", "9", "batch")).unwrap_err();
        assert_eq!(e.code, ErrorCode::NegativeQuantity);
        let e =
            solve_documents(&abc(["3", "0", "8"]), &scenario("force", "9", "batch")).unwrap_err();
        assert_eq!(e.code, ErrorCode::Domain);
        let e =
            solve_documents(&abc(["3", "5", "8"]), &scenario("force", "-1", "batch")).unwrap_err();
        assert_eq!(e.code, ErrorCode::NegativeQuantity);
        let mut s = scenario("force", "9", "batch");
        s["control"]["unit"] = json!("m");
        assert_eq!(
            solve_documents(&abc(["3", "5", "8"]), &s).unwrap_err().code,
            ErrorCode::Units
        );
        let dup = model(&[("A", "1", "1"), ("A", "1", "1")]);
        assert_eq!(
            solve_documents(&dup, &scenario("force", "1", "batch"))
                .unwrap_err()
                .code,
            ErrorCode::DuplicateId
        );
    }

    fn arb_members() -> impl Strategy<Value = Vec<(u32, u32)>> {
        prop::collection::vec((1u32..50, 1u32..60), 1..8)
    }

    fn build(ms: &[(u32, u32)], order: &[usize]) -> Value {
        let rows: Vec<(String, String, String)> = order
            .iter()
            .map(|&i| (format!("m{i:02}"), ms[i].0.to_string(), ms[i].1.to_string()))
            .collect();
        let refs: Vec<(&str, &str, &str)> = rows
            .iter()
            .map(|(a, b, c)| (a.as_str(), b.as_str(), c.as_str()))
            .collect();
        model(&refs)
    }

    fn strip(mut r: Value) -> Value {
        // Remove fields that legitimately depend on the input bytes.
        for k in ["model_sha256", "input_sha256", "result_sha256"] {
            r.as_object_mut().unwrap().remove(k);
        }
        r
    }

    proptest! {
        /// SAM-CASCADE-AC03
        #[test]
        fn input_order_does_not_change_history(ms in arb_members(), load in 0u32..400, seq: bool, seed in any::<u64>()) {
            let n = ms.len();
            let mut order: Vec<usize> = (0..n).collect();
            let mut state = seed;
            for i in (1..n).rev() {
                state = state.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
                order.swap(i, (state >> 33) as usize % (i + 1));
            }
            let p = if seq { "sequential_largest_overload" } else { "batch" };
            let s = scenario("force", &load.to_string(), p);
            let a = run(&build(&ms, &(0..n).collect::<Vec<_>>()), &s);
            let b = run(&build(&ms, &order), &s);
            prop_assert_eq!(strip(a), strip(b));
        }

        #[test]
        fn protocols_agree_on_survivors(ms in arb_members(), load in 0u32..400, ext: bool) {
            let n = ms.len();
            let m = build(&ms, &(0..n).collect::<Vec<_>>());
            let mode = if ext { "extension" } else { "force" };
            let value = if ext { format!("{}/10", load) } else { load.to_string() };
            let b = run(&m, &scenario(mode, &value, "batch"));
            let q = run(&m, &scenario(mode, &value, "sequential_largest_overload"));
            prop_assert_eq!(&b["surviving"], &q["surviving"]);
            prop_assert_eq!(&b["state"], &q["state"]);
            // Force control conserves load in every round.
            if !ext {
                prop_assert_eq!(&b["ledger"]["rounds_conserve_load"], &json!(true));
            }
        }

        #[test]
        fn scaling_keeps_extensions_and_order(ms in arb_members(), load in 1u32..400, c in 2u32..9) {
            let n = ms.len();
            let base = build(&ms, &(0..n).collect::<Vec<_>>());
            let scaled_ms: Vec<(u32, u32)> = ms.iter().map(|(k, s)| (k * c, s * c)).collect();
            let scaled = build(&scaled_ms, &(0..n).collect::<Vec<_>>());
            let a = run(&base, &scenario("force", &load.to_string(), "batch"));
            let b = run(&scaled, &scenario("force", &(load * c).to_string(), "batch"));
            prop_assert_eq!(&a["removed_batches"], &b["removed_batches"]);
            for (ra, rb) in a["rounds"].as_array().unwrap().iter().zip(b["rounds"].as_array().unwrap()) {
                prop_assert_eq!(&ra["extension_m"], &rb["extension_m"]);
            }
        }
    }
}
