//! JSON-text mechanics operations, and the split-result entry point.
//!
//! [`execute_parts`] behaves like [`crate::api::execute`] but, for results that carry a large record, returns
//! that record separately as canonical JSON texts of its elements: the envelope's `result` then lacks that one
//! member and the caller re-attaches it on demand. The result's `result_sha256` covers the whole result as if
//! the record were inside it, exactly as `execute` returns it.

use super::{fracture, Topology};
use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{as_object, check_keys, parse_strict, required};
use serde_json::{json, Value};

/// Operations this module answers through [`crate::api::run`].
pub const OPERATIONS: &[&str] = &[
    "solve_equilibrium",
    "build_lattice",
    "run_elastic_experiment",
    "elastic_display",
];

fn parsed(bytes: &[u8]) -> Value {
    // Canonical JSON written by this crate always parses.
    serde_json::from_slice(bytes).unwrap_or(Value::Null)
}

/// The canonical bytes of an operation that writes its result directly, or `None` for other operations.
fn run_bytes(operation: &str, request: Value) -> Option<Result<Vec<u8>>> {
    match operation {
        "solve_equilibrium" => Some(take_two(request, "model", "scenario").and_then(|(m, s)| {
            let out = super::net_result::equilibrium_documents(&m, &s);
            drop_later(m);
            out
        })),
        "solve_fracture" => {
            let is_net = request.get("model").is_some_and(is_network);
            is_net.then(|| {
                take_two(request, "model", "scenario").and_then(|(m, s)| {
                    let out = super::net_result::fracture_documents(&m, &s);
                    drop_later(m);
                    out
                })
            })
        }
        _ => None,
    }
}

/// Run one of [`OPERATIONS`].
pub fn run(operation: &str, request: &Value) -> Result<Value> {
    match operation {
        "build_lattice" => return build_lattice(request),
        "run_elastic_experiment" => return super::elastic::run_documents(request),
        "elastic_display" => return super::elastic::display_documents(request),
        _ => {}
    }
    match run_bytes(operation, request.clone()) {
        Some(bytes) => Ok(parsed(&bytes?)),
        None => Err(SamyaError::new(
            ErrorCode::UnsupportedOperation,
            "",
            format!("unknown operation `{operation}`"),
        )),
    }
}

/// `build_lattice`: expand a `samya.lattice/1` specification into the explicit network model document.
fn build_lattice(request: &Value) -> Result<Value> {
    let o = as_object(request, "")?;
    check_keys(o, &["model"], "")?;
    let mesh = super::lattice::load_mesh(required(o, "model", "")?)?;
    Ok(json!({
        "model": super::lattice::to_model_document(&mesh.net),
        "specification_sha256": mesh.net.sha256,
        "nodes": mesh.net.nodes(),
        "members": mesh.net.members(),
        "triangles": mesh.triangles.len(),
    }))
}

/// Whether a model document is solved as a network: `topology: network`, or a lattice specification.
pub fn is_network(model: &Value) -> bool {
    declared_topology(model) == Some(Topology::Network) || super::lattice::load_net_kind(model)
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
/// (`rayon`'s fire-and-forget task on the crate's thread pool; no process is started.)
fn drop_later(v: Value) {
    use rayon::spawn as detach;
    detach(move || drop(v));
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

/// Split execution: `(envelope_json, detached)`. When `detached` is `Some`, the envelope's result lacks one
/// array member and `"[" + detached.join(",") + "]"` is that member as canonical JSON: `rounds` of the exact
/// engine's `solve_fracture` (one text per round), or `results` of a sealed `allocate_capacity_many` (each text
/// holds whole sealed rows joined by commas; see [`crate::batch::allocate_json_parts`]).
pub fn execute_parts(operation: &str, request_json: &str) -> (String, Option<Vec<String>>) {
    if operation == "allocate_capacity_many" {
        let request = match parse_strict(request_json) {
            Ok(r) => r,
            Err(e) => return (error_envelope(&e), None),
        };
        return match crate::batch::allocate_json_parts(&request) {
            Ok((head, rows)) => (envelope_with(&head), rows),
            Err(e) => (error_envelope(&e), None),
        };
    }
    if operation != "solve_fracture" && operation != "solve_equilibrium" {
        return (crate::api::execute_text(operation, request_json), None);
    }
    let request = match parse_strict(request_json) {
        Ok(r) => r,
        Err(e) => return (error_envelope(&e), None),
    };
    if operation == "solve_fracture" && !request.get("model").is_some_and(is_network) {
        // Parallel members: the exact engine, rounds detached.
        let outcome = take_two(request, "model", "scenario").and_then(|(m, s)| {
            let out = if declared_topology(&m) == Some(Topology::Parallel) {
                fracture::solve_documents_rendered(&m, &s).map(Ok)
            } else {
                // Not a parallel model either: the reference reader reports the exact error.
                fracture::solve_documents(&m, &s).map(Err)
            };
            drop_later(m);
            out
        });
        return match outcome {
            Ok(Ok(rendered)) => (
                envelope_with(&rendered.head()),
                Some(texts(rendered.rounds)),
            ),
            Ok(Err(value)) => (json!({"ok": true, "result": value}).to_string(), None),
            Err(e) => (error_envelope(&e), None),
        };
    }
    match run_bytes(operation, request) {
        Some(Ok(bytes)) => (envelope_with(&bytes), None),
        Some(Err(e)) => (error_envelope(&e), None),
        None => (crate::api::execute_text(operation, request_json), None),
    }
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
    fn batch_rows_reassemble_to_the_execute_result() {
        let request = |seal: bool| {
            json!({
                "columns": {"demand": [30, 30, 5], "capacity": [50, null, 9], "used": [35, 1, 9],
                            "eligible": [true, true, false], "shared_headroom": [6, 2, null]},
                "options": {"unit": "reads/min", "seal": seal},
            })
            .to_string()
        };
        let whole: Value = serde_json::from_str(&crate::api::execute(
            "allocate_capacity_many",
            &request(true),
        ))
        .unwrap();
        let (head, rows) = execute_parts("allocate_capacity_many", &request(true));
        let mut head: Value = serde_json::from_str(&head).unwrap();
        assert!(head["result"].get("results").is_none());
        let rows: Value = serde_json::from_str(&format!("[{}]", rows.unwrap().join(","))).unwrap();
        assert_eq!(rows.as_array().map(Vec::len), Some(3));
        head["result"]["results"] = rows;
        assert_eq!(head, whole);

        let whole: Value = serde_json::from_str(&crate::api::execute(
            "allocate_capacity_many",
            &request(false),
        ))
        .unwrap();
        let (head, rows) = execute_parts("allocate_capacity_many", &request(false));
        assert!(rows.is_none());
        assert_eq!(serde_json::from_str::<Value>(&head).unwrap(), whole);

        let (e, rows) = execute_parts("allocate_capacity_many", r#"{"columns": {}}"#);
        assert!(rows.is_none() && e.contains("validation.field"));
        let (e, rows) = execute_parts("allocate_capacity_many", "{");
        assert!(rows.is_none() && e.contains("validation.invalid_json"));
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
