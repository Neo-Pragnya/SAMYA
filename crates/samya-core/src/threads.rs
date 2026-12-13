//! The worker pool used by every data-parallel step (batch passes, parallel canonical writing, network solves).
//!
//! The JSON entry points ([`crate::api`]) run inside one dedicated pool rather than rayon's global pool, so an
//! embedding application keeps control of its own global pool. Size:
//!
//! - `SAMYA_THREADS=<n>` (a positive integer) sets it explicitly; `SAMYA_THREADS=1` makes every solve serial;
//! - otherwise `min(available cores, 8)`.
//!
//! The cap of 8 comes from measurements in `benchmarks/README.md`: the batch capacity pass stops gaining after
//! about 8 threads, the network solver's many short parallel reductions are fastest with 4 to 8, and larger
//! pools were slower and much more variable on a loaded machine. The variable is read once, when the pool is
//! first used. Results do not depend on the pool size: every parallel reduction is ordered.

use std::sync::OnceLock;

/// The default upper bound on the pool size when `SAMYA_THREADS` is not set.
pub const DEFAULT_MAX_THREADS: usize = 8;

/// The environment variable that overrides the pool size.
pub const ENV: &str = "SAMYA_THREADS";

static POOL: OnceLock<Option<rayon::ThreadPool>> = OnceLock::new();

/// The pool size for a given `SAMYA_THREADS` value and core count.
pub fn pool_size(setting: Option<&str>, cores: usize) -> usize {
    match setting.map(str::trim).and_then(|s| s.parse::<usize>().ok()) {
        Some(n) if n > 0 => n,
        _ => cores.clamp(1, DEFAULT_MAX_THREADS),
    }
}

fn pool() -> Option<&'static rayon::ThreadPool> {
    POOL.get_or_init(|| {
        let cores = std::thread::available_parallelism().map_or(1, usize::from);
        let n = pool_size(std::env::var(ENV).ok().as_deref(), cores);
        rayon::ThreadPoolBuilder::new()
            .num_threads(n)
            .thread_name(|i| format!("samya-{i}"))
            .build()
            .ok()
    })
    .as_ref()
}

/// The number of threads parallel steps run on.
pub fn current_threads() -> usize {
    pool().map_or_else(
        rayon::current_num_threads,
        rayon::ThreadPool::current_num_threads,
    )
}

/// Run `f` inside the SAMYA pool (or rayon's global pool if the dedicated one could not be created).
pub fn install<T: Send>(f: impl FnOnce() -> T + Send) -> T {
    match pool() {
        Some(p) => p.install(f),
        None => f(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pool_size_rules() {
        assert_eq!(pool_size(None, 32), 8);
        assert_eq!(pool_size(None, 4), 4);
        assert_eq!(pool_size(None, 0), 1);
        assert_eq!(pool_size(Some("3"), 32), 3);
        assert_eq!(pool_size(Some(" 16 "), 4), 16);
        assert_eq!(pool_size(Some("0"), 32), 8);
        assert_eq!(pool_size(Some("many"), 2), 2);
        assert!(install(current_threads) >= 1);
    }
}
