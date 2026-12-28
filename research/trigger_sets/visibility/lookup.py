"""The same one-row lookup on both database backends, after Django setup."""

from django.db import models

QUERIES = ("reuse", "clone", "fresh")


class Order(models.Model):
    id = models.IntegerField(primary_key=True)
    pence = models.IntegerField()

    class Meta:
        app_label = "visibility"
        db_table = "orders"
        managed = False


def latest_tool(strategy):
    """The read-only tool receives neither a phase nor the writer."""
    if strategy not in QUERIES:
        raise ValueError("Unknown query strategy")
    query = None

    def latest():
        nonlocal query
        if query is None or strategy == "fresh":
            query = Order.objects.order_by("-id")[:1]
        elif strategy == "clone":
            query = query.all()
        # Iteration evaluates this very QuerySet. Indexing an unevaluated one may clone it.
        (order,) = query
        return order

    return latest
