"""Reference oracle for the capacity and fracture suites.

The two functions below are copied unchanged from ``Lab/check_specs.py`` of the specification. They are the
definition of the conformance profile; tests compare the Rust core against them (``tests/test_oracle.py``) and
the benchmarks time them as the pure-Python baseline. Do not edit them here.
"""
from fractions import Fraction


def capacity(data):
    """Reference projection for one eligible route with optional shared headroom."""
    if data["unit"] != "reads/min" or type(data["eligible"]) is not bool:
        raise ValueError("unsupported unit or eligibility type")
    demand = data["demand"]
    if type(demand) is not int or demand < 0:
        raise ValueError("demand must be a nonnegative integer")
    for key in ("capacity", "used", "shared_headroom"):
        value = data.get(key)
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError(f"invalid {key}")
    if demand == 0 or not data["eligible"]:
        recovered = 0
    elif data["capacity"] is None or data["used"] is None or (
        "shared_headroom" in data and data["shared_headroom"] is None
    ):
        return {"status": "unknown", "recovered": None, "unmet": None}
    else:
        spare = max(0, data["capacity"] - data["used"])
        recovered = min(demand, spare, data.get("shared_headroom", demand))
    status = "complete" if recovered == demand else "partial"
    return {"status": status, "recovered": recovered, "unmet": demand - recovered}


def fracture(data):
    """Analytical parallel-member oracle for batch/strict semantics, using exact fractions."""
    members = {m["id"]: m for m in data["members"]}
    if not members or len(members) != len(data["members"]):
        raise ValueError("expected distinct members")
    value = Fraction(data["value"])
    mode = data["control"]
    if value < 0 or mode not in {"force_N", "extension_m"} or any(
        member["k"] <= 0 or member["limit"] <= 0 for member in members.values()
    ):
        raise ValueError("invalid scalar fracture input")
    batches = []
    while members:
        total_k = sum(m["k"] for m in members.values())
        extension = value / total_k if mode == "force_N" else value
        broken = sorted(name for name, m in members.items() if m["k"] * extension > m["limit"])
        if not broken:
            return {"state": "equilibrium", "removed_batches": batches,
                    "reaction_N": str(total_k * extension)}
        batches.append(broken)
        for name in broken:
            del members[name]
    return {"state": "no_load_path", "removed_batches": batches, "reaction_N": "0"}
