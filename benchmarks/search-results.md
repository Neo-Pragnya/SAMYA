# Multi-route exact search: proven optimality within the default budget

Measured by `benchmarks/search_bench.py` (5 seeds per size, default budget of 1,000,000 search nodes, one run each). Evidence label: executed benchmark on the machine below. A seed is 'proved' when the search finished inside the budget (status `complete` or `partial`); otherwise the result is `resource_limited` with bounds. Where both wheels proved a seed, the allocations and costs were checked equal.

- Machine: macOS-27.2.1-arm64-arm-64bit, arm64; Python 3.12.11; samya 0.1.0
- Before: the release wheel of commit 92b0895 (the tree before the LP bound, dominance and greedy floor), same machine and script

| Routes (shared resources) | before | after |
|---|---|---|
| 8 (4) | 5/5 proved; nodes median 143,482, max 493,351; slowest 0.031 s | 5/5 proved; nodes median 1,547, max 5,400; slowest 0.005 s |
| 10 (5) | 4/5 proved; nodes median 189,068, max 1,000,001; slowest 0.069 s | 5/5 proved; nodes median 3,836, max 13,557; slowest 0.010 s |
| 12 (6) | 2/5 proved; nodes median 1,000,001, max 1,000,001; slowest 0.088 s | 5/5 proved; nodes median 1,724, max 15,375; slowest 0.015 s |
| 14 (7) | 1/5 proved; nodes median 1,000,001, max 1,000,001; slowest 0.121 s | 5/5 proved; nodes median 23,377, max 80,128; slowest 0.102 s |
| 16 (8) | 0/5 proved; nodes median 1,000,001, max 1,000,001; slowest 0.137 s | 5/5 proved; nodes median 34,314, max 142,524; slowest 0.113 s |
| 20 (10) | 0/5 proved; nodes median 1,000,001, max 1,000,001; slowest 0.141 s | 3/5 proved; nodes median 775,666, max 1,000,001; slowest 0.568 s |
| 24 (12) | 0/5 proved; nodes median 1,000,001, max 1,000,001; slowest 0.171 s | 0/5 proved; nodes median 1,000,001, max 1,000,001; slowest 0.363 s |
| 32 (16) | 0/5 proved; nodes median 1,000,001, max 1,000,001; slowest 0.195 s | 0/5 proved; nodes median 1,000,001, max 1,000,001; slowest 0.406 s |
| 40 (20) | 0/5 proved; nodes median 1,000,001, max 1,000,001; slowest 0.214 s | 0/5 proved; nodes median 1,000,001, max 1,000,001; slowest 0.658 s |
| 48 (24) | 0/5 proved; nodes median 1,000,001, max 1,000,001; slowest 0.291 s | 0/5 proved; nodes median 1,000,001, max 1,000,001; slowest 0.575 s |
