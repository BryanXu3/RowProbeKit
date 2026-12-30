"""Follow a real serializer price and a row revision into a private cache entry."""

from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from unittest.mock import patch

from django.db import connection
from rest_framework.renderers import JSONRenderer
from rest_framework.test import APIClient

from ..observer import observe
from ..protocol import require
from ..replay import Selects
from . import service


class Queries(Selects):
    def __init__(self):
        super().__init__()
        self.amount = 0

    def __call__(self, execute, sql, params, many, context):
        projection = sql.split(" FROM ", 1)[0]
        self.amount += int('."pence"' in projection)
        return super().__call__(execute, sql, params, many, context)


@dataclass(frozen=True)
class Origin:
    order: str | None = None
    version: int | None = None


@contextmanager
def observed():
    """Capture the revision at load and reject edits between load and serialization."""
    revisions = {}
    load = service.Entry.from_db

    def remember(cls, db, field_names, values):
        obj = load(db, field_names, values)
        revisions[id(obj)] = vars(obj).get("version")
        return obj

    with (
        patch.object(service.Entry, "from_db", classmethod(remember)),
        observe(service.Billing, service.Entry) as trace,
    ):

        def bind(pence):
            if len(trace.loaded) != 1:
                return Origin()
            obj, label, buyer, _ = trace.loaded[0]
            alias = trace.source(buyer, label, pence)
            if alias is None:
                return Origin()
            token = revisions.get(id(obj))
            current = vars(obj).get("version")
            if type(token) is not int or type(current) is not int or current != token:
                return Origin(alias)
            return Origin(alias, token)

        yield bind


class CacheCapture:
    """The watched arm stores the evidence alongside the value. No key parsing."""

    def __init__(self, store, bind):
        self.store = store
        self.bind = bind
        self.event = "skipped"
        self.wrote = False
        self.origin = Origin()

    def get(self, key):
        require(self.event == "skipped", "Multiple lookups")
        value = self.store.get(key)
        self.event = "miss" if value is None else "hit"
        if self.bind and value is not None:
            value, self.origin = value
        return value

    def set(self, key, value, timeout):
        require(self.event == "miss" and not self.wrote, "Unmatched cache write")
        self.wrote = True
        if self.bind:
            self.origin = self.bind(value["pence"])
            value = (value, self.origin)
        self.store.set(key, value, timeout=timeout)


@dataclass(frozen=True)
class Observation:
    status: int
    content: bytes
    event: str
    wrote: bool
    meta: int
    amount: int
    origin: Origin

    @property
    def public(self):
        return self.status, self.content, self.event, self.wrote, self.meta, self.amount


def capture(user, watched):
    client = APIClient()
    client.force_authenticate(user=user)
    count = Queries()
    with observed() if watched else nullcontext() as bind:
        tape = CacheCapture(service.store, bind)
        connection.connection.set_trace_callback(count.trace)
        try:
            with connection.execute_wrapper(count), patch.object(service, "store", tape):
                response = client.get("/billing/", HTTP_ACCEPT="application/json")
        finally:
            connection.connection.set_trace_callback(None)
        require(count.orm == count.driver and not count.unrecognized, "Unexpected SQL")
        require(type(response.accepted_renderer) is JSONRenderer, "Unexpected writer")
        require(response["Content-Type"] == "application/json", "Unexpected response type")
        if response.status_code == 200:
            amount = response.data["pence"]
            require(type(amount) is int and response.content == b'{"pence":%d}' % amount, "Bad body")
            if bind and tape.event == "skipped":
                tape.origin = bind(amount)
        else:
            require(response.status_code in (403, 404) and not tape.wrote, "Unexpected response")
        return Observation(
            response.status_code,
            response.content,
            tape.event,
            tape.wrote,
            count.orm - count.amount,
            count.amount,
            tape.origin,
        )
