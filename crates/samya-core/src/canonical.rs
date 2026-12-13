//! Canonical JSON and SHA-256 digests.
//!
//! Canonical form: object keys sorted by code point, compact separators, every non-ASCII character escaped as
//! `\uXXXX` (surrogate pairs above U+FFFF), arrays in their given order. This matches Python's
//! `json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":"))` for strings, integers, booleans
//! and null. Floating-point numbers are written in serde_json's shortest round-trip form; digests over models
//! that contain floats are reproducible by this library, not necessarily by other serializers.

use serde_json::Value;
use sha2::{Digest, Sha256};
use std::fmt::Write;

/// Serialize a value to canonical JSON text.
pub fn canonical_json(value: &Value) -> String {
    let mut out = String::new();
    write_value(&mut out, value);
    out
}

fn write_value(out: &mut String, value: &Value) {
    match value {
        Value::Null => out.push_str("null"),
        Value::Bool(true) => out.push_str("true"),
        Value::Bool(false) => out.push_str("false"),
        Value::Number(n) => out.push_str(&n.to_string()),
        Value::String(s) => write_string(out, s),
        Value::Array(items) => {
            out.push('[');
            for (i, item) in items.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                write_value(out, item);
            }
            out.push(']');
        }
        Value::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect();
            keys.sort();
            out.push('{');
            for (i, key) in keys.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                write_string(out, key);
                out.push(':');
                write_value(out, &map[key.as_str()]);
            }
            out.push('}');
        }
    }
}

fn write_string(out: &mut String, s: &str) {
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{08}' => out.push_str("\\b"),
            '\u{0c}' => out.push_str("\\f"),
            // Python's ensure_ascii escapes everything outside U+0020..U+007E, DEL included.
            c if (c as u32) < 0x20 || (c as u32) > 0x7e => {
                let mut buf = [0u16; 2];
                for unit in c.encode_utf16(&mut buf) {
                    // Writing to a String cannot fail.
                    let _ = write!(out, "\\u{unit:04x}");
                }
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

/// Lowercase hex SHA-256 of UTF-8 text.
pub fn sha256_hex(text: &str) -> String {
    let digest = Sha256::digest(text.as_bytes());
    let mut out = String::with_capacity(64);
    for byte in digest {
        let _ = write!(out, "{byte:02x}");
    }
    out
}

/// SHA-256 of a value's canonical JSON.
pub fn digest(value: &Value) -> String {
    sha256_hex(&canonical_json(value))
}

/// Add `result_sha256` to a result object: the digest of the object without that key.
pub fn seal(mut result: Value) -> Value {
    if let Value::Object(map) = &mut result {
        map.remove("result_sha256");
        let d = digest(&Value::Object(map.clone()));
        map.insert("result_sha256".to_owned(), Value::String(d));
    }
    result
}

/// Check a sealed result: returns the recomputed digest and whether it matches the stored one.
pub fn verify_seal(result: &Value) -> (String, bool) {
    let mut copy = result.clone();
    let stored = copy
        .as_object_mut()
        .and_then(|m| m.remove("result_sha256"))
        .and_then(|v| v.as_str().map(str::to_owned));
    let d = digest(&copy);
    let ok = stored.as_deref() == Some(d.as_str());
    (d, ok)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn sorted_compact_ascii() {
        let v = json!({"b": 1, "a": [true, null, "é😀"], "c": {"z": "x\n", "y": -2}});
        assert_eq!(
            canonical_json(&v),
            r#"{"a":[true,null,"\u00e9\ud83d\ude00"],"b":1,"c":{"y":-2,"z":"x\n"}}"#
        );
    }

    #[test]
    fn matches_python_reference_digest() {
        // python3 -c 'import json,hashlib;print(hashlib.sha256(json.dumps({"x":[1,"a"],"k":None},
        //   ensure_ascii=True,sort_keys=True,separators=(",",":")).encode()).hexdigest())'
        let v = json!({"x": [1, "a"], "k": null});
        assert_eq!(canonical_json(&v), r#"{"k":null,"x":[1,"a"]}"#);
        assert_eq!(
            digest(&v),
            "c568fbaa0c40b0c0fa65f5e00e03c28c7b0a75c2a2a37ab716927aba9e712201"
        );
    }

    #[test]
    fn seal_round_trip() {
        let sealed = seal(json!({"status": "complete", "result_sha256": "stale"}));
        let (_, ok) = verify_seal(&sealed);
        assert!(ok);
        let mut tampered = sealed.clone();
        tampered["status"] = json!("partial");
        assert!(!verify_seal(&tampered).1);
    }
}
