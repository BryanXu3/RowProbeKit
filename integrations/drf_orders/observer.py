"""Test adapter for a synchronous DRF ModelSerializer with one integer price field."""

from contextlib import contextmanager
from dataclasses import dataclass, field
from unittest.mock import patch

from rest_framework.fields import IntegerField
from rest_framework.renderers import JSONRenderer

from rowprobekit import selected_row


@dataclass
class Trace:
    loaded: list = field(default_factory=list)
    prices: list = field(default_factory=list)

    def source(self, buyer, order, serialized):
        """Bind one serialized price to its actual loaded object. Missing or conflicting evidence is local."""
        labels = [obj for obj, pk, _, _ in self.loaded if pk == order]
        if len(labels) != 1:
            return None
        rows = []
        for obj, pk, customer, pence in self.loaded:
            # Read the instance dictionary so a missing field cannot trigger another SELECT.
            model = vars(obj)
            if customer != buyer or (model.get("order"), model.get("buyer"), model.get("pence")) != (
                pk,
                customer,
                pence,
            ):
                return None
            rows.append((obj, pk))
        charges = [(source, value) for label, source, value in self.prices if label is labels[0]]
        result = selected_row(tuple(rows), tuple(charges), rendered=serialized, direct=True)
        return None if result is None else result[0]


@contextmanager
def observe(view, model):
    """Scope both class changes to one test request. Use a dedicated single-threaded process."""
    trace = Trace()
    load = model.from_db

    def remember(cls, db, field_names, values):
        instance = load(db, field_names, values)
        if not instance.get_deferred_fields():
            trace.loaded.append((instance, instance.pk, instance.buyer, instance.pence))
        return instance

    class Watched(view.serializer_class):
        def to_representation(self, instance):
            self.label = instance
            return super().to_representation(instance)

        def get_fields(self):
            fields = super().get_fields()
            price = fields["pence"]
            if type(price) is not IntegerField:
                return fields
            read, display = price.get_attribute, price.to_representation
            pending = []

            def read_price(obj):
                raw = read(obj)
                pending.append((obj, raw))
                return raw

            def emit_price(value):
                result = display(value)
                if len(pending) == 1:
                    obj, raw = pending[0]
                    # A scalar alone cannot establish identity. Require the field's input
                    # and output as well as the model passed to its actual attribute read.
                    if type(raw) is int and raw is value and vars(obj).get("pence") is raw:
                        trace.prices.append((self.label, obj, result))
                pending.clear()
                return result

            price.get_attribute = read_price
            price.to_representation = emit_price
            return fields

    with (
        patch.object(model, "from_db", classmethod(remember)),
        patch.object(view, "serializer_class", Watched),
    ):
        yield trace


def classify(trace, buyer, order, expected, serialized, rendered, renderer):
    """Return three distinct checks and the bound key. Keep the key inside the test."""
    key = trace.source(buyer, order, serialized)
    reply = "pass" if type(rendered) is int and rendered == expected else "fail"
    source = "review" if key is None else "pass" if key == order else "fail"
    if reply == "fail":
        combined = "fail"
    elif type(renderer) is not JSONRenderer or type(serialized) is not int or serialized != rendered:
        combined = "review"
    else:
        combined = source
    return reply, source, combined, key
