//! Time the stages of a component-count or logistics call on a request file: `cargo run --release --example
//! profile_geometry -- <request.json>` (a `{"graph", "query"}` or `{"model", "scenario"}` object).
use std::time::Instant;

fn main() {
    let path = std::env::args().nth(1).expect("request file");
    let text = std::fs::read_to_string(path).expect("readable request");
    let t = Instant::now();
    let req: serde_json::Value = serde_json::from_str(&text).expect("json");
    let parse_json = t.elapsed();
    if req.get("model").is_some() {
        let t = Instant::now();
        let m = samya_core::logistics::parse_model(&req["model"]).expect("model");
        println!(
            "logistics: parse_json {parse_json:?} parse_model {:?}",
            t.elapsed()
        );
        let t = Instant::now();
        let s = samya_core::logistics::parse_scenario(&req["scenario"], &m).expect("scenario");
        let ps = t.elapsed();
        let t = Instant::now();
        let body = samya_core::logistics::solve_body(&m, &s);
        let solve = t.elapsed();
        let t = Instant::now();
        let (sealed, _) = samya_core::canon::seal_text(body);
        println!(
            "parse_scenario {ps:?} solve {solve:?} seal {:?} ({} bytes)",
            t.elapsed(),
            sealed.len()
        );
        let t = Instant::now();
        let out = samya_core::api::execute_text("solve_logistics", &text);
        println!("execute_text {:?} ({} bytes)", t.elapsed(), out.len());
        return;
    }
    let t = Instant::now();
    let g = samya_core::geometry::parse_graph(&req["graph"]).expect("graph");
    let parse_graph = t.elapsed();
    let q = samya_core::geometry::parse_query(&req["query"]).expect("query");
    let t = Instant::now();
    let body = samya_core::geometry::components_body(&g, &q);
    let solve = t.elapsed();
    let t = Instant::now();
    let (sealed, _) = samya_core::canon::seal_text(body);
    let seal = t.elapsed();
    let t = Instant::now();
    let out = samya_core::api::execute_text("component_counts", &text);
    let total = t.elapsed();
    println!(
        "json {parse_json:?} parse_graph {parse_graph:?} solve {solve:?} seal {seal:?} ({} bytes) execute_text {total:?} ({} bytes)",
        sealed.len(),
        out.len()
    );
}
