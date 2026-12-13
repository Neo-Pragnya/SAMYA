//! Fast canonical JSON and the crate's one SHA-256 helper.
//!
//! Every byte written here equals what [`crate::canonical`] (the slow reference definition) writes; tests,
//! including property tests over random documents, check this. Digests use the `sha2` crate, which selects the
//! SHA-NI (x86_64) or ARMv8 SHA2 (aarch64) instructions at run time and falls back to portable code elsewhere,
//! with no C toolchain and no build-time CPU flags.
//!
//! What makes it cheaper than the reference writer:
//!
//! - keys are written in map order when the map is already sorted (serde_json's default map is ordered), so no
//!   per-object key vector is allocated and sorted; an unsorted map falls back to sorting;
//! - runs of printable ASCII in strings are copied as slices;
//! - integers and floats are formatted without a heap allocation;
//! - long arrays can be written in parallel chunks ([`write_value_par`]);
//! - sealing writes the body once, hashes it, and splices `"result_sha256"` into its sorted position
//!   ([`seal_text`]) instead of cloning the object and serializing it a second time; [`seal_fields`] does the same
//!   for objects assembled from already canonical member bytes, and [`Canon`] writes hand-ordered documents.

use serde_json::{Map, Value};
pub use sha2::{Digest, Sha256};
use std::cell::RefCell;
use std::collections::BTreeMap;

thread_local! {
    static BUFFER: RefCell<Vec<u8>> = RefCell::new(Vec::with_capacity(4096));
}

const HEX: &[u8; 16] = b"0123456789abcdef";

/// Lowercase hex of a digest (or any bytes).
pub fn hex(digest: &[u8]) -> String {
    let mut out = String::with_capacity(digest.len() * 2);
    for b in digest {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 15) as usize] as char);
    }
    out
}

/// Lowercase hex SHA-256 of bytes. Every digest in the crate goes through this function or [`Sha256`].
pub fn sha256_hex(bytes: &[u8]) -> String {
    hex(&Sha256::digest(bytes))
}

/// Append the canonical JSON of `value` to `out`.
pub fn write_value(out: &mut Vec<u8>, value: &Value) {
    match value {
        Value::Null => out.extend_from_slice(b"null"),
        Value::Bool(true) => out.extend_from_slice(b"true"),
        Value::Bool(false) => out.extend_from_slice(b"false"),
        Value::Number(n) => {
            if let Some(u) = n.as_u64() {
                write_u64(out, u);
            } else if let Some(i) = n.as_i64() {
                write_i64(out, i);
            } else {
                out.extend_from_slice(n.to_string().as_bytes());
            }
        }
        Value::String(s) => write_str(out, s),
        Value::Array(items) => {
            out.push(b'[');
            for (i, item) in items.iter().enumerate() {
                if i > 0 {
                    out.push(b',');
                }
                write_value(out, item);
            }
            out.push(b']');
        }
        Value::Object(map) => write_object(out, map, write_value),
    }
}

/// Arrays at least this long are written in parallel chunks by [`write_value_par`].
const PAR_ARRAY: usize = 4096;

/// [`write_value`], writing long arrays in parallel chunks (the bytes are the same).
pub fn write_value_par(out: &mut Vec<u8>, value: &Value) {
    use rayon::prelude::*;
    match value {
        Value::Array(items) if items.len() >= PAR_ARRAY => {
            let chunks: Vec<Vec<u8>> = items
                .par_chunks(1024)
                .map(|chunk| {
                    let mut b = Vec::with_capacity(chunk.len() * 48);
                    for (i, item) in chunk.iter().enumerate() {
                        if i > 0 {
                            b.push(b',');
                        }
                        write_value(&mut b, item);
                    }
                    b
                })
                .collect();
            out.push(b'[');
            for (i, c) in chunks.iter().enumerate() {
                if i > 0 {
                    out.push(b',');
                }
                out.extend_from_slice(c);
            }
            out.push(b']');
        }
        Value::Object(map) => write_object(out, map, write_value_par),
        other => write_value(out, other),
    }
}

fn sorted(map: &Map<String, Value>) -> bool {
    let mut keys = map.keys();
    let Some(mut prev) = keys.next() else {
        return true;
    };
    for k in keys {
        if k <= prev {
            return false;
        }
        prev = k;
    }
    true
}

fn write_object(out: &mut Vec<u8>, map: &Map<String, Value>, inner: fn(&mut Vec<u8>, &Value)) {
    out.push(b'{');
    if sorted(map) {
        for (i, (k, v)) in map.iter().enumerate() {
            if i > 0 {
                out.push(b',');
            }
            write_str(out, k);
            out.push(b':');
            inner(out, v);
        }
    } else {
        let mut keys: Vec<&String> = map.keys().collect();
        keys.sort();
        for (i, k) in keys.iter().enumerate() {
            if i > 0 {
                out.push(b',');
            }
            write_str(out, k);
            out.push(b':');
            inner(out, &map[k.as_str()]);
        }
    }
    out.push(b'}');
}

/// Append a nonnegative integer in decimal.
pub fn write_u64(out: &mut Vec<u8>, mut n: u64) {
    let mut buf = [0u8; 20];
    let mut i = buf.len();
    loop {
        i -= 1;
        buf[i] = b'0' + (n % 10) as u8;
        n /= 10;
        if n == 0 {
            break;
        }
    }
    out.extend_from_slice(&buf[i..]);
}

/// Append a signed integer in decimal.
pub fn write_i64(out: &mut Vec<u8>, v: i64) {
    if v < 0 {
        out.push(b'-');
    }
    write_u64(out, v.unsigned_abs());
}

/// Append an unsigned 128-bit integer in decimal.
pub fn write_u128(out: &mut Vec<u8>, mut v: u128) {
    if let Ok(small) = u64::try_from(v) {
        write_u64(out, small);
        return;
    }
    let mut tmp = [0u8; 40];
    let mut i = tmp.len();
    loop {
        i -= 1;
        tmp[i] = b'0' + (v % 10) as u8;
        v /= 10;
        if v == 0 {
            break;
        }
    }
    out.extend_from_slice(&tmp[i..]);
}

/// Append a float exactly as serde_json writes a finite `f64` (shortest round-trip form, `5e+29` style
/// exponents); non-finite values are `null`. It goes through serde_json's own writer so these bytes and
/// [`crate::canonical`] (which seals and verifies through `serde_json::Value`) can never spell a float
/// differently.
pub fn write_f64(out: &mut Vec<u8>, v: f64) {
    if !v.is_finite() || serde_json::to_writer(&mut *out, &v).is_err() {
        out.extend_from_slice(b"null");
    }
}

/// Append a JSON string literal escaped exactly as [`crate::canonical`] does (Python `ensure_ascii`).
pub fn write_str(out: &mut Vec<u8>, s: &str) {
    out.push(b'"');
    let bytes = s.as_bytes();
    // Printable ASCII without quote or backslash is copied in runs.
    let mut start = 0;
    let mut i = 0;
    while i < bytes.len() {
        let b = bytes[i];
        if (0x20..0x7f).contains(&b) && b != b'"' && b != b'\\' {
            i += 1;
            continue;
        }
        out.extend_from_slice(&bytes[start..i]);
        if b < 0x80 {
            match b {
                b'"' => out.extend_from_slice(b"\\\""),
                b'\\' => out.extend_from_slice(b"\\\\"),
                b'\n' => out.extend_from_slice(b"\\n"),
                b'\r' => out.extend_from_slice(b"\\r"),
                b'\t' => out.extend_from_slice(b"\\t"),
                0x08 => out.extend_from_slice(b"\\b"),
                0x0c => out.extend_from_slice(b"\\f"),
                _ => escape_unit(out, u16::from(b)),
            }
            i += 1;
        } else {
            // `i` is at a character boundary: every earlier byte was ASCII or a whole character.
            let ch = s[i..].chars().next().unwrap_or('\u{fffd}');
            let mut buf = [0u16; 2];
            for unit in ch.encode_utf16(&mut buf) {
                escape_unit(out, *unit);
            }
            i += ch.len_utf8();
        }
        start = i;
    }
    out.extend_from_slice(&bytes[start..]);
    out.push(b'"');
}

fn escape_unit(out: &mut Vec<u8>, unit: u16) {
    out.extend_from_slice(b"\\u");
    for shift in [12, 8, 4, 0] {
        out.push(HEX[((unit >> shift) & 15) as usize]);
    }
}

fn with_buffer<T>(f: impl FnOnce(&mut Vec<u8>) -> T) -> T {
    BUFFER.with(|cell| match cell.try_borrow_mut() {
        Ok(mut buf) => {
            buf.clear();
            let out = f(&mut buf);
            // Do not keep a very large buffer alive on this thread.
            if buf.capacity() > (1 << 22) {
                *buf = Vec::with_capacity(4096);
            }
            out
        }
        // Re-entrant use (not expected): fall back to a fresh buffer.
        Err(_) => f(&mut Vec::new()),
    })
}

/// Canonical JSON text of a value (same bytes as [`crate::canonical::canonical_json`]).
pub fn canonical_json(value: &Value) -> String {
    // The writer emits ASCII only.
    String::from_utf8(bytes(value)).unwrap_or_default()
}

/// Canonical bytes of a JSON value.
pub fn bytes(value: &Value) -> Vec<u8> {
    let mut out = Vec::with_capacity(256);
    write_value(&mut out, value);
    out
}

/// SHA-256 of a value's canonical JSON (same digest as [`crate::canonical::digest`]). Long arrays are written in
/// parallel chunks.
pub fn digest(value: &Value) -> String {
    with_buffer(|buf| {
        write_value_par(buf, value);
        sha256_hex(buf)
    })
}

/// `[v, v, ...]` of floats.
pub fn f64_array(values: impl Iterator<Item = f64>) -> Vec<u8> {
    let mut out = vec![b'['];
    for (i, v) in values.enumerate() {
        if i > 0 {
            out.push(b',');
        }
        write_f64(&mut out, v);
    }
    out.push(b']');
    out
}

/// `[[x, y], ...]`: `dim` floats per row, or `null` for rows where `keep` is false.
pub fn vec_rows(values: &[f64], dim: usize, keep: impl Fn(usize) -> bool) -> Vec<u8> {
    let rows = values.len() / dim.max(1);
    let mut out = Vec::with_capacity(rows * dim * 20 + 2);
    out.push(b'[');
    for r in 0..rows {
        if r > 0 {
            out.push(b',');
        }
        if keep(r) {
            out.push(b'[');
            for a in 0..dim {
                if a > 0 {
                    out.push(b',');
                }
                write_f64(&mut out, values[r * dim + a]);
            }
            out.push(b']');
        } else {
            out.extend_from_slice(b"null");
        }
    }
    out.push(b']');
    out
}

/// `["a", "b", ...]` of strings.
pub fn str_array<'a>(values: impl Iterator<Item = &'a str>) -> Vec<u8> {
    let mut out = vec![b'['];
    for (i, v) in values.enumerate() {
        if i > 0 {
            out.push(b',');
        }
        write_str(&mut out, v);
    }
    out.push(b']');
    out
}

/// An object from already canonical member values. `BTreeMap` iteration is byte order, which is canonical.
pub fn object(fields: &BTreeMap<String, Vec<u8>>) -> Vec<u8> {
    let size: usize = fields.iter().map(|(k, v)| k.len() + v.len() + 4).sum();
    let mut out = Vec::with_capacity(size + 2);
    out.push(b'{');
    for (i, (k, v)) in fields.iter().enumerate() {
        if i > 0 {
            out.push(b',');
        }
        write_str(&mut out, k);
        out.push(b':');
        out.extend_from_slice(v);
    }
    out.push(b'}');
    out
}

/// Seal a result: `result_sha256` is the digest of the object without it. Returns the sealed object's bytes.
pub fn seal_fields(mut fields: BTreeMap<String, Vec<u8>>) -> (Vec<u8>, String) {
    fields.remove("result_sha256");
    let digest = sha256_hex(&object(&fields));
    let mut v = Vec::with_capacity(66);
    write_str(&mut v, &digest);
    fields.insert("result_sha256".to_owned(), v);
    (object(&fields), digest)
}

/// The key that [`seal_text`] adds.
pub const SEAL_KEY: &str = "result_sha256";

/// Seal a result object in one pass: returns the canonical text of the object with `result_sha256` added, and
/// that digest. The digest is over the canonical JSON of the object without the key, exactly as
/// [`crate::canonical::seal`] computes it, and the text equals the canonical JSON of the sealed object.
pub fn seal_text(mut body: Map<String, Value>) -> (String, String) {
    body.remove(SEAL_KEY);
    let mut out = Vec::with_capacity(1024);
    out.push(b'{');
    let mut keys: Vec<&String> = Vec::new();
    let ordered = sorted(&body);
    if !ordered {
        keys = body.keys().collect();
        keys.sort();
    }
    let mut splice: Option<(usize, bool)> = None; // (offset, has a previous entry)
    let mut first = true;
    let mut put = |out: &mut Vec<u8>, k: &str, v: &Value| {
        if splice.is_none() && k > SEAL_KEY {
            splice = Some((out.len(), !first));
        }
        if !first {
            out.push(b',');
        }
        first = false;
        write_str(out, k);
        out.push(b':');
        write_value(out, v);
    };
    if ordered {
        for (k, v) in &body {
            put(&mut out, k, v);
        }
    } else {
        for k in &keys {
            put(&mut out, k, &body[k.as_str()]);
        }
    }
    let empty = first;
    let (offset, previous) = splice.unwrap_or((out.len(), !empty));
    out.push(b'}');
    let digest = sha256_hex(&out);
    let mut entry = Vec::with_capacity(84);
    if previous {
        entry.push(b',');
    }
    write_str(&mut entry, SEAL_KEY);
    entry.push(b':');
    write_str(&mut entry, &digest);
    if !previous && offset < out.len() - 1 {
        entry.push(b',');
    }
    let mut text = Vec::with_capacity(out.len() + entry.len());
    text.extend_from_slice(&out[..offset]);
    text.extend_from_slice(&entry);
    text.extend_from_slice(&out[offset..]);
    (String::from_utf8(text).unwrap_or_default(), digest)
}

/// Seal a result object and return it as a value (same value as [`crate::canonical::seal`]).
pub fn seal(body: Map<String, Value>) -> Value {
    let (_, digest) = seal_text(body.clone());
    let mut body = body;
    body.insert(SEAL_KEY.to_owned(), Value::String(digest));
    Value::Object(body)
}

/// A canonical writer for hand-ordered objects. Keys must be written in byte order by the caller.
#[derive(Debug, Default)]
pub struct Canon {
    /// The bytes written so far.
    pub buf: Vec<u8>,
    first: Vec<bool>,
    pending_value: bool,
}

impl Canon {
    /// A writer with a capacity hint.
    pub fn with_capacity(n: usize) -> Self {
        Canon {
            buf: Vec::with_capacity(n),
            first: Vec::new(),
            pending_value: false,
        }
    }
    fn sep(&mut self) {
        if let Some(f) = self.first.last_mut() {
            if *f {
                *f = false;
            } else {
                self.buf.push(b',');
            }
        }
    }
    /// `{`
    pub fn begin_object(&mut self) {
        self.value_start();
        self.buf.push(b'{');
        self.first.push(true);
    }
    /// `}`
    pub fn end_object(&mut self) {
        self.first.pop();
        self.buf.push(b'}');
    }
    /// `[`
    pub fn begin_array(&mut self) {
        self.value_start();
        self.buf.push(b'[');
        self.first.push(true);
    }
    /// `]`
    pub fn end_array(&mut self) {
        self.first.pop();
        self.buf.push(b']');
    }
    /// An object key; the next write is its value.
    pub fn key(&mut self, k: &str) {
        self.sep();
        write_str(&mut self.buf, k);
        self.buf.push(b':');
        // The value that follows must not write a separator.
        self.pending_value = true;
    }
    fn value_start(&mut self) {
        if self.pending_value {
            self.pending_value = false;
        } else {
            self.sep();
        }
    }
    /// A string value.
    pub fn string(&mut self, s: &str) {
        self.value_start();
        write_str(&mut self.buf, s);
    }
    /// Raw, already canonical JSON text (a number, a pre-escaped string, a nested canonical document).
    pub fn raw(&mut self, text: &[u8]) {
        self.value_start();
        self.buf.extend_from_slice(text);
    }
    /// An unsigned integer value.
    pub fn uint(&mut self, v: u64) {
        self.value_start();
        write_u64(&mut self.buf, v);
    }
    /// A boolean value.
    pub fn boolean(&mut self, v: bool) {
        self.value_start();
        self.buf
            .extend_from_slice(if v { b"true" } else { b"false" });
    }
    /// `null`
    pub fn null(&mut self) {
        self.value_start();
        self.buf.extend_from_slice(b"null");
    }
    /// Any JSON value, canonically.
    pub fn value(&mut self, v: &Value) {
        self.value_start();
        write_value(&mut self.buf, v);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::canonical;
    use proptest::prelude::*;
    use serde_json::json;

    #[test]
    fn write_f64_spells_floats_as_the_canonical_writer() {
        let mut values = vec![
            0.0,
            -0.0,
            0.1,
            1.5,
            5e29,
            -5e29,
            1e16,
            1e15,
            1e-5,
            1e-9,
            1e-300,
            f64::MAX,
        ];
        values.extend((-320..=308).map(|e| 1.234_567 * 10f64.powi(e)));
        for v in values.into_iter().filter(|v| v.is_finite()) {
            let mut out = Vec::new();
            write_f64(&mut out, v);
            assert_eq!(
                String::from_utf8(out).unwrap(),
                canonical::canonical_json(&json!(v)),
                "{v:e}"
            );
        }
        let mut out = Vec::new();
        write_f64(&mut out, f64::NAN);
        assert_eq!(out, b"null");
    }

    fn arb_value() -> impl Strategy<Value = Value> {
        let leaf = prop_oneof![
            Just(Value::Null),
            any::<bool>().prop_map(Value::Bool),
            any::<u64>().prop_map(|u| json!(u)),
            any::<i64>().prop_map(|i| json!(i)),
            "\\PC{0,12}".prop_map(Value::String),
            "[ -~\\n\\t\"\\\\é😀\u{7f}]{0,8}".prop_map(Value::String),
        ];
        leaf.prop_recursive(4, 48, 6, |inner| {
            prop_oneof![
                prop::collection::vec(inner.clone(), 0..6).prop_map(Value::Array),
                prop::collection::btree_map("[a-z_]{0,6}|result_sha256", inner, 0..6)
                    .prop_map(|m| Value::Object(m.into_iter().collect())),
            ]
        })
    }

    proptest! {
        #[test]
        fn same_bytes_as_reference(v in arb_value()) {
            prop_assert_eq!(canonical_json(&v), canonical::canonical_json(&v));
            prop_assert_eq!(digest(&v), canonical::digest(&v));
        }

        #[test]
        fn seal_matches_reference(m in prop::collection::btree_map("[a-z_]{0,14}", arb_value(), 0..8)) {
            let body: Map<String, Value> = m.into_iter().collect();
            let reference = canonical::seal(Value::Object(body.clone()));
            let (text, digest) = seal_text(body.clone());
            prop_assert_eq!(&text, &canonical::canonical_json(&reference));
            prop_assert_eq!(digest.as_str(), reference["result_sha256"].as_str().unwrap());
            prop_assert_eq!(seal(body), reference);
        }
    }

    #[test]
    fn seal_edges() {
        for body in [
            json!({}),
            json!({"a": 1}),
            json!({"z": 1}),
            json!({"a": 1, "z": [1, {"b": null}]}),
            json!({"result_sha256": "stale", "status": "x"}),
        ] {
            let Value::Object(m) = body else {
                unreachable!()
            };
            let reference = canonical::seal(Value::Object(m.clone()));
            assert_eq!(
                seal_text(m).0,
                canonical::canonical_json(&reference),
                "{reference}"
            );
        }
    }

    // Writers merged from the mechanics fast path.
    #[test]
    fn matches_reference_writer() {
        let v = json!({"b": 1, "a": [true, null, "é😀\u{7f}\u{1}"], "c": {"z": "x\n\"\\", "y": -2, "Y": 2.5},
                       "big": u64::MAX, "neg": i64::MIN});
        assert_eq!(canonical_json(&v), canonical::canonical_json(&v));
        assert_eq!(digest(&v), canonical::digest(&v));
        let long: Vec<Value> = (0..10_000)
            .map(|i| json!({"id": format!("m{i}"), "k": i}))
            .collect();
        let big = json!({"members": long, "z": [1, 2]});
        assert_eq!(digest(&big), canonical::digest(&big));
    }

    #[test]
    fn hand_ordered_writer() {
        let mut c = Canon::default();
        c.begin_object();
        c.key("a");
        c.begin_array();
        c.uint(1);
        c.string("x");
        c.null();
        c.begin_object();
        c.key("k");
        c.boolean(true);
        c.end_object();
        c.end_array();
        c.key("b");
        c.raw(b"\"7/2\"");
        c.end_object();
        assert_eq!(
            String::from_utf8(c.buf).unwrap(),
            r#"{"a":[1,"x",null,{"k":true}],"b":"7/2"}"#
        );
    }

    proptest! {
        #[test]
        fn strings_match_reference(s in any::<String>()) {
            let v = json!({"s": s});
            prop_assert_eq!(canonical_json(&v), canonical::canonical_json(&v));
        }
        #[test]
        fn u128_decimal(v in any::<u128>()) {
            let mut out = Vec::new();
            write_u128(&mut out, v);
            prop_assert_eq!(String::from_utf8(out).unwrap(), v.to_string());
        }
    }
}
