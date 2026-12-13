//! Where does one capacity call spend its time? Times each stage of the single-call path on generated
//! conformance-profile inputs, then the one-pass sealing path and the batch path.
//!
//! cargo run --release -p samya-core --example profile_capacity -- [count]

use samya_core::{api, batch, canon, canonical, capacity, json, profile};
use serde_json::{json, Value};
use std::hint::black_box;
use std::time::Instant;

struct Lcg(u64);
impl Lcg {
    fn next(&mut self, n: u64) -> u64 {
        self.0 = self
            .0
            .wrapping_mul(6_364_136_223_846_793_005)
            .wrapping_add(1_442_695_040_888_963_407);
        (self.0 >> 33) % n
    }
}

fn cases(n: usize) -> Vec<Value> {
    let mut g = Lcg(42);
    (0..n)
        .map(|_| {
            let mut c = json!({
                "demand": g.next(1001),
                "capacity": if g.next(2) == 0 { Value::Null } else { json!(g.next(1001)) },
                "used": g.next(1001),
                "eligible": g.next(10) < 8,
                "unit": "reads/min",
            });
            if g.next(2) == 0 {
                c["shared_headroom"] = if g.next(2) == 0 {
                    Value::Null
                } else {
                    json!(g.next(501))
                };
            }
            c
        })
        .collect()
}

fn stage<T>(name: &str, n: usize, f: impl FnOnce() -> T) -> T {
    let t = Instant::now();
    let out = black_box(f());
    let s = t.elapsed().as_secs_f64();
    println!(
        "{name:<52} {s:>9.4} s  {:>8.3} us/problem",
        s * 1e6 / n as f64
    );
    out
}

fn main() {
    let n: usize = std::env::args()
        .nth(1)
        .and_then(|a| a.parse().ok())
        .unwrap_or(100_000);
    let inputs = cases(n);
    let texts: Vec<String> = inputs
        .iter()
        .map(|c| json!({"operation": "capacity", "input": c}).to_string())
        .collect();
    println!("{n} single-route problems (conformance profile)");
    let parsed: Vec<Value> = stage("parse request text (strict)", n, || {
        texts
            .iter()
            .map(|t| json::parse_strict(t).unwrap())
            .collect()
    });
    let docs: Vec<(Value, Value)> = stage("lift profile -> model+scenario documents", n, || {
        inputs
            .iter()
            .map(|c| profile::capacity_documents(c).unwrap())
            .collect()
    });
    let models: Vec<_> = stage("parse_model (validate + model digest)", n, || {
        docs.iter()
            .map(|(m, _)| capacity::parse_model(m).unwrap())
            .collect()
    });
    let scenarios: Vec<_> = stage("parse_scenario (validate + scenario digest)", n, || {
        docs.iter()
            .zip(&models)
            .map(|((_, s), m)| capacity::parse_scenario(s, m).unwrap())
            .collect()
    });
    let results: Vec<Value> = stage("allocate (result value + input digest + seal)", n, || {
        models
            .iter()
            .zip(&scenarios)
            .map(|(m, s)| capacity::allocate(m, s))
            .collect()
    });
    stage("  reference canonical_json of each result", n, || {
        results
            .iter()
            .map(|r| canonical::canonical_json(r).len())
            .sum::<usize>()
    });
    stage(
        "  reference digest of each result (reference writer)",
        n,
        || {
            results
                .iter()
                .map(|r| canonical::digest(r).len())
                .sum::<usize>()
        },
    );
    stage("  one-pass canon::digest of each result", n, || {
        results
            .iter()
            .map(|r| canon::digest(r).len())
            .sum::<usize>()
    });
    stage("  reference digest(model document)", n, || {
        docs.iter()
            .map(|(m, _)| canonical::digest(m).len())
            .sum::<usize>()
    });
    stage("  one-pass canon::digest(model document)", n, || {
        docs.iter()
            .map(|(m, _)| canon::digest(m).len())
            .sum::<usize>()
    });
    stage("allocate_text (one-pass seal, canonical text)", n, || {
        models
            .iter()
            .zip(&scenarios)
            .map(|(m, s)| capacity::allocate_text(m, s).len())
            .sum::<usize>()
    });
    stage("envelope to_string of a result value", n, || {
        results
            .iter()
            .map(|r| json!({"ok": true, "result": r}).to_string().len())
            .sum::<usize>()
    });
    stage("TOTAL api::execute conformance (profile path)", n, || {
        texts
            .iter()
            .map(|t| api::execute("conformance", t).len())
            .sum::<usize>()
    });
    stage("TOTAL api::run conformance on parsed requests", n, || {
        parsed
            .iter()
            .filter(|r| api::run("conformance", r).is_ok())
            .count()
    });
    let full: Vec<String> = docs
        .iter()
        .map(|(m, s)| json!({"model": m, "scenario": s}).to_string())
        .collect();
    stage(
        "TOTAL api::execute allocate_capacity (full docs)",
        n,
        || {
            full.iter()
                .map(|t| api::execute("allocate_capacity", t).len())
                .sum::<usize>()
        },
    );
    stage("TOTAL api::execute_text allocate_capacity", n, || {
        full.iter()
            .map(|t| api::execute_text("allocate_capacity", t).len())
            .sum::<usize>()
    });

    // Columnar batch.
    let col = |key: &str| -> Vec<i64> {
        inputs
            .iter()
            .map(|c| c.get(key).and_then(Value::as_i64).unwrap_or(batch::NULL))
            .collect()
    };
    let demand = col("demand");
    let capacity_col = col("capacity");
    let used = col("used");
    let headroom = col("shared_headroom");
    let eligible: Vec<u8> = inputs
        .iter()
        .map(|c| u8::from(c["eligible"] == true))
        .collect();
    let modeled: Vec<u8> = inputs
        .iter()
        .map(|c| u8::from(c.get("shared_headroom").is_some()))
        .collect();
    let cols = batch::Columns {
        demand: &demand,
        capacity: &capacity_col,
        used: &used,
        eligible: &eligible,
        headroom: Some(&headroom),
        modeled: Some(&modeled),
    };
    let unsealed = batch::Options {
        seal: false,
        ..batch::Options::default()
    };
    stage("batch::allocate_columns (unsealed)", n, || {
        batch::allocate_columns(&cols, &unsealed)
            .unwrap()
            .status
            .len()
    });
    stage("batch::allocate_columns (every row sealed)", n, || {
        batch::allocate_columns(&cols, &batch::Options::default())
            .unwrap()
            .status
            .len()
    });
}
