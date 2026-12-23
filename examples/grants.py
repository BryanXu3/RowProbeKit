"""Check a read-only coverage preview. Only synthetic, literal codes are used."""

from rowprobekit import check_grants

REQUEST = {
    "subject": "U01",
    "app": "portal",
    "feature": "contact",
    "field": "phoneTail",
    "action": "read",
    "region": "East",
}
ALTERNATES = {
    "subject": "U02",
    "app": "desk",
    "feature": "invoice",
    "field": "email",
    "action": "confirm",
    "region": "North",
}


def complete(rows, request, reviewer_active):
    if not reviewer_active:
        return None
    return {
        "covered": any(
            grant["active"] and all(grant[k] == v for k, v in request.items()) for grant in rows.values()
        )
    }


def pooled(rows, request, reviewer_active):
    # Deliberately wrong. Ignores the link between each field and its operation.
    if not reviewer_active:
        return None
    active = [g for g in rows.values() if g["active"]]
    return {"covered": all(any(g[k] == v for g in active) for k, v in request.items())}


def run(candidate):
    return check_grants(complete, candidate, request=REQUEST, alternates=ALTERNATES)


if __name__ == "__main__":
    for version in (pooled, complete):
        report = run(version)
        print(version.__name__, report["verdict"])
        for case in report["cases"]:
            failures = case["after"]["findings"]
            if failures:
                print(" ", case["id"], len(failures), "findings. First:", failures[0])
        if report["verdict"] != ("pass" if version is complete else "fail"):
            raise SystemExit("Unexpected decision")
