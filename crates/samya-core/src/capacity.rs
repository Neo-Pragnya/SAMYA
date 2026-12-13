//! SAM-CAPACITY: capacity allocation for one approved fallback route with optional shared resources.
//!
//! Model: integer rates in one declared unit over one frozen window. Route capacity `C`, existing load `U`,
//! shared resource headroom `H_j`. Recovered `x = min(D, max(0, C - U), min_j H_j)`, unmet `D - x`.
//!
//! Tri-state inputs: a resource that is not listed is **not modeled** (no constraint); a listed resource with
//! `headroom: null` is **unknown**; `headroom: 0` is a **measured binding limit**. Route `capacity`/`used` are
//! required fields whose value may be `null` (unknown).
//!
//! Evaluation order is fixed so that unrelated missing data cannot change a logical consequence:
//! zero demand → eligibility → missing measurement → capacity and headroom bounds.

use crate::canonical::{digest, seal};
use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{
    as_array, as_object, check_keys, check_sources, child, index, nonneg_int, opt_str, req_str,
    required, string_list,
};
use crate::schema;
use crate::time::parse_utc;
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, BTreeSet};

/// Solver identity recorded in every allocation result.
pub const SOLVER: &str = "samya.capacity.single-route";

/// A measured integer quantity whose value may be unknown.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Measurement {
    /// `None` = unknown (not observed, expired or withheld by the caller).
    pub value: Option<u64>,
    /// When the value (or the last value, for an expired observation) was observed.
    pub observed_at: Option<String>,
    /// Why the value is missing or how it was obtained.
    pub note: Option<String>,
}

impl Measurement {
    fn parse(v: &Value, path: &str) -> Result<Self> {
        match v {
            Value::Null => Ok(Measurement {
                value: None,
                observed_at: None,
                note: None,
            }),
            Value::Number(_) => Ok(Measurement {
                value: Some(nonneg_int(v, path)?),
                observed_at: None,
                note: None,
            }),
            Value::Object(o) => {
                check_keys(o, &["value", "observed_at", "note"], path)?;
                let value = match required(o, "value", path)? {
                    Value::Null => None,
                    x => Some(nonneg_int(x, &child(path, "value"))?),
                };
                let observed_at = opt_str(o, "observed_at", path)?.map(str::to_owned);
                if let Some(t) = &observed_at {
                    parse_utc(t, &child(path, "observed_at"))?;
                }
                let note = opt_str(o, "note", path)?.map(str::to_owned);
                Ok(Measurement {
                    value,
                    observed_at,
                    note,
                })
            }
            other => Err(SamyaError::new(
                ErrorCode::Field,
                path,
                format!(
                    "expected an integer, null or a measurement object, found {}",
                    crate::json::type_name(other)
                ),
            )),
        }
    }
}

/// One directed route.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Route {
    /// Stable route ID.
    pub id: String,
    /// Endpoint capacity in the model unit.
    pub capacity: Measurement,
    /// Existing load in the model unit.
    pub used: Measurement,
    /// IDs of shared resources every request on this route also consumes (one unit per unit).
    pub resources: Vec<String>,
}

/// A shared resource with residual headroom.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Resource {
    /// Stable resource ID.
    pub id: String,
    /// Residual headroom in the model unit.
    pub headroom: Measurement,
}

/// A validated capacity model (`samya.capacity-model/1`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CapacityModel {
    /// Stable model ID.
    pub model_id: String,
    /// The single rate unit used by every quantity, e.g. `reads/min`.
    pub unit: String,
    /// Observation window `(start, end)` when declared.
    pub window: Option<(String, String)>,
    /// Routes by ID.
    pub routes: BTreeMap<String, Route>,
    /// Shared resources by ID.
    pub resources: BTreeMap<String, Resource>,
    /// SHA-256 of the model document's canonical JSON.
    pub sha256: String,
}

/// A validated outage scenario (`samya.outage-scenario/1`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OutageScenario {
    /// Stable scenario ID.
    pub scenario_id: String,
    /// The route that was lost, when named.
    pub lost_route: Option<String>,
    /// Displaced demand to re-route.
    pub demand: u64,
    /// Unit of `demand`; must equal the model unit.
    pub unit: String,
    /// Approved fallback route (exactly one in this release).
    pub fallback: String,
    /// Caller-supplied eligibility mask.
    pub eligibility: BTreeMap<String, bool>,
    /// Reference to the decision that established eligibility (e.g. a contract revision), kept verbatim.
    pub eligibility_ref: Option<String>,
    /// Evaluation instant, used to report the age of observations.
    pub as_of: Option<String>,
    /// SHA-256 of the scenario document's canonical JSON.
    pub sha256: String,
}

/// Result status of an allocation.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AllocationStatus {
    /// All displaced demand is recovered.
    Complete,
    /// Some demand (possibly all of it) stays unmet; quantities are known.
    Partial,
    /// A required input is unknown; quantities are null and the missing inputs are named.
    Unknown,
}

impl AllocationStatus {
    /// Stable string form.
    pub fn as_str(self) -> &'static str {
        match self {
            AllocationStatus::Complete => "complete",
            AllocationStatus::Partial => "partial",
            AllocationStatus::Unknown => "unknown",
        }
    }
}

fn parse_window(v: &Value, path: &str) -> Result<(String, String)> {
    let o = as_object(v, path)?;
    check_keys(o, &["start", "end"], path)?;
    let start = req_str(o, "start", path)?;
    let end = req_str(o, "end", path)?;
    let s = parse_utc(start, &child(path, "start"))?;
    let e = parse_utc(end, &child(path, "end"))?;
    if e <= s {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            path,
            "the window must end after it starts",
        ));
    }
    Ok((start.to_owned(), end.to_owned()))
}

/// Parse and validate a capacity model document.
pub fn parse_model(doc: &Value) -> Result<CapacityModel> {
    let path = "/model";
    schema::check(doc, schema::CAPACITY_MODEL, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema",
            "model_id",
            "unit",
            "window",
            "routes",
            "resources",
            "sources",
        ],
        path,
    )?;
    let model_id = req_str(o, "model_id", path)?.to_owned();
    let unit = req_str(o, "unit", path)?.to_owned();
    let window = match o.get("window") {
        None | Some(Value::Null) => None,
        Some(w) => Some(parse_window(w, &child(path, "window"))?),
    };
    check_sources(o, path)?;

    let mut resources = BTreeMap::new();
    if let Some(rv) = o.get("resources") {
        let rp = child(path, "resources");
        for (i, item) in as_array(rv, &rp)?.iter().enumerate() {
            let ip = index(&rp, i);
            let ro = as_object(item, &ip)?;
            check_keys(ro, &["id", "headroom"], &ip)?;
            let id = req_str(ro, "id", &ip)?.to_owned();
            let headroom =
                Measurement::parse(required(ro, "headroom", &ip)?, &child(&ip, "headroom"))?;
            if resources.contains_key(&id) {
                return Err(SamyaError::new(
                    ErrorCode::DuplicateId,
                    child(&ip, "id"),
                    format!("resource `{id}` is listed twice"),
                ));
            }
            resources.insert(id.clone(), Resource { id, headroom });
        }
    }

    let mut routes = BTreeMap::new();
    let rp = child(path, "routes");
    for (i, item) in as_array(required(o, "routes", path)?, &rp)?
        .iter()
        .enumerate()
    {
        let ip = index(&rp, i);
        let ro = as_object(item, &ip)?;
        check_keys(ro, &["id", "capacity", "used", "resources"], &ip)?;
        let id = req_str(ro, "id", &ip)?.to_owned();
        let capacity = Measurement::parse(required(ro, "capacity", &ip)?, &child(&ip, "capacity"))?;
        let used = Measurement::parse(required(ro, "used", &ip)?, &child(&ip, "used"))?;
        let uses = match ro.get("resources") {
            None => Vec::new(),
            Some(v) => {
                let up = child(&ip, "resources");
                let list = string_list(v, &up)?;
                for (j, r) in list.iter().enumerate() {
                    if !resources.contains_key(r) {
                        return Err(SamyaError::new(
                            ErrorCode::UnknownReference,
                            index(&up, j),
                            format!("route `{id}` uses unknown resource `{r}`"),
                        ));
                    }
                }
                list
            }
        };
        if routes.contains_key(&id) {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&ip, "id"),
                format!("route `{id}` is listed twice"),
            ));
        }
        routes.insert(
            id.clone(),
            Route {
                id,
                capacity,
                used,
                resources: uses,
            },
        );
    }
    if routes.is_empty() {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            rp,
            "a capacity model needs at least one route",
        ));
    }
    Ok(CapacityModel {
        model_id,
        unit,
        window,
        routes,
        resources,
        sha256: digest(doc),
    })
}

/// Parse and validate an outage scenario against its model.
pub fn parse_scenario(doc: &Value, model: &CapacityModel) -> Result<OutageScenario> {
    let path = "/scenario";
    schema::check(doc, schema::OUTAGE_SCENARIO, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema",
            "scenario_id",
            "model_sha256",
            "lost_route",
            "demand",
            "unit",
            "fallback_routes",
            "eligibility",
            "eligibility_ref",
            "as_of",
        ],
        path,
    )?;
    let scenario_id = req_str(o, "scenario_id", path)?.to_owned();
    if let Some(pin) = opt_str(o, "model_sha256", path)? {
        if pin != model.sha256 {
            return Err(SamyaError::new(
                ErrorCode::ModelDigestMismatch,
                child(path, "model_sha256"),
                "the scenario pins a different model digest",
            )
            .with_details(json!({"pinned": pin, "actual": model.sha256})));
        }
    }
    let demand = nonneg_int(required(o, "demand", path)?, &child(path, "demand"))?;
    let unit = req_str(o, "unit", path)?.to_owned();
    if unit != model.unit {
        return Err(SamyaError::new(
            ErrorCode::Units,
            child(path, "unit"),
            format!(
                "demand is in `{unit}` but the model is in `{}`; convert before allocating",
                model.unit
            ),
        ));
    }
    let fp = child(path, "fallback_routes");
    let fallbacks = string_list(required(o, "fallback_routes", path)?, &fp)?;
    for (j, r) in fallbacks.iter().enumerate() {
        if !model.routes.contains_key(r) {
            return Err(SamyaError::new(
                ErrorCode::UnknownReference,
                index(&fp, j),
                format!("fallback route `{r}` is not in the model"),
            ));
        }
    }
    let fallback = match fallbacks.as_slice() {
        [] => {
            return Err(SamyaError::new(
                ErrorCode::Domain,
                fp,
                "name the approved fallback route",
            ))
        }
        [one] => one.clone(),
        _ => {
            return Err(SamyaError::new(
                ErrorCode::UnsupportedFeature,
                fp,
                "allocation across several fallback routes is planned for 0.2; this release allocates to one",
            ))
        }
    };
    let lost_route = opt_str(o, "lost_route", path)?.map(str::to_owned);
    if lost_route.as_deref() == Some(fallback.as_str()) {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            child(path, "lost_route"),
            "the lost route cannot also be the fallback",
        ));
    }
    let ep = child(path, "eligibility");
    let mut eligibility = BTreeMap::new();
    for (route, v) in as_object(required(o, "eligibility", path)?, &ep)? {
        let p = child(&ep, route);
        if !model.routes.contains_key(route) {
            return Err(SamyaError::new(
                ErrorCode::UnknownReference,
                p,
                format!("eligibility names unknown route `{route}`"),
            ));
        }
        let b = v.as_bool().ok_or_else(|| {
            SamyaError::new(ErrorCode::Field, &p, "eligibility must be true or false")
        })?;
        eligibility.insert(route.clone(), b);
    }
    if !eligibility.contains_key(&fallback) {
        return Err(SamyaError::new(
            ErrorCode::Field,
            ep,
            format!("eligibility of fallback route `{fallback}` must be stated explicitly"),
        ));
    }
    let as_of = opt_str(o, "as_of", path)?.map(str::to_owned);
    if let Some(t) = &as_of {
        parse_utc(t, &child(path, "as_of"))?;
    }
    Ok(OutageScenario {
        scenario_id,
        lost_route,
        demand,
        unit,
        fallback,
        eligibility,
        eligibility_ref: opt_str(o, "eligibility_ref", path)?.map(str::to_owned),
        as_of,
        sha256: digest(doc),
    })
}

fn missing_entry(input: String, m: &Measurement, as_of: Option<&str>) -> Value {
    let age = match (m.observed_at.as_deref(), as_of) {
        (Some(obs), Some(now)) => {
            // Both were validated during parsing.
            let a = parse_utc(now, "").unwrap_or(0) - parse_utc(obs, "").unwrap_or(0);
            json!(a)
        }
        _ => Value::Null,
    };
    json!({
        "input": input,
        "reason": m.note.clone().unwrap_or_else(|| "unknown".to_owned()),
        "observed_at": m.observed_at,
        "age_s": age,
    })
}

/// Allocate displaced demand to the approved fallback. Returns the sealed `samya.allocation-result/1` JSON.
pub fn allocate(model: &CapacityModel, scenario: &OutageScenario) -> Value {
    let route = &model.routes[&scenario.fallback];
    let demand = scenario.demand;
    let eligible = scenario.eligibility[&scenario.fallback];

    let mut limiting: Vec<Value> = Vec::new();
    let mut missing: Vec<Value> = Vec::new();
    let (status, recovered, decided_by): (AllocationStatus, Option<u64>, &str) = if demand == 0 {
        (AllocationStatus::Complete, Some(0), "zero_demand")
    } else if !eligible {
        limiting.push(json!({"kind": "eligibility", "id": route.id, "available": 0}));
        (AllocationStatus::Partial, Some(0), "ineligible")
    } else {
        let as_of = scenario.as_of.as_deref();
        if route.capacity.value.is_none() {
            missing.push(missing_entry(
                format!("routes/{}/capacity", route.id),
                &route.capacity,
                as_of,
            ));
        }
        if route.used.value.is_none() {
            missing.push(missing_entry(
                format!("routes/{}/used", route.id),
                &route.used,
                as_of,
            ));
        }
        let uses: BTreeSet<&String> = route.resources.iter().collect();
        for r in &uses {
            let res = &model.resources[*r];
            if res.headroom.value.is_none() {
                missing.push(missing_entry(
                    format!("resources/{}/headroom", res.id),
                    &res.headroom,
                    as_of,
                ));
            }
        }
        if !missing.is_empty() {
            (AllocationStatus::Unknown, None, "missing_measurement")
        } else {
            let (c, u) = (
                route.capacity.value.unwrap_or(0),
                route.used.value.unwrap_or(0),
            );
            let spare = c.saturating_sub(u);
            let mut bounds: Vec<(&str, &str, u64)> = vec![("route_capacity", &route.id, spare)];
            for r in &uses {
                bounds.push((
                    "shared_resource",
                    r.as_str(),
                    model.resources[*r].headroom.value.unwrap_or(0),
                ));
            }
            let x = bounds.iter().map(|b| b.2).fold(demand, u64::min);
            if x < demand {
                for (kind, id, available) in &bounds {
                    if *available == x {
                        limiting.push(json!({"kind": kind, "id": id, "available": available}));
                    }
                }
            }
            let status = if x == demand {
                AllocationStatus::Complete
            } else {
                AllocationStatus::Partial
            };
            (status, Some(x), "capacity_bound")
        }
    };

    let mut assumptions = vec![
        "one approved fallback route; eligibility supplied by the caller".to_owned(),
        "equal cost per request; every request on the route consumes one unit of each listed shared resource".to_owned(),
        "integer rates in one unit over one frozen window".to_owned(),
    ];
    if model.window.is_none() {
        assumptions.push("no observation window declared in the model".to_owned());
    }
    if let (Some(c), Some(u)) = (route.capacity.value, route.used.value) {
        if u > c {
            assumptions.push(format!(
                "route `{}` is already over capacity by {}; its spare capacity is taken as 0",
                route.id,
                u - c
            ));
        }
    }

    let unmet = recovered.map(|x| demand - x);
    let input_sha256 = digest(&json!({"model": model.sha256, "scenario": scenario.sha256}));
    let mut result = Map::new();
    result.insert(
        "schema".into(),
        json!(schema::tag(schema::ALLOCATION_RESULT)),
    );
    result.insert("status".into(), json!(status.as_str()));
    result.insert("decided_by".into(), json!(decided_by));
    result.insert("unit".into(), json!(scenario.unit));
    result.insert("demand".into(), json!(demand));
    result.insert("recovered".into(), json!(recovered));
    result.insert("unmet".into(), json!(unmet));
    result.insert(
        "allocations".into(),
        json!([{"route": route.id, "recovered": recovered}]),
    );
    result.insert("limiting".into(), Value::Array(limiting));
    result.insert("missing_inputs".into(), Value::Array(missing));
    result.insert("assumptions".into(), json!(assumptions));
    result.insert("model_id".into(), json!(model.model_id));
    result.insert("scenario_id".into(), json!(scenario.scenario_id));
    result.insert("lost_route".into(), json!(scenario.lost_route));
    result.insert("eligibility_ref".into(), json!(scenario.eligibility_ref));
    result.insert(
        "window".into(),
        match &model.window {
            Some((s, e)) => json!({"start": s, "end": e}),
            None => Value::Null,
        },
    );
    result.insert(
        "solver".into(),
        json!({"name": SOLVER, "version": crate::VERSION}),
    );
    result.insert("model_sha256".into(), json!(model.sha256));
    result.insert("scenario_sha256".into(), json!(scenario.sha256));
    result.insert("input_sha256".into(), json!(input_sha256));
    seal(Value::Object(result))
}

/// Validate both documents and allocate.
pub fn allocate_documents(model: &Value, scenario: &Value) -> Result<Value> {
    let m = parse_model(model)?;
    let s = parse_scenario(scenario, &m)?;
    Ok(allocate(&m, &s))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn model(capacity: Value, used: Value, headroom: Option<Value>) -> Value {
        let mut m = json!({
            "schema": "samya.capacity-model/1",
            "model_id": "guide",
            "unit": "reads/min",
            "routes": [{"id": "mirror", "capacity": capacity, "used": used}],
        });
        if let Some(h) = headroom {
            m["resources"] = json!([{"id": "index", "headroom": h}]);
            m["routes"][0]["resources"] = json!(["index"]);
        }
        m
    }

    fn scenario(demand: u64, eligible: bool) -> Value {
        json!({
            "schema": "samya.outage-scenario/1",
            "scenario_id": "s",
            "lost_route": "primary",
            "demand": demand,
            "unit": "reads/min",
            "fallback_routes": ["mirror"],
            "eligibility": {"mirror": eligible},
        })
    }

    fn run(m: Value, s: Value) -> Value {
        allocate_documents(&m, &s).unwrap()
    }

    /// SAM-CAPACITY-AC01

    #[test]
    fn ac01_one_route_thirty_fifty_thirty_five() {
        let r = run(model(json!(50), json!(35), None), scenario(30, true));
        assert_eq!(r["status"], "partial");
        assert_eq!(r["recovered"], 15);
        assert_eq!(r["unmet"], 15);
        assert_eq!(r["limiting"][0]["kind"], "route_capacity");
    }

    /// SAM-CAPACITY-AC02

    #[test]
    fn ac02_shared_headroom_six() {
        let r = run(
            model(json!(50), json!(35), Some(json!(6))),
            scenario(30, true),
        );
        assert_eq!((&r["recovered"], &r["unmet"]), (&json!(6), &json!(24)));
        assert_eq!(r["limiting"][0]["id"], "index");
    }

    /// SAM-CAPACITY-AC03

    #[test]
    fn ac03_ineligible_with_missing_capacity() {
        let r = run(model(Value::Null, json!(35), None), scenario(30, false));
        assert_eq!(r["status"], "partial");
        assert_eq!((&r["recovered"], &r["unmet"]), (&json!(0), &json!(30)));
        assert_eq!(r["decided_by"], "ineligible");
    }

    /// SAM-CAPACITY-AC04

    #[test]
    fn ac04_unknown_names_missing_input_and_age() {
        let mut m = model(json!(50), json!(35), None);
        m["routes"][0]["capacity"] =
            json!({"value": null, "observed_at": "2026-01-01T00:00:00Z", "note": "expired"});
        let mut s = scenario(30, true);
        s["as_of"] = json!("2026-01-01T00:10:00Z");
        let r = run(m, s);
        assert_eq!(r["status"], "unknown");
        assert!(r["recovered"].is_null() && r["unmet"].is_null());
        assert_eq!(r["missing_inputs"][0]["input"], "routes/mirror/capacity");
        assert_eq!(r["missing_inputs"][0]["reason"], "expired");
        assert_eq!(r["missing_inputs"][0]["age_s"], 600);
        let r = run(
            model(json!(50), json!(35), Some(Value::Null)),
            scenario(30, true),
        );
        assert_eq!(r["missing_inputs"][0]["input"], "resources/index/headroom");
    }

    /// SAM-CAPACITY-AC05

    #[test]
    fn ac05_zero_demand_needs_no_measurements() {
        let r = run(
            model(Value::Null, Value::Null, Some(Value::Null)),
            scenario(0, true),
        );
        assert_eq!(r["status"], "complete");
        assert_eq!((&r["recovered"], &r["unmet"]), (&json!(0), &json!(0)));
    }

    #[test]
    fn omitted_null_and_zero_headroom_differ() {
        let omitted = run(model(json!(50), json!(35), None), scenario(30, true));
        let unknown = run(
            model(json!(50), json!(35), Some(Value::Null)),
            scenario(30, true),
        );
        let zero = run(
            model(json!(50), json!(35), Some(json!(0))),
            scenario(30, true),
        );
        assert_eq!(omitted["recovered"], 15);
        assert_eq!(unknown["status"], "unknown");
        assert_eq!(zero["status"], "partial");
        assert_eq!(zero["recovered"], 0);
    }

    #[test]
    fn deterministic_digests() {
        let a = run(model(json!(50), json!(35), None), scenario(30, true));
        let b = run(model(json!(50), json!(35), None), scenario(30, true));
        assert_eq!(a, b);
        assert_eq!(a["result_sha256"].as_str().unwrap().len(), 64);
    }

    #[test]
    fn validation_errors() {
        let e = allocate_documents(&model(json!(-1), json!(35), None), &scenario(30, true))
            .unwrap_err();
        assert_eq!(e.code, ErrorCode::NegativeQuantity);
        let mut s = scenario(30, true);
        s["unit"] = json!("reads/s");
        let e = allocate_documents(&model(json!(50), json!(35), None), &s).unwrap_err();
        assert_eq!(e.code, ErrorCode::Units);
        let mut m = model(json!(50), json!(35), None);
        m["routes"] =
            json!([{"id": "a", "capacity": 1, "used": 0}, {"id": "a", "capacity": 1, "used": 0}]);
        assert_eq!(parse_model(&m).unwrap_err().code, ErrorCode::DuplicateId);
        let mut s = scenario(30, true);
        s["eligibility"] = json!({});
        let e = allocate_documents(&model(json!(50), json!(35), None), &s).unwrap_err();
        assert_eq!(e.code, ErrorCode::Field);
        let mut s = scenario(30, true);
        s["model_sha256"] = json!("0".repeat(64));
        let e = allocate_documents(&model(json!(50), json!(35), None), &s).unwrap_err();
        assert_eq!(e.code, ErrorCode::ModelDigestMismatch);
    }
}
