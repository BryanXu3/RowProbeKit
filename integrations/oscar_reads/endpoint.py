"""Local support desk fixture. The deliberate read variants belong to this code, not Oscar."""

MODES = ("exact", "wide", "late", "split", "mixed", "amount")
DENIED = ("denied", None, None)


def _history(shop, buyer):
    """Use the same customer boundary as Shop.lookup for the two alternate projections."""
    from django.test import RequestFactory
    from oscar.apps.customer.views import OrderHistoryView

    request = RequestFactory().get("/accounts/orders/")
    request.user = shop._users[buyer]
    view = OrderHistoryView()
    view.setup(request)
    view.form = view.form_class()
    return view.get_queryset().order_by("-date_placed")


def make(mode, shop, cache):
    """Return a latest-order handler. Its reply is (status, pence, displayed order number)."""
    if mode not in MODES:
        raise ValueError(f"Unknown read mode: {mode}")

    def handle(request):
        if mode != "late" and request["scope"] != "full":
            return DENIED

        buyer = request["buyer"]
        if mode in ("split", "mixed"):
            key = (buyer, 1) if mode == "split" else 1
            try:
                row = cache[key]
            except KeyError:
                row = shop.lookup(buyer, 1)
                cache[key] = row
            # The support UI labels the amount with the current ticket, even on a cache hit.
            return "ok", row[1], request["ticket"]

        if mode == "amount":
            total = _history(shop, buyer).values_list("total_incl_tax", flat=True)[0]
            return "ok", int(total * 100), None

        if mode == "wide":
            rows = list(_history(shop, buyer).values_list("number", "total_incl_tax")[:2])
            order, total = rows[0]
            return "ok", int(total * 100), order

        order, pence = shop.lookup(buyer, 1)
        if mode == "late" and request["scope"] != "full":
            return DENIED
        return "ok", pence, order

    return handle
