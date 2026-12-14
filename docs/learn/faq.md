# Frequently asked questions

Short answers, each with a link to the page that explains more.

## Using SAMYA

**Does SAMYA monitor my system?**
No. SAMYA computes an answer from the numbers you give it. It does not collect measurements, watch traffic or
move anything. Your code measures, asks SAMYA, and acts. ([page 1](01-what-samya-is.md))

**Does SAMYA decide which fallback routes are allowed?**
No. You state `eligibility` for every fallback route, `True` or `False`. Leaving one out is a
`validation.field` error. ([page 4](04-first-capacity-question.md))

**Why does SAMYA not convert units for me?**
Because a wrong conversion gives a confident wrong answer. If the demand and the model use different units, the
input is refused with `validation.units` and a message that names both units. ([page 2](02-first-run.md#common-mistakes))

**Why are only whole numbers allowed?**
Capacity, load and demand are integers so that every answer is exact and the same on every machine. Pick a unit
small enough that whole numbers are precise enough, for example `reads/min` instead of `reads/s`.
A float such as `50.0` is `validation.invalid_number`. ([page 2](02-first-run.md#common-mistakes))

**What is the difference between 0 and `None`?**
`0` is a measurement: there is nothing left. `None` means nobody measured it. A 0 can make the answer `partial`;
a `None` the answer depends on makes it `unknown`. ([page 3](03-reading-a-result.md#unknown-is-not-zero))

**What is the difference between leaving a resource out and setting its headroom to `None`?**
Leaving it out says the limit does not apply. `None` says the limit exists but nobody measured it.
([page 3](03-reading-a-result.md#unknown-is-not-zero))

**Why did I get `partial` with nothing recovered?**
Either the fallback is not approved (`decided_by: ineligible` or `no_eligible_route`), or a limit is at 0 (the
constraint is in `limiting`). ([page 7](07-when-not-ok.md))

**Is a `partial` answer the best possible?**
Yes, when `decided_by` is `capacity_bound` or `optimum`: no other allocation recovers more. Only
`resource_limited` answers may not be the best. ([page 3](03-reading-a-result.md))

**What should my code do with `unknown`?**
Measure the inputs named in `missing_inputs` and ask again. If you must act now, multi-route results give
`bounds.recovered_at_least`, the amount that fits even in the worst case. ([page 7](07-when-not-ok.md))

## Results and seals

**Will I get the same digests as the documentation?**
Yes, with the same SAMYA version (`samya --version` on [page 2](02-first-run.md#step-2-check-that-it-works)) and the same inputs. The digests depend only on the inputs and the SAMYA version, never on
the machine, the time or the number of threads. ([page 2](02-first-run.md))

**Why did every `result_sha256` change after an upgrade?**
The solver version is part of every result, so it is part of what is sealed. Compare the numbers across versions,
not the digests. ([page 10](10-scripts-and-services.md))

**Does a seal prove who made the result?**
No. It proves the bytes have not changed since they were sealed. To prove where a result came from, store its
digest somewhere you control, or sign it. ([page 8](08-checking-a-seal.md))

**Can I check a seal without installing SAMYA?**
Yes, for capacity and logistics results: Python's `hashlib` and `json` are enough.
([page 8](08-checking-a-seal.md))

## Performance and limits

**Is SAMYA faster than writing the arithmetic in Python?**
Not for one question at a time. In the committed benchmark one `allocate_capacity` call took 37.9 µs per problem
against 0.42 µs for a pure-Python loop that computes only three fields, because SAMYA also builds and seals the
full result. The batch with packed arrays and no seals took 0.039 µs per problem.
([page 10](10-scripts-and-services.md#how-long-it-takes))

**How many routes can the multi-route search handle?**
On the committed random instances, every seed up to 16 routes and 8 shared resources was proved optimal within
the default budget, and none from 24 routes up, where the result is `resource_limited` with bounds.
([multi-route concept page](../concepts/multi-route-allocation.md))

**Is it safe to pass untrusted input to SAMYA?**
SAMYA validates every input and caps the sizes that a small request could blow up. From 0.1.1 every solver whose
work can grow faster than its input also has a work budget. The budgets bound work per request, not the size of
the request, so set your own memory and time limits as well. ([resource use](../concepts/resource-use.md))

## Installing

**Which Python versions are supported?**
Python 3.11 and later. One wheel per platform serves every version from 3.11 (`abi3`).
([page 2](02-first-run.md))

**Does SAMYA have dependencies?**
No runtime dependencies. ([page 2](02-first-run.md))
