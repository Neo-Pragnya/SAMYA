//! Fast canonical JSON: the same bytes as [`crate::canonical`], written once into a reusable buffer and hashed
//! with hardware SHA-256 where the CPU has it.
//!
//! [`crate::canonical`] stays the reference definition. Everything here is checked against it by tests
//! (including property tests over random documents), so a digest or a sealed text produced here is byte-identical
//! to the Stage A one.
//!
//! What makes it cheaper:
//!
//! - keys are written in map order when the map is already sorted (serde_json's default map is ordered), so no
//!   per-object key vector is allocated and sorted; an unsorted map falls back to sorting;
//! - ASCII strings without escapes are copied as one slice;
//! - integers are formatted without a heap allocation;
//! - sealing writes the body once, hashes it, and splices `"result_sha256"` into its sorted position instead of
//!   cloning the object and serializing it a second time.

use serde_json::{Map, Value};
use sha2_hw::{Digest, Sha256};
use std::cell::RefCell;

thread_local! {
    static BUFFER: RefCell<Vec<u8>> = RefCell::new(Vec::with_capacity(4096));
}

const HEX: &[u8; 16] = b"0123456789abcdef";

/// Lowercase hex SHA-256 of bytes.
pub fn sha256_hex(bytes: &[u8]) -> String {
    let digest = Sha256::digest(bytes);
    let mut out = String::with_capacity(64);
    for b in digest.iter() {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 15) as usize] as char);
    }
    out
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
                // Only negative values reach this branch.
                out.push(b'-');
                write_u64(out, i.unsigned_abs());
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
        Value::Object(map) => write_object(out, map),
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

fn write_object(out: &mut Vec<u8>, map: &Map<String, Value>) {
    out.push(b'{');
    if sorted(map) {
        for (i, (k, v)) in map.iter().enumerate() {
            if i > 0 {
                out.push(b',');
            }
            write_str(out, k);
            out.push(b':');
            write_value(out, v);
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
            write_value(out, &map[k.as_str()]);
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

/// Append a JSON string literal escaped exactly as [`crate::canonical`] does (Python `ensure_ascii`).
pub fn write_str(out: &mut Vec<u8>, s: &str) {
    out.push(b'"');
    let plain = s
        .bytes()
        .all(|b| (0x20..=0x7e).contains(&b) && b != b'"' && b != b'\\');
    if plain {
        out.extend_from_slice(s.as_bytes());
    } else {
        for ch in s.chars() {
            match ch {
                '"' => out.extend_from_slice(b"\\\""),
                '\\' => out.extend_from_slice(b"\\\\"),
                '\n' => out.extend_from_slice(b"\\n"),
                '\r' => out.extend_from_slice(b"\\r"),
                '\t' => out.extend_from_slice(b"\\t"),
                '\u{08}' => out.extend_from_slice(b"\\b"),
                '\u{0c}' => out.extend_from_slice(b"\\f"),
                c if (c as u32) < 0x20 || (c as u32) > 0x7e => {
                    let mut units = [0u16; 2];
                    for unit in c.encode_utf16(&mut units) {
                        out.extend_from_slice(b"\\u");
                        for shift in [12u16, 8, 4, 0] {
                            out.push(HEX[((*unit >> shift) & 15) as usize]);
                        }
                    }
                }
                c => out.push(c as u8),
            }
        }
    }
    out.push(b'"');
}

fn with_buffer<T>(f: impl FnOnce(&mut Vec<u8>) -> T) -> T {
    BUFFER.with(|cell| match cell.try_borrow_mut() {
        Ok(mut buf) => {
            buf.clear();
            f(&mut buf)
        }
        // Re-entrant use (not expected): fall back to a fresh buffer.
        Err(_) => f(&mut Vec::new()),
    })
}

/// Canonical JSON text of a value (same bytes as [`crate::canonical::canonical_json`]).
pub fn canonical_json(value: &Value) -> String {
    let mut out = Vec::with_capacity(256);
    write_value(&mut out, value);
    // The writer emits ASCII only.
    String::from_utf8(out).unwrap_or_default()
}

/// SHA-256 of a value's canonical JSON (same digest as [`crate::canonical::digest`]).
pub fn digest(value: &Value) -> String {
    with_buffer(|buf| {
        write_value(buf, value);
        sha256_hex(buf)
    })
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::canonical;
    use proptest::prelude::*;
    use serde_json::json;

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
}
