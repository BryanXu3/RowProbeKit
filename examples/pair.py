"""Minimal black-box reproduction. No application credentials or network."""

from rowprobekit import check_pair


def correct(customers, key):
    return {"tier": customers[key]["tier"]}


def wrong_join(customers, key):
    # An intentionally wrong implementation. Both records start at the same tier.
    return {"tier": customers["neighbor"]["tier"]}


def run(candidate=wrong_join):
    return check_pair(
        correct,
        candidate,
        records={"buyer": {"tier": "A"}, "neighbor": {"tier": "A"}},
        target="buyer",
        neighbor="neighbor",
        field="tier",
        alternate="B",
        expected={"tier": "A"},
        changed={"tier": "B"},
    )


if __name__ == "__main__":
    bad, fixed = run(), run(correct)
    print("Wrong join:", bad["verdict"], bad["cases"][0]["after"]["findings"])
    print("Correct join:", fixed["verdict"])
    assert bad["verdict"] == "fail" and fixed["verdict"] == "pass"
