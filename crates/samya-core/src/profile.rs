//! The small single-route conformance profile: projections of the full results.
//!
//! `capacity`: input `{demand, capacity, used, eligible, unit, shared_headroom?}` → `{status, recovered, unmet}`.
//! `fracture`: input `{control: force_N|extension_m, value, members: [{id, k, limit}]}` →
//! `{state, removed_batches, reaction_N}`.
//!
//! Each profile input is lifted into a full model and scenario, solved by the normal entry point, and projected.
//! The profile adds the reference oracle's own restrictions (unit `reads/min`; exact integers or decimal text).

use crate::capacity;
use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{as_array, as_object, check_keys, index, req_bool, required};
use crate::mechanics::fracture;
use serde_json::{json, Value};

/// The only unit the capacity profile accepts.
pub const PROFILE_UNIT: &str = "reads/min";

/// Lift a capacity profile input into `(model, scenario)` documents.
pub fn capacity_documents(input: &Value) -> Result<(Value, Value)> {
    let path = "/input";
    let o = as_object(input, path)?;
    check_keys(
        o,
        &[
            "demand",
            "capacity",
            "used",
            "eligible",
            "unit",
            "shared_headroom",
        ],
        path,
    )?;
    let unit = required(o, "unit", path)?;
    if unit.as_str() != Some(PROFILE_UNIT) {
        return Err(SamyaError::new(
            ErrorCode::Units,
            "/input/unit",
            format!("the capacity profile uses `{PROFILE_UNIT}`"),
        ));
    }
    let eligible = req_bool(o, "eligible", path)?;
    let demand = required(o, "demand", path)?.clone();
    // Omitted capacity/used are treated as unknown.
    let capacity = o.get("capacity").cloned().unwrap_or(Value::Null);
    let used = o.get("used").cloned().unwrap_or(Value::Null);
    let mut model = json!({
        "schema": "samya.capacity-model/1",
        "model_id": "conformance-profile",
        "unit": PROFILE_UNIT,
        "routes": [{"id": "fallback", "capacity": capacity, "used": used}],
    });
    // Omitted shared_headroom: no shared constraint modeled. Present (even null): a modeled resource.
    if let Some(h) = o.get("shared_headroom") {
        model["resources"] = json!([{"id": "shared", "headroom": h}]);
        model["routes"][0]["resources"] = json!(["shared"]);
    }
    let scenario = json!({
        "schema": "samya.outage-scenario/1",
        "scenario_id": "conformance-profile",
        "demand": demand,
        "unit": PROFILE_UNIT,
        "fallback_routes": ["fallback"],
        "eligibility": {"fallback": eligible},
    });
    Ok((model, scenario))
}

/// Run the capacity profile.
pub fn capacity(input: &Value) -> Result<Value> {
    let (m, s) = capacity_documents(input)?;
    let r = capacity::allocate_documents(&m, &s).map_err(|e| remap(e, input))?;
    Ok(json!({"status": r["status"], "recovered": r["recovered"], "unmet": r["unmet"]}))
}

/// Lift a fracture profile input into `(model, scenario)` documents.
pub fn fracture_documents(input: &Value) -> Result<(Value, Value)> {
    let path = "/input";
    let o = as_object(input, path)?;
    check_keys(o, &["control", "value", "members"], path)?;
    let (mode, unit) = match required(o, "control", path)?.as_str() {
        Some("force_N") => ("force", "N"),
        Some("extension_m") => ("extension", "m"),
        _ => {
            return Err(SamyaError::new(
                ErrorCode::Field,
                "/input/control",
                "control must be \"force_N\" or \"extension_m\"",
            ))
        }
    };
    let mp = "/input/members";
    let mut members = Vec::new();
    for (i, m) in as_array(required(o, "members", path)?, mp)?
        .iter()
        .enumerate()
    {
        let ip = index(mp, i);
        let mo = as_object(m, &ip)?;
        check_keys(mo, &["id", "k", "limit"], &ip)?;
        members.push(json!({
            "id": required(mo, "id", &ip)?,
            "stiffness": required(mo, "k", &ip)?,
            "strength": required(mo, "limit", &ip)?,
        }));
    }
    let model = json!({
        "schema": "samya.elastic-model/1",
        "model_id": "conformance-profile",
        "units": {"force": "N", "length": "m"},
        "topology": "parallel",
        "members": members,
    });
    let scenario = json!({
        "schema": "samya.load-scenario/1",
        "scenario_id": "conformance-profile",
        "control": {"mode": mode, "value": required(o, "value", path)?, "unit": unit},
        "protocol": "batch",
        "overload_rule": "strict",
        // The profile compares state, batches and reaction only; the per-member rows of survivors are not needed.
        "record": "summary",
    });
    Ok((model, scenario))
}

/// Run the fracture profile.
pub fn fracture(input: &Value) -> Result<Value> {
    let (m, s) = fracture_documents(input)?;
    let r = fracture::solve_documents(&m, &s).map_err(|e| remap(e, input))?;
    Ok(
        json!({"state": r["state"], "removed_batches": r["removed_batches"], "reaction_N": r["reaction_N"]}),
    )
}

fn remap(mut e: SamyaError, _input: &Value) -> SamyaError {
    // Paths refer to the lifted documents; say so instead of pointing at fields the caller never wrote.
    e.message = format!(
        "{} (at {} of the lifted profile document)",
        e.message, e.path
    );
    e.path = "/input".to_owned();
    e
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn capacity_vectors() {
        let cases = [
            (
                json!({"demand": 30, "capacity": 50, "used": 35, "eligible": true, "unit": "reads/min"}),
                json!({"status": "partial", "recovered": 15, "unmet": 15}),
            ),
            (
                json!({"demand": 30, "capacity": 50, "used": 35, "eligible": true, "unit": "reads/min", "shared_headroom": null}),
                json!({"status": "unknown", "recovered": null, "unmet": null}),
            ),
            (
                json!({"demand": 0, "capacity": null, "used": null, "eligible": true, "unit": "reads/min"}),
                json!({"status": "complete", "recovered": 0, "unmet": 0}),
            ),
        ];
        for (input, expected) in cases {
            assert_eq!(capacity(&input).unwrap(), expected);
        }
        assert!(capacity(
            &json!({"demand": 1, "capacity": 1, "used": 0, "eligible": 1, "unit": "reads/min"})
        )
        .is_err());
        assert!(capacity(
            &json!({"demand": 1, "capacity": 1, "used": 0, "eligible": true, "unit": "rps"})
        )
        .is_err());
    }

    #[test]
    fn fracture_vectors() {
        let m = json!([{"id": "A", "k": 10, "limit": 3}, {"id": "B", "k": 10, "limit": 5}, {"id": "C", "k": 10, "limit": 8}]);
        let r = fracture(&json!({"control": "force_N", "value": "9.6", "members": m})).unwrap();
        assert_eq!(
            r,
            json!({"state": "equilibrium", "removed_batches": [["A"]], "reaction_N": "48/5"})
        );
        let r =
            fracture(&json!({"control": "extension_m", "value": "0.35", "members": m})).unwrap();
        assert_eq!(r["reaction_N"], "7");
    }
}
