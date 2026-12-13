//! Lattice models generated inside the core (filled in by the SAM-ELASTIC work).

use super::network::Net;
use crate::error::Result;
use serde_json::Value;

/// When `model` is a lattice specification, build its network; `None` for any other document.
pub fn load_net(model: &Value) -> Option<Result<Net>> {
    let _ = model;
    None
}

/// Whether `model` names the lattice specification schema.
pub fn load_net_kind(model: &Value) -> bool {
    let _ = model;
    false
}
