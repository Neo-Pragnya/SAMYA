//! Strict JSON parsing and field access helpers.
//!
//! Parsing rejects a repeated key inside one object: with "last one wins" two readers could disagree about the
//! same bytes, and the input digest would hide the difference.

use crate::error::{ErrorCode, Result, SamyaError};
use serde::de::{self, DeserializeSeed, Deserializer, MapAccess, SeqAccess, Visitor};
use serde_json::{Map, Number, Value};
use std::collections::BTreeSet;
use std::fmt;

struct StrictValue;

impl<'de> DeserializeSeed<'de> for StrictValue {
    type Value = Value;
    fn deserialize<D: Deserializer<'de>>(self, d: D) -> std::result::Result<Value, D::Error> {
        d.deserialize_any(StrictVisitor)
    }
}

struct StrictVisitor;

impl<'de> Visitor<'de> for StrictVisitor {
    type Value = Value;

    fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("a JSON value")
    }
    fn visit_bool<E>(self, v: bool) -> std::result::Result<Value, E> {
        Ok(Value::Bool(v))
    }
    fn visit_i64<E>(self, v: i64) -> std::result::Result<Value, E> {
        Ok(Value::Number(v.into()))
    }
    fn visit_u64<E>(self, v: u64) -> std::result::Result<Value, E> {
        Ok(Value::Number(v.into()))
    }
    fn visit_f64<E: de::Error>(self, v: f64) -> std::result::Result<Value, E> {
        Number::from_f64(v)
            .map(Value::Number)
            .ok_or_else(|| E::custom("non-finite number"))
    }
    fn visit_str<E>(self, v: &str) -> std::result::Result<Value, E> {
        Ok(Value::String(v.to_owned()))
    }
    fn visit_string<E>(self, v: String) -> std::result::Result<Value, E> {
        Ok(Value::String(v))
    }
    fn visit_unit<E>(self) -> std::result::Result<Value, E> {
        Ok(Value::Null)
    }
    fn visit_none<E>(self) -> std::result::Result<Value, E> {
        Ok(Value::Null)
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> std::result::Result<Value, A::Error> {
        let mut out = Vec::new();
        while let Some(v) = seq.next_element_seed(StrictValue)? {
            out.push(v);
        }
        Ok(Value::Array(out))
    }
    fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> std::result::Result<Value, A::Error> {
        let mut out = Map::new();
        while let Some(key) = map.next_key::<String>()? {
            if out.contains_key(&key) {
                return Err(de::Error::custom(format!("duplicate JSON key: {key}")));
            }
            let value = map.next_value_seed(StrictValue)?;
            out.insert(key, value);
        }
        Ok(Value::Object(out))
    }
}

/// Parse JSON text, rejecting duplicate keys and trailing content.
pub fn parse_strict(text: &str) -> Result<Value> {
    let mut de = serde_json::Deserializer::from_str(text);
    let value = StrictValue
        .deserialize(&mut de)
        .map_err(|e| SamyaError::new(ErrorCode::InvalidJson, "", e.to_string()))?;
    de.end()
        .map_err(|e| SamyaError::new(ErrorCode::InvalidJson, "", e.to_string()))?;
    Ok(value)
}

/// Join a path and a key.
pub fn child(path: &str, key: &str) -> String {
    format!("{path}/{key}")
}

/// Join a path and an index.
pub fn index(path: &str, i: usize) -> String {
    format!("{path}/{i}")
}

/// Short JSON type name for messages.
pub fn type_name(v: &Value) -> &'static str {
    match v {
        Value::Null => "null",
        Value::Bool(_) => "boolean",
        Value::Number(_) => "number",
        Value::String(_) => "string",
        Value::Array(_) => "array",
        Value::Object(_) => "object",
    }
}

fn wrong_type(path: &str, expected: &str, got: &Value) -> SamyaError {
    SamyaError::new(
        ErrorCode::Field,
        path,
        format!("expected {expected}, found {}", type_name(got)),
    )
}

/// The value as an object.
pub fn as_object<'a>(v: &'a Value, path: &str) -> Result<&'a Map<String, Value>> {
    v.as_object()
        .ok_or_else(|| wrong_type(path, "an object", v))
}

/// The value as an array.
pub fn as_array<'a>(v: &'a Value, path: &str) -> Result<&'a Vec<Value>> {
    v.as_array().ok_or_else(|| wrong_type(path, "an array", v))
}

/// Reject keys outside `allowed`.
pub fn check_keys(obj: &Map<String, Value>, allowed: &[&str], path: &str) -> Result<()> {
    for key in obj.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(path, key),
                format!("unknown field `{key}`"),
            ));
        }
    }
    Ok(())
}

/// A required field.
pub fn required<'a>(obj: &'a Map<String, Value>, key: &str, path: &str) -> Result<&'a Value> {
    obj.get(key).ok_or_else(|| {
        SamyaError::new(
            ErrorCode::Field,
            child(path, key),
            format!("missing required field `{key}`"),
        )
    })
}

/// A required non-empty string.
pub fn req_str<'a>(obj: &'a Map<String, Value>, key: &str, path: &str) -> Result<&'a str> {
    let p = child(path, key);
    let v = required(obj, key, path)?;
    let s = v.as_str().ok_or_else(|| wrong_type(&p, "a string", v))?;
    if s.is_empty() {
        return Err(SamyaError::new(ErrorCode::Field, p, "must not be empty"));
    }
    Ok(s)
}

/// An optional non-empty string (absent or null gives `None`).
pub fn opt_str<'a>(obj: &'a Map<String, Value>, key: &str, path: &str) -> Result<Option<&'a str>> {
    match obj.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(_) => req_str(obj, key, path).map(Some),
    }
}

/// A required boolean (JSON `true`/`false`, never a number).
pub fn req_bool(obj: &Map<String, Value>, key: &str, path: &str) -> Result<bool> {
    let v = required(obj, key, path)?;
    v.as_bool()
        .ok_or_else(|| wrong_type(&child(path, key), "a boolean", v))
}

/// A nonnegative integer from a JSON value (booleans and fractional numbers are rejected).
pub fn nonneg_int(v: &Value, path: &str) -> Result<u64> {
    match v {
        Value::Number(n) => {
            if let Some(u) = n.as_u64() {
                Ok(u)
            } else if n.as_i64().is_some() {
                Err(SamyaError::new(
                    ErrorCode::NegativeQuantity,
                    path,
                    format!("must be a nonnegative integer, found {n}"),
                ))
            } else {
                Err(SamyaError::new(
                    ErrorCode::InvalidNumber,
                    path,
                    format!("must be an integer that fits in 64 bits, found {n}"),
                ))
            }
        }
        other => Err(wrong_type(path, "an integer", other)),
    }
}

/// A finite JSON number as f64.
pub fn finite_f64(v: &Value, path: &str) -> Result<f64> {
    match v {
        Value::Number(n) => n
            .as_f64()
            .filter(|x| x.is_finite())
            .ok_or_else(|| SamyaError::new(ErrorCode::InvalidNumber, path, "must be finite")),
        other => Err(wrong_type(path, "a number", other)),
    }
}

/// A list of non-empty strings with no repeats.
pub fn string_list(v: &Value, path: &str) -> Result<Vec<String>> {
    let arr = as_array(v, path)?;
    let mut seen = BTreeSet::new();
    let mut out = Vec::with_capacity(arr.len());
    for (i, item) in arr.iter().enumerate() {
        let p = index(path, i);
        let s = item
            .as_str()
            .ok_or_else(|| wrong_type(&p, "a string", item))?;
        if s.is_empty() {
            return Err(SamyaError::new(ErrorCode::Field, p, "must not be empty"));
        }
        if !seen.insert(s.to_owned()) {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                p,
                format!("`{s}` is listed twice"),
            ));
        }
        out.push(s.to_owned());
    }
    Ok(out)
}

/// Optional free-form source references: a list of `{"id": ..., "ref": ...}` objects. Validated, kept verbatim.
pub fn check_sources(obj: &Map<String, Value>, path: &str) -> Result<()> {
    let Some(v) = obj.get("sources") else {
        return Ok(());
    };
    let p = child(path, "sources");
    let mut seen = BTreeSet::new();
    for (i, item) in as_array(v, &p)?.iter().enumerate() {
        let ip = index(&p, i);
        let o = as_object(item, &ip)?;
        check_keys(o, &["id", "ref", "note"], &ip)?;
        let id = req_str(o, "id", &ip)?;
        req_str(o, "ref", &ip)?;
        opt_str(o, "note", &ip)?;
        if !seen.insert(id) {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&ip, "id"),
                format!("source `{id}` is listed twice"),
            ));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn duplicate_keys_are_rejected() {
        let err = parse_strict(r#"{"a":1,"a":2}"#).unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidJson);
        assert!(parse_strict(r#"{"a":{"b":1,"b":1}}"#).is_err());
        assert!(parse_strict(r#"[{"a":1},{"a":2}]"#).is_ok());
    }

    #[test]
    fn trailing_content_is_rejected() {
        assert!(parse_strict("{} {}").is_err());
        assert!(parse_strict("  {}  ").is_ok());
    }

    #[test]
    fn integers_and_types() {
        let v = parse_strict(r#"{"a":-1,"b":1.5,"c":true,"d":3}"#).unwrap();
        let o = v.as_object().unwrap();
        assert_eq!(
            nonneg_int(&o["a"], "/a").unwrap_err().code,
            ErrorCode::NegativeQuantity
        );
        assert_eq!(
            nonneg_int(&o["b"], "/b").unwrap_err().code,
            ErrorCode::InvalidNumber
        );
        assert_eq!(
            nonneg_int(&o["c"], "/c").unwrap_err().code,
            ErrorCode::Field
        );
        assert_eq!(nonneg_int(&o["d"], "/d").unwrap(), 3);
    }
}
