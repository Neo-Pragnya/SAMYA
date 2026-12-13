//! # samya-core
//!
//! The numerical core of SAMYA (Simulation and Analysis of Mesh Yield and Adaptation): validate a versioned
//! model, run a solver on a frozen scenario, and return a portable, digest-stamped result.
//!
//! Modules in this release:
//!
//! - [`capacity`]: single-fallback capacity allocation with tri-state measurements (SAM-CAPACITY).
//! - [`mechanics::member`]: member laws, force assembly, free residual and reactions (SAM-MEMBER).
//! - [`mechanics::fracture`]: exact quasi-static fracture of parallel members with batch and sequential
//!   rupture protocols (SAM-CASCADE, SAM-FRACTURE).
//! - [`compare`]: paired comparison of two results.
//! - [`profile`]: the small conformance projections used by the specification's golden vectors.
//! - [`api`]: one JSON-text entry point for every host.
//!
//! Stage B, discrete package:
//!
//! - [`resource`]: multi-route allocation with shared resources, costs and latency bounds (SAM-RESOURCE,
//!   INT-ROUTES numeric projection), reached through [`capacity`].
//! - [`batch`]: many single-route problems in one call, column-wise (performance of the capacity path).
//! - [`flow`] and [`logistics`]: time-expanded min-cost max-flow with inclusive deadlines (SAM-LOGISTICS).
//! - [`geometry`]: component counts and 0-dimensional persistence of a distance graph (SAM-GEOMETRY).
//! - [`bench`]: paired benchmark reports against a declared baseline (SAM-BENCH).
//! - [`canon`] and [`decimal`]: one-pass canonical sealing; exact decimals.
//!
//! Every function takes and returns JSON values; results carry `input_sha256` and `result_sha256` over canonical
//! JSON ([`canonical`]).

#![forbid(unsafe_code)]

pub mod api;
pub mod canonical;
pub mod capacity;
pub mod compare;
pub mod error;
pub mod exact;
pub mod json;
pub mod mechanics;
pub mod profile;
pub mod schema;
pub mod threads;
pub mod time;
// --- discrete (Stage B) ---
pub mod batch;
pub mod bench;
pub mod canon;
pub mod decimal;
pub mod flow;
pub mod geometry;
pub mod logistics;
pub mod resource;

pub use error::{ErrorCode, SamyaError};

/// Version of this crate, recorded as the solver version in every result.
pub const VERSION: &str = env!("CARGO_PKG_VERSION");
