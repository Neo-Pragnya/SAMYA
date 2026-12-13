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
//!
//! Stage B (SAM-RESOURCE) generalizes the model: several fallback routes, per-route resource-use vectors with
//! integer amounts, rate and concurrency resources with units, per-route costs and declared latency bounds. A
//! problem that uses none of these keeps the single-route path above, byte for byte; any other problem goes to
//! [`crate::resource`].

use crate::canon::{digest, seal};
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
    /// Stage B: resource-use vector with integer amounts (and occupancy for concurrency resources).
    pub uses: Vec<Use>,
    /// Stage B: cost per unit of allocated demand, in the model's `cost_unit`.
    pub cost: Option<u64>,
    /// Stage B: declared latency components in milliseconds (`None` when not declared).
    pub latency_ms: Option<Vec<LatencyComponent>>,
}

/// How a resource's headroom is measured.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ResourceKind {
    /// A rate over the same period as the model unit (for example index calls per minute).
    Rate,
    /// A count of slots held concurrently (for example pool connections).
    Concurrency,
}

impl ResourceKind {
    /// Stable string form.
    pub fn as_str(self) -> &'static str {
        match self {
            ResourceKind::Rate => "rate",
            ResourceKind::Concurrency => "concurrency",
        }
    }
}

/// A shared resource with residual headroom.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Resource {
    /// Stable resource ID.
    pub id: String,
    /// Residual headroom in the model unit.
    pub headroom: Measurement,
    /// Stage B: the headroom's unit when it differs from the model unit.
    pub unit: Option<String>,
    /// Stage B: rate (default) or concurrency.
    pub kind: ResourceKind,
}

impl Resource {
    /// True when the resource is a Stage A resource: a rate in the model unit.
    pub fn is_plain(&self) -> bool {
        self.unit.is_none() && self.kind == ResourceKind::Rate
    }
}

/// One entry of a route's resource-use vector.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Use {
    /// Resource ID.
    pub resource: String,
    /// Resource units consumed per unit of allocated demand (integer, at least 1).
    pub amount: u64,
    /// Seconds one request holds one slot, for concurrency resources (may be unknown).
    pub occupancy_s: Option<Measurement>,
}

/// Whether a latency component is a guaranteed upper bound or only a statistic.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LatencyKind {
    /// A deterministic upper bound: usable for a guaranteed-on-time projection.
    UpperBound,
    /// A mean: supports a forecast, not a guarantee.
    Mean,
    /// An empirical distribution summary: supports a forecast, not a guarantee.
    Distribution,
}

/// One declared latency component of a route.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LatencyComponent {
    /// Component name (queue, service, network, ...).
    pub component: String,
    /// Milliseconds (may be unknown).
    pub value: Measurement,
    /// Kind of figure.
    pub kind: LatencyKind,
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
    /// Stage B: unit of route costs, required when any route declares a cost.
    pub cost_unit: Option<String>,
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
    /// The first approved fallback route (the only one on the single-route path).
    pub fallback: String,
    /// Stage B: every approved fallback route, in the declared stable order.
    pub fallbacks: Vec<String>,
    /// Stage B: remaining deadline in milliseconds for the guaranteed-on-time projection.
    pub deadline_ms: Option<u64>,
    /// Stage B: search budget of the multi-route solver (nodes).
    pub max_search_nodes: Option<u64>,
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
    /// Stage B: the multi-route search budget ran out; the best feasible allocation found is reported.
    ResourceLimited,
}

impl AllocationStatus {
    /// Stable string form.
    pub fn as_str(self) -> &'static str {
        match self {
            AllocationStatus::Complete => "complete",
            AllocationStatus::Partial => "partial",
            AllocationStatus::Unknown => "unknown",
            AllocationStatus::ResourceLimited => "resource_limited",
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
            "cost_unit",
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
            check_keys(ro, &["id", "headroom", "unit", "kind"], &ip)?;
            let id = req_str(ro, "id", &ip)?.to_owned();
            let headroom =
                Measurement::parse(required(ro, "headroom", &ip)?, &child(&ip, "headroom"))?;
            let (unit_r, kind) = parse_resource_extension(ro, &ip, &unit)?;
            if resources.contains_key(&id) {
                return Err(SamyaError::new(
                    ErrorCode::DuplicateId,
                    child(&ip, "id"),
                    format!("resource `{id}` is listed twice"),
                ));
            }
            resources.insert(
                id.clone(),
                Resource {
                    id,
                    headroom,
                    unit: unit_r,
                    kind,
                },
            );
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
        check_keys(
            ro,
            &[
                "id",
                "capacity",
                "used",
                "resources",
                "uses",
                "cost",
                "latency_ms",
            ],
            &ip,
        )?;
        let id = req_str(ro, "id", &ip)?.to_owned();
        let capacity = Measurement::parse(required(ro, "capacity", &ip)?, &child(&ip, "capacity"))?;
        let used = Measurement::parse(required(ro, "used", &ip)?, &child(&ip, "used"))?;
        let uses = match ro.get("resources") {
            None => Vec::new(),
            Some(v) => {
                let up = child(&ip, "resources");
                let list = string_list(v, &up)?;
                for (j, r) in list.iter().enumerate() {
                    match resources.get(r) {
                        None => {
                            return Err(SamyaError::new(
                                ErrorCode::UnknownReference,
                                index(&up, j),
                                format!("route `{id}` uses unknown resource `{r}`"),
                            ))
                        }
                        Some(res) => check_plain_use(res, &index(&up, j), &unit)?,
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
        let ext = parse_route_extension(ro, &ip, &id, &uses, &resources, &unit)?;
        routes.insert(
            id.clone(),
            Route {
                id,
                capacity,
                used,
                resources: uses,
                uses: ext.0,
                cost: ext.1,
                latency_ms: ext.2,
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
    let cost_unit = opt_str(o, "cost_unit", path)?.map(str::to_owned);
    if cost_unit.is_none() {
        if let Some(r) = routes.values().find(|r| r.cost.is_some()) {
            return Err(SamyaError::new(
                ErrorCode::Units,
                child(path, "cost_unit"),
                format!(
                    "route `{}` declares a cost but the model declares no cost_unit",
                    r.id
                ),
            ));
        }
    }
    Ok(CapacityModel {
        model_id,
        unit,
        window,
        routes,
        resources,
        cost_unit,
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
            "deadline_ms",
            "max_search_nodes",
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
    let fallback = match fallbacks.first() {
        None => {
            return Err(SamyaError::new(
                ErrorCode::Domain,
                fp,
                "name the approved fallback route",
            ))
        }
        Some(first) => first.clone(),
    };
    let lost_route = opt_str(o, "lost_route", path)?.map(str::to_owned);
    if lost_route
        .as_deref()
        .is_some_and(|l| fallbacks.iter().any(|f| f == l))
    {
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
    if let Some(f) = fallbacks.iter().find(|f| !eligibility.contains_key(*f)) {
        return Err(SamyaError::new(
            ErrorCode::Field,
            ep,
            format!("eligibility of fallback route `{f}` must be stated explicitly"),
        ));
    }
    let deadline_ms = match o.get("deadline_ms") {
        None | Some(Value::Null) => None,
        Some(v) => Some(nonneg_int(v, &child(path, "deadline_ms"))?),
    };
    let max_search_nodes = match o.get("max_search_nodes") {
        None | Some(Value::Null) => None,
        Some(v) => {
            let p = child(path, "max_search_nodes");
            let n = nonneg_int(v, &p)?;
            if n == 0 {
                return Err(SamyaError::new(
                    ErrorCode::Domain,
                    p,
                    "the search budget must be at least 1 node",
                ));
            }
            Some(n)
        }
    };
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
        fallbacks,
        deadline_ms,
        max_search_nodes,
        eligibility,
        eligibility_ref: opt_str(o, "eligibility_ref", path)?.map(str::to_owned),
        as_of,
        sha256: digest(doc),
    })
}

pub(crate) fn missing_entry(input: String, m: &Measurement, as_of: Option<&str>) -> Value {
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
    seal(allocate_body(model, scenario))
}

/// Allocate and return the sealed result as canonical JSON text, written and hashed once.
pub fn allocate_text(model: &CapacityModel, scenario: &OutageScenario) -> String {
    crate::canon::seal_text(allocate_body(model, scenario)).0
}

/// True when the problem uses only Stage A features, so the single-route path answers it.
pub fn is_single_route(model: &CapacityModel, scenario: &OutageScenario) -> bool {
    if scenario.fallbacks.len() != 1
        || scenario.deadline_ms.is_some()
        || scenario.max_search_nodes.is_some()
    {
        return false;
    }
    let route = &model.routes[&scenario.fallback];
    route.uses.is_empty()
        && route.cost.is_none()
        && route.latency_ms.is_none()
        && route
            .resources
            .iter()
            .all(|r| model.resources[r].is_plain())
}

/// The unsealed result object: the single-route path for Stage A problems, the multi-route solver otherwise.
pub fn allocate_body(model: &CapacityModel, scenario: &OutageScenario) -> Map<String, Value> {
    if is_single_route(model, scenario) {
        single_route_body(model, scenario)
    } else {
        crate::resource::solve_body(model, scenario)
    }
}

fn single_route_body(model: &CapacityModel, scenario: &OutageScenario) -> Map<String, Value> {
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
    result
}

/// Validate both documents and allocate.
pub fn allocate_documents(model: &Value, scenario: &Value) -> Result<Value> {
    let m = parse_model(model)?;
    let s = parse_scenario(scenario, &m)?;
    Ok(allocate(&m, &s))
}

/// Validate both documents and allocate; the sealed result as canonical JSON text.
pub fn allocate_documents_text(model: &Value, scenario: &Value) -> Result<String> {
    let m = parse_model(model)?;
    let s = parse_scenario(scenario, &m)?;
    Ok(allocate_text(&m, &s))
}

/// The time base, in seconds, of a rate unit `<thing>/<period>` (`min`, `s`, `h`, ...).
pub fn period_seconds(unit: &str) -> Option<u64> {
    let (_, period) = unit.rsplit_once('/')?;
    match period.trim() {
        "s" | "sec" | "second" => Some(1),
        "min" | "minute" => Some(60),
        "h" | "hr" | "hour" => Some(3_600),
        "d" | "day" => Some(86_400),
        _ => None,
    }
}

fn period_of(unit: &str) -> Option<&str> {
    unit.rsplit_once('/').map(|(_, p)| p.trim())
}

fn parse_resource_extension(
    ro: &Map<String, Value>,
    ip: &str,
    model_unit: &str,
) -> Result<(Option<String>, ResourceKind)> {
    let unit = opt_str(ro, "unit", ip)?.map(str::to_owned);
    let kind = match opt_str(ro, "kind", ip)? {
        None | Some("rate") => ResourceKind::Rate,
        Some("concurrency") => ResourceKind::Concurrency,
        Some(other) => {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(ip, "kind"),
                format!("resource kind must be \"rate\" or \"concurrency\", found `{other}`"),
            ))
        }
    };
    match (kind, &unit) {
        (ResourceKind::Concurrency, None) => Err(SamyaError::new(
            ErrorCode::Units,
            child(ip, "unit"),
            "a concurrency resource must declare its unit (for example \"slots\")",
        )),
        (ResourceKind::Rate, Some(u)) if u != model_unit && period_of(u) != period_of(model_unit) => {
            Err(SamyaError::new(
                ErrorCode::Units,
                child(ip, "unit"),
                format!(
                    "rate resource unit `{u}` is over a different period from the model unit `{model_unit}`; convert first"
                ),
            ))
        }
        _ => Ok((unit, kind)),
    }
}

/// A Stage A `resources` entry consumes one resource unit per unit of demand: only a rate resource can say so.
fn check_plain_use(res: &Resource, path: &str, model_unit: &str) -> Result<()> {
    if res.kind == ResourceKind::Concurrency {
        return Err(SamyaError::new(
            ErrorCode::Units,
            path,
            format!(
                "resource `{}` is measured in `{}` (concurrency) but the model allocates `{model_unit}`; \
                 list it under `uses` with an `occupancy_s` to convert",
                res.id,
                res.unit.as_deref().unwrap_or("slots")
            ),
        ));
    }
    Ok(())
}

type RouteExtension = (Vec<Use>, Option<u64>, Option<Vec<LatencyComponent>>);

fn parse_route_extension(
    ro: &Map<String, Value>,
    ip: &str,
    id: &str,
    plain: &[String],
    resources: &BTreeMap<String, Resource>,
    model_unit: &str,
) -> Result<RouteExtension> {
    let mut uses = Vec::new();
    if let Some(v) = ro.get("uses") {
        let up = child(ip, "uses");
        let mut seen: BTreeSet<String> = plain.iter().cloned().collect();
        for (j, item) in as_array(v, &up)?.iter().enumerate() {
            let jp = index(&up, j);
            let uo = as_object(item, &jp)?;
            check_keys(uo, &["resource", "amount", "occupancy_s"], &jp)?;
            let rid = req_str(uo, "resource", &jp)?.to_owned();
            let Some(res) = resources.get(&rid) else {
                return Err(SamyaError::new(
                    ErrorCode::UnknownReference,
                    child(&jp, "resource"),
                    format!("route `{id}` uses unknown resource `{rid}`"),
                ));
            };
            if !seen.insert(rid.clone()) {
                return Err(SamyaError::new(
                    ErrorCode::DuplicateId,
                    child(&jp, "resource"),
                    format!("route `{id}` lists resource `{rid}` twice"),
                ));
            }
            let amount = match uo.get("amount") {
                None => 1,
                Some(a) => {
                    let ap = child(&jp, "amount");
                    let n = nonneg_int(a, &ap)?;
                    if n == 0 {
                        return Err(SamyaError::new(
                            ErrorCode::Domain,
                            ap,
                            "a listed use must consume at least 1 unit; remove the entry instead",
                        ));
                    }
                    n
                }
            };
            let occupancy_s = match (res.kind, uo.get("occupancy_s")) {
                (ResourceKind::Rate, None) => None,
                (ResourceKind::Rate, Some(_)) => {
                    return Err(SamyaError::new(
                        ErrorCode::Units,
                        child(&jp, "occupancy_s"),
                        format!("`{rid}` is a rate resource; occupancy applies to concurrency resources only"),
                    ))
                }
                (ResourceKind::Concurrency, None) => {
                    return Err(SamyaError::new(
                        ErrorCode::Units,
                        child(&jp, "occupancy_s"),
                        format!(
                            "resource `{rid}` is measured in `{}` but the model allocates `{model_unit}`: \
                             give occupancy_s (null if unknown) to convert slots into a rate",
                            res.unit.as_deref().unwrap_or("slots")
                        ),
                    ))
                }
                (ResourceKind::Concurrency, Some(m)) => {
                    if period_seconds(model_unit).is_none() {
                        return Err(SamyaError::new(
                            ErrorCode::Units,
                            child(&jp, "occupancy_s"),
                            format!("the model unit `{model_unit}` has no known period (/s, /min, /h, /d) to convert slots"),
                        ));
                    }
                    Some(Measurement::parse(m, &child(&jp, "occupancy_s"))?)
                }
            };
            uses.push(Use {
                resource: rid,
                amount,
                occupancy_s,
            });
        }
    }
    let cost = match ro.get("cost") {
        None | Some(Value::Null) => None,
        Some(v) => Some(nonneg_int(v, &child(ip, "cost"))?),
    };
    let latency_ms = match ro.get("latency_ms") {
        None => None,
        Some(v) => {
            let lp = child(ip, "latency_ms");
            let mut out = Vec::new();
            let mut names = BTreeSet::new();
            for (j, item) in as_array(v, &lp)?.iter().enumerate() {
                let jp = index(&lp, j);
                let lo = as_object(item, &jp)?;
                check_keys(lo, &["component", "value", "kind"], &jp)?;
                let component = req_str(lo, "component", &jp)?.to_owned();
                if !names.insert(component.clone()) {
                    return Err(SamyaError::new(
                        ErrorCode::DuplicateId,
                        child(&jp, "component"),
                        format!("latency component `{component}` is listed twice"),
                    ));
                }
                let value = Measurement::parse(required(lo, "value", &jp)?, &child(&jp, "value"))?;
                let kind = match req_str(lo, "kind", &jp)? {
                    "upper_bound" => LatencyKind::UpperBound,
                    "mean" => LatencyKind::Mean,
                    "distribution" => LatencyKind::Distribution,
                    other => {
                        return Err(SamyaError::new(
                            ErrorCode::Field,
                            child(&jp, "kind"),
                            format!("latency kind must be upper_bound, mean or distribution, found `{other}`"),
                        ))
                    }
                };
                out.push(LatencyComponent {
                    component,
                    value,
                    kind,
                });
            }
            Some(out)
        }
    };
    Ok((uses, cost, latency_ms))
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
