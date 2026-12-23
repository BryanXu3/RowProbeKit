"""Negative controls for v1 contracts and local capture files."""

import json
from copy import deepcopy
from unittest import TestCase

from rowprobekit import InputError, canonical, capture, compare, loads, ok, validate
from rowprobekit.spec import LIMIT

CASE = {
    "id": "one",
    "tool": "query",
    "args": {"a": "中文"},
    "expect": {"result": True},
    "probes": [
        {"id": "outside", "kind": "invariant"},
        {"id": "inside", "kind": "responsive", "expect": {"result": False}},
    ],
}
SPEC = {"format": "rowprobekit/v1", "name": "test", "cases": [CASE]}


class FormatTests(TestCase):
    def test_exact_values_and_utf8(self):
        self.assertEqual(canonical({"b": True, "a": "中文"}), b'{"a":"' + "中文".encode() + b'","b":true}')
        self.assertNotEqual(canonical(1), canonical(True))
        self.assertNotEqual(canonical(["a", "b"]), canonical(["b", "a"]))
        self.assertEqual(loads(canonical(SPEC)), SPEC)
        self.assertEqual(validate(SPEC), validate(loads(json.dumps(SPEC, indent=4))))
        self.assertEqual(validate(SPEC), validate(dict(reversed(SPEC.items()))))
        self.assertNotEqual(validate(SPEC), validate({**SPEC, "name": "different"}))

    def test_invalid_json(self):
        for bad in (
            b"\xff",
            b"",
            b"[]",
            b"null",
            b'{"s":1,"s":2}',
            b'{"nested":{"a":1,"\\u0061":2}}',
            b'{"n":NaN}',
            b'{"n":Infinity}',
            b'{"n":0.0}',
            b'{"n":2e1}',
            b'{"s":"\\ud800"}',
            b'{"n":-9007199254740992}',
            b"{bad}",
            " " * (LIMIT + 1),
            {"id": 1},
        ):
            with self.subTest(kind=str(type(bad))), self.assertRaises(InputError):
                loads(bad)
        loop = []
        loop.append(loop)
        for bad in (loop, {3: True}, 1.0, 2**53, b"b", {"x": object()}, ["x" * 1_000_000] * 10):
            with self.assertRaises(InputError):
                canonical(bad)
        self.assertEqual(loads('{"v":9007199254740991}')["v"], 2**53 - 1)

    def test_invalid_specs(self):
        for update in (
            {"format": "other"},
            {"name": "x" * 49},
            {"name": "x / foo"},
            {"cases": []},
            {"cases": [CASE, CASE]},
            {"unexpected": None},
            {"fixture_sha256": "X" * 64},
        ):
            with self.subTest(update=update), self.assertRaises(InputError):
                validate({**SPEC, **update})
        other, own = CASE["probes"]
        for update in (
            {"id": "_x"},
            {"tool": "not a tool"},
            {"args": []},
            {"expect": {}},
            {"expect": False},
            {"sources": []},
            {"sources": ["aaa", "aaa"]},
            {"sources": ["x", True]},
            {"probes": None},
            {"probes": [other]},
            {"probes": [own]},
            {"probes": [other, own, own]},
            {"probes": [other, {**own, "id": "base"}]},
            {"probes": [other, {**own, "kind": "unknown"}]},
            {"probes": [other, {**own, "expect": CASE["expect"]}]},
            {"probes": [other, {"id": "own", "kind": "responsive"}]},
            {"probes": [other, own, {"id": "reject", "kind": "deny", "expect": {"s": True}}]},
            {"probes": [{**other, "expect": {}}, own]},
        ):
            with self.subTest(update=update), self.assertRaises(InputError):
                validate({**SPEC, "cases": [{**CASE, **update}]})

    def test_capture_keys_and_ids(self):
        def observe(_case, probe, *_):
            return ok({"result": probe != "inside"})

        left = capture(SPEC, "v1", observe)
        right = capture(SPEC, "v2", observe)
        self.assertEqual(compare(SPEC, left, right)["verdict"], "pass")
        with self.assertRaises(InputError):
            compare(SPEC, left, left)
        for update in (
            {"format": "other"},
            {"build": "untrusted text"},
            {"events": {}},
            {"contract_sha256": "0" * 64},
            {"extra": "x"},
            {"events": right["events"] * 2},
        ):
            with self.assertRaises(InputError):
                compare(SPEC, left, {**right, **update})
        for update in (
            {"case": "absent"},
            {"probe": "absent"},
            {"attempt": True},
            {"attempt": 0},
            {"note": "private"},
            {"result": {"status": "denied", "data": {}}},
            {"result": {"status": "unavailable", "sources": []}},
            {"result": {"status": "unknown"}},
            {"result": ok({}, ["a", "a"])},
            {"result": ok([], [])},
            {"result": ok({}, ["?"])},
            {"result": None},
        ):
            wrong = deepcopy(right)
            wrong["events"][0].update(update)
            with self.subTest(update=update), self.assertRaises(InputError):
                compare(SPEC, left, wrong)

    def test_world_limit(self):
        many = [{**CASE, "id": f"c{i}"} for i in range(341)]
        validate({**SPEC, "cases": many})
        with self.assertRaisesRegex(InputError, "contexts"):
            validate({**SPEC, "cases": [*many, CASE]})
