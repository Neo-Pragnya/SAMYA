//! Batch capacity allocation: many independent single-route problems in one call.
//!
//! The input is columnar: one integer column per quantity, with `-1` meaning unknown (`null`). Row `i` stands
//! for the documents [`row_documents`] builds (model `model_id`, route `fallback`, optional resource `shared`,
//! scenario `<scenario_prefix><i>`), so its answer is defined by the single call on those documents.
//!
//! Output is columnar too: a status code, recovered and unmet per row (`-1` when unknown). With `seal` set, each
//! row's full sealed `samya.allocation-result/1` is also produced, byte-identical to
//! [`crate::capacity::allocate_documents_text`] on the row's documents (the batch calls exactly that, in
//! parallel). Without `seal` no digest is computed: that is the explicitly unsealed bulk mode.
//!
//! Column sentinels below `-1` are reserved for a host bridge: [`NEGATIVE`] (a negative integer was supplied),
//! [`NOT_AN_INTEGER`] and [`TOO_LARGE`]. Each one is reported as the matching validation error at its row.

use crate::capacity;
use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{as_array, as_object, check_keys, nonneg_int, opt_str, required};
use rayon::prelude::*;
use serde_json::{json, Value};
use std::sync::atomic::{AtomicBool, Ordering};

/// Unknown (`null`).
pub const NULL: i64 = -1;
/// A host bridge saw a negative integer.
pub const NEGATIVE: i64 = i64::MIN;
/// A host bridge saw something that is not an integer (or `null`).
pub const NOT_AN_INTEGER: i64 = i64::MIN + 1;
/// A host bridge saw an integer above `i64::MAX`.
pub const TOO_LARGE: i64 = i64::MIN + 2;

/// Status codes of the `status` column, in code order.
pub const STATUS_CODES: [&str; 3] = ["complete", "partial", "unknown"];

/// Schema of the batch header.
pub const BATCH_SCHEMA: &str = "samya.allocation-batch/1";

/// Input columns. All have the same length.
#[derive(Debug, Clone, Copy)]
pub struct Columns<'a> {
    /// Displaced demand per row (never unknown).
    pub demand: &'a [i64],
    /// Route capacity (`-1` unknown).
    pub capacity: &'a [i64],
    /// Existing load (`-1` unknown).
    pub used: &'a [i64],
    /// Eligibility: 0 or 1 (anything else is invalid).
    pub eligible: &'a [u8],
    /// Shared headroom (`-1` unknown); `None` when no row models a shared resource.
    pub headroom: Option<&'a [i64]>,
    /// Whether the row models the shared resource (0/1); `None` means every row does when `headroom` is given.
    pub modeled: Option<&'a [u8]>,
}

/// Batch options.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Options {
    /// Unit of every quantity.
    pub unit: String,
    /// Model ID of every row's model document.
    pub model_id: String,
    /// Scenario ID prefix; row `i` gets `<prefix><i>`.
    pub scenario_prefix: String,
    /// Produce each row's sealed result document.
    pub seal: bool,
}

impl Default for Options {
    fn default() -> Self {
        Options {
            unit: "reads/min".to_owned(),
            model_id: "capacity-batch".to_owned(),
            scenario_prefix: "row-".to_owned(),
            seal: true,
        }
    }
}

/// Batch output.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Output {
    /// Status code per row (index into [`STATUS_CODES`]).
    pub status: Vec<u8>,
    /// Recovered per row (`-1` unknown).
    pub recovered: Vec<i64>,
    /// Unmet per row (`-1` unknown).
    pub unmet: Vec<i64>,
    /// With `seal`: every row's sealed result text, concatenated.
    pub sealed: Option<Vec<u8>>,
    /// With `seal`: `n + 1` byte offsets into `sealed`.
    pub offsets: Option<Vec<u64>>,
}

/// Rows per piece of sealed text in [`ChunkedOutput`] (the last piece may hold fewer).
pub const SEALED_PIECE_ROWS: usize = 8192;

/// Batch output with the sealed text in pieces of [`SEALED_PIECE_ROWS`] rows, so that a caller copying it
/// elsewhere (into Python objects) can release each piece as it goes instead of holding the text twice.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ChunkedOutput {
    /// Status code per row (index into [`STATUS_CODES`]).
    pub status: Vec<u8>,
    /// Recovered per row (`-1` unknown).
    pub recovered: Vec<i64>,
    /// Unmet per row (`-1` unknown).
    pub unmet: Vec<i64>,
    /// With `seal`: the sealed result texts, concatenated within each piece. No row spans two pieces.
    pub sealed: Option<Vec<Vec<u8>>>,
    /// With `seal`: `n + 1` byte offsets into the concatenation of every piece.
    pub offsets: Option<Vec<u64>>,
}

fn quantity(col: &str, i: usize, v: i64, nullable: bool) -> Result<Option<u64>> {
    if v >= 0 {
        return Ok(Some(v as u64));
    }
    if v == NULL && nullable {
        return Ok(None);
    }
    let path = format!("/columns/{col}/{i}");
    match v {
        NULL if nullable => Ok(None),
        NOT_AN_INTEGER => Err(SamyaError::new(
            ErrorCode::Field,
            path,
            "expected an integer or null",
        )),
        TOO_LARGE => Err(SamyaError::new(
            ErrorCode::InvalidNumber,
            path,
            "integers in a batch column must fit in a signed 64-bit integer",
        )),
        v if v < 0 => Err(SamyaError::new(
            ErrorCode::NegativeQuantity,
            path,
            if nullable {
                "must be a nonnegative integer, or -1 for unknown"
            } else {
                "must be a nonnegative integer"
            },
        )),
        v => Ok(Some(v as u64)),
    }
}

fn flag(col: &str, i: usize, b: u8) -> Result<bool> {
    match b {
        0 => Ok(false),
        1 => Ok(true),
        _ => Err(SamyaError::new(
            ErrorCode::Field,
            format!("/columns/{col}/{i}"),
            "must be true or false",
        )),
    }
}

/// One validated row.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct RowInput {
    /// Demand.
    pub demand: u64,
    /// Capacity (`None` unknown).
    pub capacity: Option<u64>,
    /// Used (`None` unknown).
    pub used: Option<u64>,
    /// Eligibility.
    pub eligible: bool,
    /// `None`: no shared resource modeled; `Some(None)`: modeled, unknown; `Some(Some(h))`: measured.
    pub headroom: Option<Option<u64>>,
}

fn check_lengths(cols: &Columns<'_>) -> Result<()> {
    let n = cols.demand.len();
    let mut lens = vec![
        ("capacity", cols.capacity.len()),
        ("used", cols.used.len()),
        ("eligible", cols.eligible.len()),
    ];
    if let Some(h) = cols.headroom {
        lens.push(("shared_headroom", h.len()));
    }
    if let Some(m) = cols.modeled {
        if cols.headroom.is_none() {
            return Err(SamyaError::new(
                ErrorCode::Field,
                "/columns/shared_modeled",
                "shared_modeled needs a shared_headroom column",
            ));
        }
        lens.push(("shared_modeled", m.len()));
    }
    for (name, len) in lens {
        if len != n {
            return Err(SamyaError::new(
                ErrorCode::Field,
                format!("/columns/{name}"),
                format!("column has {len} rows but demand has {n}"),
            ));
        }
    }
    Ok(())
}

/// Validate row `i` (lengths already checked).
pub fn row(cols: &Columns<'_>, i: usize) -> Result<RowInput> {
    let headroom = match cols.headroom {
        None => None,
        Some(h) => {
            let modeled = match cols.modeled {
                None => true,
                Some(m) => flag("shared_modeled", i, m[i])?,
            };
            if modeled {
                Some(quantity("shared_headroom", i, h[i], true)?)
            } else {
                None
            }
        }
    };
    Ok(RowInput {
        demand: quantity("demand", i, cols.demand[i], false)?.unwrap_or(0),
        capacity: quantity("capacity", i, cols.capacity[i], true)?,
        used: quantity("used", i, cols.used[i], true)?,
        eligible: flag("eligible", i, cols.eligible[i])?,
        headroom,
    })
}

/// The single-route answer for one row: `(status code, recovered, unmet)`, the same as the single call gives.
pub fn answer(r: &RowInput) -> (u8, Option<u64>) {
    if r.demand == 0 {
        return (0, Some(0));
    }
    if !r.eligible {
        return (1, Some(0));
    }
    let (Some(c), Some(u)) = (r.capacity, r.used) else {
        return (2, None);
    };
    let mut x = r.demand.min(c.saturating_sub(u));
    match r.headroom {
        Some(None) => return (2, None),
        Some(Some(h)) => x = x.min(h),
        None => {}
    }
    (if x == r.demand { 0 } else { 1 }, Some(x))
}

fn opt(v: Option<u64>) -> Value {
    v.map_or(Value::Null, |x| json!(x))
}

/// The model and scenario documents that row `i` stands for.
pub fn row_documents(r: &RowInput, i: usize, options: &Options) -> (Value, Value) {
    let mut route = json!({"id": "fallback", "capacity": opt(r.capacity), "used": opt(r.used)});
    let mut model = json!({
        "schema": "samya.capacity-model/1",
        "model_id": options.model_id,
        "unit": options.unit,
    });
    if let Some(h) = r.headroom {
        route["resources"] = json!(["shared"]);
        model["resources"] = json!([{"id": "shared", "headroom": opt(h)}]);
    }
    model["routes"] = json!([route]);
    let scenario = json!({
        "schema": "samya.outage-scenario/1",
        "scenario_id": format!("{}{i}", options.scenario_prefix),
        "demand": r.demand,
        "unit": options.unit,
        "fallback_routes": ["fallback"],
        "eligibility": {"fallback": r.eligible},
    });
    (model, scenario)
}

/// The sealed result text of row `i` (the single call on the row's documents).
pub fn row_sealed(r: &RowInput, i: usize, options: &Options) -> Result<String> {
    let (m, s) = row_documents(r, i, options);
    capacity::allocate_documents_text(&m, &s)
}

/// Rows below this count are solved on the calling thread.
const PARALLEL_MIN: usize = 4096;

fn check_options(options: &Options) -> Result<()> {
    for (name, v) in [("unit", &options.unit), ("model_id", &options.model_id)] {
        if v.is_empty() {
            return Err(SamyaError::new(
                ErrorCode::Field,
                format!("/options/{name}"),
                "must not be empty",
            ));
        }
    }
    Ok(())
}

/// Solve every row. Invalid input anywhere is a validation error naming the first offending row.
pub fn allocate_columns(cols: &Columns<'_>, options: &Options) -> Result<Output> {
    let out = allocate_columns_chunked(cols, options)?;
    let sealed = out.sealed.map(|pieces| {
        let mut blob = Vec::with_capacity(pieces.iter().map(Vec::len).sum());
        for piece in pieces {
            blob.extend_from_slice(&piece);
        }
        blob
    });
    Ok(Output {
        status: out.status,
        recovered: out.recovered,
        unmet: out.unmet,
        sealed,
        offsets: out.offsets,
    })
}

/// [`allocate_columns`] with the sealed text in pieces. Each row's text is written straight into its piece
/// (no per-row string outlives its row), so the pieces hold the sealed text once.
pub fn allocate_columns_chunked(cols: &Columns<'_>, options: &Options) -> Result<ChunkedOutput> {
    check_options(options)?;
    check_lengths(cols)?;
    let n = cols.demand.len();
    let mut status = vec![0u8; n];
    let mut recovered = vec![NULL; n];
    let mut unmet = vec![NULL; n];
    let invalid = AtomicBool::new(false);
    let fill = |(i, ((s, rec), un)): (usize, ((&mut u8, &mut i64), &mut i64))| {
        let Ok(r) = row(cols, i) else {
            invalid.store(true, Ordering::Relaxed);
            return;
        };
        let (code, x) = answer(&r);
        *s = code;
        if let Some(x) = x {
            *rec = x as i64;
            *un = (r.demand - x) as i64;
        }
    };
    if n >= PARALLEL_MIN {
        status
            .par_iter_mut()
            .zip(recovered.par_iter_mut())
            .zip(unmet.par_iter_mut())
            .enumerate()
            .with_min_len(PARALLEL_MIN / 4)
            .for_each(fill);
    } else {
        status
            .iter_mut()
            .zip(recovered.iter_mut())
            .zip(unmet.iter_mut())
            .enumerate()
            .for_each(fill);
    }
    if invalid.load(Ordering::Relaxed) {
        // Report the first offending row, whichever thread saw an error first.
        for i in 0..n {
            row(cols, i)?;
        }
    }
    let (sealed, offsets) = if options.seal {
        // Pieces are written one after another, each piece's rows in parallel. A piece is large enough that
        // the allocator returns its memory to the system when the caller releases it.
        let mut pieces: Vec<(Vec<u8>, Vec<u32>)> =
            Vec::with_capacity(n.div_ceil(SEALED_PIECE_ROWS));
        for p in 0..n.div_ceil(SEALED_PIECE_ROWS) {
            let rows = p * SEALED_PIECE_ROWS..((p + 1) * SEALED_PIECE_ROWS).min(n);
            let texts: Vec<String> = rows
                .into_par_iter()
                .with_min_len(64)
                .map(|i| row_sealed(&row(cols, i)?, i, options))
                .collect::<Result<Vec<_>>>()?;
            let mut text = Vec::with_capacity(texts.iter().map(String::len).sum());
            let mut lengths = Vec::with_capacity(texts.len());
            for t in texts {
                text.extend_from_slice(t.as_bytes());
                lengths.push(t.len() as u32);
            }
            pieces.push((text, lengths));
        }
        let mut offsets = Vec::with_capacity(n + 1);
        let mut at = 0u64;
        offsets.push(at);
        for (_, lengths) in &pieces {
            for &len in lengths {
                at += u64::from(len);
                offsets.push(at);
            }
        }
        (
            Some(pieces.into_iter().map(|(text, _)| text).collect()),
            Some(offsets),
        )
    } else {
        (None, None)
    };
    Ok(ChunkedOutput {
        status,
        recovered,
        unmet,
        sealed,
        offsets,
    })
}

/// The batch header: schema, count, unit, IDs, status codes and whether rows are sealed.
pub fn header(n: usize, options: &Options) -> Value {
    json!({
        "schema": BATCH_SCHEMA,
        "count": n,
        "unit": options.unit,
        "model_id": options.model_id,
        "scenario_prefix": options.scenario_prefix,
        "status_codes": STATUS_CODES,
        "null": NULL,
        "sealed": options.seal,
        "solver": {"name": capacity::SOLVER, "version": crate::VERSION},
    })
}

/// Parse batch options from JSON (`{"unit", "model_id", "scenario_prefix", "seal"}`, all optional).
pub fn parse_options(v: Option<&Value>) -> Result<Options> {
    let mut o = Options::default();
    let Some(v) = v else {
        return Ok(o);
    };
    let path = "/options";
    let obj = as_object(v, path)?;
    check_keys(obj, &["unit", "model_id", "scenario_prefix", "seal"], path)?;
    if let Some(u) = opt_str(obj, "unit", path)? {
        o.unit = u.to_owned();
    }
    if let Some(m) = opt_str(obj, "model_id", path)? {
        o.model_id = m.to_owned();
    }
    if let Some(p) = obj.get("scenario_prefix") {
        o.scenario_prefix = p
            .as_str()
            .ok_or_else(|| {
                SamyaError::new(
                    ErrorCode::Field,
                    "/options/scenario_prefix",
                    "expected a string",
                )
            })?
            .to_owned();
    }
    if let Some(s) = obj.get("seal") {
        o.seal = s.as_bool().ok_or_else(|| {
            SamyaError::new(ErrorCode::Field, "/options/seal", "expected true or false")
        })?;
    }
    Ok(o)
}

fn int_column(v: &Value, name: &str) -> Result<Vec<i64>> {
    let path = format!("/columns/{name}");
    as_array(v, &path)?
        .iter()
        .enumerate()
        .map(|(i, x)| match x {
            Value::Null => Ok(NULL),
            other => {
                let u = nonneg_int(other, &format!("{path}/{i}"))?;
                i64::try_from(u).or(Ok(TOO_LARGE))
            }
        })
        .collect()
}

fn bool_column(v: &Value, name: &str) -> Result<Vec<u8>> {
    let path = format!("/columns/{name}");
    as_array(v, &path)?
        .iter()
        .map(|x| Ok(x.as_bool().map_or(2, u8::from)))
        .collect()
}

/// The columns of a JSON request, owned.
struct ColumnData {
    demand: Vec<i64>,
    capacity: Vec<i64>,
    used: Vec<i64>,
    eligible: Vec<u8>,
    headroom: Option<Vec<i64>>,
    modeled: Option<Vec<u8>>,
}

impl ColumnData {
    fn columns(&self) -> Columns<'_> {
        Columns {
            demand: &self.demand,
            capacity: &self.capacity,
            used: &self.used,
            eligible: &self.eligible,
            headroom: self.headroom.as_deref(),
            modeled: self.modeled.as_deref(),
        }
    }
}

/// Read `{"columns": {...}, "options": {...}}`.
fn parse_request(request: &Value) -> Result<(ColumnData, Options)> {
    let o = as_object(request, "")?;
    check_keys(o, &["columns", "options"], "")?;
    let options = parse_options(o.get("options"))?;
    let c = as_object(required(o, "columns", "")?, "/columns")?;
    check_keys(
        c,
        &[
            "demand",
            "capacity",
            "used",
            "eligible",
            "shared_headroom",
            "shared_modeled",
        ],
        "/columns",
    )?;
    let data = ColumnData {
        demand: int_column(required(c, "demand", "/columns")?, "demand")?,
        capacity: int_column(required(c, "capacity", "/columns")?, "capacity")?,
        used: int_column(required(c, "used", "/columns")?, "used")?,
        eligible: bool_column(required(c, "eligible", "/columns")?, "eligible")?,
        headroom: c
            .get("shared_headroom")
            .map(|v| int_column(v, "shared_headroom"))
            .transpose()?,
        modeled: c
            .get("shared_modeled")
            .map(|v| bool_column(v, "shared_modeled"))
            .transpose()?,
    };
    Ok((data, options))
}

/// JSON form (for the CLI and non-Python hosts): `{"columns": {...}, "options": {...}}` →
/// `{header..., "status": [...], "recovered": [...], "unmet": [...], "results": [...]?}`.
pub fn allocate_json(request: &Value) -> Result<Value> {
    let (data, options) = parse_request(request)?;
    let out = allocate_columns(&data.columns(), &options)?;
    let mut h = header(data.demand.len(), &options);
    let nullable = |v: &[i64]| -> Value {
        Value::Array(
            v.iter()
                .map(|&x| if x == NULL { Value::Null } else { json!(x) })
                .collect(),
        )
    };
    h["status"] = Value::Array(
        out.status
            .iter()
            .map(|&s| json!(STATUS_CODES[s as usize]))
            .collect(),
    );
    h["recovered"] = nullable(&out.recovered);
    h["unmet"] = nullable(&out.unmet);
    if let (Some(blob), Some(offsets)) = (&out.sealed, &out.offsets) {
        let mut results = Vec::with_capacity(data.demand.len());
        for w in offsets.windows(2) {
            let text = std::str::from_utf8(&blob[w[0] as usize..w[1] as usize]).unwrap_or("null");
            results.push(crate::json::parse_strict(text)?);
        }
        h["results"] = Value::Array(results);
    }
    Ok(h)
}

/// `[x, null, ...]`: a column with [`NULL`] written as `null`.
fn nullable_array(values: &[i64]) -> Vec<u8> {
    let mut out = Vec::with_capacity(values.len() * 4 + 2);
    out.push(b'[');
    for (i, &v) in values.iter().enumerate() {
        if i > 0 {
            out.push(b',');
        }
        if v == NULL {
            out.extend_from_slice(b"null");
        } else {
            crate::canon::write_i64(&mut out, v);
        }
    }
    out.push(b']');
    out
}

/// [`allocate_json`] split for a caller that writes the result out: the result without `results` as canonical
/// text, and, with `seal`, the sealed rows as a few texts of whole rows joined by commas, in row order (one text
/// per piece of [`SEALED_PIECE_ROWS`] rows). The rows are the solver's own sealed documents, copied once and never
/// parsed again, so the result is never held as a tree. `"[" + texts.join(",") + "]"` is the `results` member;
/// put back in its sorted place, the parts parse to the value [`allocate_json`] returns.
pub fn allocate_json_parts(request: &Value) -> Result<(Vec<u8>, Option<Vec<String>>)> {
    let (data, options) = parse_request(request)?;
    let n = data.demand.len();
    let out = allocate_columns_chunked(&data.columns(), &options)?;
    drop(data);
    let mut fields = std::collections::BTreeMap::new();
    if let Value::Object(map) = header(n, &options) {
        for (k, v) in map {
            fields.insert(k, crate::canon::bytes(&v));
        }
    }
    fields.insert(
        "status".to_owned(),
        crate::canon::str_array(out.status.iter().map(|&s| STATUS_CODES[s as usize])),
    );
    fields.insert("recovered".to_owned(), nullable_array(&out.recovered));
    fields.insert("unmet".to_owned(), nullable_array(&out.unmet));
    let head = crate::canon::object(&fields);
    let rows = match (out.sealed, out.offsets) {
        (Some(pieces), Some(offsets)) => {
            let mut texts = Vec::with_capacity(pieces.len());
            let (mut row, mut base) = (0usize, 0u64);
            for piece in pieces {
                let end = base + piece.len() as u64;
                let mut text = Vec::with_capacity(piece.len() + SEALED_PIECE_ROWS);
                while row < n && offsets[row + 1] <= end {
                    if !text.is_empty() {
                        text.push(b',');
                    }
                    let (a, b) = (
                        (offsets[row] - base) as usize,
                        (offsets[row + 1] - base) as usize,
                    );
                    text.extend_from_slice(&piece[a..b]);
                    row += 1;
                }
                base = end;
                // Sealed text written by this crate is ASCII.
                texts.push(String::from_utf8(text).unwrap_or_default());
            }
            Some(texts)
        }
        _ => None,
    };
    Ok((head, rows))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::capacity::allocate_documents;
    use proptest::prelude::*;

    fn arb_row() -> impl Strategy<Value = RowInput> {
        (
            0u64..60,
            prop::option::of(0u64..60),
            prop::option::of(0u64..60),
            any::<bool>(),
            prop::option::of(prop::option::of(0u64..60)),
        )
            .prop_map(|(demand, capacity, used, eligible, headroom)| RowInput {
                demand,
                capacity,
                used,
                eligible,
                headroom,
            })
    }

    proptest! {
        #[test]
        fn columns_equal_single_call(rows in prop::collection::vec(arb_row(), 1..40)) {
            let enc = |v: Option<u64>| v.map_or(NULL, |x| x as i64);
            let demand: Vec<i64> = rows.iter().map(|r| r.demand as i64).collect();
            let capacity: Vec<i64> = rows.iter().map(|r| enc(r.capacity)).collect();
            let used: Vec<i64> = rows.iter().map(|r| enc(r.used)).collect();
            let eligible: Vec<u8> = rows.iter().map(|r| u8::from(r.eligible)).collect();
            let headroom: Vec<i64> = rows.iter().map(|r| enc(r.headroom.flatten())).collect();
            let modeled: Vec<u8> = rows.iter().map(|r| u8::from(r.headroom.is_some())).collect();
            let cols = Columns {
                demand: &demand, capacity: &capacity, used: &used, eligible: &eligible,
                headroom: Some(&headroom), modeled: Some(&modeled),
            };
            let options = Options::default();
            let out = allocate_columns(&cols, &options).unwrap();
            let blob = out.sealed.unwrap();
            let offsets = out.offsets.unwrap();
            for (i, r) in rows.iter().enumerate() {
                let (m, s) = row_documents(r, i, &options);
                let single = allocate_documents(&m, &s).unwrap();
                prop_assert_eq!(single["status"].as_str().unwrap(), STATUS_CODES[out.status[i] as usize]);
                prop_assert_eq!(single["recovered"].as_i64().unwrap_or(NULL), out.recovered[i]);
                prop_assert_eq!(single["unmet"].as_i64().unwrap_or(NULL), out.unmet[i]);
                let text = std::str::from_utf8(&blob[offsets[i] as usize..offsets[i + 1] as usize]).unwrap();
                prop_assert_eq!(text, crate::canonical::canonical_json(&single));
            }
        }
    }

    #[test]
    fn json_parts_split_rows_across_pieces() {
        let n = 2 * SEALED_PIECE_ROWS + 5;
        let request = json!({
            "columns": {
                "demand": (0..n).map(|i| 30 + i % 7).collect::<Vec<_>>(),
                "capacity": vec![50; n],
                "used": (0..n).map(|i| 35 + i % 11).collect::<Vec<_>>(),
                "eligible": vec![true; n],
            },
        });
        let whole = allocate_json(&request).unwrap();
        let (head, rows) = allocate_json_parts(&request).unwrap();
        let rows = rows.unwrap();
        assert_eq!(rows.len(), 3);
        let mut joined: Value = serde_json::from_slice(&head).unwrap();
        joined["results"] = serde_json::from_str(&format!("[{}]", rows.join(","))).unwrap();
        assert_eq!(joined["results"].as_array().map(Vec::len), Some(n));
        assert_eq!(joined, whole);
    }

    #[test]
    fn invalid_cells_name_their_row() {
        let cols = Columns {
            demand: &[1, 2],
            capacity: &[1, NOT_AN_INTEGER],
            used: &[0, 0],
            eligible: &[1, 1],
            headroom: None,
            modeled: None,
        };
        let e = allocate_columns(&cols, &Options::default()).unwrap_err();
        assert_eq!(
            (e.code, e.path.as_str()),
            (ErrorCode::Field, "/columns/capacity/1")
        );
        let cols = Columns {
            demand: &[-1],
            capacity: &[1],
            used: &[0],
            eligible: &[1],
            headroom: None,
            modeled: None,
        };
        let e = allocate_columns(&cols, &Options::default()).unwrap_err();
        assert_eq!(e.code, ErrorCode::NegativeQuantity);
        let cols = Columns {
            demand: &[1],
            capacity: &[1, 2],
            used: &[0],
            eligible: &[1],
            headroom: None,
            modeled: None,
        };
        assert_eq!(
            allocate_columns(&cols, &Options::default())
                .unwrap_err()
                .code,
            ErrorCode::Field
        );
        let cols = Columns {
            demand: &[1],
            capacity: &[TOO_LARGE],
            used: &[0],
            eligible: &[3],
            headroom: None,
            modeled: None,
        };
        assert_eq!(
            allocate_columns(&cols, &Options::default())
                .unwrap_err()
                .code,
            ErrorCode::InvalidNumber
        );
    }
}
