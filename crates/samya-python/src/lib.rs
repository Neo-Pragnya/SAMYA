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

// --- discrete (Stage B) ---

use pyo3::types::{PyBool, PyBytes, PyList};
use samya_core::{batch, ErrorCode, SamyaError};

/// Like `execute`, but sealed results come back as canonical text written once (no second serialization).
#[pyfunction]
fn execute_text(py: Python<'_>, operation: &str, request_json: &str) -> String {
    let operation = operation.to_owned();
    let request = request_json.to_owned();
    py.detach(move || samya_core::api::execute_text(&operation, &request))
}

fn column_error(name: &str, message: &str) -> SamyaError {
    SamyaError::new(ErrorCode::Field, format!("/columns/{name}"), message)
}

/// An integer column from packed little-endian int64 `bytes` or a `list` of int/None. Elements the core must
/// reject are mapped to its reserved sentinels so the core reports them with their row.
fn int_column(name: &str, obj: &Bound<'_, PyAny>) -> Result<Vec<i64>, SamyaError> {
    if let Ok(b) = obj.cast::<PyBytes>() {
        let raw = b.as_bytes();
        if raw.len() % 8 != 0 {
            return Err(column_error(
                name,
                "packed column length is not a multiple of 8 bytes",
            ));
        }
        return Ok(raw
            .chunks_exact(8)
            .map(|c| i64::from_le_bytes([c[0], c[1], c[2], c[3], c[4], c[5], c[6], c[7]]))
            .collect());
    }
    let list = obj
        .cast::<PyList>()
        .map_err(|_| column_error(name, "expected a list of integers or packed int64 bytes"))?;
    let mut out = Vec::with_capacity(list.len());
    for item in list.iter() {
        let v = if item.is_none() {
            batch::NULL
        } else if item.is_instance_of::<PyBool>() {
            batch::NOT_AN_INTEGER
        } else {
            match item.extract::<i64>() {
                Ok(v) if v < 0 => batch::NEGATIVE,
                Ok(v) => v,
                Err(_) => match item.extract::<u128>() {
                    Ok(_) => batch::TOO_LARGE,
                    Err(_) => match item.extract::<i128>() {
                        Ok(_) => batch::NEGATIVE,
                        Err(_) => batch::NOT_AN_INTEGER,
                    },
                },
            }
        };
        out.push(v);
    }
    Ok(out)
}

/// A boolean column from `bytes` (0/1 per row) or a `list` of bools (anything else becomes an invalid flag).
fn bool_column(name: &str, obj: &Bound<'_, PyAny>) -> Result<Vec<u8>, SamyaError> {
    if let Ok(b) = obj.cast::<PyBytes>() {
        return Ok(b.as_bytes().to_vec());
    }
    let list = obj
        .cast::<PyList>()
        .map_err(|_| column_error(name, "expected a list of booleans or bytes of 0/1"))?;
    Ok(list
        .iter()
        .map(|item| {
            if item.is_instance_of::<PyBool>() {
                u8::from(item.is_truthy().unwrap_or(false))
            } else {
                2
            }
        })
        .collect())
}

type BatchReturn<'py> = (
    String,
    Option<Bound<'py, PyBytes>>,
    Option<Bound<'py, PyBytes>>,
    Option<Bound<'py, PyBytes>>,
    Option<Bound<'py, PyBytes>>,
    Option<Bound<'py, PyBytes>>,
);

fn int_bytes<'py>(py: Python<'py>, v: &[i64]) -> PyResult<Bound<'py, PyBytes>> {
    PyBytes::new_with(py, v.len() * 8, |buf| {
        for (dst, x) in buf.chunks_exact_mut(8).zip(v) {
            dst.copy_from_slice(&x.to_le_bytes());
        }
        Ok(())
    })
}

/// Batch capacity allocation. Returns `(envelope_json, status, recovered, unmet, sealed, offsets)`: the
/// envelope holds the header (or the error); the columns are packed bytes (u8 status codes, little-endian int64
/// recovered/unmet with -1 for unknown, the concatenated sealed texts and little-endian uint64 offsets).
#[pyfunction]
#[pyo3(signature = (demand, capacity, used, eligible, headroom, modeled, options_json))]
#[allow(clippy::too_many_arguments)]
fn capacity_batch<'py>(
    py: Python<'py>,
    demand: &Bound<'py, PyAny>,
    capacity: &Bound<'py, PyAny>,
    used: &Bound<'py, PyAny>,
    eligible: &Bound<'py, PyAny>,
    headroom: Option<&Bound<'py, PyAny>>,
    modeled: Option<&Bound<'py, PyAny>>,
    options_json: &str,
) -> PyResult<BatchReturn<'py>> {
    let fail = |e: SamyaError| -> BatchReturn<'py> {
        (
            format!(r#"{{"ok":false,"error":{}}}"#, e.to_json()),
            None,
            None,
            None,
            None,
            None,
        )
    };
    let columns = (|| -> Result<_, SamyaError> {
        Ok((
            int_column("demand", demand)?,
            int_column("capacity", capacity)?,
            int_column("used", used)?,
            bool_column("eligible", eligible)?,
            headroom
                .map(|h| int_column("shared_headroom", h))
                .transpose()?,
            modeled
                .map(|m| bool_column("shared_modeled", m))
                .transpose()?,
        ))
    })();
    let (d, c, u, e, h, m) = match columns {
        Ok(cols) => cols,
        Err(err) => return Ok(fail(err)),
    };
    let options =
        samya_core::json::parse_strict(options_json).and_then(|v| batch::parse_options(Some(&v)));
    let options = match options {
        Ok(o) => o,
        Err(err) => return Ok(fail(err)),
    };
    let outcome = py.detach(|| {
        let cols = batch::Columns {
            demand: &d,
            capacity: &c,
            used: &u,
            eligible: &e,
            headroom: h.as_deref(),
            modeled: m.as_deref(),
        };
        batch::allocate_columns(&cols, &options).map(|out| (out, batch::header(d.len(), &options)))
    });
    let (out, header) = match outcome {
        Ok(x) => x,
        Err(err) => return Ok(fail(err)),
    };
    let envelope = format!(r#"{{"ok":true,"result":{header}}}"#);
    let sealed = out.sealed.as_deref().map(|b| PyBytes::new(py, b));
    let offsets = match &out.offsets {
        Some(o) => Some(PyBytes::new_with(py, o.len() * 8, |buf| {
            for (dst, x) in buf.chunks_exact_mut(8).zip(o) {
                dst.copy_from_slice(&x.to_le_bytes());
            }
            Ok(())
        })?),
        None => None,
    };
    Ok((
        envelope,
        Some(PyBytes::new(py, &out.status)),
        Some(int_bytes(py, &out.recovered)?),
        Some(int_bytes(py, &out.unmet)?),
        sealed,
        offsets,
    ))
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
    // --- discrete (Stage B) ---
    m.add_function(wrap_pyfunction!(execute_text, m)?)?;
    m.add_function(wrap_pyfunction!(capacity_batch, m)?)?;
    // --- mechanics (Stage B) ---
    m.add_function(wrap_pyfunction!(execute_parts, m)?)?;
    Ok(())
}
