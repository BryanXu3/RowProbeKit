"""Compare a reservation lookup against the reviewed policy."""

from rowprobekit import check_sqlite_handler

import policy


def evaluate(candidate) -> dict:
    return check_sqlite_handler(
        policy.original,
        candidate,
        name="reservation",
        table=policy.TABLE,
        key=policy.KEY,
        records=policy.ROWS,
        target=policy.TARGET,
        request=policy.REQUEST,
        edits=policy.EDITS,
        expected=policy.EXPECTED,
        changed=policy.CHANGED,
        denials=policy.DENIALS,
        refused=policy.NoAccess,
        rotate=False,
    )
