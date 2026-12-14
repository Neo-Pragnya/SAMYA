//! SAM-LOGISTICS: on-time recovery of one integral commodity on a time-expanded network.
//!
//! A vertex is a facility at an instant (UTC, whole seconds). Declared arcs (transport, handling or holdover)
//! join a departure vertex to an arrival vertex with an integer capacity and a nonnegative integer cost per unit.
//! Goods may wait at a facility: consecutive instants of a facility are joined by holdover arcs whose capacity is
//! the facility's storage (unbounded when not declared). A vertex capacity (for example a shared dock) limits the
//! units passing through that facility-time vertex.
//!
//! Supply enters at origin vertices. A delivery names a facility and an **inclusive** deadline: a unit counts as
//! on time when it reaches that facility at an instant `t ≤ deadline` (seconds resolution, so `12:00:00` is on
//! time for a noon deadline and `12:00:01` is late). Units that cannot reach any delivery in time are
//! `unmet_by_cutoff`; they stay in the accounting (`supply = on_time + unmet_by_cutoff`).
//!
//! Objective, lexicographic: maximize on-time units; then minimize total cost; then minimize
//! `Σ rank(arc) · flow(arc)`, where `rank` is the 1-based position of a declared arc in the scenario's
//! `tie_order` (default: arc IDs in sorted order). Solved exactly by [`crate::flow`].
//!
//! Unknown capacities (`null`) are bounded as in [`crate::resource`]: the solver evaluates the network with each
//! unknown at 0 and at unbounded. Equal on-time totals give a known answer from the pessimistic network; different
//! totals give `unknown` with both totals as bounds and the missing inputs named.

use crate::canon::digest;
use crate::capacity::{missing_entry, Measurement};
use crate::error::{ErrorCode, Result, SamyaError};
use crate::flow::{Cost, Network, INF};
use crate::json::{
    as_array, as_object, check_keys, check_sources, child, index, nonneg_int, opt_str, req_str,
    required, string_list,
};
use crate::schema;
use crate::time::parse_utc;
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, BTreeSet};

/// Solver identity recorded in logistics results.
pub const SOLVER: &str = "samya.logistics.successive-shortest-paths";

/// Model envelope.
pub const LOGISTICS_MODEL: &str = "samya.logistics-model";
/// Scenario envelope.
pub const SHIPMENT_SCENARIO: &str = "samya.shipment-scenario";
/// Result envelope.
pub const LOGISTICS_RESULT: &str = "samya.logistics-result";

/// A declared arc.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Arc {
    /// Stable ID.
    pub id: String,
    /// `transport`, `handling` or `holdover`.
    pub kind: String,
    /// Departure facility.
    pub from: String,
    /// Departure instant (Unix seconds) and its text.
    pub depart: (i64, String),
    /// Arrival facility.
    pub to: String,
    /// Arrival instant (Unix seconds) and its text.
    pub arrive: (i64, String),
    /// Capacity in quantity units (may be unknown).
    pub capacity: Measurement,
    /// Cost per unit in the cost unit.
    pub cost: u64,
}

/// A validated logistics model.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LogisticsModel {
    /// Stable model ID.
    pub model_id: String,
    /// Unit of every quantity (for example `pallets`).
    pub quantity_unit: String,
    /// Unit of arc costs.
    pub cost_unit: String,
    /// Facilities with their storage capacity (`None` = unbounded storage).
    pub facilities: BTreeMap<String, Option<Measurement>>,
    /// Arcs by ID.
    pub arcs: BTreeMap<String, Arc>,
    /// Vertex capacities: `(facility, instant)` → (capacity, instant text).
    pub vertex_capacities: BTreeMap<(String, i64), (Measurement, String)>,
    /// Digest of the model document.
    pub sha256: String,
}

/// A supply entry.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Supply {
    /// Stable ID.
    pub id: String,
    /// Origin facility.
    pub facility: String,
    /// Instant (seconds) and text.
    pub at: (i64, String),
    /// Units.
    pub quantity: u64,
}

/// A delivery entry.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Delivery {
    /// Stable ID.
    pub id: String,
    /// Destination facility.
    pub facility: String,
    /// Inclusive deadline (seconds) and text.
    pub deadline: (i64, String),
    /// Optional cap on units this delivery accepts.
    pub quantity: Option<u64>,
}

/// Arcs the flow solves' shortest-path searches may examine when the scenario does not set `max_flow_work`.
pub const DEFAULT_MAX_FLOW_WORK: u64 = 100_000_000;

/// A validated shipment scenario.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ShipmentScenario {
    /// Stable scenario ID.
    pub scenario_id: String,
    /// Supplies.
    pub supply: Vec<Supply>,
    /// Deliveries.
    pub deliveries: Vec<Delivery>,
    /// Declared stable tie order of arcs.
    pub tie_order: Vec<String>,
    /// Evaluation instant for observation ages.
    pub as_of: Option<String>,
    /// Work budget of the flow solves (`None`: [`DEFAULT_MAX_FLOW_WORK`]).
    pub max_flow_work: Option<u64>,
    /// Digest of the scenario document.
    pub sha256: String,
}

/// `YYYY-MM-DDTHH:MM:SSZ` for Unix seconds (inverse of [`parse_utc`] on valid input).
pub fn utc_text(secs: i64) -> String {
    let days = secs.div_euclid(86_400);
    let rem = secs.rem_euclid(86_400);
    // Civil date from days since 1970-01-01 (proleptic Gregorian).
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = yoe + era * 400 + i64::from(m <= 2);
    format!(
        "{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}Z",
        rem / 3_600,
        rem % 3_600 / 60,
        rem % 60
    )
}

fn instant(o: &Map<String, Value>, key: &str, path: &str) -> Result<(i64, String)> {
    let text = req_str(o, key, path)?;
    Ok((parse_utc(text, &child(path, key))?, text.to_owned()))
}

fn measurement(v: &Value, path: &str) -> Result<Measurement> {
    match v {
        Value::Null => Ok(Measurement {
            value: None,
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
            Ok(Measurement {
                value,
                observed_at,
                note: opt_str(o, "note", path)?.map(str::to_owned),
            })
        }
        other => Ok(Measurement {
            value: Some(nonneg_int(other, path)?),
            observed_at: None,
            note: None,
        }),
    }
}

/// Parse and validate a logistics model.
pub fn parse_model(doc: &Value) -> Result<LogisticsModel> {
    let path = "/model";
    schema::check(doc, LOGISTICS_MODEL, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema",
            "model_id",
            "quantity_unit",
            "cost_unit",
            "time_resolution",
            "facilities",
            "arcs",
            "vertex_capacities",
            "sources",
        ],
        path,
    )?;
    check_sources(o, path)?;
    if let Some(r) = opt_str(o, "time_resolution", path)? {
        if r != "s" {
            return Err(SamyaError::new(
                ErrorCode::Units,
                child(path, "time_resolution"),
                "this release supports seconds resolution (\"s\") only",
            ));
        }
    }
    let mut facilities = BTreeMap::new();
    let fp = child(path, "facilities");
    for (i, item) in as_array(required(o, "facilities", path)?, &fp)?
        .iter()
        .enumerate()
    {
        let ip = index(&fp, i);
        let fo = as_object(item, &ip)?;
        check_keys(fo, &["id", "storage"], &ip)?;
        let id = req_str(fo, "id", &ip)?.to_owned();
        let storage = match fo.get("storage") {
            None => None,
            Some(v) => Some(measurement(v, &child(&ip, "storage"))?),
        };
        if facilities.insert(id.clone(), storage).is_some() {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&ip, "id"),
                format!("facility `{id}` is listed twice"),
            ));
        }
    }
    let known = |f: &str, p: &str| -> Result<()> {
        if facilities.contains_key(f) {
            Ok(())
        } else {
            Err(SamyaError::new(
                ErrorCode::UnknownReference,
                p,
                format!("unknown facility `{f}`"),
            ))
        }
    };
    let mut arcs = BTreeMap::new();
    let ap = child(path, "arcs");
    for (i, item) in as_array(required(o, "arcs", path)?, &ap)?
        .iter()
        .enumerate()
    {
        let ip = index(&ap, i);
        let ao = as_object(item, &ip)?;
        check_keys(
            ao,
            &[
                "id", "kind", "from", "depart", "to", "arrive", "capacity", "cost",
            ],
            &ip,
        )?;
        let id = req_str(ao, "id", &ip)?.to_owned();
        let kind = req_str(ao, "kind", &ip)?.to_owned();
        if !["transport", "handling", "holdover"].contains(&kind.as_str()) {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(&ip, "kind"),
                "kind must be transport, handling or holdover",
            ));
        }
        let from = req_str(ao, "from", &ip)?.to_owned();
        let to = req_str(ao, "to", &ip)?.to_owned();
        known(&from, &child(&ip, "from"))?;
        known(&to, &child(&ip, "to"))?;
        let depart = instant(ao, "depart", &ip)?;
        let arrive = instant(ao, "arrive", &ip)?;
        if arrive.0 < depart.0 {
            return Err(SamyaError::new(
                ErrorCode::Domain,
                child(&ip, "arrive"),
                format!("arc `{id}` arrives before it departs"),
            ));
        }
        if from == to && arrive.0 == depart.0 {
            return Err(SamyaError::new(
                ErrorCode::Domain,
                &ip,
                format!("arc `{id}` joins a vertex to itself"),
            ));
        }
        if kind == "holdover" && from != to {
            return Err(SamyaError::new(
                ErrorCode::Domain,
                &ip,
                format!("holdover arc `{id}` must stay at one facility"),
            ));
        }
        let capacity = measurement(required(ao, "capacity", &ip)?, &child(&ip, "capacity"))?;
        let cost = match ao.get("cost") {
            None => 0,
            Some(c) => nonneg_int(c, &child(&ip, "cost"))?,
        };
        let arc = Arc {
            id: id.clone(),
            kind,
            from,
            depart,
            to,
            arrive,
            capacity,
            cost,
        };
        if arcs.insert(id.clone(), arc).is_some() {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&ip, "id"),
                format!("arc `{id}` is listed twice"),
            ));
        }
    }
    let mut vertex_capacities = BTreeMap::new();
    if let Some(v) = o.get("vertex_capacities") {
        let vp = child(path, "vertex_capacities");
        for (i, item) in as_array(v, &vp)?.iter().enumerate() {
            let ip = index(&vp, i);
            let vo = as_object(item, &ip)?;
            check_keys(vo, &["facility", "at", "capacity"], &ip)?;
            let f = req_str(vo, "facility", &ip)?.to_owned();
            known(&f, &child(&ip, "facility"))?;
            let at = instant(vo, "at", &ip)?;
            let cap = measurement(required(vo, "capacity", &ip)?, &child(&ip, "capacity"))?;
            if vertex_capacities
                .insert((f.clone(), at.0), (cap, at.1))
                .is_some()
            {
                return Err(SamyaError::new(
                    ErrorCode::DuplicateId,
                    &ip,
                    format!("vertex ({f}, {}) has two capacities", vo["at"]),
                ));
            }
        }
    }
    Ok(LogisticsModel {
        model_id: req_str(o, "model_id", path)?.to_owned(),
        quantity_unit: req_str(o, "quantity_unit", path)?.to_owned(),
        cost_unit: req_str(o, "cost_unit", path)?.to_owned(),
        facilities,
        arcs,
        vertex_capacities,
        sha256: digest(doc),
    })
}

/// Parse and validate a shipment scenario against its model.
pub fn parse_scenario(doc: &Value, model: &LogisticsModel) -> Result<ShipmentScenario> {
    let path = "/scenario";
    schema::check(doc, SHIPMENT_SCENARIO, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema",
            "scenario_id",
            "model_sha256",
            "quantity_unit",
            "supply",
            "deliveries",
            "tie_order",
            "as_of",
            "max_flow_work",
        ],
        path,
    )?;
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
    let unit = req_str(o, "quantity_unit", path)?;
    if unit != model.quantity_unit {
        return Err(SamyaError::new(
            ErrorCode::Units,
            child(path, "quantity_unit"),
            format!(
                "the scenario counts `{unit}` but the model counts `{}`",
                model.quantity_unit
            ),
        ));
    }
    let facility = |o: &Map<String, Value>, p: &str| -> Result<String> {
        let f = req_str(o, "facility", p)?;
        if !model.facilities.contains_key(f) {
            return Err(SamyaError::new(
                ErrorCode::UnknownReference,
                child(p, "facility"),
                format!("unknown facility `{f}`"),
            ));
        }
        Ok(f.to_owned())
    };
    let mut ids = BTreeSet::new();
    let mut supply = Vec::new();
    let sp = child(path, "supply");
    for (i, item) in as_array(required(o, "supply", path)?, &sp)?
        .iter()
        .enumerate()
    {
        let ip = index(&sp, i);
        let so = as_object(item, &ip)?;
        check_keys(so, &["id", "facility", "at", "quantity"], &ip)?;
        let id = req_str(so, "id", &ip)?.to_owned();
        if !ids.insert(id.clone()) {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&ip, "id"),
                format!("`{id}` is listed twice"),
            ));
        }
        supply.push(Supply {
            id,
            facility: facility(so, &ip)?,
            at: instant(so, "at", &ip)?,
            quantity: nonneg_int(required(so, "quantity", &ip)?, &child(&ip, "quantity"))?,
        });
    }
    let mut deliveries = Vec::new();
    let dp = child(path, "deliveries");
    let mut dest = BTreeSet::new();
    for (i, item) in as_array(required(o, "deliveries", path)?, &dp)?
        .iter()
        .enumerate()
    {
        let ip = index(&dp, i);
        let d = as_object(item, &ip)?;
        check_keys(d, &["id", "facility", "deadline", "quantity"], &ip)?;
        let id = req_str(d, "id", &ip)?.to_owned();
        if !ids.insert(id.clone()) {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&ip, "id"),
                format!("`{id}` is listed twice"),
            ));
        }
        let f = facility(d, &ip)?;
        if !dest.insert(f.clone()) {
            return Err(SamyaError::new(
                ErrorCode::Domain,
                child(&ip, "facility"),
                format!("facility `{f}` has two deliveries; give one deadline per facility"),
            ));
        }
        let quantity = match d.get("quantity") {
            None | Some(Value::Null) => None,
            Some(q) => Some(nonneg_int(q, &child(&ip, "quantity"))?),
        };
        deliveries.push(Delivery {
            id,
            facility: f,
            deadline: instant(d, "deadline", &ip)?,
            quantity,
        });
    }
    if deliveries.is_empty() {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            dp,
            "name at least one delivery",
        ));
    }
    let tie_order = match o.get("tie_order") {
        None => model.arcs.keys().cloned().collect(),
        Some(v) => {
            let tp = child(path, "tie_order");
            let list = string_list(v, &tp)?;
            for (j, a) in list.iter().enumerate() {
                if !model.arcs.contains_key(a) {
                    return Err(SamyaError::new(
                        ErrorCode::UnknownReference,
                        index(&tp, j),
                        format!("tie_order names unknown arc `{a}`"),
                    ));
                }
            }
            if list.len() != model.arcs.len() {
                return Err(SamyaError::new(
                    ErrorCode::Field,
                    tp,
                    "tie_order must list every arc exactly once",
                ));
            }
            list
        }
    };
    let as_of = opt_str(o, "as_of", path)?.map(str::to_owned);
    if let Some(t) = &as_of {
        parse_utc(t, &child(path, "as_of"))?;
    }
    let max_flow_work = match o.get("max_flow_work") {
        None => None,
        Some(v) => {
            let wp = child(path, "max_flow_work");
            let w = nonneg_int(v, &wp)?;
            if w == 0 {
                return Err(SamyaError::new(
                    ErrorCode::Domain,
                    wp,
                    "the flow work budget must be positive",
                ));
            }
            Some(w)
        }
    };
    Ok(ShipmentScenario {
        scenario_id: req_str(o, "scenario_id", path)?.to_owned(),
        supply,
        deliveries,
        tie_order,
        as_of,
        max_flow_work,
        sha256: digest(doc),
    })
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode {
    Pessimistic,
    Optimistic,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Handle {
    Declared(usize),
    Holdover(usize),
    Vertex(usize),
    Supply(usize),
    Delivery(usize),
    Arrival(usize),
}

struct Built {
    net: Network,
    source: usize,
    sink: usize,
    /// (handle kind, arc handle)
    handles: Vec<(Handle, usize)>,
    /// vertex list: (facility, instant)
    vertices: Vec<(String, i64)>,
    holdovers: Vec<(usize, usize)>,
    arrivals: Vec<(usize, usize, i64)>,
}

fn cap_of(m: &Measurement, mode: Mode) -> i64 {
    match (m.value, mode) {
        (Some(v), _) => i64::try_from(v).unwrap_or(INF).min(INF),
        (None, Mode::Pessimistic) => 0,
        (None, Mode::Optimistic) => INF,
    }
}

fn build(model: &LogisticsModel, scenario: &ShipmentScenario, mode: Mode) -> Built {
    let mut times: BTreeSet<(String, i64)> = BTreeSet::new();
    for a in model.arcs.values() {
        times.insert((a.from.clone(), a.depart.0));
        times.insert((a.to.clone(), a.arrive.0));
    }
    for s in &scenario.supply {
        times.insert((s.facility.clone(), s.at.0));
    }
    for k in model.vertex_capacities.keys() {
        times.insert(k.clone());
    }
    let vertices: Vec<(String, i64)> = times.into_iter().collect();
    let pos: BTreeMap<(String, i64), usize> = vertices
        .iter()
        .enumerate()
        .map(|(i, v)| (v.clone(), i))
        .collect();
    let mut net = Network::new(2);
    let (source, sink) = (0, 1);
    let mut handles = Vec::new();
    let mut nodes = Vec::with_capacity(vertices.len());
    for (i, v) in vertices.iter().enumerate() {
        let a = net.add_node();
        if let Some((cap, _)) = model.vertex_capacities.get(v) {
            let b = net.add_node();
            let h = net.add_arc(a, b, cap_of(cap, mode), Cost(0, 0));
            handles.push((Handle::Vertex(i), h));
            nodes.push((a, b));
        } else {
            nodes.push((a, a));
        }
    }
    let rank: BTreeMap<&str, i128> = scenario
        .tie_order
        .iter()
        .enumerate()
        .map(|(i, a)| (a.as_str(), i as i128 + 1))
        .collect();
    for (k, a) in model.arcs.values().enumerate() {
        let u = nodes[pos[&(a.from.clone(), a.depart.0)]].1;
        let v = nodes[pos[&(a.to.clone(), a.arrive.0)]].0;
        let h = net.add_arc(
            u,
            v,
            cap_of(&a.capacity, mode),
            Cost(a.cost as i128, rank[a.id.as_str()]),
        );
        handles.push((Handle::Declared(k), h));
    }
    let mut holdovers = Vec::new();
    for i in 1..vertices.len() {
        if vertices[i - 1].0 == vertices[i].0 {
            let storage = model.facilities[&vertices[i].0].as_ref();
            let cap = storage.map_or(INF, |m| cap_of(m, mode));
            let h = net.add_arc(nodes[i - 1].1, nodes[i].0, cap, Cost(0, 0));
            handles.push((Handle::Holdover(holdovers.len()), h));
            holdovers.push((i - 1, i));
        }
    }
    for (k, s) in scenario.supply.iter().enumerate() {
        let v = nodes[pos[&(s.facility.clone(), s.at.0)]].0;
        let h = net.add_arc(
            source,
            v,
            i64::try_from(s.quantity).unwrap_or(INF),
            Cost(0, 0),
        );
        handles.push((Handle::Supply(k), h));
    }
    let mut arrivals = Vec::new();
    for (k, d) in scenario.deliveries.iter().enumerate() {
        let hub = net.add_node();
        for (i, (f, t)) in vertices.iter().enumerate() {
            if *f == d.facility && *t <= d.deadline.0 {
                let h = net.add_arc(nodes[i].1, hub, INF, Cost(0, 0));
                handles.push((Handle::Arrival(arrivals.len()), h));
                arrivals.push((k, i, *t));
            }
        }
        let cap = d.quantity.map_or(INF, |q| i64::try_from(q).unwrap_or(INF));
        let h = net.add_arc(hub, sink, cap, Cost(0, 0));
        handles.push((Handle::Delivery(k), h));
    }
    Built {
        net,
        source,
        sink,
        handles,
        vertices,
        holdovers,
        arrivals,
    }
}

fn unknown_inputs(model: &LogisticsModel, scenario: &ShipmentScenario) -> Vec<Value> {
    let as_of = scenario.as_of.as_deref();
    let mut out = Vec::new();
    for a in model.arcs.values() {
        if a.capacity.value.is_none() {
            out.push(missing_entry(
                format!("arcs/{}/capacity", a.id),
                &a.capacity,
                as_of,
            ));
        }
    }
    for (f, s) in &model.facilities {
        if let Some(m) = s {
            if m.value.is_none() {
                out.push(missing_entry(format!("facilities/{f}/storage"), m, as_of));
            }
        }
    }
    for ((f, _), (m, at)) in &model.vertex_capacities {
        if m.value.is_none() {
            out.push(missing_entry(
                format!("vertex_capacities/{f}@{at}/capacity"),
                m,
                as_of,
            ));
        }
    }
    out
}

/// A cost total as a JSON integer, or as exact decimal text above 2^64 - 1 (as the capacity path writes them).
fn exact_total(v: i128) -> Value {
    match u64::try_from(v) {
        Ok(u) => json!(u),
        Err(_) => json!(v.to_string()),
    }
}

/// Solve and return the unsealed `samya.logistics-result/1` object.
pub fn solve_body(model: &LogisticsModel, scenario: &ShipmentScenario) -> Map<String, Value> {
    let supply_total: u64 = scenario.supply.iter().map(|s| s.quantity).sum();
    let unknowns = unknown_inputs(model, scenario);
    let max_work = scenario.max_flow_work.unwrap_or(DEFAULT_MAX_FLOW_WORK);
    let mut b = build(model, scenario, Mode::Pessimistic);
    let pess = b.net.min_cost_max_flow_within(b.source, b.sink, max_work);
    let (mut work_done, mut limited) = (pess.work, pess.limited);
    let opt_flow = if unknowns.is_empty() || limited {
        pess.flow
    } else {
        let mut o = build(model, scenario, Mode::Optimistic);
        let r =
            o.net
                .min_cost_max_flow_within(o.source, o.sink, max_work - pess.work.min(max_work));
        work_done += r.work;
        limited = r.limited;
        r.flow
    };
    // A budget-limited solve decides nothing: its flow is a lower bound, the supply an upper bound.
    let known = !limited && pess.flow == opt_flow;
    let opt_flow = if limited {
        supply_total as i64
    } else {
        opt_flow
    };
    let on_time = pess.flow as u64;
    let status = if limited {
        "resource_limited"
    } else if !known {
        "unknown"
    } else if on_time == supply_total {
        "complete"
    } else {
        "partial"
    };

    let arcs: Vec<&Arc> = model.arcs.values().collect();
    let mut flows = vec![0i64; arcs.len()];
    let mut hold_flow = vec![0i64; b.holdovers.len()];
    let mut vertex_flow: BTreeMap<usize, (i64, i64)> = BTreeMap::new();
    let mut arrival_flow = vec![0i64; b.arrivals.len()];
    let mut supply_flow = vec![0i64; scenario.supply.len()];
    for &(h, e) in &b.handles {
        match h {
            Handle::Declared(k) => flows[k] = b.net.flow(e),
            Handle::Holdover(k) => hold_flow[k] = b.net.flow(e),
            Handle::Vertex(i) => {
                vertex_flow.insert(i, (b.net.flow(e), b.net.capacity(e)));
            }
            Handle::Arrival(k) => arrival_flow[k] = b.net.flow(e),
            Handle::Supply(k) => supply_flow[k] = b.net.flow(e),
            Handle::Delivery(_) => {}
        }
    }

    // Conservation at every facility-time vertex: dispatched supply + arriving = departing + delivered.
    // Units that cannot be delivered in time are held at their origin and are the unmet-by-cutoff term.
    let mut balance = vec![0i64; b.vertices.len()];
    let pos: BTreeMap<(&str, i64), usize> = b
        .vertices
        .iter()
        .enumerate()
        .map(|(i, (f, t))| ((f.as_str(), *t), i))
        .collect();
    for (k, s) in scenario.supply.iter().enumerate() {
        balance[pos[&(s.facility.as_str(), s.at.0)]] += supply_flow[k];
    }
    let held: Vec<Value> = scenario
        .supply
        .iter()
        .enumerate()
        .map(|(k, s)| json!({"supply": s.id, "dispatched": supply_flow[k], "held_at_origin": s.quantity as i64 - supply_flow[k]}))
        .collect();
    for (k, a) in arcs.iter().enumerate() {
        balance[pos[&(a.from.as_str(), a.depart.0)]] -= flows[k];
        balance[pos[&(a.to.as_str(), a.arrive.0)]] += flows[k];
    }
    for (k, &(u, v)) in b.holdovers.iter().enumerate() {
        balance[u] -= hold_flow[k];
        balance[v] += hold_flow[k];
    }
    for (k, &(_, i, _)) in b.arrivals.iter().enumerate() {
        balance[i] -= arrival_flow[k];
    }
    let max_imbalance = balance.iter().map(|x| x.unsigned_abs()).max().unwrap_or(0);
    let delivered: i64 = arrival_flow.iter().sum();

    // Binding constraints: arcs from the source side of the minimum cut to the sink side.
    let mut limiting = Vec::new();
    if known && on_time < supply_total {
        let side = b.net.residual_reachable(b.source);
        for &(h, e) in &b.handles {
            let (u, v) = b.net.ends(e);
            if !(side[u] && !side[v]) || b.net.capacity(e) >= INF {
                continue;
            }
            let entry = match h {
                Handle::Declared(k) => {
                    json!({"kind": "arc", "id": arcs[k].id, "capacity": b.net.capacity(e)})
                }
                Handle::Vertex(i) => json!({
                    "kind": "vertex_capacity", "id": format!("{}@{}", b.vertices[i].0, model.vertex_capacities[&b.vertices[i]].1),
                    "capacity": b.net.capacity(e),
                }),
                Handle::Holdover(k) => json!({
                    "kind": "storage", "id": b.vertices[b.holdovers[k].0].0, "capacity": b.net.capacity(e),
                }),
                Handle::Delivery(k) => json!({
                    "kind": "delivery_quantity", "id": scenario.deliveries[k].id, "capacity": b.net.capacity(e),
                }),
                Handle::Supply(_) | Handle::Arrival(_) => continue,
            };
            limiting.push(entry);
        }
        limiting.sort_by(|a, b| {
            (a["kind"].as_str(), a["id"].as_str()).cmp(&(b["kind"].as_str(), b["id"].as_str()))
        });
    }

    // Arcs that reach a delivery facility only after its deadline (excluded by the cutoff, not by capacity).
    let mut late = Vec::new();
    for a in &arcs {
        for d in &scenario.deliveries {
            if a.to == d.facility && a.arrive.0 > d.deadline.0 {
                late.push(json!({
                    "arc": a.id, "delivery": d.id, "arrives": a.arrive.1, "deadline": d.deadline.1,
                    "late_by_s": a.arrive.0 - d.deadline.0,
                }));
            }
        }
    }
    let deliveries: Vec<Value> = scenario
        .deliveries
        .iter()
        .enumerate()
        .map(|(k, d)| {
            let mut by_time: BTreeMap<i64, i64> = BTreeMap::new();
            for (j, &(dk, _, t)) in b.arrivals.iter().enumerate() {
                if dk == k && arrival_flow[j] > 0 {
                    *by_time.entry(t).or_default() += arrival_flow[j];
                }
            }
            let arrivals: Vec<Value> = by_time
                .iter()
                .map(|(t, q)| json!({"at": utc_text(*t), "quantity": q}))
                .collect();
            json!({
                "delivery": d.id, "facility": d.facility, "deadline": d.deadline.1,
                "on_time": if known { json!(by_time.values().sum::<i64>()) } else { Value::Null },
                "arrivals": if known { Value::Array(arrivals) } else { Value::Null },
            })
        })
        .collect();
    let flow_rows: Vec<Value> = arcs
        .iter()
        .enumerate()
        .map(|(k, a)| {
            json!({
                "arc": a.id, "kind": a.kind, "from": a.from, "depart": a.depart.1, "to": a.to,
                "arrive": a.arrive.1, "capacity": a.capacity.value, "cost_per_unit": a.cost,
                "flow": if known { json!(flows[k]) } else { Value::Null },
            })
        })
        .collect();
    let holdover_rows: Vec<Value> = if known {
        b.holdovers
            .iter()
            .enumerate()
            .filter(|(k, _)| hold_flow[*k] > 0)
            .map(|(k, &(u, v))| {
                json!({
                    "facility": b.vertices[u].0, "from": utc_text(b.vertices[u].1),
                    "to": utc_text(b.vertices[v].1), "flow": hold_flow[k],
                })
            })
            .collect()
    } else {
        Vec::new()
    };
    let vertex_rows: Vec<Value> = vertex_flow
        .iter()
        .map(|(&i, &(f, c))| {
            json!({
                "facility": b.vertices[i].0, "at": model.vertex_capacities[&b.vertices[i]].1,
                "capacity": c, "flow": if known { json!(f) } else { Value::Null },
            })
        })
        .collect();

    let mut assumptions = vec![
        "one integral commodity; every unit is interchangeable".to_owned(),
        "a delivery deadline is inclusive at seconds resolution: arrival at the deadline instant is on time".to_owned(),
        "goods may wait at a facility between its instants (holdover), limited by declared storage".to_owned(),
        "a unit arriving at a facility at instant t can depart on an arc leaving at t or later".to_owned(),
        "objective: maximize on-time units, then minimize total cost, then minimize the tie-order rank sum".to_owned(),
    ];
    if !unknowns.is_empty() && known {
        assumptions.push(
            "the unresolved inputs cannot change the on-time total; the plan uses known capacity only"
                .to_owned(),
        );
    }
    let (missing, unresolved) = if known {
        (Vec::new(), unknowns)
    } else {
        (unknowns, Vec::new())
    };
    let input_sha256 = digest(&json!({"model": model.sha256, "scenario": scenario.sha256}));
    let mut r = Map::new();
    r.insert("schema".into(), json!(schema::tag(LOGISTICS_RESULT)));
    r.insert("status".into(), json!(status));
    r.insert(
        "decided_by".into(),
        json!(if limited {
            "work_budget"
        } else if known {
            "optimum"
        } else {
            "missing_measurement"
        }),
    );
    r.insert("quantity_unit".into(), json!(model.quantity_unit));
    r.insert("supply".into(), json!(supply_total));
    r.insert(
        "on_time".into(),
        if known { json!(on_time) } else { Value::Null },
    );
    r.insert(
        "unmet_by_cutoff".into(),
        if known {
            json!(supply_total - on_time)
        } else {
            Value::Null
        },
    );
    r.insert(
        "bounds".into(),
        json!({"on_time_at_least": on_time, "on_time_at_most": opt_flow}),
    );
    r.insert(
        "cost".into(),
        json!({"total": if known { exact_total(pess.cost.0) } else { Value::Null }, "unit": model.cost_unit}),
    );
    r.insert(
        "tie_rule".into(),
        json!({
            "criteria": ["max_on_time", "min_cost", "min_tie_rank_sum"],
            "tie_order": scenario.tie_order,
            "tie_rank_sum": if known { exact_total(pess.cost.1) } else { Value::Null },
        }),
    );
    if limited {
        r.insert(
            "budget".into(),
            json!({"max_flow_work": max_work, "work_done": work_done}),
        );
    }
    r.insert("flows".into(), Value::Array(flow_rows));
    r.insert("holdovers".into(), Value::Array(holdover_rows));
    r.insert("vertex_capacities".into(), Value::Array(vertex_rows));
    r.insert("deliveries".into(), Value::Array(deliveries));
    r.insert("excluded_late".into(), Value::Array(late));
    r.insert(
        "conservation".into(),
        json!({
            "supply": supply_total,
            "delivered_on_time": if known { json!(delivered) } else { Value::Null },
            "unmet_by_cutoff": if known { json!(supply_total as i64 - delivered) } else { Value::Null },
            "balanced": max_imbalance == 0,
            "max_vertex_imbalance": max_imbalance,
            "by_supply": if known { Value::Array(held) } else { Value::Null },
            "vertices": b.vertices.len(),
        }),
    );
    r.insert("limiting".into(), Value::Array(limiting));
    r.insert("missing_inputs".into(), Value::Array(missing));
    r.insert("unresolved_inputs".into(), Value::Array(unresolved));
    r.insert("assumptions".into(), json!(assumptions));
    r.insert(
        "network".into(),
        json!({"vertices": b.vertices.len(), "arcs": model.arcs.len(), "holdover_arcs": b.holdovers.len(), "augmentations": pess.augmentations}),
    );
    r.insert("model_id".into(), json!(model.model_id));
    r.insert("scenario_id".into(), json!(scenario.scenario_id));
    r.insert(
        "solver".into(),
        json!({"name": SOLVER, "version": crate::VERSION}),
    );
    r.insert("model_sha256".into(), json!(model.sha256));
    r.insert("scenario_sha256".into(), json!(scenario.sha256));
    r.insert("input_sha256".into(), json!(input_sha256));
    r
}

/// Validate both documents and solve; the sealed result as canonical JSON text.
pub fn solve_documents_text(model: &Value, scenario: &Value) -> Result<String> {
    let m = parse_model(model)?;
    let s = parse_scenario(scenario, &m)?;
    check_magnitudes(&m, &s)?;
    Ok(crate::canon::seal_text(solve_body(&m, &s)).0)
}

/// Validate both documents and solve; the sealed result as a value.
pub fn solve_documents(model: &Value, scenario: &Value) -> Result<Value> {
    let m = parse_model(model)?;
    let s = parse_scenario(scenario, &m)?;
    check_magnitudes(&m, &s)?;
    Ok(crate::canon::seal(solve_body(&m, &s)))
}

/// The largest quantity (capacity, storage, supply, delivery, and their total supply) the solver accepts:
/// 2^53 - 1. Flows are `i64` with [`INF`] (about 2.3e18) marking an unbounded arc, so larger values would be
/// clamped or would wrap; this bound also keeps every quantity exact for readers that hold numbers as doubles.
pub const MAX_QUANTITY: u64 = (1 << 53) - 1;

/// Total supply times the sum of all arc costs must stay below this, so every cost the solver accumulates (each
/// is at most that product) fits in its `i128` arithmetic with room to spare.
const MAX_COST_PRODUCT: u128 = 1 << 120;

/// Refuse magnitudes the integer flow arithmetic cannot carry exactly.
fn check_magnitudes(model: &LogisticsModel, scenario: &ShipmentScenario) -> Result<()> {
    let too_large = |path: String, v: u64| {
        SamyaError::new(
            ErrorCode::InvalidNumber,
            path,
            format!("at most {MAX_QUANTITY} (2^53 - 1), found {v}"),
        )
    };
    let check = |path: String, v: Option<u64>| match v {
        Some(v) if v > MAX_QUANTITY => Err(too_large(path, v)),
        _ => Ok(()),
    };
    for (id, a) in &model.arcs {
        check(format!("/model/arcs/{id}/capacity"), a.capacity.value)?;
    }
    for (f, storage) in &model.facilities {
        check(
            format!("/model/facilities/{f}/storage"),
            storage.as_ref().and_then(|m| m.value),
        )?;
    }
    for ((f, at), (m, _)) in &model.vertex_capacities {
        check(format!("/model/vertex_capacities/{f}@{at}"), m.value)?;
    }
    let mut total: u64 = 0;
    for sup in &scenario.supply {
        check(
            format!("/scenario/supply/{}/quantity", sup.id),
            Some(sup.quantity),
        )?;
        total = total.saturating_add(sup.quantity);
    }
    for d in &scenario.deliveries {
        check(
            format!("/scenario/deliveries/{}/quantity", d.id),
            d.quantity,
        )?;
    }
    if total > MAX_QUANTITY {
        return Err(too_large("/scenario/supply".to_owned(), total));
    }
    let cost_sum: u128 = model.arcs.values().map(|a| u128::from(a.cost)).sum();
    if cost_sum.saturating_mul(u128::from(total)) >= MAX_COST_PRODUCT {
        return Err(SamyaError::new(
            ErrorCode::InvalidNumber,
            "/model/arcs",
            format!(
                "total supply {total} times the sum of arc costs {cost_sum} reaches 2^120; \
                 the cost accounting would not stay exact"
            ),
        ));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn model(dock: Option<u64>) -> Value {
        let src = if dock.is_some() { "DOCK" } else { "ORIGIN" };
        let mut m = json!({
            "schema": "samya.logistics-model/1",
            "model_id": "cancelled-flight",
            "quantity_unit": "pallets",
            "cost_unit": "usd",
            "facilities": [{"id": "ORIGIN"}, {"id": "DOCK"}, {"id": "HUB"}, {"id": "DEST"}],
            "arcs": [
                {"id": "early-flight", "kind": "transport", "from": src, "depart": "2026-03-02T09:00:00Z",
                 "to": "DEST", "arrive": "2026-03-02T11:30:00Z", "capacity": 12, "cost": 40},
                {"id": "ground", "kind": "transport", "from": src, "depart": "2026-03-02T08:00:00Z",
                 "to": "DEST", "arrive": "2026-03-02T12:00:00Z", "capacity": 8, "cost": 25},
                {"id": "late-flight", "kind": "transport", "from": src, "depart": "2026-03-02T10:00:00Z",
                 "to": "DEST", "arrive": "2026-03-02T12:15:00Z", "capacity": 20, "cost": 30},
            ],
        });
        if let Some(c) = dock {
            m["arcs"].as_array_mut().unwrap().push(json!({
                "id": "load", "kind": "handling", "from": "ORIGIN", "depart": "2026-03-02T08:00:00Z",
                "to": "DOCK", "arrive": "2026-03-02T08:00:01Z", "capacity": null, "cost": 0,
            }));
            m["arcs"][3]["capacity"] = json!(100);
            m["vertex_capacities"] =
                json!([{"facility": "DOCK", "at": "2026-03-02T08:00:01Z", "capacity": c}]);
            for k in 0..3 {
                if m["arcs"][k]["depart"] == "2026-03-02T08:00:00Z" {
                    m["arcs"][k]["depart"] = json!("2026-03-02T08:00:01Z");
                }
            }
        }
        m
    }

    fn scenario(deadline: &str) -> Value {
        json!({
            "schema": "samya.shipment-scenario/1",
            "scenario_id": "cancel",
            "quantity_unit": "pallets",
            "supply": [{"id": "stranded", "facility": "ORIGIN", "at": "2026-03-02T08:00:00Z", "quantity": 30}],
            "deliveries": [{"id": "noon", "facility": "DEST", "deadline": deadline}],
        })
    }

    /// SAM-LOGISTICS-AC01
    #[test]
    fn ac01_twenty_on_time_ten_unmet() {
        let r = solve_documents(&model(None), &scenario("2026-03-02T12:00:00Z")).unwrap();
        assert_eq!(
            (&r["on_time"], &r["unmet_by_cutoff"]),
            (&json!(20), &json!(10))
        );
        assert_eq!(r["status"], "partial");
        assert_eq!(r["conservation"]["balanced"], true);
        assert_eq!(r["excluded_late"][0]["arc"], "late-flight");
    }

    /// SAM-LOGISTICS-AC02
    #[test]
    fn ac02_shared_dock_fifteen() {
        let r = solve_documents(&model(Some(15)), &scenario("2026-03-02T12:00:00Z")).unwrap();
        assert_eq!(
            (&r["on_time"], &r["unmet_by_cutoff"]),
            (&json!(15), &json!(15))
        );
        assert_eq!(r["limiting"][0]["kind"], "vertex_capacity");
    }

    /// SAM-LOGISTICS-AC03
    #[test]
    fn ac03_inclusive_deadline_seconds() {
        let r = solve_documents(&model(None), &scenario("2026-03-02T12:00:00Z")).unwrap();
        assert_eq!(r["on_time"], 20);
        let r = solve_documents(&model(None), &scenario("2026-03-02T11:59:59Z")).unwrap();
        assert_eq!(r["on_time"], 12);
        let mut m = model(None);
        m["arcs"][1]["arrive"] = json!("2026-03-02T12:00:01Z");
        let r = solve_documents(&m, &scenario("2026-03-02T12:00:00Z")).unwrap();
        assert_eq!(r["on_time"], 12);
    }

    /// SAM-LOGISTICS-AC04
    #[test]
    fn ac04_volume_then_cost_then_tie_order() {
        let mut m = model(None);
        m["arcs"][0]["capacity"] = json!(10);
        m["arcs"][1]["capacity"] = json!(10);
        let mut s = scenario("2026-03-02T12:00:00Z");
        s["supply"][0]["quantity"] = json!(10);
        let r = solve_documents(&m, &s).unwrap();
        // Equal volume (10 either way): the cheaper ground route wins.
        assert_eq!(r["flows"][1]["flow"], 10);
        assert_eq!(r["cost"]["total"], 250);
        m["arcs"][0]["cost"] = json!(25);
        let r = solve_documents(&m, &s).unwrap();
        // Equal volume and cost: the earlier arc in the default tie order (sorted IDs) wins.
        assert_eq!(r["flows"][0]["flow"], 10);
        s["tie_order"] = json!(["ground", "early-flight", "late-flight"]);
        let r = solve_documents(&m, &s).unwrap();
        assert_eq!(r["flows"][1]["flow"], 10);
    }

    #[test]
    fn utc_round_trip() {
        for t in [
            "1970-01-01T00:00:00Z",
            "2024-02-29T23:59:59Z",
            "2026-03-02T12:00:00Z",
            "2100-03-01T00:00:01Z",
        ] {
            assert_eq!(utc_text(parse_utc(t, "").unwrap()), t);
        }
    }

    #[test]
    fn unknown_capacity_bounds() {
        let mut m = model(None);
        m["arcs"][1]["capacity"] = Value::Null;
        let r = solve_documents(&m, &scenario("2026-03-02T12:00:00Z")).unwrap();
        assert_eq!(r["status"], "unknown");
        assert_eq!(r["missing_inputs"][0]["input"], "arcs/ground/capacity");
        m["arcs"][2]["capacity"] = Value::Null;
        m["arcs"][1]["capacity"] = json!(8);
        let r = solve_documents(&m, &scenario("2026-03-02T12:00:00Z")).unwrap();
        assert_eq!(r["status"], "partial");
        assert_eq!(
            r["unresolved_inputs"][0]["input"],
            "arcs/late-flight/capacity"
        );
    }
}
