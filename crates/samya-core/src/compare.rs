//! Paired comparison of two results of the same kind (allocation or fracture).
//!
//! Both results are checked first: schema, supported major, and `result_sha256` against their content. The
//! comparison reports what changed and never reorders or rewrites either result.

use crate::canonical::{seal, verify_seal};
use crate::error::{ErrorCode, Result, SamyaError};
use crate::exact;
use crate::schema;
use serde_json::{json, Value};

fn kind_of(doc: &Value, path: &str) -> Result<&'static str> {
    let name = doc
        .get("schema")
        .and_then(Value::as_str)
        .and_then(schema::split)
        .map(|(n, _)| n.to_owned());
    let kind = match name.as_deref() {
        Some(schema::ALLOCATION_RESULT) => schema::ALLOCATION_RESULT,
        Some(schema::FRACTURE_RESULT) => schema::FRACTURE_RESULT,
        _ => {
            return Err(SamyaError::new(
                ErrorCode::Schema,
                format!("{path}/schema"),
                "compare accepts allocation or fracture results",
            ))
        }
    };
    schema::check(doc, kind, path)?;
    let (_, ok) = verify_seal(doc);
    if !ok {
        return Err(SamyaError::new(
            ErrorCode::ResultDigestMismatch,
            format!("{path}/result_sha256"),
            "result_sha256 does not match the result content",
        ));
    }
    Ok(kind)
}

fn int_delta(a: &Value, b: &Value) -> Value {
    match (a.as_i64(), b.as_i64()) {
        (Some(x), Some(y)) => json!(y - x),
        _ => Value::Null,
    }
}

fn exact_delta(a: &Value, b: &Value) -> Result<Value> {
    match (a.as_str(), b.as_str()) {
        (Some(x), Some(y)) => {
            let d = exact::parse_text(y, "/candidate/reaction_N")?
                - exact::parse_text(x, "/baseline/reaction_N")?;
            Ok(json!(exact::format(&d)))
        }
        _ => Ok(Value::Null),
    }
}

fn pair(a: &Value, b: &Value, key: &str) -> Value {
    json!({"baseline": a[key], "candidate": b[key], "changed": a[key] != b[key]})
}

/// Compare two sealed results. Returns the sealed `samya.comparison/1`.
pub fn compare(baseline: &Value, candidate: &Value) -> Result<Value> {
    let kb = kind_of(baseline, "/baseline")?;
    let kc = kind_of(candidate, "/candidate")?;
    if kb != kc {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            "/candidate/schema",
            "baseline and candidate must be results of the same kind",
        ));
    }
    let fields: &[&str] = if kb == schema::ALLOCATION_RESULT {
        &["status", "recovered", "unmet", "limiting", "missing_inputs"]
    } else {
        &["state", "removed_batches", "reaction_N", "surviving"]
    };
    let mut changes = serde_json::Map::new();
    let mut changed_fields = Vec::new();
    for f in fields {
        let p = pair(baseline, candidate, f);
        if p["changed"] == json!(true) {
            changed_fields.push(*f);
        }
        changes.insert((*f).to_owned(), p);
    }
    let deltas = if kb == schema::ALLOCATION_RESULT {
        json!({
            "recovered": int_delta(&baseline["recovered"], &candidate["recovered"]),
            "unmet": int_delta(&baseline["unmet"], &candidate["unmet"]),
        })
    } else {
        json!({"reaction_N": exact_delta(&baseline["reaction_N"], &candidate["reaction_N"])?})
    };
    let out = json!({
        "schema": schema::tag(schema::COMPARISON),
        "kind": kb.trim_start_matches("samya."),
        "baseline_sha256": baseline["result_sha256"],
        "candidate_sha256": candidate["result_sha256"],
        "same_model": baseline["model_sha256"] == candidate["model_sha256"],
        "same_scenario": baseline["scenario_sha256"] == candidate["scenario_sha256"],
        "same_solver": baseline["solver"] == candidate["solver"],
        "changed": changed_fields,
        "fields": changes,
        "deltas": deltas,
        "note": "deltas are candidate minus baseline; null when either side is unknown",
    });
    Ok(seal(out))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::capacity::allocate_documents;

    fn alloc(headroom: Option<u64>) -> Value {
        let mut m = json!({"schema": "samya.capacity-model/1", "model_id": "g", "unit": "r",
            "routes": [{"id": "mirror", "capacity": 50, "used": 35}]});
        if let Some(h) = headroom {
            m["resources"] = json!([{"id": "index", "headroom": h}]);
            m["routes"][0]["resources"] = json!(["index"]);
        }
        let s = json!({"schema": "samya.outage-scenario/1", "scenario_id": "s", "demand": 30, "unit": "r",
            "fallback_routes": ["mirror"], "eligibility": {"mirror": true}});
        allocate_documents(&m, &s).unwrap()
    }

    #[test]
    fn allocation_deltas() {
        let c = compare(&alloc(None), &alloc(Some(6))).unwrap();
        assert_eq!(c["deltas"]["recovered"], -9);
        assert_eq!(c["deltas"]["unmet"], 9);
        assert_eq!(c["same_model"], false);
        assert_eq!(c["same_scenario"], true);
        assert!(c["changed"]
            .as_array()
            .unwrap()
            .contains(&json!("recovered")));
    }

    #[test]
    fn tampered_result_is_rejected() {
        let mut a = alloc(None);
        a["recovered"] = json!(30);
        assert_eq!(
            compare(&a, &alloc(None)).unwrap_err().code,
            ErrorCode::ResultDigestMismatch
        );
    }
}
