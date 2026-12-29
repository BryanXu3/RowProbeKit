"""Local DRF billing view with a server-supplied inclusive visibility cutoff."""

from django.urls import path
from rest_framework.permissions import IsAuthenticated

from ..latest.service import Latest, ReadLatest


class ReadWindow(ReadLatest):
    def has_object_permission(self, request, view, obj):
        return super().has_object_permission(request, view, obj) and obj.minute <= request.user.through


class WindowLatest(Latest):
    permission_classes = (IsAuthenticated, ReadWindow)
    key_by = "cutoff"

    def cache_key(self, user):
        key = f"window:{user.buyer}"
        if self.key_by == "buyer":
            return key
        suffix = {"revision": user.revision, "cutoff": user.through}[self.key_by]
        return f"{key}:{self.key_by}:{suffix}"

    def get_queryset(self):
        return super().get_queryset().filter(minute__lte=self.request.user.through)


urlpatterns = [path("window/", WindowLatest.as_view())]
