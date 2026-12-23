"""Local aggregate views for Oscar's unchanged order history template."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum
from django.urls import path
from oscar.apps.customer.views import OrderHistoryView
from oscar.apps.order.models import Line

from .line_urls import urlpatterns as line_urls
from .rollup_store import ROUTES


@dataclass(frozen=True, slots=True)
class _OrderRow:
    number: str
    num_items: int
    total_incl_tax: Decimal
    currency: str
    date_placed: datetime


class RollupHistory(OrderHistoryView):
    method = "sum"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        orders = list(context["orders"])
        if self.method == "history":
            # The control joins the same buyer's orders without fetching extra headers.
            lines = Line.objects.filter(order__user=self.request.user)
        else:
            lines = Line.objects.filter(order_id__in=[order.pk for order in orders])
        aggregate = Count("id") if self.method == "count" else Sum("quantity")
        grouped = lines.order_by().values("order_id").annotate(units=aggregate)
        units = {row["order_id"]: row["units"] for row in grouped}
        context["orders"] = [
            _OrderRow(
                order.number, units[order.pk], order.total_incl_tax, order.currency, order.date_placed
            )
            for order in orders
        ]
        return context


urlpatterns = [
    path(f"accounts/{route}/", login_required(RollupHistory.as_view(method=method)), name=route)
    for method, route in ROUTES.items()
] + line_urls
