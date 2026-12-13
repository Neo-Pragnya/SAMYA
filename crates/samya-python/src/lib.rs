//! PyO3 bridge: `execute(operation, request_json) -> envelope_json` over `samya_core::api`.
//! The Python package in `python/samya` adds typed dataclasses and the CLI; it never computes a domain answer.

use pyo3::prelude::*;

/// Run one operation on a JSON request and return the JSON envelope. The GIL is released while solving.
#[pyfunction]
fn execute(py: Python<'_>, operation: &str, request_json: &str) -> String {
    let operation = operation.to_owned();
    let request = request_json.to_owned();
    py.detach(move || samya_core::api::execute(&operation, &request))
}

/// Version of the Rust core (the package version).
#[pyfunction]
fn core_version() -> &'static str {
    samya_core::VERSION
}

// --- mechanics (Stage B) ---
/// Like `execute`, but a large result record (a fracture result's `rounds`) comes back separately as a list of
/// canonical JSON texts, one per element, so Python parses only what it reads. The GIL is released while solving.
#[pyfunction]
fn execute_parts(
    py: Python<'_>,
    operation: &str,
    request_json: &str,
) -> (String, Option<Vec<String>>) {
    let operation = operation.to_owned();
    let request = request_json.to_owned();
    py.detach(move || samya_core::api::execute_parts(&operation, &request))
}

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(execute, m)?)?;
    m.add_function(wrap_pyfunction!(core_version, m)?)?;
    m.add("__version__", samya_core::VERSION)?;
    // --- mechanics (Stage B) ---
    m.add_function(wrap_pyfunction!(execute_parts, m)?)?;
    Ok(())
}
