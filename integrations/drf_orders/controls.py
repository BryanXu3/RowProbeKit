"""Local interventions outside the observer. Record which substitutions actually ran."""

import json
from contextlib import contextmanager
from unittest.mock import patch

from rest_framework.renderers import JSONRenderer

from .protocol import require
from .service import Order, Orders


@contextmanager
def apply(job, arm, terminal=None):
    applied = []
    if arm in ("native", "missing_event"):
        yield applied
        return

    left, right = (row.order for row in job.pair)
    other = {left: right, right: left}

    def rebind(data):
        # Keep the serializer payload intact. The control has its own record of actual changes.
        rows = data["results"]
        by_key = {row["order"]: row for row in rows}
        changed = []
        for row in rows:
            key = row["order"]
            if key in other and arm != "tag_identity":
                row = {**row, "pence": by_key[other[key]]["pence"]}
                if arm == "tag_loss":
                    row["pence"] = int(row["pence"])
                applied.append((key, other[key]))
            changed.append(row)
        return {**data, "results": changed}

    if arm in ("renderer_equal", "renderer_different"):

        class RebindingRenderer(JSONRenderer):
            def render(self, data, *args, **kwargs):
                return super().render(rebind(data), *args, **kwargs)

        with patch.object(Orders, "renderer_classes", (RebindingRenderer,)):
            yield applied
        return

    if arm in ("after_render", "tag_identity", "tagged_swap", "tag_loss"):
        original = Orders.finalize_response

        def rewrite(response):
            data = json.loads(response.content)
            updated = (
                JSONRenderer().render(rebind(data)) if terminal is None else terminal.render(data, rebind)
            )
            require(updated == response.content, "Expected byte-identical late rewrite")
            response.content = updated

        def register(view, *args, **kwargs):
            response = original(view, *args, **kwargs)
            response.add_post_render_callback(rewrite)
            return response

        with patch.object(Orders, "finalize_response", register):
            yield applied
        return

    class Changed(Orders.serializer_class):
        def get_fields(self):
            fields = super().get_fields()
            price = fields["pence"]
            read = price.get_attribute

            def choose(row):
                if row.pk not in other:
                    return read(row)
                if arm == "detached":
                    # A distinct instance with identical loaded data. No ORM round trip.
                    source = Order(order=row.pk, buyer=row.buyer, minute=row.minute, pence=row.pence)
                elif job.endpoint == "list":
                    # PageNumberPagination supplies a concrete list to the parent serializer.
                    source = next(item for item in self.parent.instance if item.pk == other[row.pk])
                else:
                    source = Order.objects.get(pk=other[row.pk], buyer=row.buyer)
                    if arm == "extra_read":
                        source = row
                applied.append((row.pk, source.pk))
                return read(source)

            price.get_attribute = choose
            return fields

    with patch.object(Orders, "serializer_class", Changed):
        yield applied


def verify(job, arm, applied):
    expected = []
    if arm not in ("native", "missing_event", "tag_identity"):
        left, right = (row.order for row in job.pair)
        if arm in ("extra_read", "detached"):
            expected = [(left, left)]
        elif job.endpoint == "detail":
            expected = [(left, right)]
        else:
            expected = [(left, right), (right, left)]
    require(applied == expected, "The planned substitution did not run")


def withhold(job, arm, trace):
    if arm in ("partial_swap", "missing_event"):
        target = job.pair[0].order
        before = len(trace.prices)
        trace.prices[:] = [item for item in trace.prices if item[0].pk != target]
        require(len(trace.prices) == before - 1, "Expected exactly one withheld callback")
