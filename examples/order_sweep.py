"""Why a passing check may just mean the target happened to come last."""

from rowprobekit import check_records


def tracking_id(parcels, key):
    return {"collect": parcels[key]["ready"]}


def last_at_depot(parcels, key):
    at_depot = {v["depot"]: v for v in parcels.values()}
    return {"collect": at_depot[parcels[key]["depot"]]["ready"]}


def run(candidate, *, rotate=True):
    return check_records(
        tracking_id,
        candidate,
        records={
            "third": {"depot": "north", "ready": True},
            "second": {"depot": "north", "ready": True},
            "buyer": {"depot": "north", "ready": True},
        },
        target="buyer",
        field="ready",
        alternate=False,
        expected={"collect": True},
        changed={"collect": False},
        rotate=rotate,
    )


if __name__ == "__main__":
    original = run(last_at_depot, rotate=False)
    swept = run(last_at_depot)
    repaired = run(tracking_id)
    print("One order:", original["verdict"])
    for case in swept["cases"]:
        print(case["id"], case["gate"], [p["probe"] for p in case["after"]["findings"]])
    print("Corrected lookup, all rotations:", repaired["verdict"])
    if [r["verdict"] for r in (original, swept, repaired)] != ["pass", "fail", "pass"]:
        raise SystemExit("Unexpected ordering result")
