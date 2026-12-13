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
    // --- discrete (Stage B) ---
    "allocate_capacity_many",
    "solve_logistics",
    "component_counts",
    "evaluate_benchmark",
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
        // --- discrete (Stage B) ---
        "allocate_capacity_many" => crate::batch::allocate_json(request),
        "solve_logistics" => {
            let (m, s) = two(request, "model", "scenario")?;
            crate::logistics::solve_documents(&m, &s)
        }
        "component_counts" => {
            let (g, q) = two(request, "graph", "query")?;
            crate::geometry::components_documents(&g, &q)
        }
        "evaluate_benchmark" => {
            let (m, o) = two(request, "manifest", "observations")?;
            crate::bench::evaluate_documents(&m, &o)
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
    crate::threads::install(|| execute_in_pool(operation, request_json))
}

fn execute_in_pool(operation: &str, request_json: &str) -> String {
    let outcome = parse_strict(request_json).and_then(|req| run(operation, &req));
    let envelope = match outcome {
        Ok(result) => json!({"ok": true, "result": result}),
        Err(e) => json!({"ok": false, "error": e.to_json()}),
    };
    envelope.to_string()
}

// --- discrete (Stage B) ---

fn two_ref<'a>(request: &'a Value, a: &str, b: &str) -> Result<(&'a Value, &'a Value)> {
    let o = as_object(request, "")?;
    check_keys(o, &[a, b], "")?;
    Ok((required(o, a, "")?, required(o, b, "")?))
}

/// Run an operation whose sealed result is produced as canonical text in one pass; `None` for the others.
fn run_text(operation: &str, request: &Value) -> Option<Result<String>> {
    let out = match operation {
        "allocate_capacity" => two_ref(request, "model", "scenario")
            .and_then(|(m, s)| capacity::allocate_documents_text(m, s)),
        "solve_logistics" => two_ref(request, "model", "scenario")
            .and_then(|(m, s)| crate::logistics::solve_documents_text(m, s)),
        "component_counts" => two_ref(request, "graph", "query")
            .and_then(|(g, q)| crate::geometry::components_documents_text(g, q)),
        "evaluate_benchmark" => two_ref(request, "manifest", "observations")
            .and_then(|(m, o)| crate::bench::evaluate_documents_text(m, o)),
        _ => return None,
    };
    Some(out)
}

/// Like [`execute`], but sealed results are written once as canonical JSON and placed in the envelope as text,
/// with no second serialization. The envelope's `result` parses to the same value [`execute`] returns. This is
/// the non-detaching half of [`execute_parts`].
pub fn execute_text(operation: &str, request_json: &str) -> String {
    crate::threads::install(|| execute_text_in_pool(operation, request_json))
}

fn execute_text_in_pool(operation: &str, request_json: &str) -> String {
    let request = match parse_strict(request_json) {
        Ok(r) => r,
        Err(e) => return json!({"ok": false, "error": e.to_json()}).to_string(),
    };
    match run_text(operation, &request) {
        Some(Ok(text)) => {
            let mut out = String::with_capacity(text.len() + 22);
            out.push_str("{\"ok\":true,\"result\":");
            out.push_str(&text);
            out.push('}');
            out
        }
        Some(Err(e)) => json!({"ok": false, "error": e.to_json()}).to_string(),
        None => {
            let envelope = match run(operation, &request) {
                Ok(result) => json!({"ok": true, "result": result}),
                Err(e) => json!({"ok": false, "error": e.to_json()}),
            };
            envelope.to_string()
        }
    }
}

// --- mechanics (Stage B) ---
/// The fast entry point used by the Python package: the same envelope as [`execute`] (its `result` parses to the
/// same value), with two savings. Sealed results are written once as canonical text ([`execute_text`]), and a
/// large record (a fracture result's `rounds`) comes back separately as one canonical JSON text per element,
/// absent from the envelope's `result`; the second item is then `Some`. The seal covers the whole result as if
/// the record were inside it. See [`mechanics::ops::execute_parts`].
pub fn execute_parts(operation: &str, request_json: &str) -> (String, Option<Vec<String>>) {
    crate::threads::install(|| mechanics::ops::execute_parts(operation, request_json))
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

    // --- discrete (Stage B) ---
    #[test]
    fn execute_text_matches_execute() {
        let req = r#"{"model":{"schema":"samya.capacity-model/1","model_id":"g","unit":"reads/min","routes":[{"id":"m","capacity":50,"used":35}]},"scenario":{"schema":"samya.outage-scenario/1","scenario_id":"s","demand":30,"unit":"reads/min","fallback_routes":["m"],"eligibility":{"m":true}}}"#;
        let a: Value = serde_json::from_str(&execute("allocate_capacity", req)).unwrap();
        let b: Value = serde_json::from_str(&execute_text("allocate_capacity", req)).unwrap();
        assert_eq!(a, b);
        let a: Value = serde_json::from_str(&execute_text("compare", "{")).unwrap();
        assert_eq!(a["error"]["code"], "validation.invalid_json");
        let a: Value = serde_json::from_str(&execute_text("digest", r#"{"document":{}}"#)).unwrap();
        assert_eq!(a["ok"], true);
        let a: Value = serde_json::from_str(&execute_text("allocate_capacity", "{}")).unwrap();
        assert_eq!(a["error"]["code"], "validation.field");
    }
}
