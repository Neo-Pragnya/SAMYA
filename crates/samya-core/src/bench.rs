//! SAM-BENCH: a paired comparison of a candidate against a declared simple baseline.
//!
//! The manifest is written and frozen before any outcome is seen: benchmark ID, decision unit, the frozen
//! population of unit IDs, the scenario cut-off, the baseline and candidate, the decision metric and its
//! direction, the missing-data rule, the temporal-leakage policy and the adoption rule. The observations carry,
//! per unit, the baseline outcome, the candidate outcome (or an abstention) and the timestamps of the features the
//! candidate used.
//!
//! The report keeps every unit of the frozen population in its denominators. Abstentions, missing units and
//! units whose candidate outcome was excluded for leakage stay in the population count; coverage is
//! `compared / population`. Per-unit paired improvements give the win, loss and tie counts, the aggregate change
//! and the worst loss. A result where the candidate underperforms the baseline is reported in full, with the
//! verdict to retain the baseline: negative results are part of the artifact, never dropped.
//!
//! Under the `abstain` missing-data rule a unit without a candidate outcome has no decision. An adoption rule that
//! declares no `min_coverage` therefore needs every unit compared: while one abstains or is missing, an implied
//! `min_coverage` check of 1/1 (`declared: false`) is added and fails, so the verdict is to retain the baseline.
//! Under `fall_back_to_baseline` the baseline decides those units (improvement 0) and the declared checks stand.
//!
//! Temporal leakage: a feature observed after its unit's cut-off was not available when the decision had to be
//! made. Under the `reject` policy the whole evaluation is refused (`validation.temporal_leakage`). Under
//! `exclude` the leaked features are listed and the unit's candidate outcome, which used them, is treated as an
//! abstention (kept in the denominator).

use crate::canon::digest;
use crate::decimal::Decimal;
use crate::error::{ErrorCode, Result, SamyaError};
use crate::json::{
    as_array, as_object, check_keys, child, index, opt_str, req_str, required, string_list,
};
use crate::schema;
use crate::time::parse_utc;
use num_integer::Integer;
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, BTreeSet};

/// Manifest envelope.
pub const BENCHMARK_MANIFEST: &str = "samya.benchmark-manifest";
/// Observations envelope.
pub const BENCHMARK_OBSERVATIONS: &str = "samya.benchmark-observations";
/// Report envelope.
pub const BENCHMARK_REPORT: &str = "samya.benchmark-report";
/// Solver identity.
pub const SOLVER: &str = "samya.bench.paired";

/// Direction of the decision metric.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Direction {
    /// A larger value is better.
    HigherIsBetter,
    /// A smaller value is better.
    LowerIsBetter,
}

/// What a missing candidate outcome means for the fallback figure.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MissingRule {
    /// Abstentions count against coverage; no decision is available for the unit.
    Abstain,
    /// Abstentions count against coverage; the declared fallback is the baseline decision (improvement 0).
    FallBackToBaseline,
}

/// Leakage policy.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LeakagePolicy {
    /// Refuse the evaluation.
    Reject,
    /// Exclude leaked features and treat the unit's candidate outcome as an abstention.
    Exclude,
}

/// The adoption rule; every present threshold must be met.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct AdoptionRule {
    /// Minimum aggregate change.
    pub min_aggregate_change: Option<Decimal>,
    /// Minimum fraction of compared units won, as `(numerator, denominator)`.
    pub min_win_fraction: Option<(u64, u64)>,
    /// Largest acceptable single-unit loss (a nonnegative magnitude).
    pub max_unit_loss: Option<Decimal>,
    /// Minimum coverage, as `(numerator, denominator)`.
    pub min_coverage: Option<(u64, u64)>,
}

/// A validated manifest.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Manifest {
    /// Stable ID.
    pub benchmark_id: String,
    /// When the manifest was frozen.
    pub frozen_at: (i64, String),
    /// Decision unit name (incident, release, seed, ...).
    pub decision_unit: String,
    /// Frozen population, sorted.
    pub population: Vec<String>,
    /// Default scenario cut-off.
    pub cutoff: (i64, String),
    /// Baseline identity and description (kept verbatim).
    pub baseline: Value,
    /// Candidate identity and description (kept verbatim).
    pub candidate: Value,
    /// Metric name.
    pub metric: String,
    /// Metric unit.
    pub metric_unit: String,
    /// Metric direction.
    pub direction: Direction,
    /// Missing-data rule.
    pub missing: MissingRule,
    /// Leakage policy.
    pub leakage: LeakagePolicy,
    /// Adoption rule.
    pub adoption: AdoptionRule,
    /// Digest of the manifest document.
    pub sha256: String,
}

fn ts(o: &Map<String, Value>, key: &str, path: &str) -> Result<(i64, String)> {
    let t = req_str(o, key, path)?;
    Ok((parse_utc(t, &child(path, key))?, t.to_owned()))
}

fn fraction(v: &Value, path: &str) -> Result<(u64, u64)> {
    let bad = || {
        SamyaError::new(
            ErrorCode::InvalidNumber,
            path,
            "expected a fraction \"p/q\" with 0 <= p <= q and q > 0",
        )
    };
    let s = v.as_str().ok_or_else(bad)?;
    let (p, q) = s.split_once('/').ok_or_else(bad)?;
    let digits = |x: &str| !x.is_empty() && x.bytes().all(|b| b.is_ascii_digit());
    if !digits(p) || !digits(q) {
        return Err(bad());
    }
    let (p, q): (u64, u64) = (p.parse().map_err(|_| bad())?, q.parse().map_err(|_| bad())?);
    if q == 0 || p > q {
        return Err(bad());
    }
    Ok((p, q))
}

fn reduced(p: u64, q: u64) -> String {
    if q == 0 {
        return "0/0".to_owned();
    }
    let g = p.gcd(&q).max(1);
    format!("{}/{}", p / g, q / g)
}

/// Parse and validate a manifest.
pub fn parse_manifest(doc: &Value) -> Result<Manifest> {
    let path = "/manifest";
    schema::check(doc, BENCHMARK_MANIFEST, path)?;
    let o = as_object(doc, path)?;
    check_keys(
        o,
        &[
            "schema",
            "benchmark_id",
            "frozen_at",
            "decision_unit",
            "population",
            "cutoff",
            "baseline",
            "candidate",
            "metric",
            "missing_data_rule",
            "leakage_policy",
            "adoption_rule",
        ],
        path,
    )?;
    let pp = child(path, "population");
    let mut population = string_list(required(o, "population", path)?, &pp)?;
    if population.is_empty() {
        return Err(SamyaError::new(
            ErrorCode::Domain,
            pp,
            "the frozen population must not be empty",
        ));
    }
    population.sort();
    let side = |key: &str| -> Result<Value> {
        let p = child(path, key);
        let so = as_object(required(o, key, path)?, &p)?;
        check_keys(so, &["id", "description"], &p)?;
        req_str(so, "id", &p)?;
        opt_str(so, "description", &p)?;
        Ok(Value::Object(so.clone()))
    };
    let baseline = side("baseline")?;
    let candidate = side("candidate")?;
    let mp = child(path, "metric");
    let mo = as_object(required(o, "metric", path)?, &mp)?;
    check_keys(mo, &["name", "unit", "direction"], &mp)?;
    let direction = match req_str(mo, "direction", &mp)? {
        "higher_is_better" => Direction::HigherIsBetter,
        "lower_is_better" => Direction::LowerIsBetter,
        other => {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(&mp, "direction"),
                format!("direction must be higher_is_better or lower_is_better, found `{other}`"),
            ))
        }
    };
    let missing = match req_str(o, "missing_data_rule", path)? {
        "abstain" => MissingRule::Abstain,
        "fall_back_to_baseline" => MissingRule::FallBackToBaseline,
        other => {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(path, "missing_data_rule"),
                format!(
                    "missing_data_rule must be abstain or fall_back_to_baseline, found `{other}`"
                ),
            ))
        }
    };
    let leakage = match req_str(o, "leakage_policy", path)? {
        "reject" => LeakagePolicy::Reject,
        "exclude" => LeakagePolicy::Exclude,
        other => {
            return Err(SamyaError::new(
                ErrorCode::Field,
                child(path, "leakage_policy"),
                format!("leakage_policy must be reject or exclude, found `{other}`"),
            ))
        }
    };
    let mut adoption = AdoptionRule::default();
    if let Some(v) = o.get("adoption_rule") {
        let ap = child(path, "adoption_rule");
        let ao = as_object(v, &ap)?;
        check_keys(
            ao,
            &[
                "min_aggregate_change",
                "min_win_fraction",
                "max_unit_loss",
                "min_coverage",
            ],
            &ap,
        )?;
        if let Some(x) = ao.get("min_aggregate_change") {
            adoption.min_aggregate_change =
                Some(Decimal::parse(x, &child(&ap, "min_aggregate_change"))?);
        }
        if let Some(x) = ao.get("min_win_fraction") {
            adoption.min_win_fraction = Some(fraction(x, &child(&ap, "min_win_fraction"))?);
        }
        if let Some(x) = ao.get("max_unit_loss") {
            adoption.max_unit_loss = Some(Decimal::parse_nonneg(x, &child(&ap, "max_unit_loss"))?);
        }
        if let Some(x) = ao.get("min_coverage") {
            adoption.min_coverage = Some(fraction(x, &child(&ap, "min_coverage"))?);
        }
    }
    Ok(Manifest {
        benchmark_id: req_str(o, "benchmark_id", path)?.to_owned(),
        frozen_at: ts(o, "frozen_at", path)?,
        decision_unit: req_str(o, "decision_unit", path)?.to_owned(),
        population,
        cutoff: ts(o, "cutoff", path)?,
        baseline,
        candidate,
        metric: req_str(mo, "name", &mp)?.to_owned(),
        metric_unit: req_str(mo, "unit", &mp)?.to_owned(),
        direction,
        missing,
        leakage,
        adoption,
        sha256: digest(doc),
    })
}

struct Unit {
    id: String,
    cutoff: String,
    baseline: Option<Decimal>,
    candidate: Option<Decimal>,
    reason: Option<String>,
    leaked: Vec<Value>,
}

fn cmp_frac(a: (u64, u64), b: (u64, u64)) -> std::cmp::Ordering {
    (a.0 as u128 * b.1 as u128).cmp(&(b.0 as u128 * a.1 as u128))
}

/// Evaluate observations against a frozen manifest; the unsealed `samya.benchmark-report/1` object.
pub fn evaluate(m: &Manifest, obs: &Value) -> Result<Map<String, Value>> {
    let path = "/observations";
    schema::check(obs, BENCHMARK_OBSERVATIONS, path)?;
    let o = as_object(obs, path)?;
    check_keys(
        o,
        &["schema", "benchmark_id", "evaluated_at", "units"],
        path,
    )?;
    let bid = req_str(o, "benchmark_id", path)?;
    if bid != m.benchmark_id {
        return Err(SamyaError::new(
            ErrorCode::UnknownReference,
            child(path, "benchmark_id"),
            format!(
                "observations are for `{bid}` but the manifest is `{}`",
                m.benchmark_id
            ),
        ));
    }
    if o.contains_key("evaluated_at") {
        let at = ts(o, "evaluated_at", path)?;
        if at.0 < m.frozen_at.0 {
            return Err(SamyaError::new(
                ErrorCode::Domain,
                child(path, "evaluated_at"),
                "the manifest was frozen after the evaluation; freeze it before looking at outcomes",
            ));
        }
    }
    let frozen: BTreeSet<&str> = m.population.iter().map(String::as_str).collect();
    let up = child(path, "units");
    let mut units: BTreeMap<String, Unit> = BTreeMap::new();
    let mut leaks = Vec::new();
    for (i, item) in as_array(required(o, "units", path)?, &up)?
        .iter()
        .enumerate()
    {
        let ip = index(&up, i);
        let uo = as_object(item, &ip)?;
        check_keys(
            uo,
            &[
                "id",
                "cutoff",
                "baseline",
                "candidate",
                "abstain_reason",
                "features",
            ],
            &ip,
        )?;
        let id = req_str(uo, "id", &ip)?.to_owned();
        if !frozen.contains(id.as_str()) {
            return Err(SamyaError::new(
                ErrorCode::Domain,
                child(&ip, "id"),
                format!("`{id}` is not in the frozen population; the population cannot change after freezing"),
            ));
        }
        if units.contains_key(&id) {
            return Err(SamyaError::new(
                ErrorCode::DuplicateId,
                child(&ip, "id"),
                format!("`{id}` is listed twice"),
            ));
        }
        let cutoff = if uo.contains_key("cutoff") {
            ts(uo, "cutoff", &ip)?
        } else {
            m.cutoff.clone()
        };
        let baseline = Decimal::parse(required(uo, "baseline", &ip)?, &child(&ip, "baseline"))?;
        let candidate = match required(uo, "candidate", &ip)? {
            Value::Null => None,
            v => Some(Decimal::parse(v, &child(&ip, "candidate"))?),
        };
        let mut reason = opt_str(uo, "abstain_reason", &ip)?.map(str::to_owned);
        if candidate.is_none() && reason.is_none() {
            reason = Some("abstained".to_owned());
        }
        let mut leaked = Vec::new();
        if let Some(fv) = uo.get("features") {
            let fp = child(&ip, "features");
            for (j, f) in as_array(fv, &fp)?.iter().enumerate() {
                let jp = index(&fp, j);
                let fo = as_object(f, &jp)?;
                check_keys(fo, &["id", "observed_at"], &jp)?;
                let fid = req_str(fo, "id", &jp)?;
                let at = ts(fo, "observed_at", &jp)?;
                if at.0 > cutoff.0 {
                    let entry = json!({
                        "unit": id, "feature": fid, "observed_at": at.1, "cutoff": cutoff.1,
                        "late_by_s": at.0 - cutoff.0,
                    });
                    leaks.push((jp.clone(), entry.clone()));
                    leaked.push(entry);
                }
            }
        }
        units.insert(
            id.clone(),
            Unit {
                id,
                cutoff: cutoff.1,
                baseline: Some(baseline),
                candidate,
                reason,
                leaked,
            },
        );
    }
    if m.leakage == LeakagePolicy::Reject {
        if let Some((p, _)) = leaks.first() {
            return Err(SamyaError::new(
                ErrorCode::TemporalLeakage,
                p.clone(),
                format!(
                    "{} feature(s) were observed after their scenario cut-off; the declared policy rejects the run",
                    leaks.len()
                ),
            )
            .with_details(json!({"leaked": leaks.iter().map(|(_, e)| e.clone()).collect::<Vec<_>>()})));
        }
    }

    let mut rows = Vec::with_capacity(m.population.len());
    let (mut wins, mut losses, mut ties, mut abstained, mut missing) =
        (0u64, 0u64, 0u64, 0u64, 0u64);
    let mut aggregate = Decimal::ZERO;
    let mut worst: Option<Decimal> = None;
    let mut best: Option<Decimal> = None;
    let mut excluded = Vec::new();
    let overflow = || {
        SamyaError::new(
            ErrorCode::InvalidNumber,
            child(path, "units"),
            "outcome sums exceed the exact decimal range",
        )
    };
    for id in &m.population {
        let Some(u) = units.get(id) else {
            missing += 1;
            rows.push(json!({
                "unit": id, "baseline": null, "candidate": null, "improvement": null,
                "outcome": "missing", "reason": "no observation for this unit",
            }));
            continue;
        };
        let mut candidate = u.candidate;
        let mut reason = u.reason.clone();
        if !u.leaked.is_empty() {
            excluded.extend(u.leaked.iter().cloned());
            candidate = None;
            reason = Some(
                "temporal_leakage: candidate used features observed after the cut-off".to_owned(),
            );
        }
        let base = u.baseline.unwrap_or(Decimal::ZERO);
        let Some(c) = candidate else {
            abstained += 1;
            rows.push(json!({
                "unit": u.id, "cutoff": u.cutoff, "baseline": base.to_string(), "candidate": null,
                "improvement": null, "outcome": "abstained", "reason": reason,
            }));
            continue;
        };
        let diff = match m.direction {
            Direction::HigherIsBetter => c.checked_sub(base),
            Direction::LowerIsBetter => base.checked_sub(c),
        }
        .ok_or_else(overflow)?;
        aggregate = aggregate.checked_add(diff).ok_or_else(overflow)?;
        worst = Some(worst.map_or(diff, |w| w.min(diff)));
        best = Some(best.map_or(diff, |b| b.max(diff)));
        let outcome = match diff.cmp(&Decimal::ZERO) {
            std::cmp::Ordering::Greater => {
                wins += 1;
                "win"
            }
            std::cmp::Ordering::Less => {
                losses += 1;
                "loss"
            }
            std::cmp::Ordering::Equal => {
                ties += 1;
                "tie"
            }
        };
        rows.push(json!({
            "unit": u.id, "cutoff": u.cutoff, "baseline": base.to_string(), "candidate": c.to_string(),
            "improvement": diff.to_string(), "outcome": outcome, "reason": null,
        }));
    }
    let population = m.population.len() as u64;
    let compared = wins + losses + ties;
    let worst_loss = worst.filter(|w| w.is_negative());

    // Adoption rule.
    let mut checks = Vec::new();
    if let Some(min) = m.adoption.min_aggregate_change {
        checks.push(json!({
            "rule": "min_aggregate_change", "required": min.to_string(), "observed": aggregate.to_string(),
            "met": compared > 0 && aggregate >= min,
        }));
    }
    if let Some(f) = m.adoption.min_win_fraction {
        checks.push(json!({
            "rule": "min_win_fraction", "required": reduced(f.0, f.1), "observed": format!("{wins}/{compared}"),
            "met": compared > 0 && cmp_frac((wins, compared), f).is_ge(),
        }));
    }
    if let Some(max) = m.adoption.max_unit_loss {
        let loss = worst_loss.map_or(Decimal::ZERO, |w| Decimal::ZERO.checked_sub(w).unwrap_or(w));
        checks.push(json!({
            "rule": "max_unit_loss", "required": max.to_string(), "observed": loss.to_string(),
            "met": compared > 0 && loss <= max,
        }));
    }
    if let Some(f) = m.adoption.min_coverage {
        checks.push(json!({
            "rule": "min_coverage", "required": reduced(f.0, f.1), "observed": format!("{compared}/{population}"),
            "met": cmp_frac((compared, population), f).is_ge(),
        }));
    }
    // Under `abstain` an abstained or missing unit has no decision. Without a declared `min_coverage` the rule asks
    // for a decision on the whole frozen population, so it cannot be met while a unit has none: otherwise an
    // abstention on a losing unit would lift the aggregate and turn the verdict to adopt. Under
    // `fall_back_to_baseline` the baseline decides such a unit (improvement 0) and the declared checks stand.
    if m.missing == MissingRule::Abstain
        && m.adoption.min_coverage.is_none()
        && compared < population
    {
        checks.push(json!({
            "rule": "min_coverage", "required": reduced(1, 1), "observed": format!("{compared}/{population}"),
            "met": false, "declared": false,
        }));
    }
    let all_met = checks.iter().all(|c| c["met"] == true);
    let underperforms = compared > 0 && aggregate.is_negative();
    let verdict = if compared > 0 && all_met && !underperforms {
        "adopt"
    } else {
        "retain_baseline"
    };
    let negatives: Vec<Value> = rows
        .iter()
        .filter(|r| r["outcome"] == "loss")
        .cloned()
        .collect();

    let mut r = Map::new();
    r.insert("schema".into(), json!(schema::tag(BENCHMARK_REPORT)));
    r.insert("status".into(), json!("complete"));
    r.insert("benchmark_id".into(), json!(m.benchmark_id));
    r.insert("decision_unit".into(), json!(m.decision_unit));
    r.insert(
        "metric".into(),
        json!({"name": m.metric, "unit": m.metric_unit, "direction": match m.direction {
            Direction::HigherIsBetter => "higher_is_better",
            Direction::LowerIsBetter => "lower_is_better",
        }}),
    );
    r.insert("baseline".into(), m.baseline.clone());
    r.insert("candidate".into(), m.candidate.clone());
    r.insert(
        "counts".into(),
        json!({
            "population": population, "compared": compared, "wins": wins, "losses": losses, "ties": ties,
            "abstained": abstained, "missing": missing,
        }),
    );
    r.insert(
        "win_rate".into(),
        json!({"wins": wins, "compared": compared, "fraction": reduced(wins, compared)}),
    );
    r.insert(
        "coverage".into(),
        json!({"supported": compared, "population": population, "fraction": reduced(compared, population)}),
    );
    r.insert("aggregate_change".into(), json!(aggregate.to_string()));
    r.insert(
        "aggregate_under_fallback".into(),
        match m.missing {
            MissingRule::FallBackToBaseline => json!(aggregate.to_string()),
            MissingRule::Abstain => Value::Null,
        },
    );
    r.insert(
        "worst_unit_change".into(),
        worst.map_or(Value::Null, Decimal::to_json),
    );
    r.insert(
        "best_unit_change".into(),
        best.map_or(Value::Null, Decimal::to_json),
    );
    r.insert("units".into(), Value::Array(rows));
    r.insert("negative_results".into(), Value::Array(negatives));
    r.insert("excluded_features".into(), Value::Array(excluded));
    r.insert(
        "adoption".into(),
        json!({"checks": checks, "verdict": verdict}),
    );
    r.insert(
        "candidate_underperforms_baseline".into(),
        json!(underperforms),
    );
    r.insert(
        "protocol".into(),
        json!({
            "frozen_at": m.frozen_at.1, "cutoff": m.cutoff.1,
            "missing_data_rule": match m.missing { MissingRule::Abstain => "abstain", MissingRule::FallBackToBaseline => "fall_back_to_baseline" },
            "leakage_policy": match m.leakage { LeakagePolicy::Reject => "reject", LeakagePolicy::Exclude => "exclude" },
        }),
    );
    r.insert(
        "assumptions".into(),
        json!([
            "every unit of the frozen population stays in the denominators, including abstentions and missing units",
            "improvement is candidate minus baseline for higher_is_better metrics and baseline minus candidate otherwise",
            "negative results are retained in the report and in its digest",
        ]),
    );
    r.insert(
        "solver".into(),
        json!({"name": SOLVER, "version": crate::VERSION}),
    );
    let obs_sha = digest(obs);
    r.insert("manifest_sha256".into(), json!(m.sha256));
    r.insert("observations_sha256".into(), json!(obs_sha));
    r.insert(
        "input_sha256".into(),
        json!(digest(
            &json!({"manifest": m.sha256, "observations": obs_sha})
        )),
    );
    Ok(r)
}

/// Validate and evaluate; the sealed report as canonical JSON text.
pub fn evaluate_documents_text(manifest: &Value, observations: &Value) -> Result<String> {
    let m = parse_manifest(manifest)?;
    Ok(crate::canon::seal_text(evaluate(&m, observations)?).0)
}

/// Validate and evaluate; the sealed report as a value.
pub fn evaluate_documents(manifest: &Value, observations: &Value) -> Result<Value> {
    let m = parse_manifest(manifest)?;
    Ok(crate::canon::seal(evaluate(&m, observations)?))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn manifest(ids: &[String], policy: &str) -> Value {
        json!({
            "schema": "samya.benchmark-manifest/1",
            "benchmark_id": "recovery-2026q1",
            "frozen_at": "2026-01-01T00:00:00Z",
            "decision_unit": "incident",
            "population": ids,
            "cutoff": "2026-02-01T00:00:00Z",
            "baseline": {"id": "spare-headroom", "description": "eligible spare headroom, fixed priority"},
            "candidate": {"id": "samya-multi-route"},
            "metric": {"name": "eligible_completions", "unit": "requests", "direction": "higher_is_better"},
            "missing_data_rule": "abstain",
            "leakage_policy": policy,
            "adoption_rule": {"min_aggregate_change": "0", "min_coverage": "1/2"},
        })
    }

    fn ids() -> Vec<String> {
        (1..=10).map(|i| format!("i{i:02}")).collect()
    }

    fn obs(units: Vec<Value>) -> Value {
        json!({"schema": "samya.benchmark-observations/1", "benchmark_id": "recovery-2026q1", "units": units})
    }

    /// SAM-BENCH-AC01 SAM-BENCH-AC04
    #[test]
    fn ac01_nine_wins_aggregate_minus_eleven() {
        let units = ids()
            .iter()
            .enumerate()
            .map(|(k, id)| json!({"id": id, "baseline": 100, "candidate": if k == 9 { 80 } else { 101 }}))
            .collect();
        let r = evaluate_documents(&manifest(&ids(), "reject"), &obs(units)).unwrap();
        assert_eq!(
            r["win_rate"],
            json!({"wins": 9, "compared": 10, "fraction": "9/10"})
        );
        assert_eq!(r["aggregate_change"], "-11");
        assert_eq!(r["adoption"]["verdict"], "retain_baseline");
        assert_eq!(r["negative_results"].as_array().unwrap().len(), 1);
    }

    /// SAM-BENCH-AC02
    #[test]
    fn ac02_coverage_keeps_abstentions() {
        let units = ids()
            .iter()
            .enumerate()
            .map(|(k, id)| json!({"id": id, "baseline": 10, "candidate": if k < 5 { json!(12) } else { Value::Null }}))
            .collect();
        let r = evaluate_documents(&manifest(&ids(), "reject"), &obs(units)).unwrap();
        assert_eq!(
            r["coverage"],
            json!({"supported": 5, "population": 10, "fraction": "1/2"})
        );
        assert_eq!(r["counts"]["abstained"], 5);
        assert_eq!(r["counts"]["population"], 10);
    }

    /// SAM-BENCH-AC03
    #[test]
    fn ac03_leakage_rejected_or_excluded() {
        let units = vec![
            json!({"id": "i01", "baseline": 1, "candidate": 2, "features": [{"id": "queue_depth", "observed_at": "2026-02-01T00:00:01Z"}]}),
            json!({"id": "i02", "baseline": 1, "candidate": 2, "features": [{"id": "queue_depth", "observed_at": "2026-02-01T00:00:00Z"}]}),
        ];
        let e = evaluate_documents(&manifest(&ids(), "reject"), &obs(units.clone())).unwrap_err();
        assert_eq!(e.code, ErrorCode::TemporalLeakage);
        let r = evaluate_documents(&manifest(&ids(), "exclude"), &obs(units)).unwrap();
        assert_eq!(r["excluded_features"][0]["feature"], "queue_depth");
        assert_eq!(r["units"][0]["outcome"], "abstained");
        assert_eq!(r["units"][1]["outcome"], "win");
        assert_eq!(r["counts"]["missing"], 8);
    }

    #[test]
    fn frozen_population_and_order() {
        let e = evaluate_documents(
            &manifest(&ids(), "reject"),
            &obs(vec![json!({"id": "i99", "baseline": 1, "candidate": 1})]),
        )
        .unwrap_err();
        assert_eq!(e.code, ErrorCode::Domain);
        let a: Vec<Value> = ids()
            .iter()
            .map(|id| json!({"id": id, "baseline": 1, "candidate": "1.5"}))
            .collect();
        let mut b = a.clone();
        b.reverse();
        let ra = evaluate_documents(&manifest(&ids(), "reject"), &obs(a)).unwrap();
        let rb = evaluate_documents(&manifest(&ids(), "reject"), &obs(b)).unwrap();
        assert_eq!(ra["units"], rb["units"]);
        assert_eq!(ra["aggregate_change"], "5");
    }
}
