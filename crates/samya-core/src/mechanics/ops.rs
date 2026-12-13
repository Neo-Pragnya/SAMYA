//! JSON-text operations added by the mechanics work package, and the split-result entry point.
//!
//! [`execute_parts`] behaves like [`crate::api::execute`] but, for results that carry a large record, returns
//! that record separately as one canonical JSON text per element: the envelope's `result` then lacks that one
//! member and the caller re-attaches it on demand. The result's `result_sha256` covers the whole result as if
//! the record were inside it, exactly as `execute` returns it.

use super::{fracture, Topology};
use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{as_object, check_keys, parse_strict, required};
use serde_json::{json, Value};

/// Operations this module answers through [`crate::api::run`].
pub const OPERATIONS: &[&str] = &[];

/// Run one of [`OPERATIONS`].
pub fn run(operation: &str, request: &Value) -> Result<Value> {
    Err(SamyaError::new(
        ErrorCode::UnsupportedOperation,
        "",
        format!("unknown operation `{operation}`"),
    )
    .with_details(json!({"request_type": crate::json::type_name(request)})))
}

/// The two documents of a request, moved out of it (no copy).
fn take_two(mut request: Value, a: &str, b: &str) -> Result<(Value, Value)> {
    {
        let o = as_object(&request, "")?;
        check_keys(o, &[a, b], "")?;
        required(o, a, "")?;
        required(o, b, "")?;
    }
    let o = request
        .as_object_mut()
        .map(std::mem::take)
        .unwrap_or_default();
    let mut o = o.into_iter();
    let (mut first, mut second) = (Value::Null, Value::Null);
    for (k, v) in o.by_ref() {
        if k == a {
            first = v;
        } else {
            second = v;
        }
    }
    Ok((first, second))
}

/// Free a large document on another thread: dropping a tree of many small allocations is not free, and the
/// caller is waiting for the answer, not for the cleanup.
fn drop_later(v: Value) {
    rayon::spawn(move || drop(v));
}

/// The topology a model document declares, when it declares a known one.
pub fn declared_topology(model: &Value) -> Option<Topology> {
    match model.get("topology").and_then(Value::as_str) {
        Some("parallel") => Some(Topology::Parallel),
        Some("network") => Some(Topology::Network),
        _ => None,
    }
}

fn envelope_with(result: &[u8]) -> String {
    let mut out = Vec::with_capacity(result.len() + 24);
    out.extend_from_slice(b"{\"ok\":true,\"result\":");
    out.extend_from_slice(result);
    out.push(b'}');
    // Canonical JSON written by this crate is ASCII.
    String::from_utf8(out).unwrap_or_default()
}

fn error_envelope(e: &SamyaError) -> String {
    json!({"ok": false, "error": e.to_json()}).to_string()
}

fn texts(parts: Vec<Vec<u8>>) -> Vec<String> {
    parts
        .into_iter()
        .map(|p| String::from_utf8(p).unwrap_or_default())
        .collect()
}

/// Split execution: `(envelope_json, detached)`. When `detached` is `Some`, the envelope's result lacks its
/// `rounds` member and `detached` holds one canonical JSON text per round, in order.
pub fn execute_parts(operation: &str, request_json: &str) -> (String, Option<Vec<String>>) {
    if operation == "solve_fracture" {
        let outcome = parse_strict(request_json)
            .and_then(|req| take_two(req, "model", "scenario"))
            .and_then(|(m, s)| {
                let out = if declared_topology(&m) == Some(Topology::Parallel) {
                    fracture::solve_documents_rendered(&m, &s).map(Some)
                } else {
                    Ok(None)
                };
                drop_later(m);
                out
            });
        match outcome {
            Ok(Some(rendered)) => {
                let head = rendered.head();
                return (envelope_with(&head), Some(texts(rendered.rounds)));
            }
            Ok(None) => {}
            Err(e) => return (error_envelope(&e), None),
        }
    }
    (crate::api::execute(operation, request_json), None)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn request() -> String {
        json!({
            "model": {"schema": "samya.elastic-model/1", "model_id": "abc", "units": {"force": "N", "length": "m"},
                      "topology": "parallel",
                      "members": [{"id": "A", "stiffness": 10, "strength": 3}, {"id": "B", "stiffness": 10, "strength": 5},
                                  {"id": "C", "stiffness": 10, "strength": 8}]},
            "scenario": {"schema": "samya.load-scenario/1", "scenario_id": "s",
                         "control": {"mode": "force", "value": "10.5", "unit": "N"}},
        })
        .to_string()
    }

    #[test]
    fn parts_reassemble_to_the_execute_result() {
        let whole: Value =
            serde_json::from_str(&crate::api::execute("solve_fracture", &request())).unwrap();
        let (head, rounds) = execute_parts("solve_fracture", &request());
        let mut head: Value = serde_json::from_str(&head).unwrap();
        let rounds: Vec<Value> = rounds
            .unwrap()
            .iter()
            .map(|t| serde_json::from_str(t).unwrap())
            .collect();
        assert!(head["result"].get("rounds").is_none());
        head["result"]["rounds"] = Value::Array(rounds);
        assert_eq!(head, whole);
        let (sha, ok) = crate::canonical::verify_seal(&head["result"]);
        assert!(ok, "{sha}");
    }

    #[test]
    fn errors_and_other_operations_pass_through() {
        let (e, none) = execute_parts("solve_fracture", "{");
        assert!(none.is_none());
        assert!(e.contains("validation.invalid_json"));
        let (d, none) = execute_parts("digest", r#"{"document": {"a": 1}}"#);
        assert!(none.is_none());
        assert!(d.contains("sha256"));
    }
}
