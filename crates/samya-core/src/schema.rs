//! Versioned document envelopes: every model, scenario and result names its schema as `samya.<kind>/<major>`.
//! A reader checks the schema before reading anything else, and rejects an unsupported major outright.

use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::child;
use serde_json::Value;

/// Capacity model envelope.
pub const CAPACITY_MODEL: &str = "samya.capacity-model";
/// Outage scenario envelope.
pub const OUTAGE_SCENARIO: &str = "samya.outage-scenario";
/// Allocation result envelope.
pub const ALLOCATION_RESULT: &str = "samya.allocation-result";
/// Elastic model envelope.
pub const ELASTIC_MODEL: &str = "samya.elastic-model";
/// Load scenario envelope.
pub const LOAD_SCENARIO: &str = "samya.load-scenario";
/// Fracture result envelope.
pub const FRACTURE_RESULT: &str = "samya.fracture-result";
/// Member report envelope.
pub const MEMBER_REPORT: &str = "samya.member-report";
/// Comparison envelope.
pub const COMPARISON: &str = "samya.comparison";

/// The schema major every reader in this release supports.
pub const SUPPORTED_MAJOR: u64 = 1;

/// `"samya.<kind>/1"`.
pub fn tag(kind: &str) -> String {
    format!("{kind}/{SUPPORTED_MAJOR}")
}

/// Split `name/major[.minor]` into its name and major.
pub fn split(schema: &str) -> Option<(&str, u64)> {
    let (name, version) = schema.rsplit_once('/')?;
    let major = version.split('.').next()?;
    if name.is_empty() || major.is_empty() || !major.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    Some((name, major.parse().ok()?))
}

/// Check the envelope of a document: an object whose `schema` names `expected` at a supported major.
pub fn check(doc: &Value, expected: &str, path: &str) -> Result<()> {
    let p = child(path, "schema");
    let obj = doc.as_object().ok_or_else(|| {
        SamyaError::new(
            ErrorCode::Field,
            path,
            format!("expected a `{expected}` object"),
        )
    })?;
    let schema = obj.get("schema").and_then(Value::as_str).ok_or_else(|| {
        SamyaError::new(
            ErrorCode::Schema,
            &p,
            format!("missing `schema`; expected `{}`", tag(expected)),
        )
    })?;
    let (name, major) = split(schema).ok_or_else(|| {
        SamyaError::new(
            ErrorCode::Schema,
            &p,
            format!("`{schema}` is not of the form name/major"),
        )
    })?;
    if name != expected {
        return Err(SamyaError::new(
            ErrorCode::Schema,
            &p,
            format!("expected `{}`, found `{schema}`", tag(expected)),
        ));
    }
    if major != SUPPORTED_MAJOR {
        return Err(SamyaError::new(
            ErrorCode::UnsupportedSchemaVersion,
            &p,
            format!("`{schema}` is not supported; this release reads major {SUPPORTED_MAJOR}"),
        )
        .with_details(serde_json::json!({"schema": schema, "supported_major": SUPPORTED_MAJOR})));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn majors() {
        assert!(check(
            &json!({"schema": "samya.capacity-model/1"}),
            CAPACITY_MODEL,
            ""
        )
        .is_ok());
        assert!(check(
            &json!({"schema": "samya.capacity-model/1.4"}),
            CAPACITY_MODEL,
            ""
        )
        .is_ok());
        assert_eq!(
            check(
                &json!({"schema": "samya.capacity-model/2"}),
                CAPACITY_MODEL,
                ""
            )
            .unwrap_err()
            .code,
            ErrorCode::UnsupportedSchemaVersion
        );
        assert_eq!(
            check(
                &json!({"schema": "samya.elastic-model/1"}),
                CAPACITY_MODEL,
                ""
            )
            .unwrap_err()
            .code,
            ErrorCode::Schema
        );
        assert_eq!(
            check(&json!({}), CAPACITY_MODEL, "").unwrap_err().code,
            ErrorCode::Schema
        );
        assert_eq!(
            check(
                &json!({"schema": "samya.capacity-model/x"}),
                CAPACITY_MODEL,
                ""
            )
            .unwrap_err()
            .code,
            ErrorCode::Schema
        );
    }
}
