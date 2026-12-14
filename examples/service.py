"""SAMYA inside a service: one function takes a JSON request and returns a JSON reply.

The function is what a web handler or a queue worker would call. It never guesses: each status maps to one action,
and a refused input becomes an error reply with the error's code and path. Three requests are sent below, with
synthetic numbers; no network is used.

    python service.py
"""

import json

import samya

ACTION = {
    "complete": "move all of it",
    "partial": "move what fits, shed or queue the rest",
    "unknown": "measure the missing inputs, then ask again",
    "resource_limited": "use the allocation found, or raise max_search_nodes",
}


def handle(request_text: str) -> str:
    """Answer one {"model": ..., "scenario": ...} request."""
    try:
        request = json.loads(request_text)
        model = samya.CapacityModel.from_dict(request["model"])
        scenario = samya.OutageScenario.from_dict(request["scenario"])
        result = samya.allocate_capacity(model, scenario)
    except samya.SamyaError as error:
        return json.dumps({"ok": False, "code": error.code, "path": error.path})
    reply = {
        "ok": True,
        "status": result.status.value,
        "recovered": result.recovered,
        "unmet": result.unmet,
        "action": ACTION[result.status.value],
        "result_sha256": result.result_sha256,  # store this with the decision
    }
    return json.dumps(reply)


def request(used: object, capacity: object = 50) -> str:
    return json.dumps(
        {
            "model": {
                "model_id": "guide-mirror",
                "unit": "reads/min",
                "routes": [{"id": "mirror", "capacity": capacity, "used": used}],
            },
            "scenario": {
                "scenario_id": "primary-lost",
                "lost_route": "primary",
                "demand": 30,
                "unit": "reads/min",
                "fallback_routes": ["mirror"],
                "eligibility": {"mirror": True},
            },
        }
    )


print(handle(request(used=35)))
print(handle(request(used=None)))
print(handle(request(used=35, capacity=-50)))
