"""One local order card. The rendering observer has no declared or expected key."""

from django.template import Context, Engine, Library
from django.template.base import VariableNode

FIRST = "{{ orders.0|amount }}"
OLDER = "{{ orders.1|amount }}"
SUBSTITUTE = "{{ substitute|amount }}"
HIDDEN = "{% with unused=orders.0|amount %}{{ orders.1|other }}{% endwith %}"
BROKEN = "{{ orders.0|broken }}"


class RenderingFailure(Exception):
    pass


def _broken(order):
    raise RenderingFailure()


def pence(order):
    return str(int(order.total_incl_tax * 100))


def render(source, context, amount=pence, other=pence):
    """Run a real Django template. Only one direct output through the observed filter qualifies."""
    engine, library = Engine(), Library()

    @library.filter(name="amount")
    def total(order):
        return amount(order)

    library.filter("other", lambda order: other(order))
    library.filter("broken", _broken)
    engine.template_builtins.append(library)
    template = engine.from_string(source)
    body = template.render(Context(context))
    nodes = template.nodelist
    direct = (
        len(nodes) == 1
        and type(nodes[0]) is VariableNode
        and nodes[0].filter_expression.filters == [(total, [])]
    )
    return body, direct


class Selection:
    """Record the formatter input once, without evaluating a QuerySet a second time."""

    def __init__(self):
        self.events = []

    def amount(self, order):
        fragment = pence(order)
        self.events.append((order, fragment))
        return fragment

    def resolve(self, page, body, direct):
        if not direct or len(self.events) != 1:
            return None, "unbound_output"
        order, fragment = self.events[0]
        if fragment != body:
            return None, "changed_output"
        if type(page) is not tuple or not any(order is row for row in page):
            return None, "unbound_object"
        # Reading a deferred Django attribute here could perform a new SELECT.
        key = vars(order).get("number")
        if type(key) is not str or not key:
            return None, "missing_key"
        return key, "bound"
