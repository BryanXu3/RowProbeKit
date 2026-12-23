"""Verify three static upstream files and emit the minimal local retail seed."""

import argparse
import hashlib
import json
from pathlib import Path

COMMIT = "989d3285ae669e49503324bdb9981bf14fccedeb"
SHA256 = {
    "LICENSE": "e67c5aa0074dfcaefd3c3a1aedb94cb539234aecd15d5a972574e3200e6252fe",
    "policy.md": "2c9652afbce57d6e087768d37cda64d31c53d50b3e3225cfdb791bac66466467",
    "db.json": "413a65160adbdb5fde0ffc0015c49b6d70250b10c18128de169b597af7766765",
}
GROUPS = ("normal", "same", "different", "collision")


def select(db):
    """Greedy, deterministic sampling without reusing a customer. See PLAN.md."""
    users = db["users"]
    rows = [
        row
        for key, row in sorted(db["orders"].items())
        if key == row["order_id"] and row["user_id"] in users and key in users[row["user_id"]]["orders"]
    ]
    states = sorted({row["status"] for row in rows})
    if len(states) < 2:
        raise ValueError("The fixture needs at least two states")
    used, pairs, missing = set(), [], []
    for state in states:
        for group in GROUPS:
            free = [row for row in rows if row["user_id"] not in used]
            a = next((row for row in free if row["status"] == state), None)
            b = next(
                (
                    row
                    for row in free
                    if a
                    and row["user_id"] != a["user_id"]
                    and (row["status"] != state) == (group == "different")
                ),
                None,
            )
            if not a or not b:
                missing.append([state, group])
                continue
            pair = {"id": f"pair-{len(pairs) + 1:02d}", "group": group, "orders": []}
            for row in (a, b):
                used.add(row["user_id"])
                n = len(used)
                pair["orders"].append(
                    {"order_id": f"order-{n:02d}", "user_id": f"user-{n:02d}", "status": row["status"]}
                )
            pairs.append(pair)
    return {
        "counts": {
            "users": len(users),
            "orders": len(db["orders"]),
            "eligible": len(rows),
            "sample_users": len(used),
            "sample_pairs": len(pairs),
        },
        "states": states,
        "missing": missing,
        "pairs": pairs,
    }


def prepare(directory):
    files = {name: (directory / name).read_bytes() for name in SHA256}
    for name, expected in SHA256.items():
        if hashlib.sha256(files[name]).hexdigest() != expected:
            raise ValueError(f"SHA-256 mismatch for {name}")
    origin = {"repo": "sierra-research/tau2-bench", "commit": COMMIT, "sha256": SHA256}
    return {"origin": origin, **select(json.loads(files["db.json"]))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Folder with LICENSE, policy.md and db.json")
    print(json.dumps(prepare(parser.parse_args().directory), indent=2))
