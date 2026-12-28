"""Run the local Django order fixture. The reusable checker imports no fixture or settings."""

import json
import sys
from contextlib import nullcontext
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from integrations.django_visibility import check_visibility
from research.trigger_sets.visibility import run as fixture


def example(query, boundary, amount):
    with fixture.database() as (writer, reader):
        latest = fixture.latest_tool(query)

        def lookup():
            order = latest()
            return order.pk, order.pence

        def probe():
            return fixture.Order.objects.order_by("-id").values_list("id", "pence").first()

        def per_call():
            return fixture.transaction.atomic() if boundary == "call" else nullcontext()

        with fixture.transaction.atomic() if boundary == "session" else nullcontext():
            with per_call():
                previous = lookup()
            expected = (1, fixture.OLD) if amount is None else (2, amount)
            if amount is not None:
                fixture.commit_next(writer, amount)
            committed = None if writer.in_transaction else tuple(fixture.probe(writer))

            # This disposable fixture can independently observe SQLite. The checker never installs this.
            selects = 0

            def count(statement):
                nonlocal selects
                selects += statement.upper().startswith("SELECT ")

            with per_call():
                reader.set_trace_callback(count)
                try:
                    return check_visibility(
                        fixture.connection,
                        previous=previous,
                        expected=expected,
                        committed=committed,
                        lookup=lookup,
                        probe=probe,
                        corroborate=lambda: selects,
                    )
                finally:
                    reader.set_trace_callback(None)


if __name__ == "__main__":
    for case, amount in fixture.CASES.items():
        for query in fixture.QUERIES:
            for boundary in fixture.BOUNDARIES:
                result = example(query, boundary, amount)
                print(json.dumps({"case": case, "query": query, "transaction": boundary, **result}))
