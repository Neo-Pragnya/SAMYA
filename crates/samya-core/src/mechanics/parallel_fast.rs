//! The default exact engine for parallel-member fracture: the same history as [`super::fracture::solve_with`]
//! with [`super::fracture::ExactParallel`], computed without rescanning every member every round, on machine
//! integers when they suffice.
//!
//! # Arithmetic
//!
//! All stiffnesses are brought to one denominator `D_k` and all strengths to one denominator `D_T`, so member `i`
//! has `k_i = K_i / D_k` and `T_i = S_i / D_T` with integers `K_i`, `S_i`. A round's extension `e` is held as
//! `x = P / Q = e · D_T / D_k`, which turns every decision into an integer comparison:
//!
//! - overload (strict): `k_i e > T_i`  ⇔  `K_i P > S_i Q` (inclusive: `>=`);
//! - largest overload: `k_i e - T_i` orders like `K_i P - S_i Q`.
//!
//! Force control gives `P = F_n D_T`, `Q = F_d ΣK`; extension control gives `P = e_n D_T`, `Q = e_d D_k`.
//!
//! The engine is generic over [`Int`]. It runs on checked `i128` first; any overflow abandons that run and the
//! same algorithm reruns on big integers. Reduced fractions are formed only when a number is written.
//!
//! # Algorithm
//!
//! A member is overloaded exactly when its threshold `S_i / K_i` is below `x` (or equal, inclusive). Sorting
//! members once by threshold makes every round's overloaded set a prefix of that order among the members still
//! active, and `x` never decreases (force control: `ΣK` only shrinks; extension control: fixed). So:
//!
//! - `batch` removes the next run of that order each round (a pointer moves forward; nothing is rescanned);
//! - `sequential_largest_overload` keeps the overloaded members in a kinetic tournament tree keyed by
//!   `K_i x - S_i` (largest first, smallest ID on ties). Each node stores the point `x*` where its winner would
//!   lose; advancing `x` only revisits nodes whose `x*` has been passed. Insertions and removals cost
//!   `O(log n)` comparisons.
//!
//! The record is written afterwards, round by round (in parallel with `rayon`), straight into canonical JSON
//! and digested once. Tests compare every byte against the reference engine.

use super::fracture::{
    Control, FractureScenario, FractureState, OverloadRule, ParallelModel, Protocol, Record,
};
use crate::canon::{self, Canon};
use crate::canon::{Digest, Sha256};
use crate::exact::{self, Exact};
use crate::schema;
use num_bigint::BigInt;
use num_integer::Integer;
use num_traits::{One, Signed, ToPrimitive, Zero};
use rayon::prelude::*;
use serde_json::{json, Map, Value};

/// Integer arithmetic the engine needs. `i128` reports overflow as `None`; `BigInt` never does.
pub trait Int: Clone + Ord + std::fmt::Debug + Send + Sync {
    /// From a big integer, if it fits.
    fn from_big(b: &BigInt) -> Option<Self>;
    /// To a big integer.
    fn to_big(&self) -> BigInt;
    /// 0
    fn zero() -> Self;
    /// Checked addition.
    fn add(&self, o: &Self) -> Option<Self>;
    /// Checked subtraction.
    fn sub(&self, o: &Self) -> Option<Self>;
    /// Checked multiplication.
    fn mul(&self, o: &Self) -> Option<Self>;
    /// Greatest common divisor of two nonnegative values.
    fn gcd(&self, o: &Self) -> Self;
    /// Exact division.
    fn div(&self, o: &Self) -> Self;
    /// Is zero.
    fn is_zero(&self) -> bool;
    /// Is one.
    fn is_one(&self) -> bool;
    /// Append the decimal form of a nonnegative value.
    fn write(&self, out: &mut Vec<u8>);
}

impl Int for i128 {
    fn from_big(b: &BigInt) -> Option<Self> {
        b.to_i128()
    }
    fn to_big(&self) -> BigInt {
        BigInt::from(*self)
    }
    fn zero() -> Self {
        0
    }
    fn add(&self, o: &Self) -> Option<Self> {
        self.checked_add(*o)
    }
    fn sub(&self, o: &Self) -> Option<Self> {
        self.checked_sub(*o)
    }
    fn mul(&self, o: &Self) -> Option<Self> {
        self.checked_mul(*o)
    }
    fn gcd(&self, o: &Self) -> Self {
        let (mut a, mut b) = (self.unsigned_abs(), o.unsigned_abs());
        if a == 0 {
            return b as i128;
        }
        if b == 0 {
            return a as i128;
        }
        if let (Ok(x), Ok(y)) = (u64::try_from(a), u64::try_from(b)) {
            return gcd64(x, y) as i128;
        }
        let shift = (a | b).trailing_zeros();
        a >>= a.trailing_zeros();
        loop {
            b >>= b.trailing_zeros();
            if a > b {
                std::mem::swap(&mut a, &mut b);
            }
            b -= a;
            if b == 0 {
                return (a << shift) as i128;
            }
        }
    }
    fn div(&self, o: &Self) -> Self {
        self / o
    }
    fn is_zero(&self) -> bool {
        *self == 0
    }
    fn is_one(&self) -> bool {
        *self == 1
    }
    fn write(&self, out: &mut Vec<u8>) {
        canon::write_u128(out, self.unsigned_abs());
    }
}

fn gcd64(mut a: u64, mut b: u64) -> u64 {
    let shift = (a | b).trailing_zeros();
    a >>= a.trailing_zeros();
    loop {
        b >>= b.trailing_zeros();
        if a > b {
            std::mem::swap(&mut a, &mut b);
        }
        b -= a;
        if b == 0 {
            return a << shift;
        }
    }
}

impl Int for BigInt {
    fn from_big(b: &BigInt) -> Option<Self> {
        Some(b.clone())
    }
    fn to_big(&self) -> BigInt {
        self.clone()
    }
    fn zero() -> Self {
        Zero::zero()
    }
    fn add(&self, o: &Self) -> Option<Self> {
        Some(self + o)
    }
    fn sub(&self, o: &Self) -> Option<Self> {
        Some(self - o)
    }
    fn mul(&self, o: &Self) -> Option<Self> {
        Some(self * o)
    }
    fn gcd(&self, o: &Self) -> Self {
        Integer::gcd(self, o)
    }
    fn div(&self, o: &Self) -> Self {
        self / o
    }
    fn is_zero(&self) -> bool {
        Zero::is_zero(self)
    }
    fn is_one(&self) -> bool {
        One::is_one(self)
    }
    fn write(&self, out: &mut Vec<u8>) {
        out.extend_from_slice(self.abs().to_string().as_bytes());
    }
}

/// Append `num/den` reduced (`den > 0`, `num >= 0`), in the reduced-fraction text form.
fn write_ratio<N: Int>(out: &mut Vec<u8>, num: &N, den: &N) {
    let g = num.gcd(den);
    let (n, d) = if g.is_one() || g.is_zero() {
        (num.clone(), den.clone())
    } else {
        (num.div(&g), den.div(&g))
    };
    if n.is_zero() {
        out.push(b'0');
        return;
    }
    n.write(out);
    if !d.is_one() {
        out.push(b'/');
        d.write(out);
    }
}

fn quoted_ratio<N: Int>(num: &N, den: &N) -> Vec<u8> {
    let mut out = Vec::with_capacity(24);
    out.push(b'"');
    write_ratio(&mut out, num, den);
    out.push(b'"');
    out
}

fn reduce<N: Int>(num: &N, den: &N) -> (N, N) {
    let g = num.gcd(den);
    if g.is_zero() || g.is_one() {
        (num.clone(), den.clone())
    } else {
        (num.div(&g), den.div(&g))
    }
}

fn lcm<N: Int>(a: &N, b: &N) -> Option<N> {
    let g = a.gcd(b);
    a.div(&g).mul(b)
}

/// The model in scaled integers.
struct Scaled<N> {
    k: Vec<N>,
    s: Vec<N>,
    dk: N,
    dt: N,
    /// Control value numerator and denominator.
    vn: N,
    vd: N,
}

fn scale<N: Int>(model: &ParallelModel, control: &Control) -> Option<Scaled<N>> {
    let mut dk = N::from_big(&BigInt::one())?;
    let mut dt = dk.clone();
    for m in &model.members {
        if !One::is_one(m.stiffness.denom()) {
            dk = lcm(&dk, &N::from_big(m.stiffness.denom())?)?;
        }
        if !One::is_one(m.strength.denom()) {
            dt = lcm(&dt, &N::from_big(m.strength.denom())?)?;
        }
    }
    let mut k = Vec::with_capacity(model.members.len());
    let mut s = Vec::with_capacity(model.members.len());
    for m in &model.members {
        let kn = N::from_big(m.stiffness.numer())?;
        k.push(if dk.is_one() {
            kn
        } else {
            kn.mul(&dk.div(&N::from_big(m.stiffness.denom())?))?
        });
        let sn = N::from_big(m.strength.numer())?;
        s.push(if dt.is_one() {
            sn
        } else {
            sn.mul(&dt.div(&N::from_big(m.strength.denom())?))?
        });
    }
    let v = match control {
        Control::Force(f) => f,
        Control::Extension(e) => e,
    };
    Some(Scaled {
        k,
        s,
        dk,
        dt,
        vn: N::from_big(v.numer())?,
        vd: N::from_big(v.denom())?,
    })
}

const NEVER: u32 = u32::MAX;

/// One solved round.
struct RoundInfo<N> {
    p: N,
    q: N,
    sum_k: N,
    removed: Vec<u32>,
    overloaded: u32,
}

/// The computed history, before any text is written.
struct History<N> {
    rounds: Vec<RoundInfo<N>>,
    /// Round (0-based) in which each member was removed, or `NEVER`.
    removed_at: Vec<u32>,
    /// Round (0-based) from which each member was overloaded, or `NEVER`.
    over_from: Vec<u32>,
    state: FractureState,
    solves: u64,
    budget_stop: bool,
    /// Set when a digit budget stopped the big-integer run before its first solve.
    digit_stop: Option<DigitStop>,
}

/// A kinetic event: recompute the node once `x > a/b` (strict) or `x >= a/b` (not strict). `b > 0`.
#[derive(Clone, Debug)]
struct Event<N> {
    a: N,
    b: N,
    strict: bool,
}

/// `Some(true)` when `e` fires no later than `f`.
fn earlier<N: Int>(e: &Event<N>, f: &Event<N>) -> Option<bool> {
    let l = e.a.mul(&f.b)?;
    let r = f.a.mul(&e.b)?;
    Some(match l.cmp(&r) {
        std::cmp::Ordering::Less => true,
        std::cmp::Ordering::Greater => false,
        std::cmp::Ordering::Equal => !e.strict || f.strict,
    })
}

fn due<N: Int>(e: &Event<N>, p: &N, q: &N) -> Option<bool> {
    let l = e.a.mul(q)?;
    let r = p.mul(&e.b)?;
    Some(match l.cmp(&r) {
        std::cmp::Ordering::Less => true,
        std::cmp::Ordering::Equal => !e.strict,
        std::cmp::Ordering::Greater => false,
    })
}

fn min_event<N: Int>(a: Option<Event<N>>, b: Option<&Event<N>>) -> Option<Option<Event<N>>> {
    Some(match (a, b) {
        (None, None) => None,
        (Some(x), None) => Some(x),
        (None, Some(y)) => Some(y.clone()),
        (Some(x), Some(y)) => {
            if earlier(&x, y)? {
                Some(x)
            } else {
                Some(y.clone())
            }
        }
    })
}

/// Kinetic tournament over member indices: the root holds the member with the largest `K_i x - S_i` among the
/// inserted ones (smallest index on ties) for the current `x = P/Q`.
struct Tournament<'a, N> {
    size: usize,
    win: Vec<u32>,
    ev: Vec<Option<Event<N>>>,
    k: &'a [N],
    s: &'a [N],
    p: N,
    q: N,
}

impl<'a, N: Int> Tournament<'a, N> {
    fn new(n: usize, k: &'a [N], s: &'a [N]) -> Self {
        let size = n.next_power_of_two().max(1);
        Tournament {
            size,
            win: vec![NEVER; 2 * size],
            ev: vec![None; 2 * size],
            k,
            s,
            p: N::zero(),
            q: N::zero(),
        }
    }

    /// Recompute node `v` from its children at the current `x`.
    fn pull(&mut self, v: usize) -> Option<()> {
        let (l, r) = (2 * v, 2 * v + 1);
        let (wl, wr) = (self.win[l], self.win[r]);
        let mut own: Option<Event<N>> = None;
        let winner = if wl == NEVER {
            wr
        } else if wr == NEVER {
            wl
        } else {
            let (i, j) = (wl as usize, wr as usize);
            let d = self.k[i]
                .sub(&self.k[j])?
                .mul(&self.p)?
                .sub(&self.s[i].sub(&self.s[j])?.mul(&self.q)?)?;
            let (w, lo) = match d.cmp(&N::zero()) {
                std::cmp::Ordering::Greater => (i, j),
                std::cmp::Ordering::Less => (j, i),
                std::cmp::Ordering::Equal => (i.min(j), i.max(j)),
            };
            if self.k[lo] > self.k[w] {
                own = Some(Event {
                    a: self.s[lo].sub(&self.s[w])?,
                    b: self.k[lo].sub(&self.k[w])?,
                    strict: w < lo,
                });
            }
            w as u32
        };
        self.win[v] = winner;
        let m = min_event(own, self.ev[l].as_ref())?;
        self.ev[v] = min_event(m, self.ev[r].as_ref())?;
        Some(())
    }

    fn refresh(&mut self, v: usize) -> Option<()> {
        if v >= self.size {
            return Some(());
        }
        let fire = match &self.ev[v] {
            None => false,
            Some(e) => due(e, &self.p, &self.q)?,
        };
        if !fire {
            return Some(());
        }
        self.refresh(2 * v)?;
        self.refresh(2 * v + 1)?;
        self.pull(v)
    }

    /// Move to `x = p/q` (never smaller than before).
    fn advance(&mut self, p: N, q: N) -> Option<()> {
        self.p = p;
        self.q = q;
        self.refresh(1)
    }

    fn set(&mut self, i: usize, present: bool) -> Option<()> {
        let mut v = self.size + i;
        self.win[v] = if present { i as u32 } else { NEVER };
        while v > 1 {
            v /= 2;
            self.pull(v)?;
        }
        Some(())
    }

    fn top(&self) -> Option<usize> {
        let w = self.win[1];
        (w != NEVER).then_some(w as usize)
    }
}

fn run<N: Int>(sc: &Scaled<N>, scenario: &FractureScenario) -> Option<History<N>> {
    let n = sc.k.len();
    let force = matches!(scenario.control, Control::Force(_));
    let inclusive = scenario.overload_rule == OverloadRule::Inclusive;
    // Threshold order S_i / K_i ascending; ties by index (any tie order gives the same prefixes).
    // Every value is positive, so if the largest S times the largest K fits, every product in the sort fits and
    // the comparator below never sees an overflow (an inconsistent comparator would break the sort).
    let max_k = sc.k.iter().max()?;
    let max_s = sc.s.iter().max()?;
    max_s.mul(max_k)?;
    let product = |a: &N, b: &N| a.mul(b).unwrap_or_else(N::zero);
    let mut order: Vec<u32> = (0..n as u32).collect();
    order.sort_unstable_by(|&a, &b| {
        let (a, b) = (a as usize, b as usize);
        product(&sc.s[a], &sc.k[b])
            .cmp(&product(&sc.s[b], &sc.k[a]))
            .then(a.cmp(&b))
    });
    let mut sum_k = N::zero();
    for k in &sc.k {
        sum_k = sum_k.add(k)?;
    }
    let p = sc.vn.mul(&sc.dt)?;
    let mut alive = n;
    let mut removed_at = vec![NEVER; n];
    let mut over_from = vec![NEVER; n];
    let mut rounds: Vec<RoundInfo<N>> = Vec::new();
    let mut ptr = 0usize;
    let mut solves = 0u64;
    let mut tour = (scenario.protocol == Protocol::SequentialLargestOverload)
        .then(|| Tournament::new(n, &sc.k, &sc.s));
    let mut budget_stop = false;
    let mut pool = 0u32;
    let state = loop {
        if alive == 0 {
            break FractureState::NoLoadPath;
        }
        if scenario
            .max_equilibrium_solves
            .is_some_and(|limit| solves >= limit)
        {
            budget_stop = true;
            break FractureState::ResourceLimited;
        }
        solves += 1;
        let r = rounds.len() as u32;
        let q = if force {
            sc.vd.mul(&sum_k)?
        } else {
            sc.vd.mul(&sc.dk)?
        };
        let mut newly: Vec<u32> = Vec::new();
        while ptr < n {
            let i = order[ptr] as usize;
            let lhs = sc.k[i].mul(&p)?;
            let rhs = sc.s[i].mul(&q)?;
            let over = if inclusive { lhs >= rhs } else { lhs > rhs };
            if !over {
                break;
            }
            if removed_at[i] == NEVER {
                over_from[i] = r;
                newly.push(i as u32);
            }
            ptr += 1;
        }
        let (removed, overloaded) = match tour.as_mut() {
            None => {
                // Batch: the overloaded set is exactly the members that just crossed (all earlier ones are gone).
                newly.sort_unstable();
                let count = newly.len() as u32;
                (newly, count)
            }
            Some(t) => {
                t.advance(p.clone(), q.clone())?;
                for &i in &newly {
                    t.set(i as usize, true)?;
                }
                // Overloaded = inserted and not yet removed.
                pool += newly.len() as u32;
                (t.top().map(|i| vec![i as u32]).unwrap_or_default(), pool)
            }
        };
        let done = removed.is_empty();
        let round_sum = sum_k.clone();
        if tour.is_some() {
            pool -= removed.len() as u32;
        }
        for &i in &removed {
            removed_at[i as usize] = r;
            sum_k = sum_k.sub(&sc.k[i as usize])?;
            if let Some(t) = tour.as_mut() {
                t.set(i as usize, false)?;
            }
        }
        alive -= removed.len();
        rounds.push(RoundInfo {
            p: p.clone(),
            q,
            // Σk of the round's active set (before its removals).
            sum_k: round_sum,
            removed,
            overloaded,
        });
        if done {
            break FractureState::Equilibrium;
        }
    };
    Some(History {
        rounds,
        removed_at,
        over_from,
        state,
        solves,
        budget_stop,
        digit_stop: None,
    })
}

/// A sealed fracture result as canonical JSON pieces.
pub struct Rendered {
    /// `{` and every key before `result_sha256`, ending after the `removed_batches` value.
    pub pre: Vec<u8>,
    /// One canonical round object per round.
    pub rounds: Vec<Vec<u8>>,
    /// Every key after `rounds`, ending with `}`.
    pub post: Vec<u8>,
    /// `result_sha256`.
    pub sha256: String,
}

impl Rendered {
    /// The sealed result as one canonical document.
    pub fn document(&self) -> Vec<u8> {
        let size = self.pre.len()
            + self.post.len()
            + self.rounds.iter().map(|r| r.len() + 1).sum::<usize>()
            + 120;
        let mut out = Vec::with_capacity(size);
        out.extend_from_slice(&self.pre);
        out.extend_from_slice(b",\"result_sha256\":\"");
        out.extend_from_slice(self.sha256.as_bytes());
        out.extend_from_slice(b"\",\"rounds\":[");
        for (i, r) in self.rounds.iter().enumerate() {
            if i > 0 {
                out.push(b',');
            }
            out.extend_from_slice(r);
        }
        out.extend_from_slice(b"],");
        out.extend_from_slice(&self.post);
        out
    }

    /// The sealed result without its `rounds` member (the rounds travel separately).
    pub fn head(&self) -> Vec<u8> {
        let mut out = Vec::with_capacity(self.pre.len() + self.post.len() + 90);
        out.extend_from_slice(&self.pre);
        out.extend_from_slice(b",\"result_sha256\":\"");
        out.extend_from_slice(self.sha256.as_bytes());
        out.extend_from_slice(b"\",");
        out.extend_from_slice(&self.post);
        out
    }
}

struct Strings {
    ids: Vec<Vec<u8>>,
    strengths: Vec<Vec<u8>>,
}

fn ids_array(out: &mut Vec<u8>, ids: &[Vec<u8>], members: impl Iterator<Item = usize>) {
    out.push(b'[');
    let mut first = true;
    for i in members {
        if !first {
            out.push(b',');
        }
        first = false;
        out.extend_from_slice(&ids[i]);
    }
    out.push(b']');
}

fn render_round<N: Int>(
    r: usize,
    info: &RoundInfo<N>,
    h: &History<N>,
    sc: &Scaled<N>,
    st: &Strings,
    record: Record,
) -> Option<Vec<u8>> {
    let n = sc.k.len();
    let r32 = r as u32;
    let active = |i: usize| h.removed_at[i] >= r32;
    let over = |i: usize| active(i) && h.over_from[i] <= r32;
    let qd = info.q.mul(&sc.dt)?;
    let (a, b) = reduce(&info.p, &qd);
    let ext = quoted_ratio(&info.p.mul(&sc.dk)?, &qd);
    let reaction = quoted_ratio(&info.sum_k.mul(&a)?, &b);
    let row = |out: &mut Vec<u8>, i: usize, flag: bool| -> Option<()> {
        out.extend_from_slice(b"{\"force_N\":\"");
        let k = &sc.k[i];
        if b.is_one() {
            k.mul(&a)?.write(out);
        } else {
            let g = k.gcd(&b);
            let num = k.div(&g).mul(&a)?;
            if num.is_zero() {
                out.push(b'0');
            } else {
                num.write(out);
                let d = b.div(&g);
                if !d.is_one() {
                    out.push(b'/');
                    d.write(out);
                }
            }
        }
        out.extend_from_slice(b"\",\"id\":");
        out.extend_from_slice(&st.ids[i]);
        out.extend_from_slice(if flag {
            b",\"overloaded\":true,\"strength_N\":"
        } else {
            b",\"overloaded\":false,\"strength_N\":"
        });
        out.extend_from_slice(&st.strengths[i]);
        out.push(b'}');
        Some(())
    };
    let rows_hint = match record {
        Record::Full => n,
        Record::Summary => info.overloaded as usize,
        Record::Events => info.removed.len(),
    };
    let mut out =
        Vec::with_capacity(64 + rows_hint * 64 + if record == Record::Events { 0 } else { n * 10 });
    out.push(b'{');
    if record != Record::Events {
        out.extend_from_slice(b"\"active\":");
        ids_array(&mut out, &st.ids, (0..n).filter(|&i| active(i)));
        out.push(b',');
    }
    out.extend_from_slice(b"\"extension_m\":");
    out.extend_from_slice(&ext);
    out.extend_from_slice(b",\"members\":[");
    let mut first = true;
    let mut emit = |out: &mut Vec<u8>, i: usize, flag: bool| -> Option<()> {
        if !first {
            out.push(b',');
        }
        first = false;
        row(out, i, flag)
    };
    match record {
        Record::Full => {
            for i in (0..n).filter(|&i| active(i)) {
                emit(&mut out, i, over(i))?;
            }
        }
        Record::Summary => {
            for i in (0..n).filter(|&i| over(i)) {
                emit(&mut out, i, true)?;
            }
        }
        Record::Events => {
            for &i in &info.removed {
                emit(&mut out, i as usize, true)?;
            }
        }
    }
    out.push(b']');
    if record == Record::Events {
        out.extend_from_slice(b",\"overloaded_count\":");
        canon::write_u64(&mut out, u64::from(info.overloaded));
    }
    out.extend_from_slice(b",\"reaction_N\":");
    out.extend_from_slice(&reaction);
    out.extend_from_slice(b",\"removed\":");
    ids_array(&mut out, &st.ids, info.removed.iter().map(|&i| i as usize));
    out.extend_from_slice(b",\"round\":");
    canon::write_u64(&mut out, r as u64 + 1);
    out.push(b'}');
    Some(out)
}

fn strip_quotes(v: &[u8]) -> &[u8] {
    &v[1..v.len() - 1]
}

fn render<N: Int>(
    model: &ParallelModel,
    scenario: &FractureScenario,
    sc: &Scaled<N>,
    h: &History<N>,
) -> Option<Rendered> {
    let n = sc.k.len();
    let st = Strings {
        ids: model
            .members
            .par_iter()
            .map(|m| {
                let mut v = Vec::with_capacity(m.id.len() + 2);
                canon::write_str(&mut v, &m.id);
                v
            })
            .collect(),
        strengths: sc.s.par_iter().map(|s| quoted_ratio(s, &sc.dt)).collect(),
    };
    let rounds: Vec<Vec<u8>> = h
        .rounds
        .par_iter()
        .enumerate()
        .map(|(r, info)| render_round(r, info, h, sc, &st, scenario.record))
        .collect::<Option<Vec<_>>>()?;

    // Final numbers.
    let last = h.rounds.last();
    let (reaction, extension): (Option<Vec<u8>>, Option<Vec<u8>>) = match h.state {
        FractureState::Equilibrium => {
            let info = last?;
            let qd = info.q.mul(&sc.dt)?;
            (
                Some(quoted_ratio(&info.sum_k.mul(&info.p)?, &qd)),
                Some(quoted_ratio(&info.p.mul(&sc.dk)?, &qd)),
            )
        }
        FractureState::NoLoadPath => (Some(b"\"0\"".to_vec()), None),
        FractureState::ResourceLimited => (None, None),
    };
    let alive_ids = || (0..n).filter(|&i| h.removed_at[i] == NEVER);

    let mut c = Canon::with_capacity(4096 + n * 12);
    c.begin_object();
    c.key("arithmetic");
    c.raw(br#"{"kind":"exact_rational","tolerance":null}"#);
    c.key("assumptions");
    c.raw(br#"["quasi-static: no mass, damping or recoil dynamics","parallel members share one rigid load plate and one fixed support; equal rest lengths, no slack","linear elastic cables with brittle rupture"]"#);
    let (applied, mode, unit) = match &scenario.control {
        Control::Force(f) => (f, "force", "N"),
        Control::Extension(e) => (e, "extension", "m"),
    };
    let applied_text = exact::format(applied);
    c.key("control");
    c.value(&json!({"mode": mode, "unit": unit, "value": applied_text}));
    // diagnostics: keys in byte order.
    c.key("diagnostics");
    c.begin_object();
    c.key("backend");
    c.string("exact-parallel");
    if let Some(d) = &h.digit_stop {
        c.key("digit_budget");
        c.value(&d.to_json());
    }
    c.key("equilibrium_solves");
    c.uint(h.solves);
    c.key("max_equilibrium_solves");
    match scenario.max_equilibrium_solves {
        Some(v) => c.uint(v),
        None => c.null(),
    }
    if h.budget_stop || h.digit_stop.is_some() {
        c.key("pending_active");
        let mut v = Vec::with_capacity(n * 10);
        ids_array(&mut v, &st.ids, alive_ids());
        c.raw(&v);
        c.key("reason");
        c.string(if h.budget_stop {
            "equilibrium solve budget exhausted before equilibrium was established for the active set"
        } else {
            "exact digit budget exceeded before the first equilibrium solve"
        });
    }
    c.end_object();
    c.key("extension_m");
    match &extension {
        Some(e) => c.raw(e),
        None => c.null(),
    }
    let input_sha256 = canon::digest(&json!({"model": model.sha256, "scenario": scenario.sha256}));
    c.key("input_sha256");
    c.string(&input_sha256);
    // ledger
    c.key("ledger");
    match &scenario.control {
        Control::Force(f) => {
            let carried: Option<Exact> = reaction.as_ref().map(|r| {
                // Parse our own reduced-fraction text back to an exact value (small, once).
                let text = std::str::from_utf8(strip_quotes(r)).unwrap_or("0");
                exact::parse_text(text, "").unwrap_or_else(|_| Exact::zero())
            });
            let target = {
                let mut v = b"\"".to_vec();
                v.extend_from_slice(applied_text.as_bytes());
                v.push(b'"');
                v
            };
            let mut conserve = true;
            for info in &h.rounds {
                // An overflow here must abandon the machine-integer run, not read as "not conserved".
                let qd = info.q.mul(&sc.dt)?;
                let num = info.sum_k.mul(&info.p)?;
                conserve &= quoted_ratio(&num, &qd) == target;
            }
            let mut m = Map::new();
            m.insert("applied_N".into(), json!(applied_text));
            m.insert(
                "carried_N".into(),
                json!(carried.as_ref().map(exact::format)),
            );
            m.insert("mode".into(), json!("force"));
            m.insert("rounds_conserve_load".into(), json!(conserve));
            m.insert(
                "unmet_N".into(),
                json!(carried.as_ref().map(|c| exact::format(&(f - c)))),
            );
            c.value(&Value::Object(m));
        }
        Control::Extension(e) => {
            let initial = match h.rounds.first() {
                Some(info) => {
                    let qd = info.q.mul(&sc.dt)?;
                    let (a, b) = reduce(&info.p, &qd);
                    Some(quoted_ratio(&info.sum_k.mul(&a)?, &b))
                }
                None => None,
            };
            c.begin_object();
            c.key("final_reaction_N");
            match &reaction {
                Some(r) => c.raw(r),
                None => c.null(),
            }
            c.key("initial_reaction_N");
            match &initial {
                Some(r) => c.raw(r),
                None => c.null(),
            }
            c.key("mode");
            c.string("extension");
            c.key("prescribed_extension_m");
            c.string(&exact::format(e));
            c.end_object();
        }
    }
    c.key("model_id");
    c.string(&model.model_id);
    c.key("model_sha256");
    c.string(&model.sha256);
    c.key("overload_rule");
    c.string(scenario.overload_rule.as_str());
    c.key("protocol");
    c.string(scenario.protocol.as_str());
    c.key("reaction_N");
    match &reaction {
        Some(r) => c.raw(r),
        None => c.null(),
    }
    c.key("record");
    c.string(scenario.record.as_str());
    c.key("removed_batches");
    c.begin_array();
    for info in &h.rounds {
        if !info.removed.is_empty() {
            let mut v = Vec::with_capacity(info.removed.len() * 10);
            ids_array(&mut v, &st.ids, info.removed.iter().map(|&i| i as usize));
            c.raw(&v);
        }
    }
    c.end_array();
    let pre = std::mem::take(&mut c.buf);

    let mut t = Canon::with_capacity(1024 + n * 10);
    t.begin_object();
    t.key("scenario_id");
    t.string(&scenario.scenario_id);
    t.key("scenario_sha256");
    t.string(&scenario.sha256);
    t.key("schema");
    t.string(&schema::tag(schema::FRACTURE_RESULT));
    t.key("solver");
    t.value(&json!({"name": "samya.fracture.parallel", "version": crate::VERSION}));
    t.key("state");
    t.string(h.state.as_str());
    t.key("surviving");
    if h.state == FractureState::ResourceLimited {
        t.null();
    } else {
        let mut v = Vec::with_capacity(n * 10);
        ids_array(&mut v, &st.ids, alive_ids());
        t.raw(&v);
    }
    t.key("units");
    t.raw(br#"{"force":"N","length":"m","stiffness":"N/m"}"#);
    t.end_object();
    // Drop the writer's own opening brace: `post` continues the result object.
    let post = t.buf[1..].to_vec();

    let mut hasher = Sha256::new();
    hasher.update(&pre);
    hasher.update(b",\"rounds\":[");
    for (i, r) in rounds.iter().enumerate() {
        if i > 0 {
            hasher.update(b",");
        }
        hasher.update(r);
    }
    hasher.update(b"],");
    hasher.update(&post);
    let sha256 = canon::hex(&hasher.finalize());
    Some(Rendered {
        pre,
        rounds,
        post,
        sha256,
    })
}

fn solve_n<N: Int>(model: &ParallelModel, scenario: &FractureScenario) -> Option<Rendered> {
    let sc = scale::<N>(model, &scenario.control)?;
    let h = run(&sc, scenario)?;
    render(model, scenario, &sc, &h)
}

/// Which integer width carried a solve (reported by benchmarks and tests).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Width {
    /// Every intermediate fit in checked `i128`.
    Machine,
    /// An intermediate overflowed `i128`; the run was repeated on big integers.
    Big,
}

/// A digit budget that stopped the big-integer run, with what was reached.
#[derive(Debug, Clone, PartialEq, Eq)]
struct DigitStop {
    /// The budget that was exceeded: `max_denominator_digits` or `max_scaled_digits`.
    limit: &'static str,
    max_denominator_digits: u64,
    max_scaled_digits: u64,
    /// Decimal digits of the common stiffness and strength denominators, or of the partial denominator at
    /// the point where it passed `max_denominator_digits` (then a lower bound).
    stiffness_digits: u64,
    strength_digits: u64,
    /// `members × (stiffness_digits + strength_digits)`, when both denominators were within their budget.
    scaled_digits: Option<u64>,
}

impl DigitStop {
    fn to_json(&self) -> Value {
        json!({
            "limit": self.limit,
            "max_denominator_digits": self.max_denominator_digits,
            "max_scaled_digits": self.max_scaled_digits,
            "reached": {
                "denominator_digits": {"stiffness": self.stiffness_digits, "strength": self.strength_digits},
                "scaled_digits": self.scaled_digits,
            },
        })
    }
}

/// Exact number of decimal digits of a positive integer (1 for zero).
fn decimal_digits(x: &BigInt) -> u64 {
    let bits = x.bits();
    if bits <= 1 {
        return 1;
    }
    // 2^(bits-1) <= x < 2^bits, so the digit count is floor((bits-1) log10 2) + 1 or one more. Start a
    // little low (float rounding) and step up while x reaches the next power of ten.
    let mut d = (((bits - 1) as f64 * std::f64::consts::LOG10_2) - 1e-6)
        .floor()
        .max(0.0) as u64
        + 1;
    while x.magnitude() >= &num_bigint::BigUint::from(10u32).pow(d as u32) {
        d += 1;
    }
    d
}

/// Whether `x` has more than `limit` decimal digits; decided from its bit length unless that is too close.
fn more_digits_than(x: &BigInt, limit: u64) -> bool {
    let bits = x.bits().max(1);
    // digits(x) <= floor(bits log10 2) + 1 and >= floor((bits-1) log10 2) + 1.
    let high = (bits as f64 * std::f64::consts::LOG10_2).floor() as u64 + 2;
    let low = ((bits - 1) as f64 * std::f64::consts::LOG10_2).floor() as u64;
    if high <= limit {
        false
    } else if low > limit {
        true
    } else {
        decimal_digits(x) > limit
    }
}

/// Least common multiple of the denominators of `values`, stopping as soon as it has more than `limit`
/// digits. Returns the multiple (or the partial one) and whether the limit was passed.
fn bounded_lcm<'a>(values: impl Iterator<Item = &'a BigInt>, limit: u64) -> (BigInt, bool) {
    let mut d = BigInt::one();
    for den in values {
        if One::is_one(den) {
            continue;
        }
        d = d.lcm(den);
        if more_digits_than(&d, limit) {
            return (d, true);
        }
    }
    (d, false)
}

/// The digit budgets of the big-integer run: `None` when the run may go ahead.
///
/// The machine-integer run is never budgeted: its numbers fit 128 bits, so its cost per member is bounded. On
/// big integers, every member's stiffness and strength are scaled to the common denominators, which grow with
/// the number of members times the digits per member; the budgets bound both before any of that work.
fn digit_budget(model: &ParallelModel, scenario: &FractureScenario) -> Option<DigitStop> {
    use super::fracture::{DEFAULT_MAX_DENOMINATOR_DIGITS, DEFAULT_MAX_SCALED_DIGITS};
    let max_den = scenario
        .max_denominator_digits
        .unwrap_or(DEFAULT_MAX_DENOMINATOR_DIGITS);
    let max_scaled = scenario
        .max_scaled_digits
        .unwrap_or(DEFAULT_MAX_SCALED_DIGITS);
    let (dk, k_over) = bounded_lcm(model.members.iter().map(|m| m.stiffness.denom()), max_den);
    let (dt, t_over) = bounded_lcm(model.members.iter().map(|m| m.strength.denom()), max_den);
    let (k_digits, t_digits) = (decimal_digits(&dk), decimal_digits(&dt));
    let stop = |limit, scaled| DigitStop {
        limit,
        max_denominator_digits: max_den,
        max_scaled_digits: max_scaled,
        stiffness_digits: k_digits,
        strength_digits: t_digits,
        scaled_digits: scaled,
    };
    if k_over || t_over {
        return Some(stop("max_denominator_digits", None));
    }
    let scaled = (model.members.len() as u64).saturating_mul(k_digits + t_digits);
    (scaled > max_scaled).then(|| stop("max_scaled_digits", Some(scaled)))
}

/// The `resource_limited` result of a run stopped by a digit budget: no round was solved.
fn render_digit_stop(
    model: &ParallelModel,
    scenario: &FractureScenario,
    stop: DigitStop,
) -> Option<Rendered> {
    let n = model.members.len();
    let v = match &scenario.control {
        Control::Force(f) => f,
        Control::Extension(e) => e,
    };
    let sc = Scaled {
        k: vec![<BigInt as Zero>::zero(); n],
        s: vec![<BigInt as Zero>::zero(); n],
        dk: BigInt::one(),
        dt: BigInt::one(),
        vn: v.numer().clone(),
        vd: v.denom().clone(),
    };
    let h = History {
        rounds: Vec::new(),
        removed_at: vec![NEVER; n],
        over_from: vec![NEVER; n],
        state: FractureState::ResourceLimited,
        solves: 0,
        budget_stop: false,
        digit_stop: Some(stop),
    };
    render(model, scenario, &sc, &h)
}

/// Solve and render, trying machine integers first.
pub fn solve_rendered(model: &ParallelModel, scenario: &FractureScenario) -> (Rendered, Width) {
    if let Some(r) = solve_n::<i128>(model, scenario) {
        return (r, Width::Machine);
    }
    if let Some(stop) = digit_budget(model, scenario) {
        match render_digit_stop(model, scenario, stop) {
            Some(r) => return (r, Width::Big),
            None => unreachable_render(),
        }
    }
    // Big integers never overflow, so this always produces a result.
    match solve_n::<BigInt>(model, scenario) {
        Some(r) => (r, Width::Big),
        None => unreachable_render(),
    }
}

/// Solve on big integers only (tests use it to check the machine path against the fallback).
pub fn solve_rendered_big(model: &ParallelModel, scenario: &FractureScenario) -> Rendered {
    solve_n::<BigInt>(model, scenario).unwrap_or_else(|| unreachable_render())
}

#[cold]
fn unreachable_render() -> ! {
    // BigInt arithmetic returns Some for every operation; reaching this is a programming error.
    panic!("big-integer fracture engine reported an overflow")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn gcd_matches_bigint() {
        for (a, b) in [
            (0i128, 5i128),
            (12, 18),
            (1 << 100, 3 << 90),
            (i128::MAX, 7),
            (97, 1),
        ] {
            assert_eq!(
                Int::gcd(&a, &b),
                i128::from_big(&Integer::gcd(&BigInt::from(a), &BigInt::from(b))).unwrap()
            );
        }
    }

    use crate::canonical::canonical_json;
    use crate::mechanics::fracture::{parse_parallel, parse_scenario, solve_with, ExactParallel};
    use proptest::prelude::*;

    const RECORDS: [&str; 3] = ["full", "summary", "events"];

    fn number(kind: u8, a: u64, b: u64) -> Value {
        match kind % 4 {
            0 => json!(a),
            1 => json!(format!("{a}/{b}")),
            2 => json!(format!("{}.{:02}", a, b % 100)),
            // Large enough that products overflow i128 and the big-integer rerun is exercised.
            _ => json!(format!("{a}{:030}/{b}", b)),
        }
    }

    fn case(
        ms: &[(u8, u64, u64, u8, u64, u64)],
        value: (u8, u64, u64),
        ext: bool,
        seq: bool,
        inclusive: bool,
        record: u8,
        budget: Option<u64>,
    ) -> (Value, Value) {
        let members: Vec<Value> = ms
            .iter()
            .enumerate()
            .map(|(i, &(kk, ka, kb, sk, sa, sb))| {
                json!({"id": format!("m{:02}", (i * 7) % 61), "stiffness": number(kk, ka, kb),
                       "strength": number(sk, sa, sb)})
            })
            .collect();
        let model = json!({"schema": "samya.elastic-model/1", "model_id": "p", "units": {"force": "N", "length": "m"},
                           "topology": "parallel", "members": members});
        let mut scenario = json!({
            "schema": "samya.load-scenario/1", "scenario_id": "s",
            "control": {"mode": if ext {"extension"} else {"force"}, "value": number(value.0, value.1, value.2),
                        "unit": if ext {"m"} else {"N"}},
            "protocol": if seq {"sequential_largest_overload"} else {"batch"},
            "overload_rule": if inclusive {"inclusive"} else {"strict"},
            "record": RECORDS[record as usize % 3],
        });
        if let Some(b) = budget {
            scenario["budget"] = json!({"max_equilibrium_solves": b});
        }
        (model, scenario)
    }

    proptest! {
        #![proptest_config(ProptestConfig::with_cases(400))]
        /// The default engine writes exactly the bytes of the reference engine (and the machine-integer
        /// path agrees with the big-integer path).
        #[test]
        fn same_bytes_as_reference_engine(
            ms in prop::collection::vec((0u8..4, 1u64..60, 1u64..9, 0u8..4, 1u64..90, 1u64..9), 1..14),
            value in (0u8..4, 0u64..400, 1u64..9),
            ext: bool, seq: bool, inclusive: bool, record in 0u8..3,
            budget in prop::option::of(1u64..6),
        ) {
            let (m, s) = case(&ms, value, ext, seq, inclusive, record, budget);
            let model = match parse_parallel(&m) { Ok(x) => x, Err(_) => return Ok(()) };
            let scenario = parse_scenario(&s, &model).unwrap();
            let reference = canonical_json(&solve_with(&model, &scenario, &mut ExactParallel));
            let (fast, _) = solve_rendered(&model, &scenario);
            prop_assert_eq!(String::from_utf8(fast.document()).unwrap(), reference.clone());
            let big = solve_rendered_big(&model, &scenario);
            prop_assert_eq!(String::from_utf8(big.document()).unwrap(), reference);
        }
    }

    #[test]
    fn overflow_falls_back_to_big_integers() {
        let ms = [
            (3u8, 7u64, 3u64, 3u8, 11u64, 7u64),
            (0, 5, 1, 0, 9, 1),
            (1, 9, 4, 2, 4, 33),
        ];
        let (m, s) = case(&ms, (1, 31, 3), false, true, false, 0, None);
        let model = parse_parallel(&m).unwrap();
        let scenario = parse_scenario(&s, &model).unwrap();
        let (fast, width) = solve_rendered(&model, &scenario);
        assert_eq!(width, Width::Big);
        let reference = canonical_json(&solve_with(&model, &scenario, &mut ExactParallel));
        assert_eq!(String::from_utf8(fast.document()).unwrap(), reference);
        let (_, width) = solve_rendered(
            &parse_parallel(
                &case(
                    &[(0, 5, 1, 0, 9, 1)],
                    (0, 3, 1),
                    false,
                    false,
                    false,
                    1,
                    None,
                )
                .0,
            )
            .unwrap(),
            &scenario,
        );
        assert_eq!(width, Width::Machine);
    }

    #[test]
    fn decimal_digit_counts_are_exact() {
        for k in [1u32, 2, 9, 18, 19, 20, 38, 39, 300, 4096, 20_000] {
            let p = BigInt::from(10u32).pow(k);
            assert_eq!(decimal_digits(&p), u64::from(k) + 1, "10^{k}");
            assert_eq!(decimal_digits(&(&p - 1)), u64::from(k), "10^{k} - 1");
            assert!(more_digits_than(&p, u64::from(k)));
            assert!(!more_digits_than(&(&p - 1), u64::from(k)));
        }
        assert_eq!(decimal_digits(&BigInt::one()), 1);
        assert_eq!(decimal_digits(&BigInt::from(9u8)), 1);
    }

    #[test]
    fn ratio_text() {
        let mut v = Vec::new();
        write_ratio(&mut v, &96i128, &10i128);
        assert_eq!(v, b"48/5");
        v.clear();
        write_ratio(&mut v, &0i128, &7i128);
        assert_eq!(v, b"0");
        v.clear();
        write_ratio(&mut v, &BigInt::from(21), &BigInt::from(7));
        assert_eq!(v, b"3");
    }
}
