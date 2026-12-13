//! Time one network equilibrium solve (or cascade) on a generated triangulated lattice.
//!
//! cargo run --release -p samya-core --example network_profile -- <nx> <ny> [equilibrium|cascade] [max_solves]
//!
//! The lattice is a triangulated spring mesh held on its bottom row; every top-row node is pulled up
//! and sideways. The cascade variant gives bonds seeded strengths so that some of them break.
//! Prints members, status, iterations and milliseconds for the whole request through `api::execute`.

use samya_core::api;
use serde_json::{json, Value};
use std::time::Instant;

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let nx: usize = args.get(1).and_then(|s| s.parse().ok()).unwrap_or(100);
    let ny: usize = args.get(2).and_then(|s| s.parse().ok()).unwrap_or(100);
    let mode = args.get(3).map(String::as_str).unwrap_or("equilibrium");
    let cascade = mode == "cascade";
    let mut model = json!({
        "schema": "samya.lattice/1", "model_id": format!("tri-{nx}x{ny}"),
        "units": {"force": "N", "length": "m", "stiffness": "N/m"},
        "kind": "triangulated", "nx": nx, "ny": ny, "spacing_m": 1.0,
        "law": "spring", "stiffness": 1000.0, "supports": "bottom",
    });
    let per_node = 30.0 / (nx as f64).sqrt();
    if cascade {
        // The same settings as benchmarks/mechanics.py.
        model["strength"] = json!({"min": 1.6 * per_node, "max": 5.0 * per_node, "seed": 11});
    }
    let loads: Vec<Value> = (0..nx)
        .map(|c| {
            json!({"node": format!("n{:05}_{c:05}", ny - 1), "force": [0.2 * per_node, per_node], "unit": "N"})
        })
        .collect();
    let mut scenario = json!({
        "schema": "samya.load-scenario/1", "scenario_id": "pull",
        "loads": loads,
        "tolerance": {"absolute_N": 1e-6, "relative": 1e-8, "reference_force_N": 30.0},
    });
    let op = if cascade {
        scenario["protocol"] = json!("batch");
        scenario["overload_rule"] = json!("strict");
        scenario["record"] = json!("events");
        let budget: Option<u64> = args
            .get(4)
            .and_then(|s| s.parse().ok())
            .or((nx > 100).then_some(5));
        if let Some(b) = budget {
            scenario["budget"] = json!({"max_equilibrium_solves": b});
        }
        "solve_fracture"
    } else {
        "solve_equilibrium"
    };
    let request = json!({"model": model, "scenario": scenario}).to_string();
    let t = Instant::now();
    let out = api::execute(op, &request);
    let ms = t.elapsed().as_secs_f64() * 1e3;
    let v: Value = serde_json::from_str(&out).expect("envelope");
    if v["ok"] != json!(true) {
        println!("error: {}", v["error"]);
        return;
    }
    let r = &v["result"];
    let members = r["members"]["id"].as_array().map(Vec::len).unwrap_or(0);
    println!(
        "op={op} nx={nx} ny={ny} members={} status={} state={} newton={} linear={} rounds={} residual={} ms={ms:.1} bytes={}",
        if members > 0 { members.to_string() } else { "-".into() },
        r["status"],
        r["state"],
        r["diagnostics"]["newton_iterations"],
        r["diagnostics"]["linear_iterations"],
        r["rounds"].as_array().map(Vec::len).unwrap_or(0),
        r["free_residual_inf_N"],
        out.len()
    );
    let last = &r["diagnostics"]["last_solve"];
    if !last.is_null() {
        println!(
            "  stopping solve: stop_reason={} newton={}",
            last["stop_reason"], last["newton_iterations"]
        );
    }
    if let Some(rounds) = r["rounds"].as_array() {
        for (i, round) in rounds.iter().enumerate() {
            let count = |k: &str| round[k].as_array().map(Vec::len).unwrap_or(0);
            println!(
                "  round {}: status={} newton={} removed={} pruned={}",
                i + 1,
                round["equilibrium"]["status"],
                round["equilibrium"]["newton_iterations"],
                count("removed"),
                count("pruned"),
            );
        }
    }
}
