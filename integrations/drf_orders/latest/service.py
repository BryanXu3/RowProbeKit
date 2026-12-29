"""Local test endpoint. The two independent switches belong to this adapter."""

from django.core.cache.backends.locmem import LocMemCache
from django.urls import path
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response

from ..service import Order, OrderSerializer

store = LocMemCache("rowprobekit:latest", {})


class ReadLatest(BasePermission):
    def has_permission(self, request, view):
        return not view.early or request.user.granted

    def has_object_permission(self, request, view, obj):
        return request.user.granted and obj.buyer == request.user.buyer


class Latest(GenericAPIView):
    permission_classes = (IsAuthenticated, ReadLatest)
    serializer_class = OrderSerializer
    renderer_classes = (JSONRenderer,)
    scoped = True
    early = True

    def cache_key(self, user):
        return f"latest:{user.buyer}" if self.scoped else "latest"

    def get_queryset(self):
        return Order.objects.filter(buyer=self.request.user.buyer).order_by("-minute")

    def get(self, request):
        key = self.cache_key(request.user)
        result = store.get(key)
        if result is None:
            order = self.get_queryset()[0]
            self.check_object_permissions(request, order)
            result = {"pence": self.get_serializer(order).data["pence"]}
            store.set(key, result, timeout=None)
        return Response(result)


urlpatterns = [path("latest/", Latest.as_view())]
