//! JSON-text entry point shared by the Python bridge and any other host.
//!
//! `execute(operation, request_json)` returns an envelope: `{"ok": true, "result": ...}` or
//! `{"ok": false, "error": {"code", "message", "path", "details"}}`. A bad outcome of a valid problem is an
//! `ok` result with a status; only an input that cannot be evaluated is an error.

use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{as_object, check_keys, parse_strict, required};
use crate::{capacity, compare, mechanics, profile};
use serde_json::{json, Value};

/// Operation names accepted by [`execute`].
pub const OPERATIONS: &[&str] = &[
    "allocate_capacity",
    "solve_fracture",
    "evaluate_members",
    "compare",
    "conformance",
    "digest",
];

fn two(request: &Value, a: &str, b: &str) -> Result<(Value, Value)> {
    let o = as_object(request, "")?;
    check_keys(o, &[a, b], "")?;
    Ok((required(o, a, "")?.clone(), required(o, b, "")?.clone()))
}

/// Run one operation on a parsed request.
pub fn run(operation: &str, request: &Value) -> Result<Value> {
    match operation {
        "allocate_capacity" => {
            let (m, s) = two(request, "model", "scenario")?;
            capacity::allocate_documents(&m, &s)
        }
        "solve_fracture" => {
            let (m, s) = two(request, "model", "scenario")?;
            mechanics::fracture::solve_documents(&m, &s)
        }
        "evaluate_members" => {
            let (m, s) = two(request, "model", "scenario")?;
            mechanics::member::evaluate_documents(&m, &s)
        }
        "compare" => {
            let (b, c) = two(request, "baseline", "candidate")?;
            compare::compare(&b, &c)
        }
        "digest" => {
            let o = as_object(request, "")?;
            check_keys(o, &["document"], "")?;
            Ok(json!({"sha256": crate::canonical::digest(required(o, "document", "")?)}))
        }
        "conformance" => {
            let (op, input) = two(request, "operation", "input")?;
            match op.as_str() {
                Some("capacity") => profile::capacity(&input),
                Some("fracture") => profile::fracture(&input),
                _ => Err(SamyaError::new(
                    ErrorCode::UnsupportedOperation,
                    "/operation",
                    format!("SAMYA implements the capacity and fracture suites, not {op}"),
                )),
            }
        }
        // --- mechanics (Stage B) ---
        op if mechanics::ops::OPERATIONS.contains(&op) => mechanics::ops::run(op, request),
        other => Err(SamyaError::new(
            ErrorCode::UnsupportedOperation,
            "",
            format!("unknown operation `{other}`"),
        )
        .with_details(json!({"operations": OPERATIONS}))),
    }
}

/// Parse, run and wrap in an envelope. Never panics on bad input.
pub fn execute(operation: &str, request_json: &str) -> String {
    let outcome = parse_strict(request_json).and_then(|req| run(operation, &req));
    let envelope = match outcome {
        Ok(result) => json!({"ok": true, "result": result}),
        Err(e) => json!({"ok": false, "error": e.to_json()}),
    };
    envelope.to_string()
}

// --- mechanics (Stage B) ---
/// [`execute`], with a large result record (a fracture result's `rounds`) returned separately as one canonical
/// JSON text per element instead of inside the envelope. See [`mechanics::ops::execute_parts`].
pub fn execute_parts(operation: &str, request_json: &str) -> (String, Option<Vec<String>>) {
    mechanics::ops::execute_parts(operation, request_json)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn envelopes() {
        let ok: Value = serde_json::from_str(&execute(
            "conformance",
            r#"{"operation":"capacity","input":{"demand":30,"capacity":50,"used":35,"eligible":true,"unit":"reads/min","shared_headroom":6}}"#,
        ))
        .unwrap();
        assert_eq!(
            ok["result"],
            json!({"status": "partial", "recovered": 6, "unmet": 24})
        );
        let bad: Value = serde_json::from_str(&execute("nope", "{}")).unwrap();
        assert_eq!(bad["error"]["code"], "unsupported.operation");
        let bad: Value = serde_json::from_str(&execute("compare", "{")).unwrap();
        assert_eq!(bad["error"]["code"], "validation.invalid_json");
    }
}
