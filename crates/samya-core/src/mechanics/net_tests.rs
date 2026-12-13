//! Tests of the network equilibrium solver and the network fracture cascade against hand solutions, the exact
//! parallel-member engine, and invariance properties.

use super::fracture;
use super::net_result::{equilibrium_documents, fracture_documents};
use proptest::prelude::*;
use serde_json::{json, Value};

const TOL: f64 = 1e-6;

fn model(dim: usize, nodes: &[(&str, Vec<f64>)], supports: &[&str], members: &[Value]) -> Value {
    json!({
        "schema": "samya.elastic-model/1", "model_id": "net", "units": {"force": "N", "length": "m"},
        "topology": "network", "dimension": dim,
        "nodes": nodes.iter().map(|(id, p)| json!({"id": id, "position": p})).collect::<Vec<_>>(),
        "supports": supports.iter().map(|s| json!({"node": s})).collect::<Vec<_>>(),
        "members": members,
    })
}

fn member(id: &str, law: &str, a: &str, b: &str, rest: f64, k: f64) -> Value {
    json!({"id": id, "law": law, "from": a, "to": b, "rest_length": rest, "stiffness": k})
}

fn scenario(loads: &[(&str, Vec<f64>)]) -> Value {
    json!({
        "schema": "samya.load-scenario/1", "scenario_id": "s",
        "loads": loads.iter().map(|(n, f)| json!({"node": n, "force": f, "unit": "N"})).collect::<Vec<_>>(),
        "tolerance": {"absolute_N": 1e-9, "relative": 1e-10, "reference_force_N": 10.0},
    })
}

fn solve(m: &Value, s: &Value) -> Value {
    serde_json::from_slice(&equilibrium_documents(m, s).unwrap()).unwrap()
}

fn col(r: &Value, table: &str, key: &str, id: &str) -> Value {
    let ids = r[table]["id"].as_array().unwrap();
    let i = ids.iter().position(|x| x == id).unwrap();
    r[table][key][i].clone()
}

fn force(r: &Value, id: &str) -> f64 {
    col(r, "members", "signed_force_N", id).as_f64().unwrap()
}

fn pos(r: &Value, id: &str) -> Vec<f64> {
    col(r, "nodes", "position_m", id)
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_f64().unwrap())
        .collect()
}

#[test]
fn parallel_bundle_matches_closed_form() {
    let ms = [
        member("a", "cable", "S", "P", 1.0, 10.0),
        member("b", "cable", "S", "P", 1.0, 30.0),
        member("c", "spring", "P", "S", 1.0, 60.0),
    ];
    let m = model(1, &[("S", vec![0.0]), ("P", vec![1.0])], &["S"], &ms);
    let r = solve(&m, &scenario(&[("P", vec![25.0])]));
    assert_eq!(r["status"], "converged");
    let e = 25.0 / 100.0;
    assert!((force(&r, "a") - 10.0 * e).abs() < TOL);
    assert!((force(&r, "b") - 30.0 * e).abs() < TOL);
    assert!((force(&r, "c") - 60.0 * e).abs() < TOL);
    assert!((col(&r, "nodes", "reaction_N", "S")[0].as_f64().unwrap() + 25.0).abs() < TOL);
    assert!((pos(&r, "P")[0] - 1.25).abs() < 1e-9);
    assert_eq!(r["active_set"], json!(["a", "b", "c"]));
    let (_, ok) = crate::canonical::verify_seal(&r);
    assert!(ok);
}

#[test]
fn two_bar_truss_hand_solution() {
    // Supports at (±3, 0), apex at (0, 4); vertical load P down. Bars are compressed struts.
    let (a, h, p, k) = (3.0f64, 4.0f64, 1000.0f64, 1e7f64);
    let l = (a * a + h * h).sqrt();
    let ms = [
        member("left", "strut", "L", "T", l, k),
        member("right", "strut", "R", "T", l, k),
    ];
    let m = model(
        2,
        &[
            ("L", vec![-a, 0.0]),
            ("R", vec![a, 0.0]),
            ("T", vec![0.0, h]),
        ],
        &["L", "R"],
        &ms,
    );
    let r = solve(&m, &scenario(&[("T", vec![0.0, -p])]));
    assert_eq!(r["status"], "converged");
    let apex = pos(&r, "T");
    assert!(apex[0].abs() < 1e-9, "symmetric: {apex:?}");
    // Equilibrium in the deformed position: N = -P / (2 sin θ), θ from the deformed apex.
    let ld = (a * a + apex[1] * apex[1]).sqrt();
    let n_exact = -p / (2.0 * apex[1] / ld);
    assert!((force(&r, "left") - n_exact).abs() < 1e-6 * p);
    assert!((force(&r, "right") - n_exact).abs() < 1e-6 * p);
    // Small-displacement hand value -P l / (2 h) within the geometric change.
    assert!((force(&r, "left") + p * l / (2.0 * h)).abs() < 1e-3 * p);
    // Strut shortening matches N / k.
    assert!(
        (col(&r, "members", "extension_m", "left").as_f64().unwrap() - n_exact / k).abs() < 1e-9
    );
    let ry: f64 = ["L", "R"]
        .iter()
        .map(|n| col(&r, "nodes", "reaction_N", n)[1].as_f64().unwrap())
        .sum();
    assert!((ry - p).abs() < 1e-6 * p);
}

/// Four pre-stressed cables from (±a, 0), (0, ±a) to a free node at the origin; a load P along x.
fn cable_cross(p: f64) -> (Value, Value) {
    let (a, rest, k) = (1.0, 0.8, 100.0);
    let ms = [
        member("east", "cable", "C", "E", rest, k),
        member("west", "cable", "W", "C", rest, k),
        member("north", "cable", "C", "N", rest, k),
        member("south", "cable", "S", "C", rest, k),
    ];
    let m = model(
        2,
        &[
            ("C", vec![0.0, 0.0]),
            ("E", vec![a, 0.0]),
            ("W", vec![-a, 0.0]),
            ("N", vec![0.0, a]),
            ("S", vec![0.0, -a]),
        ],
        &["E", "W", "N", "S"],
        &ms,
    );
    (m, scenario(&[("C", vec![p, 0.0])]))
}

/// Hand solution of the cable cross: the x-equilibrium of the centre as a scalar equation, by bisection.
fn cross_displacement(p: f64) -> f64 {
    let (a, rest, k) = (1.0f64, 0.8f64, 100.0f64);
    let resid = |d: f64| {
        let east = k * (a - d - rest).max(0.0);
        let west = k * (a + d - rest).max(0.0);
        let side = (a * a + d * d).sqrt();
        let ty = k * (side - rest).max(0.0);
        p + east - west - 2.0 * ty * d / side
    };
    let (mut lo, mut hi) = (0.0, a);
    for _ in 0..200 {
        let mid = 0.5 * (lo + hi);
        if resid(mid) > 0.0 {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    0.5 * (lo + hi)
}

#[test]
fn prestressed_cable_net_hand_solution_and_active_set() {
    for p in [5.0, 30.0, 60.0] {
        let (m, s) = cable_cross(p);
        let r = solve(&m, &s);
        assert_eq!(r["status"], "converged");
        let d = cross_displacement(p);
        let c = pos(&r, "C");
        assert!((c[0] - d).abs() < 1e-8, "p={p}: {} vs {d}", c[0]);
        assert!(c[1].abs() < 1e-9);
        // Prestress T0 = k(a - L) = 20 N; the east cable goes slack once d > a - L = 0.2.
        let east_taut = 1.0 - d - 0.8 > 0.0;
        let active = r["active_set"].as_array().unwrap();
        assert_eq!(active.contains(&json!("east")), east_taut, "p={p}");
        assert_eq!(
            col(&r, "members", "state", "east"),
            if east_taut { "taut" } else { "slack" }
        );
    }
    // Small load: prestress adds geometric stiffness 2 T0 / a to the axial 2k.
    let (m, s) = cable_cross(0.01);
    let r = solve(&m, &s);
    let linear = 0.01 / (2.0 * 100.0 + 2.0 * 20.0 / 1.0);
    assert!((pos(&r, "C")[0] - linear).abs() < 1e-8);
}

#[test]
fn statuses_no_load_path_underdetermined_resource_limited() {
    // A strut pulled in tension carries nothing: the node runs away.
    let m = model(
        1,
        &[("S", vec![0.0]), ("P", vec![1.0])],
        &["S"],
        &[member("s", "strut", "S", "P", 1.0, 10.0)],
    );
    let r = solve(&m, &scenario(&[("P", vec![5.0])]));
    assert_eq!(r["status"], "no_load_path");
    assert_eq!(r["diagnostics"]["stop_reason"], "unbounded_displacement");
    assert_eq!(r["diagnostics"]["unbounded_nodes"], json!(["P"]));
    // A loaded part with no support is found before iterating.
    let m = model(
        1,
        &[
            ("S", vec![0.0]),
            ("P", vec![1.0]),
            ("Q", vec![3.0]),
            ("R", vec![4.0]),
        ],
        &["S"],
        &[
            member("a", "spring", "S", "P", 1.0, 10.0),
            member("b", "spring", "Q", "R", 1.0, 10.0),
        ],
    );
    let r = solve(&m, &scenario(&[("R", vec![1.0])]));
    assert_eq!(r["status"], "no_load_path");
    assert_eq!(r["diagnostics"]["unsupported_loaded_nodes"], json!(["R"]));
    assert_eq!(r["diagnostics"]["newton_iterations"], 0);
    // The same floating part without load: positions are not unique.
    let r = solve(&m, &scenario(&[("P", vec![1.0])]));
    assert_eq!(r["status"], "underdetermined");
    assert_eq!(r["diagnostics"]["floating_parts"], json!([["Q", "R"]]));
    assert!((force(&r, "a") - 1.0).abs() < TOL);
    // A node held only by a slack cable in 2D has no stiffness in any direction.
    let m = model(
        2,
        &[("S", vec![0.0, 0.0]), ("P", vec![0.5, 0.0])],
        &["S"],
        &[member("c", "cable", "S", "P", 1.0, 10.0)],
    );
    let r = solve(&m, &scenario(&[]));
    assert_eq!(r["status"], "underdetermined");
    assert_eq!(r["diagnostics"]["mechanism_nodes"], json!(["P"]));
    // One Newton iteration is not enough for a large-rotation problem: partial state and residuals.
    let (m, mut s) = cable_cross(60.0);
    s["solver"] = json!({"max_iterations": 1});
    let r = solve(&m, &s);
    assert_eq!(r["status"], "resource_limited");
    assert_eq!(
        r["diagnostics"]["stop_reason"],
        "iteration_budget_exhausted"
    );
    assert!(
        r["free_residual_inf_N"].as_f64().unwrap()
            > r["tolerance"]["threshold_N"].as_f64().unwrap()
    );
    assert!(col(&r, "nodes", "residual_N", "C").is_array());
}

#[test]
fn prescribed_displacement_and_three_dimensions() {
    // Tripod: three springs from a free apex to supports; the apex is prescribed 0.01 m down.
    let ms = [
        member("a", "spring", "A", "T", 0.0f64.max(1.5), 200.0),
        member("b", "spring", "B", "T", 1.5, 200.0),
        member("c", "spring", "C", "T", 1.5, 200.0),
        member("d", "cable", "T", "U", 1.0, 50.0),
    ];
    let r3 = 3.0f64.sqrt();
    let nodes = [
        ("A", vec![1.0, 0.0, 0.0]),
        ("B", vec![-0.5, r3 / 2.0, 0.0]),
        ("C", vec![-0.5, -r3 / 2.0, 0.0]),
        ("T", vec![0.0, 0.0, 1.118_033_988_749_895]),
        ("U", vec![0.0, 0.0, 2.2]),
    ];
    let m = model(3, &nodes, &["A", "B", "C"], &ms);
    let mut s = scenario(&[("T", vec![0.0, 0.0, -30.0])]);
    s["prescribed"] = json!([{"node": "U", "displacement": [0.0, 0.0, 0.05], "unit": "m"}]);
    let r = solve(&m, &s);
    assert_eq!(r["status"], "converged");
    let t = pos(&r, "T");
    assert!(t[0].abs() < 1e-9 && t[1].abs() < 1e-9);
    assert!((pos(&r, "U")[2] - 2.25).abs() < 1e-12);
    // Vertical balance at the apex: cable pull up + three spring z-components = 30 N.
    let cable = force(&r, "d");
    let springs: f64 = ["a", "b", "c"]
        .iter()
        .map(|id| force(&r, id) * t[2] / col(&r, "members", "length_m", id).as_f64().unwrap())
        .sum();
    assert!((cable - springs - 30.0).abs() < 1e-6, "{cable} {springs}");
}

fn abc(limits: [&str; 3]) -> (Value, Value) {
    let ms: Vec<Value> = ["A", "B", "C"]
        .iter()
        .zip(limits)
        .map(|(id, s)| json!({"id": id, "stiffness": 10, "strength": s}))
        .collect();
    let parallel = json!({"schema": "samya.elastic-model/1", "model_id": "abc", "units": {"force": "N", "length": "m"},
                          "topology": "parallel", "members": ms});
    let net_members: Vec<Value> = ["A", "B", "C"]
        .iter()
        .zip(limits)
        .map(|(id, s)| {
            let mut v = member(id, "cable", "S", "P", 1.0, 10.0);
            v["strength"] = json!(s.parse::<f64>().unwrap());
            v
        })
        .collect();
    (
        parallel,
        model(
            1,
            &[("S", vec![0.0]), ("P", vec![1.0])],
            &["S"],
            &net_members,
        ),
    )
}

fn net_fracture_scenario(mode: &str, value: f64, protocol: &str) -> Value {
    let mut s = json!({"schema": "samya.load-scenario/1", "scenario_id": "s", "protocol": protocol,
                       "tolerance": {"absolute_N": 1e-9, "relative": 1e-12, "reference_force_N": 10.0}});
    if mode == "force" {
        s["loads"] = json!([{"node": "P", "force": [value], "unit": "N"}]);
    } else {
        s["prescribed"] = json!([{"node": "P", "displacement": [value], "unit": "m"}]);
    }
    s
}

/// The network cascade reproduces the exact parallel-member engine on F01-F06 and the counterfactuals.
#[test]
fn network_cascade_reproduces_exact_oracle() {
    let cases = [
        (["3", "5", "8"], "force", "9", "batch"),
        (["3", "5", "8"], "force", "9.6", "batch"),
        (["3", "5", "8"], "force", "10.5", "batch"),
        (["3", "5", "8"], "extension", "0.35", "batch"),
        (["3", "3", "8"], "force", "9.6", "batch"),
        (
            ["3", "3", "8"],
            "force",
            "9.6",
            "sequential_largest_overload",
        ),
        (
            ["3", "5", "8"],
            "extension",
            "0.8",
            "sequential_largest_overload",
        ),
        (["3", "5", "8"], "force", "0", "batch"),
    ];
    for (limits, mode, value, protocol) in cases {
        let (parallel, network) = abc(limits);
        let unit = if mode == "force" { "N" } else { "m" };
        let exact_s = json!({"schema": "samya.load-scenario/1", "scenario_id": "s", "protocol": protocol,
                             "control": {"mode": mode, "value": value, "unit": unit}});
        let exact = fracture::solve_documents(&parallel, &exact_s).unwrap();
        let v: f64 = value.parse().unwrap();
        let net: Value = serde_json::from_slice(
            &fracture_documents(&network, &net_fracture_scenario(mode, v, protocol)).unwrap(),
        )
        .unwrap();
        assert_eq!(
            net["state"], exact["state"],
            "{limits:?} {mode} {value} {protocol}"
        );
        assert_eq!(
            net["removed_batches"], exact["removed_batches"],
            "{limits:?} {mode} {value}"
        );
        assert_eq!(net["surviving"], exact["surviving"]);
        let carried = |r: &Value| -> f64 {
            // Force control: the support reaction; extension control: the reaction at the held plate.
            let node = if mode == "force" { "S" } else { "P" };
            r["reactions_N"][node][0].as_f64().map_or(0.0, f64::abs)
        };
        let want = exact::to_f64(
            &crate::exact::parse_text(exact["reaction_N"].as_str().unwrap(), "").unwrap(),
        );
        assert!(
            (carried(&net) - want).abs() < 1e-6,
            "{} vs {want}",
            carried(&net)
        );
        // Every round's member forces agree with the exact record.
        for (rn, re) in net["rounds"]
            .as_array()
            .unwrap()
            .iter()
            .zip(exact["rounds"].as_array().unwrap())
        {
            for (mn, me) in rn["members"]
                .as_array()
                .unwrap()
                .iter()
                .zip(re["members"].as_array().unwrap())
            {
                let fe = exact::to_f64(
                    &crate::exact::parse_text(me["force_N"].as_str().unwrap(), "").unwrap(),
                );
                assert!((mn["force_N"].as_f64().unwrap() - fe).abs() < 1e-6);
                assert_eq!(mn["overloaded"], me["overloaded"]);
            }
        }
    }
}

use crate::exact;

/// SAM-CASCADE-AC04
#[test]
fn network_cascade_iteration_limit_is_resource_limited_without_new_fracture() {
    // The cable cross with weak east and west cables: a load that needs several Newton steps per round.
    let (mut m, _) = cable_cross(0.0);
    for mm in m["members"].as_array_mut().unwrap() {
        mm["strength"] = json!(70.0);
    }
    let mut s = json!({"schema": "samya.load-scenario/1", "scenario_id": "s",
                       "loads": [{"node": "C", "force": [60.0, 0.0], "unit": "N"}],
                       "tolerance": {"absolute_N": 1e-9, "relative": 1e-10, "reference_force_N": 10.0}});
    let full: Value = serde_json::from_slice(&fracture_documents(&m, &s).unwrap()).unwrap();
    assert_eq!(full["state"], "equilibrium");
    s["solver"] = json!({"max_iterations": 1});
    let limited: Value = serde_json::from_slice(&fracture_documents(&m, &s).unwrap()).unwrap();
    assert_eq!(limited["state"], "resource_limited");
    assert_eq!(limited["removed_batches"], json!([]));
    assert_eq!(limited["rounds"], json!([]));
    assert!(limited["surviving"].is_null());
    assert!(limited["reactions_N"].is_null());
    assert_eq!(limited["diagnostics"]["backend_iterations"], 1);
    assert!(limited["diagnostics"]["last_residual_N"].as_f64().unwrap() > 0.0);
    assert_eq!(
        limited["diagnostics"]["pending_active"],
        json!(["east", "north", "south", "west"])
    );
}

fn tri(shift: [f64; 2], reverse: bool, rename: bool, order: &[usize]) -> (Value, Value) {
    let n = |id: &str| {
        if rename {
            format!("n_{id}")
        } else {
            id.to_owned()
        }
    };
    let p = |x: f64, y: f64| vec![x + shift[0], y + shift[1]];
    let nodes = [
        (n("A"), p(0.0, 0.0)),
        (n("B"), p(3.0, 0.0)),
        (n("C"), p(1.0, 2.0)),
        (n("D"), p(2.0, 3.5)),
    ];
    let raw = [
        ("ab", "A", "B", "cable", 2.8, 40.0),
        ("bc", "B", "C", "strut", 3.0, 25.0),
        ("ca", "C", "A", "spring", 2.0, 10.0),
        ("cd", "C", "D", "cable", 1.5, 30.0),
        ("bd", "B", "D", "spring", 3.4, 20.0),
    ];
    let members: Vec<Value> = order
        .iter()
        .map(|&i| {
            let (id, a, b, law, rest, k) = raw[i];
            let (a, b) = if reverse { (b, a) } else { (a, b) };
            member(
                &if rename {
                    format!("m_{id}")
                } else {
                    id.to_owned()
                },
                law,
                &n(a),
                &n(b),
                rest,
                k,
            )
        })
        .collect();
    let nodes_v: Vec<(&str, Vec<f64>)> =
        nodes.iter().map(|(a, b)| (a.as_str(), b.clone())).collect();
    let m = model(2, &nodes_v, &[&n("A"), &n("B")], &members);
    let s = scenario(&[(&n("D"), vec![3.0, -7.0]), (&n("C"), vec![-1.0, 0.5])]);
    (m, s)
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(48))]
    /// Translation, endpoint reversal, input reordering and relabeling leave forces, energy and displacements
    /// unchanged (by physical member and node).
    #[test]
    fn equilibrium_invariances(dx in -50.0f64..50.0, dy in -50.0f64..50.0, reverse: bool, rename: bool, seed in any::<u64>()) {
        let mut order: Vec<usize> = (0..5).collect();
        let mut st = seed;
        for i in (1..5).rev() {
            st = st.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            order.swap(i, (st >> 33) as usize % (i + 1));
        }
        let (bm, bs) = tri([0.0, 0.0], false, false, &[0, 1, 2, 3, 4]);
        let (mm, ms) = tri([dx, dy], reverse, rename, &order);
        let base = solve(&bm, &bs);
        let moved = solve(&mm, &ms);
        prop_assert_eq!(&base["status"], &moved["status"]);
        let pre = |id: &str| if rename { format!("m_{id}") } else { id.to_owned() };
        for id in ["ab", "bc", "ca", "cd", "bd"] {
            prop_assert!((force(&base, id) - force(&moved, &pre(id))).abs() < 1e-6, "{}", id);
        }
        let npre = |id: &str| if rename { format!("n_{id}") } else { id.to_owned() };
        for id in ["C", "D"] {
            let (a, b) = (pos(&base, id), pos(&moved, &npre(id)));
            prop_assert!((a[0] + dx - b[0]).abs() < 1e-6 && (a[1] + dy - b[1]).abs() < 1e-6);
        }
        prop_assert!((base["total_energy_J"].as_f64().unwrap() - moved["total_energy_J"].as_f64().unwrap()).abs() < 1e-6);
    }
}
