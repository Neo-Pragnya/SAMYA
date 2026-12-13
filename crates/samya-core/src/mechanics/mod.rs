//! Elastic models: shared validation for the parallel-member fracture solver and the member-law network.
//!
//! An `ElasticModel` (`samya.elastic-model/1`) declares its units and one topology:
//!
//! - `parallel`: members between one fixed support and one rigid load plate, so every member has the same
//!   extension. Stiffness and strength are exact numbers. Used by [`fracture`].
//! - `network`: pin-jointed nodes in 1, 2 or 3 dimensions with members between them. Geometry is f64. Used by
//!   [`member`] (and, from 0.2, by a general equilibrium and fracture solver).

pub mod fracture;
pub mod member;

// --- mechanics (Stage B) ---
pub mod canon;
pub mod elastic;
pub mod equilibrium;
pub mod lattice;
pub mod net_result;
pub mod network;
pub mod ops;
pub mod parallel_fast;

/// Equilibrium result envelope (network solves).
pub const EQUILIBRIUM_RESULT: &str = "samya.equilibrium-result";
/// Network fracture result envelope.
pub const NETWORK_FRACTURE_RESULT: &str = "samya.network-fracture-result";

use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{as_object, check_keys, child, opt_str, required};
use serde_json::{Map, Value};

/// Force unit supported by this release.
pub const FORCE_UNIT: &str = "N";
/// Length unit supported by this release.
pub const LENGTH_UNIT: &str = "m";
/// Stiffness unit implied by the force and length units.
pub const STIFFNESS_UNIT: &str = "N/m";

/// Member constitutive law.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MemberLaw {
    /// Tension only: `T = k * max(0, e)`.
    Cable,
    /// Compression only: `T = k * min(0, e)`.
    Strut,
    /// Bilateral linear spring: `T = k * e`.
    Spring,
}

impl MemberLaw {
    /// Stable string form.
    pub fn as_str(self) -> &'static str {
        match self {
            MemberLaw::Cable => "cable",
            MemberLaw::Strut => "strut",
            MemberLaw::Spring => "spring",
        }
    }

    fn parse(o: &Map<String, Value>, path: &str) -> Result<Self> {
        match opt_str(o, "law", path)? {
            None | Some("cable") => Ok(MemberLaw::Cable),
            Some("strut") => Ok(MemberLaw::Strut),
            Some("spring") => Ok(MemberLaw::Spring),
            Some(other) => Err(SamyaError::new(
                ErrorCode::Field,
                child(path, "law"),
                format!("unknown member law `{other}`; expected cable, strut or spring"),
            )),
        }
    }
}

/// Topology of an elastic model.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Topology {
    /// Members in parallel between a support and a load plate.
    Parallel,
    /// Pin-jointed network.
    Network,
}

/// Check the `units` object: `{"force": "N", "length": "m"}`, optionally `"stiffness": "N/m"`.
pub fn check_units(o: &Map<String, Value>, path: &str) -> Result<()> {
    let up = child(path, "units");
    let units = o.get("units").ok_or_else(|| {
        SamyaError::new(
            ErrorCode::Units,
            &up,
            "declare units: {\"force\": \"N\", \"length\": \"m\"}",
        )
    })?;
    let u = as_object(units, &up)?;
    check_keys(u, &["force", "length", "stiffness"], &up)?;
    let expect = |key: &str, want: &str| -> Result<()> {
        match u.get(key) {
            None => Err(SamyaError::new(
                ErrorCode::Units,
                child(&up, key),
                format!("undeclared {key} unit"),
            )),
            Some(Value::String(s)) if s == want => Ok(()),
            Some(other) => Err(SamyaError::new(
                ErrorCode::Units,
                child(&up, key),
                format!("{key} unit {other} is not supported; this release uses SI ({want})"),
            )),
        }
    };
    expect("force", FORCE_UNIT)?;
    expect("length", LENGTH_UNIT)?;
    if u.contains_key("stiffness") {
        expect("stiffness", STIFFNESS_UNIT)?;
    }
    Ok(())
}

/// Read the topology of a model document (after its schema is checked).
pub fn topology(o: &Map<String, Value>, path: &str) -> Result<Topology> {
    let p = child(path, "topology");
    match required(o, "topology", path)?.as_str() {
        Some("parallel") => Ok(Topology::Parallel),
        Some("network") => Ok(Topology::Network),
        _ => Err(SamyaError::new(
            ErrorCode::Field,
            p,
            "topology must be \"parallel\" or \"network\"",
        )),
    }
}

/// Check a declared unit on a scenario quantity.
pub fn check_quantity_unit(o: &Map<String, Value>, want: &str, path: &str) -> Result<()> {
    match o.get("unit") {
        None => Err(SamyaError::new(
            ErrorCode::Units,
            child(path, "unit"),
            format!("undeclared unit; expected `{want}`"),
        )),
        Some(Value::String(s)) if s == want => Ok(()),
        Some(other) => Err(SamyaError::new(
            ErrorCode::Units,
            child(path, "unit"),
            format!("unit {other} does not match the model; expected `{want}`"),
        )),
    }
}

#[cfg(test)]
mod net_tests;
