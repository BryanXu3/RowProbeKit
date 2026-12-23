"""Post-hoc bridge for the single-tool recording schema."""

from rowprobekit import review_recordings


def score(policy, accepted, candidate):
    report = review_recordings(policy, accepted, candidate)
    locations = {
        f"{case['id']}/{world['id']}"
        for case in report["behavior"]["cases"]
        for world in case["after"]["worlds"]
        if world["verdict"] != "pass"
    }
    labels = {"DEFINITION_CHANGED": "definition", "GRANT_ADDED": "added", "GRANT_REMOVED": "removed"}
    locations.update(labels[code] for code in report["tools"][0]["codes"] if code in labels)
    return {"decision": report["verdict"], "locations": sorted(locations)}
