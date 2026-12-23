"""Use the installed shop's complete URL tree, including customer:order-list."""

from django.apps import apps

urlpatterns = apps.get_app_config("oscar").get_urls()
