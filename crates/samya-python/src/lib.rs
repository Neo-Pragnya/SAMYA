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

// --- discrete ---

use pyo3::types::{PyBool, PyBytes, PyList};
use samya_core::{batch, ErrorCode, SamyaError};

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
    Option<Bound<'py, PyList>>,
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
        samya_core::threads::install(|| batch::allocate_columns_chunked(&cols, &options))
            .map(|out| (out, batch::header(d.len(), &options)))
    });
    let (out, header) = match outcome {
        Ok(x) => x,
        Err(err) => return Ok(fail(err)),
    };
    let envelope = format!(r#"{{"ok":true,"result":{header}}}"#);
    // One Python bytes object per piece, each piece released as soon as it is copied: the sealed text is held
    // about once, not as Rust text and a Python copy side by side.
    let sealed = match out.sealed {
        Some(pieces) => {
            let list = PyList::empty(py);
            for piece in pieces {
                list.append(PyBytes::new(py, &piece))?;
            }
            Some(list)
        }
        None => None,
    };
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

// --- mechanics ---
/// Like `execute`, but sealed results are written once as canonical text, and a large result record (a fracture
/// result's `rounds`) comes back separately as a list of canonical JSON texts, one per element, so Python parses
/// only what it reads. The GIL is released while solving.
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

/// An integer column from packed little-endian int64 `bytes`, any buffer of 64- or 32-bit integers (an
/// `array.array`, a NumPy array, a memoryview), or a `list` of `int`.
fn index_column(
    py: Python<'_>,
    name: &str,
    obj: &Bound<'_, PyAny>,
) -> Result<Vec<i64>, SamyaError> {
    use pyo3::buffer::PyBuffer;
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
    if let Ok(list) = obj.cast::<PyList>() {
        return list
            .iter()
            .enumerate()
            .map(|(i, item)| {
                if item.is_instance_of::<PyBool>() {
                    return Err(column_error(
                        name,
                        &format!("row {i}: expected an integer, found a bool"),
                    ));
                }
                item.extract::<i64>().map_err(|_| {
                    column_error(
                        name,
                        &format!("row {i}: expected an integer that fits in 64 bits"),
                    )
                })
            })
            .collect();
    }
    let bad = || {
        column_error(
            name,
            "expected a list of int, packed int64 bytes or a buffer of integers",
        )
    };
    if let Ok(buf) = PyBuffer::<i64>::get(obj) {
        return buf.to_vec(py).map_err(|_| bad());
    }
    if let Ok(buf) = PyBuffer::<i32>::get(obj) {
        return Ok(buf
            .to_vec(py)
            .map_err(|_| bad())?
            .into_iter()
            .map(i64::from)
            .collect());
    }
    if let Ok(buf) = PyBuffer::<u32>::get(obj) {
        return Ok(buf
            .to_vec(py)
            .map_err(|_| bad())?
            .into_iter()
            .map(i64::from)
            .collect());
    }
    Err(bad())
}

/// Component counts of a graph given as columns (`samya.geometry.components_columns_text`). `vertices` is a
/// vertex count or a list of names; `distance` is an integer column (scaled by `distance_scale` in the options)
/// or a list of decimal strings. Returns the same envelope as `execute("component_counts", ...)` on the
/// equivalent document. The columns are copied once; the GIL is released while solving.
#[pyfunction]
fn component_counts_columns(
    py: Python<'_>,
    a: &Bound<'_, PyAny>,
    b: &Bound<'_, PyAny>,
    distance: &Bound<'_, PyAny>,
    vertices: &Bound<'_, PyAny>,
    options_json: &str,
) -> String {
    use samya_core::geometry::{components_columns_text, DistanceColumn, GraphColumns};
    let fail = |e: SamyaError| format!(r#"{{"ok":false,"error":{}}}"#, e.to_json());
    let parsed = (|| -> Result<_, SamyaError> {
        let opts = samya_core::json::parse_strict(options_json)?;
        let text = |key: &str, default: &str| -> String {
            opts.get(key)
                .and_then(|v| v.as_str())
                .unwrap_or(default)
                .to_owned()
        };
        let scale = match opts.get("distance_scale") {
            None => 0,
            Some(v) => v
                .as_u64()
                .and_then(|s| u32::try_from(s).ok())
                .ok_or_else(|| column_error("distance_scale", "expected a nonnegative integer"))?,
        };
        let query = opts
            .get("query")
            .cloned()
            .ok_or_else(|| column_error("query", "missing"))?;
        let (names, count) = if let Ok(n) = vertices.extract::<usize>() {
            (None, n)
        } else {
            let names: Vec<String> = vertices.extract().map_err(|_| {
                column_error("vertices", "expected a vertex count or a list of str")
            })?;
            let n = names.len();
            (Some(names), n)
        };
        let distance = match distance.cast::<PyList>() {
            Ok(list)
                if list.len() > 0
                    && list
                        .get_item(0)
                        .is_ok_and(|x| x.is_instance_of::<pyo3::types::PyString>()) =>
            {
                DistanceColumn::Text(list.extract().map_err(|_| {
                    column_error("distance", "a list of decimal strings must hold only str")
                })?)
            }
            _ => DistanceColumn::Scaled {
                values: index_column(py, "distance", distance)?,
                scale,
            },
        };
        Ok((
            GraphColumns {
                graph_id: text("graph_id", "graph"),
                distance_unit: text("distance_unit", "dimensionless"),
                names,
                vertex_count: count,
                a: index_column(py, "a", a)?,
                b: index_column(py, "b", b)?,
                distance,
            },
            query,
        ))
    })();
    let (cols, query) = match parsed {
        Ok(x) => x,
        Err(e) => return fail(e),
    };
    py.detach(move || {
        match samya_core::threads::install(|| components_columns_text(&cols, &query)) {
            Ok(text) => format!(r#"{{"ok":true,"result":{text}}}"#),
            Err(e) => fail(e),
        }
    })
}

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(execute, m)?)?;
    m.add_function(wrap_pyfunction!(core_version, m)?)?;
    m.add("__version__", samya_core::VERSION)?;
    // --- discrete ---
    m.add_function(wrap_pyfunction!(capacity_batch, m)?)?;
    m.add_function(wrap_pyfunction!(component_counts_columns, m)?)?;
    // --- mechanics ---
    m.add_function(wrap_pyfunction!(execute_parts, m)?)?;
    Ok(())
}
