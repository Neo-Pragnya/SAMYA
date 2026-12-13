//! Times the Rust core alone (no Python, no process start) on a file of requests written by
//! `benchmarks/bench.py`. Prints one JSON object: request count, total seconds, and a digest of the outputs so the
//! caller can check the work was done.
//!
//! cargo run --release -p samya-core --example bench_core -- <operation> <requests.json>

use samya_core::{api, canonical, json};
use std::time::Instant;

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() != 3 {
        eprintln!("usage: bench_core <operation> <requests.json>");
        std::process::exit(2);
    }
    let text = std::fs::read_to_string(&args[2]).expect("read requests");
    let requests = json::parse_strict(&text).expect("parse requests");
    let list = requests.as_array().expect("a JSON array of requests");
    let started = Instant::now();
    let mut outputs = Vec::with_capacity(list.len());
    for request in list {
        outputs.push(api::run(&args[1], request).expect("valid request"));
    }
    let seconds = started.elapsed().as_secs_f64();
    let digest = canonical::digest(&serde_json::Value::Array(outputs));
    println!(
        "{}",
        serde_json::json!({"requests": list.len(), "seconds": seconds, "outputs_sha256": digest})
    );
}
