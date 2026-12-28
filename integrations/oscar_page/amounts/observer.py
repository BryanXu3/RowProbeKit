"""Test-only evidence for the pinned Oscar order history table."""

from collections import defaultdict
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.template.base import VariableNode
from django.template.context import BaseContext
from oscar import __file__ as oscar_file
from oscar.apps.order.models import Order
from oscar.templatetags.currency_filters import currency

NAME = "oscar/customer/order/order_list.html"
INSTALLED = (Path(oscar_file).parent / "templates" / NAME).resolve()
LABEL = ("order", "number")
AMOUNT = ("order", "total_incl_tax")


def native(node):
    origin = getattr(node, "origin", None)
    path = getattr(origin, "name", None)
    return bool(path) and origin.template_name == NAME and Path(path).resolve() == INSTALLED


def kind(node):
    if type(node) is not VariableNode or not native(node):
        return None
    expression = node.filter_expression
    path = getattr(expression.var, "lookups", None)
    if path == LABEL and not expression.filters:
        return "label"
    if path != AMOUNT or len(expression.filters) != 1:
        return None
    fn, args = expression.filters[0]
    if (
        fn is currency
        and len(args) == 1
        and args[0][0]
        and getattr(args[0][1], "lookups", None) == ("order", "currency")
    ):
        return "amount"
    return None


@dataclass(repr=False)
class Event:
    objects: list = field(default_factory=list)
    calls: list = field(default_factory=list)
    text: str = ""


@dataclass(repr=False)
class Trace:
    """Hold the original materializations separately from the mutable QuerySet cache."""

    loaded: list = field(default_factory=list)
    cells: dict = field(default_factory=lambda: defaultdict(list))

    def matches(self, page, receipt):
        if len(self.loaded) != len(page):
            return False
        for binding, item, number in zip(self.loaded, page, receipt, strict=True):
            obj, db, pk, key, total, code = binding
            fields = vars(item)
            if (
                obj is not item
                or type(obj) is not Order
                or db != "default"
                or type(pk) is not int
                or pk != fields.get("id")
                or key != number
                or type(total) is not Decimal
                or total is not fields.get("total_incl_tax")
                or code != "GBP"
                or code != fields.get("currency")
            ):
                return False
        return True


@contextmanager
def observe():
    """Forward actual ORM and template calls. Restore methods and cached filters on every exit."""
    evidence = Trace()
    active = []
    render, read = VariableNode.render, BaseContext.__getitem__
    load = Order.from_db.__func__

    def materialize(cls, db, field_names, values):
        obj = load(cls, db, field_names, values)
        fields = vars(obj)
        evidence.loaded.append(
            (
                obj,
                db,
                fields.get("id"),
                fields.get("number"),
                fields.get("total_incl_tax"),
                fields.get("currency"),
            )
        )
        return obj

    def context_read(context, key):
        obj = read(context, key)
        if active and key == "order":
            active[-1].objects.append(obj)
        return obj

    def trace(node, context):
        field_name = kind(node)
        if not field_name:
            return render(node, context)
        index = context.get("forloop", {}).get("counter0")
        event = Event()

        def format_total(value, code):
            text = currency(value, code)
            event.calls.append((value, code, text))
            return text

        with ExitStack() as scope:
            if field_name == "amount":
                expr = node.filter_expression
                filters = [(format_total, expr.filters[0][1])]
                scope.enter_context(patch.object(expr, "filters", filters))
            active.append(event)
            try:
                event.text = render(node, context)
            finally:
                active.pop()
        evidence.cells[index, field_name].append(event)
        return event.text

    with (
        patch.object(Order, "from_db", classmethod(materialize)),
        patch.object(VariableNode, "render", trace),
        patch.object(BaseContext, "__getitem__", context_read),
    ):
        yield evidence


def position(page, obj):
    matches = [i for i, item in enumerate(page, 1) if item is obj]
    return matches[0] if len(matches) == 1 else None


def decide(page, receipt, slot, html, events):
    """Use page-relative object identity. Equal prices or model keys do not select a source."""
    labels = events.get((slot - 1, "label"), ())
    amounts = events.get((slot - 1, "amount"), ())
    if len(labels) != 1 or len(amounts) != 1:
        return "unknown", "event_count", None
    label, amount = labels[0], amounts[0]
    if len(label.objects) != 1 or len(amount.objects) != 2 or len(amount.calls) != 1:
        return "unknown", "lookup_count", None
    item, unit = amount.objects
    source = position(page, item)
    target = position(page, label.objects[0])
    if target is None or source is None or item is not unit:
        return "unknown", "unbound_object", None
    value, code, text = amount.calls[0]
    if (
        value is not vars(item).get("total_incl_tax")
        or code != vars(item).get("currency")
        or sum(value is vars(row).get("total_incl_tax") for row in page) != 1
    ):
        return "unknown", "filter_input", None
    if label.text != receipt[target - 1] or (label.text, amount.text) != html or text != amount.text:
        return "unknown", "output_conflict", None
    if target != slot:
        return "fail", "row_order", source
    if source != target:
        return "fail", "wrong_source", source
    return "pass", "bound", source
