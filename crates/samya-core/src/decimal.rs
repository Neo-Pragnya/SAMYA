//! Exact decimals for thresholds, distances and benchmark outcomes.
//!
//! A value is a JSON integer or a decimal string (`"3.99"`, `"-11"`, `"0.5"`; no exponent, no spaces). JSON
//! floats are refused: `3.99` as a binary float is not 3.99, and an inclusive threshold compared against it can
//! flip. Internally a value is `mantissa · 10^-scale` with at most 18 fractional digits and a mantissa below
//! `10^20` in magnitude, so two values brought to a common scale fit in `i128` and compare exactly.

use crate::error::{ErrorCode, Result, SamyaError};
use serde_json::Value;
use std::cmp::Ordering;
use std::fmt;

/// Largest number of fractional digits accepted.
pub const MAX_SCALE: u32 = 18;
const MAX_MANTISSA: i128 = 100_000_000_000_000_000_000; // 10^20

/// An exact decimal in normalized form (no trailing fractional zeros).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct Decimal {
    mantissa: i128,
    scale: u32,
}

fn pow10(n: u32) -> i128 {
    10i128.pow(n)
}

impl Decimal {
    /// Zero.
    pub const ZERO: Decimal = Decimal {
        mantissa: 0,
        scale: 0,
    };

    fn normalized(mut mantissa: i128, mut scale: u32) -> Decimal {
        while scale > 0 && mantissa % 10 == 0 {
            mantissa /= 10;
            scale -= 1;
        }
        if mantissa == 0 {
            scale = 0;
        }
        Decimal { mantissa, scale }
    }

    /// From an integer.
    pub fn from_i64(v: i64) -> Decimal {
        Decimal {
            mantissa: v as i128,
            scale: 0,
        }
    }

    /// `mantissa · 10^-scale`, normalized. The caller keeps `scale` at most [`MAX_SCALE`] and the mantissa below
    /// `10^20` in magnitude (an `i64` always is).
    pub fn from_scaled(mantissa: i128, scale: u32) -> Decimal {
        Decimal::normalized(mantissa, scale)
    }

    /// Fractional digits after normalization.
    pub fn scale(self) -> u32 {
        self.scale
    }

    /// True when negative.
    pub fn is_negative(self) -> bool {
        self.mantissa < 0
    }

    /// The value scaled to `scale` fractional digits (`scale` at least `self.scale()`), as an integer.
    pub fn at_scale(self, scale: u32) -> i128 {
        self.mantissa * pow10(scale - self.scale)
    }

    /// Parse decimal text.
    pub fn parse_str(text: &str, path: &str) -> Result<Decimal> {
        let bad = || {
            SamyaError::new(
                ErrorCode::InvalidNumber,
                path,
                format!("`{text}` is not a decimal number such as \"3.99\""),
            )
        };
        let (neg, body) = match text.strip_prefix('-') {
            Some(rest) => (true, rest),
            None => (false, text),
        };
        let (int, frac) = match body.split_once('.') {
            Some((i, f)) => (i, f),
            None => (body, ""),
        };
        if int.is_empty()
            || !int.bytes().all(|b| b.is_ascii_digit())
            || !frac.bytes().all(|b| b.is_ascii_digit())
            || (body.contains('.') && frac.is_empty())
        {
            return Err(bad());
        }
        let frac = frac.trim_end_matches('0');
        if frac.len() as u32 > MAX_SCALE {
            return Err(SamyaError::new(
                ErrorCode::InvalidNumber,
                path,
                format!("`{text}` has more than {MAX_SCALE} fractional digits"),
            ));
        }
        let digits = format!("{int}{frac}");
        let digits = digits.trim_start_matches('0');
        if digits.len() > 21 {
            return Err(SamyaError::new(
                ErrorCode::InvalidNumber,
                path,
                format!("`{text}` is too large"),
            ));
        }
        let m: i128 = if digits.is_empty() {
            0
        } else {
            digits.parse().map_err(|_| bad())?
        };
        if m >= MAX_MANTISSA {
            return Err(SamyaError::new(
                ErrorCode::InvalidNumber,
                path,
                format!("`{text}` is too large"),
            ));
        }
        Ok(Decimal::normalized(
            if neg { -m } else { m },
            frac.len() as u32,
        ))
    }

    /// Parse a JSON integer or decimal string (floats are refused).
    pub fn parse(v: &Value, path: &str) -> Result<Decimal> {
        match v {
            Value::String(s) => Decimal::parse_str(s, path),
            Value::Number(n) => {
                if let Some(i) = n.as_i64() {
                    Ok(Decimal::from_i64(i))
                } else if let Some(u) = n.as_u64() {
                    Decimal::parse_str(&u.to_string(), path)
                } else {
                    Err(SamyaError::new(
                        ErrorCode::InvalidNumber,
                        path,
                        format!(
                            "{n} is a binary float; write exact decimals as strings (\"3.99\")"
                        ),
                    ))
                }
            }
            other => Err(SamyaError::new(
                ErrorCode::Field,
                path,
                format!(
                    "expected an integer or a decimal string, found {}",
                    crate::json::type_name(other)
                ),
            )),
        }
    }

    /// Parse a nonnegative value.
    pub fn parse_nonneg(v: &Value, path: &str) -> Result<Decimal> {
        let d = Decimal::parse(v, path)?;
        if d.is_negative() {
            return Err(SamyaError::new(
                ErrorCode::NegativeQuantity,
                path,
                format!("must be nonnegative, found {d}"),
            ));
        }
        Ok(d)
    }

    /// Exact sum (fails only beyond the representable range).
    pub fn checked_add(self, o: Decimal) -> Option<Decimal> {
        let s = self.scale.max(o.scale);
        let d = Decimal::normalized(self.at_scale(s).checked_add(o.at_scale(s))?, s);
        (d.mantissa.abs() < MAX_MANTISSA).then_some(d)
    }

    /// Exact difference.
    pub fn checked_sub(self, o: Decimal) -> Option<Decimal> {
        self.checked_add(Decimal {
            mantissa: -o.mantissa,
            scale: o.scale,
        })
    }

    /// Append the normalized decimal text (the same characters as `to_string()`) without allocating.
    pub fn write_text(self, out: &mut Vec<u8>) {
        let mut digits = [0u8; 40];
        let mut i = digits.len();
        let mut m = self.mantissa.unsigned_abs();
        loop {
            i -= 1;
            digits[i] = b'0' + (m % 10) as u8;
            m /= 10;
            if m == 0 {
                break;
            }
        }
        let digits = &digits[i..];
        if self.mantissa < 0 {
            out.push(b'-');
        }
        let s = self.scale as usize;
        if s == 0 {
            out.extend_from_slice(digits);
        } else if digits.len() <= s {
            out.extend_from_slice(b"0.");
            out.extend(std::iter::repeat_n(b'0', s - digits.len()));
            out.extend_from_slice(digits);
        } else {
            let (int, frac) = digits.split_at(digits.len() - s);
            out.extend_from_slice(int);
            out.push(b'.');
            out.extend_from_slice(frac);
        }
    }

    /// JSON form: the normalized decimal text.
    pub fn to_json(self) -> Value {
        Value::String(self.to_string())
    }
}

impl Ord for Decimal {
    fn cmp(&self, o: &Self) -> Ordering {
        let s = self.scale.max(o.scale);
        self.at_scale(s).cmp(&o.at_scale(s))
    }
}

impl PartialOrd for Decimal {
    fn partial_cmp(&self, o: &Self) -> Option<Ordering> {
        Some(self.cmp(o))
    }
}

impl fmt::Display for Decimal {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let neg = self.mantissa < 0;
        let digits = self.mantissa.unsigned_abs().to_string();
        let s = self.scale as usize;
        let sign = if neg { "-" } else { "" };
        if s == 0 {
            return write!(f, "{sign}{digits}");
        }
        let padded = if digits.len() <= s {
            format!("{}{digits}", "0".repeat(s - digits.len() + 1))
        } else {
            digits
        };
        let (i, fr) = padded.split_at(padded.len() - s);
        write!(f, "{sign}{i}.{fr}")
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn write_text_matches_display() {
        for (m, s) in [
            (0i128, 0u32),
            (5, 0),
            (-5, 0),
            (15, 1),
            (-15, 1),
            (5, 3),
            (-5, 3),
            (123456, 2),
            (1, 18),
        ] {
            let d = Decimal::from_scaled(m, s);
            let mut out = Vec::new();
            d.write_text(&mut out);
            assert_eq!(String::from_utf8(out).unwrap(), d.to_string());
        }
    }

    #[test]
    fn parse_compare_print() {
        let d = |s: &str| Decimal::parse_str(s, "/").unwrap();
        assert!(d("3.99") < d("4"));
        assert_eq!(d("4.000"), d("4"));
        assert_eq!(d("0.10").to_string(), "0.1");
        assert_eq!(d("-0.05").to_string(), "-0.05");
        assert_eq!(d("-11").to_string(), "-11");
        assert_eq!(d("007.50").to_string(), "7.5");
        assert_eq!(d("0.000").to_string(), "0");
        assert_eq!(d("1").checked_sub(d("21")).unwrap().to_string(), "-20");
        for bad in [
            "",
            "1.",
            ".5",
            "1e3",
            " 1",
            "1,5",
            "--1",
            "0.1234567890123456789",
        ] {
            assert!(Decimal::parse_str(bad, "/").is_err(), "{bad}");
        }
        assert_eq!(
            Decimal::parse(&json!(3.99), "/").unwrap_err().code,
            ErrorCode::InvalidNumber
        );
        assert_eq!(Decimal::parse(&json!(7), "/").unwrap(), d("7"));
        assert_eq!(
            Decimal::parse_nonneg(&json!("-1"), "/").unwrap_err().code,
            ErrorCode::NegativeQuantity
        );
        assert_eq!(
            Decimal::parse(&json!(true), "/").unwrap_err().code,
            ErrorCode::Field
        );
    }
}
