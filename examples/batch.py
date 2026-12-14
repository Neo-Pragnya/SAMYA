"""Many single-route capacity questions in one call, given as columns.

Four rows, one per service that lost its primary route. Row 2's current load was not measured (None) and row 3's
fallback is not approved. The numbers are synthetic.

    python batch.py
"""

import samya

batch = samya.allocate_capacity_many(
    demand=[30, 10, 30, 30],
    capacity=[50, 50, 50, 50],
    used=[35, 35, None, 35],
    eligible=[True, True, True, False],
)

print("rows:", len(batch))
for i in range(len(batch)):
    print(f"row {i}: {batch.row(i)}")
print("counts:", {status.value: n for status, n in batch.counts().items() if n})

# Every row is sealed by default. Any row can be opened as a full result.
first = batch.result(0)
print("row 0 limited by:", [(c.kind, c.available) for c in first.limiting])
print("row 0 result_sha256:", first.result_sha256)

# One bad value refuses the whole call and names the row.
try:
    samya.allocate_capacity_many(
        demand=[30, -1], capacity=[50, 50], used=[35, 35], eligible=[True, True]
    )
except samya.ValidationError as error:
    print("refused:", error.code, "at", error.path)
