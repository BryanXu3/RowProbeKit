"""A local billing endpoint. Keep every cache private to this test process."""

from django.core.cache.backends.locmem import LocMemCache
from django.db import models
from django.urls import path
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response

from ..windows.service import ReadWindow

store = LocMemCache("rowprobekit:ledger", {"OPTIONS": {"MAX_ENTRIES": 1024}})


class Entry(models.Model):
    order = models.CharField(primary_key=True, max_length=12)
    buyer = models.CharField(max_length=12)
    minute = models.IntegerField()
    pence = models.IntegerField()
    version = models.PositiveIntegerField(default=1)
    cancelled = models.BooleanField(default=False)

    class Meta:
        app_label = "drf_ledger"
        unique_together = (("buyer", "minute"),)


class LedgerClock(models.Model):
    buyer = models.CharField(primary_key=True, max_length=12)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        app_label = "drf_ledger"


class Total(serializers.ModelSerializer):
    class Meta:
        model = Entry
        fields = ("pence",)


class ReadActive(ReadWindow):
    def has_object_permission(self, request, view, obj):
        return not obj.cancelled and super().has_object_permission(request, view, obj)


class Billing(GenericAPIView):
    permission_classes = (IsAuthenticated, ReadActive)
    serializer_class = Total
    renderer_classes = (JSONRenderer,)
    early = True
    strategy = "direct"

    def get_queryset(self):
        user = self.request.user
        return Entry.objects.filter(buyer=user.buyer, minute__lte=user.through, cancelled=False).order_by(
            "-minute"
        )

    def cache_key(self, user, orders):
        prefix = f"billing:{self.strategy}:{user.buyer}"
        if self.strategy == "cutoff":
            return f"{prefix}:{user.through}"
        if self.strategy == "grant":
            return f"{prefix}:{user.revision}"
        if self.strategy in ("ledger", "both"):
            clock = LedgerClock.objects.values_list("revision", flat=True).get(buyer=user.buyer)
            return f"{prefix}:{clock}" if self.strategy == "ledger" else f"{prefix}:{user.revision}:{clock}"
        fields = {"row": ("order",), "version": ("order", "version")}[self.strategy]
        head = orders.values_list(*fields).first()
        if head is None:
            return None
        return prefix + ":" + ":".join(map(str, head))

    def get(self, request):
        orders = self.get_queryset()
        missing = Response({"detail": "No active order."}, status=404)
        if self.strategy != "direct":
            key = self.cache_key(request.user, orders)
            if key is None:
                return missing
            cached = store.get(key)
            if cached is not None:
                return Response(cached)
        order = orders.first()
        if order is None:
            return missing
        self.check_object_permissions(request, order)
        result = {"pence": self.get_serializer(order).data["pence"]}
        if self.strategy != "direct":
            store.set(key, result, timeout=None)
        return Response(result)


urlpatterns = [path("billing/", Billing.as_view())]
