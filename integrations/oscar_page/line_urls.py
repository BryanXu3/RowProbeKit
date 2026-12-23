"""Local test routes. The unmodified Oscar URL tree serves the original history."""

from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.urls import path
from oscar.apps.customer.views import OrderHistoryView
from oscar.apps.order.models import Line

from .urls import urlpatterns as shop_urls


class BatchedHistory(OrderHistoryView):
    def get_queryset(self):
        return super().get_queryset().prefetch_related("lines")


class LeanHistory(OrderHistoryView):
    def get_queryset(self):
        lines = Prefetch("lines", queryset=Line.objects.only("id", "order_id", "quantity"))
        return super().get_queryset().prefetch_related(lines)


urlpatterns = [
    path("accounts/batched-orders/", login_required(BatchedHistory.as_view()), name="batched-orders"),
    path("accounts/lean-orders/", login_required(LeanHistory.as_view()), name="lean-orders"),
    *shop_urls,
]
