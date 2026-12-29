"""Local order API. The service itself has no tracing or control code."""

from django.db import models
from rest_framework import serializers, viewsets
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.routers import SimpleRouter


class Order(models.Model):
    order = models.CharField(primary_key=True, max_length=12)
    buyer = models.CharField(max_length=12)
    minute = models.IntegerField()
    pence = models.IntegerField()

    class Meta:
        app_label = "drf_orders"


class OrderSerializer(serializers.ModelSerializer):
    class Meta:
        model = Order
        fields = ("order", "pence")


class OrderPage(PageNumberPagination):
    page_size = 20


class Orders(viewsets.ReadOnlyModelViewSet):
    serializer_class = OrderSerializer
    pagination_class = OrderPage
    renderer_classes = (JSONRenderer,)
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return Order.objects.filter(buyer=self.request.user.buyer).order_by("-minute")


router = SimpleRouter()
router.register("orders", Orders, basename="orders")
urlpatterns = router.urls
