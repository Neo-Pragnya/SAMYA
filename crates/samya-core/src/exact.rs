//! Exact rational numbers for the hand-checkable fracture solver.
//!
//! Inputs are JSON integers or strings holding a decimal (`"9.6"`, `"-0.35"`, `"1e-3"`) or a reduced or
//! unreduced fraction (`"48/5"`). Binary floating-point JSON numbers are rejected in exact fields: `0.1` has no
//! exact binary value, and silently rounding it would move a strength threshold. Outputs are reduced fractions
//! in the form Python's `str(Fraction)` prints: `"9"`, `"48/5"`, `"-3/2"`.

use crate::error::{ErrorCode, Result, SamyaError};
use num_bigint::BigInt;
use num_rational::BigRational;
use num_traits::{One, Zero};
use serde_json::Value;

/// Exact rational value used across the mechanics modules.
pub type Exact = BigRational;

/// Largest decimal exponent magnitude accepted (keeps a hostile `1e999999999` from allocating gigabytes).
pub const MAX_EXPONENT: i64 = 4096;
/// Longest accepted numeric text.
pub const MAX_TEXT: usize = 4096;

fn bad(path: &str, text: &str, why: &str) -> SamyaError {
    SamyaError::new(
        ErrorCode::InvalidNumber,
        path,
        format!("`{text}` is not an exact decimal or fraction: {why}"),
    )
}

fn digits(s: &str) -> bool {
    !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit())
}

/// Parse decimal or fraction text exactly.
pub fn parse_text(text: &str, path: &str) -> Result<Exact> {
    if text.len() > MAX_TEXT {
        return Err(bad(path, &text[..32], "too long"));
    }
    let (negative, body) = match text.as_bytes().first() {
        Some(b'-') => (true, &text[1..]),
        Some(b'+') => (false, &text[1..]),
        _ => (false, text),
    };
    let value = if let Some((num, den)) = body.split_once('/') {
        if !digits(num) || !digits(den) {
            return Err(bad(
                path,
                text,
                "a fraction needs digits on both sides of `/`",
            ));
        }
        let d: BigInt = den
            .parse()
            .map_err(|_| bad(path, text, "bad denominator"))?;
        if d.is_zero() {
            return Err(bad(path, text, "zero denominator"));
        }
        let n: BigInt = num.parse().map_err(|_| bad(path, text, "bad numerator"))?;
        Exact::new(n, d)
    } else {
        let (mantissa, exponent) = match body.find(['e', 'E']) {
            Some(i) => {
                let exp_text = &body[i + 1..];
                let (sign, exp_digits) = match exp_text.as_bytes().first() {
                    Some(b'-') => (-1i64, &exp_text[1..]),
                    Some(b'+') => (1, &exp_text[1..]),
                    _ => (1, exp_text),
                };
                if !digits(exp_digits) || exp_digits.len() > 6 {
                    return Err(bad(path, text, "bad exponent"));
                }
                let e: i64 = exp_digits
                    .parse()
                    .map_err(|_| bad(path, text, "bad exponent"))?;
                (&body[..i], sign * e)
            }
            None => (body, 0),
        };
        let (int_part, frac_part) = match mantissa.split_once('.') {
            Some((a, b)) => (a, b),
            None => (mantissa, ""),
        };
        if (int_part.is_empty() && frac_part.is_empty())
            || (!int_part.is_empty() && !digits(int_part))
            || (!frac_part.is_empty() && !digits(frac_part))
        {
            return Err(bad(path, text, "expected digits"));
        }
        let scale = exponent - frac_part.len() as i64;
        if scale.abs() > MAX_EXPONENT {
            return Err(bad(path, text, "exponent out of range"));
        }
        let all: BigInt = format!("{int_part}{frac_part}")
            .parse()
            .map_err(|_| bad(path, text, "expected digits"))?;
        let ten = BigInt::from(10u8);
        if scale >= 0 {
            Exact::from_integer(all * num_traits::pow(ten, scale as usize))
        } else {
            Exact::new(all, num_traits::pow(ten, (-scale) as usize))
        }
    };
    Ok(if negative { -value } else { value })
}

/// Parse an exact field: a JSON integer or decimal/fraction text.
pub fn parse_value(v: &Value, path: &str) -> Result<Exact> {
    match v {
        Value::String(s) => parse_text(s, path),
        Value::Number(n) => {
            if let Some(i) = n.as_i64() {
                Ok(Exact::from_integer(BigInt::from(i)))
            } else if let Some(u) = n.as_u64() {
                Ok(Exact::from_integer(BigInt::from(u)))
            } else {
                Err(SamyaError::new(
                    ErrorCode::InvalidNumber,
                    path,
                    format!(
                        "{n} is a binary floating-point number; write exact values as an integer or a decimal string"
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

/// Reduced-fraction text, e.g. `"48/5"` or `"9"`.
pub fn format(x: &Exact) -> String {
    if x.denom().is_one() {
        x.numer().to_string()
    } else {
        format!("{}/{}", x.numer(), x.denom())
    }
}

/// Nearest f64 (for reporting only, never for decisions).
pub fn to_f64(x: &Exact) -> f64 {
    use num_traits::ToPrimitive;
    x.to_f64().unwrap_or(f64::NAN)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn p(s: &str) -> String {
        format(&parse_text(s, "/").unwrap())
    }

    #[test]
    fn decimals_and_fractions() {
        assert_eq!(p("9.6"), "48/5");
        assert_eq!(p("10.5"), "21/2");
        assert_eq!(p("0.35"), "7/20");
        assert_eq!(p("9"), "9");
        assert_eq!(p("-0"), "0");
        assert_eq!(p("+1.50"), "3/2");
        assert_eq!(p(".5"), "1/2");
        assert_eq!(p("5."), "5");
        assert_eq!(p("1e3"), "1000");
        assert_eq!(p("12E-1"), "6/5");
        assert_eq!(p("96/10"), "48/5");
        assert_eq!(p("-3/2"), "-3/2");
    }

    #[test]
    fn rejects_bad_text() {
        for s in [
            "",
            ".",
            "1..2",
            "1/0",
            "a",
            "1e",
            "1e+",
            " 1",
            "1 ",
            "1/",
            "/2",
            "0x10",
            "1e9999999",
            "--1",
        ] {
            assert!(parse_text(s, "/").is_err(), "{s:?} accepted");
        }
    }

    #[test]
    fn floats_are_not_exact_inputs() {
        let v: Value = serde_json::from_str("9.6").unwrap();
        assert_eq!(
            parse_value(&v, "/").unwrap_err().code,
            ErrorCode::InvalidNumber
        );
        let v: Value = serde_json::from_str("10").unwrap();
        assert_eq!(format(&parse_value(&v, "/").unwrap()), "10");
        let v: Value = serde_json::from_str("true").unwrap();
        assert_eq!(parse_value(&v, "/").unwrap_err().code, ErrorCode::Field);
    }
}
