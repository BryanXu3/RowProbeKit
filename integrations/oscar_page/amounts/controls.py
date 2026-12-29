"""Local negative controls. These change one test rendering only, independently of the observer."""

from contextlib import contextmanager
from copy import copy
from unittest.mock import patch

from django.template.base import Variable, VariableNode
from django.template.defaulttags import ForNode

TEMPLATE = "oscar/customer/order/order_list.html"


def cached(context):
    # The native template has already tested the truth of the QuerySet.
    return vars(context.get("orders"))["_result_cache"]


@contextmanager
def inject(mode, pair=(0, 1), *, source_map=None):
    if mode == "reorder":
        original = ForNode.render

        def reverse_pair(node, context):
            if node.origin.template_name == TEMPLATE and node.sequence.token == "orders":
                rows = cached(context)
                with context.push(orders=(rows[1], rows[0], *rows[2:])):
                    return original(node, context)
            return original(node, context)

        with patch.object(ForNode, "render", reverse_pair):
            yield
        return

    if mode not in ("exchange", "different", "detached", "input_only", "mapping"):
        yield
        return

    original = VariableNode.render

    def substitute(node, context):
        expr = node.filter_expression
        if node.origin.template_name != TEMPLATE or getattr(expr.var, "lookups", ()) != (
            "order",
            "total_incl_tax",
        ):
            return original(node, context)
        slot = context.get("forloop")["counter0"]
        if mode == "mapping":
            rows = cached(context)
            if len(source_map) != len(rows) or any(
                type(i) is not int or not 0 <= i < len(rows) for i in source_map
            ):
                raise ValueError("Invalid page source map")
            if source_map[slot] == slot:
                return original(node, context)
            with context.push(order=rows[source_map[slot]]):
                return original(node, context)
        if slot not in (pair if mode == "exchange" else (0,)):
            return original(node, context)
        rows = cached(context)
        if mode == "input_only":
            resolve = Variable.resolve

            def replace_input(variable, ctx):
                value = resolve(variable, ctx)
                return rows[1].total_incl_tax if variable is expr.var else value

            with patch.object(Variable, "resolve", replace_input):
                return original(node, context)
        if mode == "detached":
            alternate = copy(rows[slot])
        else:
            other = pair[1] if slot == pair[0] else pair[0]
            alternate = rows[2 if mode == "different" else other]
        with context.push(order=alternate):
            return original(node, context)

    with patch.object(VariableNode, "render", substitute):
        yield
