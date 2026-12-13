//! Fast canonical JSON for the mechanics solvers: the same bytes as [`crate::canonical::canonical_json`], written
//! straight into one buffer (no per-number `String`, no per-object key vector), so a large result is serialized
//! and digested once.
//!
//! [`Canon`] is a small writer for hand-ordered output: the caller writes object keys in canonical (byte) order.
//! [`write_value`] writes any `serde_json::Value` canonically. Tests check both against the reference writer.

use serde_json::Value;
use sha2::{Digest, Sha256};

/// Lowercase hex of a SHA-256 digest.
pub fn hex(digest: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(64);
    for b in digest {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 15) as usize] as char);
    }
    out
}

/// SHA-256 (hex) of a value's canonical JSON. Same result as [`crate::canonical::digest`]. Large arrays are
/// written in parallel chunks (the bytes are the same).
pub fn digest(value: &Value) -> String {
    let mut buf = Vec::with_capacity(256);
    write_value_par(&mut buf, value);
    hex(&Sha256::digest(&buf))
}

/// Arrays at least this long are written in parallel chunks.
const PAR_ARRAY: usize = 4096;

/// [`write_value`], writing long arrays in parallel chunks.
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
        Value::Object(map) => {
            out.push(b'{');
            for (i, (key, v)) in map.iter().enumerate() {
                if i > 0 {
                    out.push(b',');
                }
                write_str(out, key);
                out.push(b':');
                write_value_par(out, v);
            }
            out.push(b'}');
        }
        other => write_value(out, other),
    }
}

/// Canonical JSON text of a value. Same bytes as [`crate::canonical::canonical_json`].
pub fn to_text(value: &Value) -> String {
    let mut buf = Vec::with_capacity(256);
    write_value(&mut buf, value);
    // Canonical text is ASCII by construction.
    String::from_utf8(buf).unwrap_or_default()
}

/// Write a value canonically (sorted keys, compact, ASCII escapes).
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
        Value::Object(map) => {
            // serde_json's default Map is a BTreeMap: iteration is already in key order, which is the canonical
            // (code point) order for these keys. A test guards this assumption.
            out.push(b'{');
            for (i, (key, v)) in map.iter().enumerate() {
                if i > 0 {
                    out.push(b',');
                }
                write_str(out, key);
                out.push(b':');
                write_value(out, v);
            }
            out.push(b'}');
        }
    }
}

/// Write an unsigned integer in decimal.
pub fn write_u64(out: &mut Vec<u8>, mut v: u64) {
    let mut tmp = [0u8; 20];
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

/// Write a float as serde_json writes a finite `f64` (shortest round-trip form); non-finite values are `null`.
pub fn write_f64(out: &mut Vec<u8>, v: f64) {
    if v.is_finite() {
        let mut b = ryu::Buffer::new();
        out.extend_from_slice(b.format_finite(v).as_bytes());
    } else {
        out.extend_from_slice(b"null");
    }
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

/// Canonical bytes of a JSON value.
pub fn bytes(v: &Value) -> Vec<u8> {
    let mut out = Vec::new();
    write_value(&mut out, v);
    out
}

/// An object from already canonical member values. `BTreeMap` iteration is byte order, which is canonical.
pub fn object(fields: &std::collections::BTreeMap<String, Vec<u8>>) -> Vec<u8> {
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
pub fn seal_fields(mut fields: std::collections::BTreeMap<String, Vec<u8>>) -> (Vec<u8>, String) {
    fields.remove("result_sha256");
    let digest = hex(&Sha256::digest(object(&fields)));
    let mut v = Vec::with_capacity(66);
    write_str(&mut v, &digest);
    fields.insert("result_sha256".to_owned(), v);
    (object(&fields), digest)
}

/// Write a signed integer in decimal.
pub fn write_i64(out: &mut Vec<u8>, v: i64) {
    if v < 0 {
        out.push(b'-');
    }
    write_u64(out, v.unsigned_abs());
}

/// Write an unsigned 128-bit integer in decimal.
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

/// Write a JSON string with Python-compatible `ensure_ascii` escaping.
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
    const HEX: &[u8; 16] = b"0123456789abcdef";
    out.extend_from_slice(b"\\u");
    for shift in [12, 8, 4, 0] {
        out.push(HEX[((unit >> shift) & 15) as usize]);
    }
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
    fn matches_reference_writer() {
        let v = json!({"b": 1, "a": [true, null, "é😀\u{7f}\u{1}"], "c": {"z": "x\n\"\\", "y": -2, "Y": 2.5},
                       "big": u64::MAX, "neg": i64::MIN});
        assert_eq!(to_text(&v), canonical::canonical_json(&v));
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
            prop_assert_eq!(to_text(&v), canonical::canonical_json(&v));
        }
        #[test]
        fn u128_decimal(v in any::<u128>()) {
            let mut out = Vec::new();
            write_u128(&mut out, v);
            prop_assert_eq!(String::from_utf8(out).unwrap(), v.to_string());
        }
    }
}
