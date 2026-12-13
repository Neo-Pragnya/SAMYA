//! Errors with stable, machine-readable codes.
//!
//! An error means the request could not be evaluated: malformed JSON, a value outside a field's domain,
//! undeclared or mixed units, an unsupported schema major. A valid problem with a bad outcome (no load path,
//! unknown capacity, an exhausted budget) is never an error; it is a result status.

use serde_json::{json, Value};
use std::fmt;

/// Stable error codes. The string form (`as_str`) is part of the public contract.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum ErrorCode {
    /// The request text is not valid JSON, or repeats a key inside one object.
    InvalidJson,
    /// The `schema` field is missing or names a different document type.
    Schema,
    /// A required field is missing, has the wrong JSON type, or an unknown field is present.
    Field,
    /// A quantity is negative where its domain is nonnegative.
    NegativeQuantity,
    /// A quantity is outside its domain for another reason (zero stiffness, empty member set, bad budget).
    Domain,
    /// A number cannot be represented exactly as required (floats in exact fields, overflow, bad decimal text).
    InvalidNumber,
    /// Two records share one stable identifier.
    DuplicateId,
    /// A record refers to an identifier that does not exist.
    UnknownReference,
    /// Units are missing, mixed, or not supported by this release.
    Units,
    /// A member joins two nodes at the same position, so its direction is undefined.
    CoincidentNodes,
    /// A timestamp is not a calendar-valid UTC instant in whole seconds ending in `Z`.
    Timestamp,
    /// A scenario pins a model digest that does not match the model supplied.
    ModelDigestMismatch,
    /// A result's `result_sha256` does not match its content.
    ResultDigestMismatch,
    /// The document's schema major is newer or older than this reader supports.
    UnsupportedSchemaVersion,
    /// The request uses a feature this release does not implement yet.
    UnsupportedFeature,
    /// The operation name is not known.
    UnsupportedOperation,
    // --- discrete (Stage B) ---
    /// A benchmark feature was observed after its scenario cut-off and the declared policy rejects the run.
    TemporalLeakage,
}

impl ErrorCode {
    /// The stable string form, e.g. `"validation.coincident_nodes"`.
    pub fn as_str(self) -> &'static str {
        match self {
            ErrorCode::InvalidJson => "validation.invalid_json",
            ErrorCode::Schema => "validation.schema",
            ErrorCode::Field => "validation.field",
            ErrorCode::NegativeQuantity => "validation.negative_quantity",
            ErrorCode::Domain => "validation.domain",
            ErrorCode::InvalidNumber => "validation.invalid_number",
            ErrorCode::DuplicateId => "validation.duplicate_id",
            ErrorCode::UnknownReference => "validation.unknown_reference",
            ErrorCode::Units => "validation.units",
            ErrorCode::CoincidentNodes => "validation.coincident_nodes",
            ErrorCode::Timestamp => "validation.timestamp",
            ErrorCode::ModelDigestMismatch => "validation.model_digest_mismatch",
            ErrorCode::ResultDigestMismatch => "validation.result_digest_mismatch",
            ErrorCode::UnsupportedSchemaVersion => "unsupported.schema_version",
            ErrorCode::UnsupportedFeature => "unsupported.feature",
            ErrorCode::UnsupportedOperation => "unsupported.operation",
            // --- discrete (Stage B) ---
            ErrorCode::TemporalLeakage => "validation.temporal_leakage",
        }
    }
}

impl fmt::Display for ErrorCode {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// An evaluation error: a stable code, a human message, the JSON path involved and optional details.
#[derive(Debug, Clone, PartialEq, thiserror::Error)]
#[error("{code}: {message}")]
pub struct SamyaError {
    /// Stable machine-readable code.
    pub code: ErrorCode,
    /// Human-readable explanation. Free to change between releases.
    pub message: String,
    /// JSON-pointer-like path of the offending field (`""` when not tied to one field).
    pub path: String,
    /// Extra machine-readable context (for example the member IDs involved).
    pub details: Value,
}

impl SamyaError {
    /// Build an error with no details.
    pub fn new(code: ErrorCode, path: impl Into<String>, message: impl Into<String>) -> Self {
        SamyaError {
            code,
            message: message.into(),
            path: path.into(),
            details: Value::Null,
        }
    }

    /// Attach machine-readable details.
    pub fn with_details(mut self, details: Value) -> Self {
        self.details = details;
        self
    }

    /// The JSON form that crosses the language boundary.
    pub fn to_json(&self) -> Value {
        json!({
            "code": self.code.as_str(),
            "message": self.message,
            "path": self.path,
            "details": self.details,
        })
    }
}

/// Result alias used throughout the crate.
pub type Result<T> = std::result::Result<T, SamyaError>;
