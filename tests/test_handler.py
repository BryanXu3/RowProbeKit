"""Exercise the public handler adapter using real in-memory SQLite result rows."""

import json
import sqlite3
import unittest
from copy import deepcopy
from unittest.mock import patch

from rowprobekit import (
    InputError,
    LookupRefused,
    SQLiteTrial,
    check_sqlite_handler,
    fingerprint,
    pin,
    review,
    validate_review,
)
from rowprobekit.output import documents

ONE = "SELECT row_key, state FROM records WHERE ticket = :ticket"
ALL = "SELECT row_key, state, ticket FROM records ORDER BY ticket"


def fixture(**changes):
    request = {"ticket": "private-1", "allowed": True}
    return {
        "records": {
            "private-a": {"ticket": "private-1", "state": "private-open"},
            "private-b": {"state": "private-open", "ticket": "private-2"},
            "private-c": {"ticket": "private-3", "state": "private-open"},
        },
        "target": "private-a",
        "request": request,
        "edits": {
            "private-a": {"state": "private-closed"},
            "private-b": {"state": "private-lost"},
            "private-c": {"state": "private-late"},
        },
        "expected": {"state": "private-open"},
        "changed": {"state": "private-closed"},
        "denials": {"revoked": {**request, "allowed": False}},
        **changes,
    }


def exact(db, request):
    if not request["allowed"]:
        raise LookupRefused("private-reason")
    return {"state": db.execute(ONE, request).fetchone()[1]}


def filtered(db, request):
    if not request["allowed"]:
        raise LookupRefused("private-reason")
    rows = db.execute(ALL).fetchall()
    return {"state": next(row[1] for row in rows if row[2] == request["ticket"])}


def check(candidate, **options):
    return check_sqlite_handler(exact, candidate, **fixture(**options))


def condition(report, name="base"):
    return next(w for w in report["cases"][0]["after"]["worlds"] if w["id"] == name)


class SQLiteHandlerTests(unittest.TestCase):
    def test_text_factory_cannot_merge_two_distinct_keys_into_a_pass(self):
        def reference(db, request):
            row = db.execute("SELECT row_key, n FROM records WHERE seq = 1").fetchone()
            return {"n": row[1]}

        def folded(db, request):
            db.text_factory = lambda raw: raw.decode().lower()
            rows = db.execute("SELECT row_key, n FROM records ORDER BY seq").fetchall()
            return {"n": rows[0][1]}

        report = check_sqlite_handler(
            reference,
            folded,
            records={"a": {"seq": 1, "n": 0}, "A": {"seq": 2, "n": 0}},
            target="a",
            request={},
            edits={"a": {"n": 1}, "A": {"n": 2}},
            expected={"n": 0},
            changed={"n": 1},
        )
        self.assertEqual(report["verdict"], "review")
        self.assertEqual([item["unknown"] for item in condition(report)["fetches"]], [2, 2])

    def test_only_rows_delivered_to_python_count(self):
        # All three rows satisfy the query, but none cross the boundary until a fetch.
        for style, row_type in (("tuple", tuple), ("row", sqlite3.Row)):
            for fetch in ("one", "many", "iteration"):
                seen = []

                def first(db, request, mode=fetch, types=seen):
                    if not request["allowed"]:
                        raise LookupRefused()
                    db.execute(ALL).close()
                    if mode == "one":
                        row = db.execute(ALL).fetchone()
                    elif mode == "many":
                        (row,) = db.cursor().execute(ALL).fetchmany(1)
                    else:
                        row = next(db.cursor(factory=sqlite3.Cursor).execute(ALL))
                    types.append(type(row))
                    return {"state": row["state"] if isinstance(row, sqlite3.Row) else row[1]}

                with self.subTest(style=style, fetch=fetch):
                    report = check(first, row_style=style)
                    self.assertEqual(report["verdict"], "pass")
                    self.assertEqual(seen, [row_type] * 8)
                    self.assertEqual([s["count"] for s in condition(report)["fetches"]], [1, 1])

    def test_python_filter_keeps_every_output_but_fetches_extra_rows(self):
        report = check(filtered)
        (case,) = report["cases"]
        self.assertEqual(case["transition"], "regression")
        self.assertEqual(set(case["output_delta"].values()), {"same"})
        for world in case["after"]["worlds"]:
            if world["kind"] == "deny":
                self.assertEqual(world["verdict"], "pass")
                continue
            self.assertEqual(world["codes"], ["SOURCE_MISMATCH"])
            rows = [(s["count"], s["matched"], s["other"]) for s in world["fetches"]]
            self.assertEqual(rows, [(3, 1, 2)] * 2)

    def test_repeated_reads_of_the_same_key_accumulate_across_cursors(self):
        def twice(db, request):
            exact(db, request)
            return exact(db, request)

        report = check(twice)
        self.assertEqual(report["verdict"], "pass")
        rows = [(s["count"], s["matched"]) for s in condition(report)["fetches"]]
        self.assertEqual(rows, [(2, 1)] * 2)

    def test_rotation_exposes_first_row_lookup_with_equal_initial_values(self):
        def first(db, request):
            if not request["allowed"]:
                raise LookupRefused()
            return {"state": db.execute("SELECT row_key, state FROM records ORDER BY rowid").fetchone()[1]}

        self.assertEqual(check(first)["verdict"], "pass")
        report = check(first, rotate=True)
        self.assertEqual([c["gate"] for c in report["cases"]], ["pass", "fail", "fail"])
        for case, edit in zip(report["cases"][1:], ("other-02", "other-03"), strict=True):
            worlds = {w["id"]: w for w in case["after"]["worlds"]}
            self.assertEqual(case["output_delta"]["base"], "same")
            self.assertEqual(worlds["base"]["codes"], ["SOURCE_MISMATCH"])
            self.assertIn("INVARIANT_CHANGED", worlds[edit]["codes"])
            self.assertIn("RESPONSIVE_STUCK", worlds["target"]["codes"])

    def test_presence_is_boolean_and_disabled_by_default(self):
        default = SQLiteTrial(**fixture())
        disabled = SQLiteTrial(**fixture(presence=False))
        self.assertEqual(default.contract, disabled.contract)
        probes = default.contract["cases"][0]["probes"]
        self.assertEqual([p["id"] for p in probes], ["other-02", "other-03", "target", "revoked"])
        for flag in (0, 1, None, "true"):
            with self.subTest(flag=flag), self.assertRaises(InputError):
                SQLiteTrial(**fixture(presence=flag))

    def test_presence_with_two_rows_adds_only_one_distinct_removal(self):
        data = fixture(presence=True)
        del data["records"]["private-c"]
        del data["edits"]["private-c"]
        trial = SQLiteTrial(**data)
        report = trial.compare(exact, exact)
        self.assertEqual(report["verdict"], "pass")
        worlds = report["cases"][0]["after"]["worlds"]
        self.assertEqual([w["id"] for w in worlds], ["base", "other-02", "target", "alone", "revoked"])
        before = trial.capture("probe", filtered)
        alone = [e["result"]["fetch"]["keys"] for e in before["events"] if e["probe"] == "alone"]
        self.assertEqual(alone, [["private-a"], ["private-a"]])

    def test_presence_removes_each_neighbor_in_order_then_keeps_only_the_target(self):
        data = fixture(presence=True)
        # Place the target in the middle to exercise the original record numbers.
        order = ("private-b", "private-a", "private-c")
        data["records"] = {key: data["records"][key] for key in order}
        trial = SQLiteTrial(**data)
        probes = trial.contract["cases"][0]["probes"]
        self.assertEqual(
            [p["id"] for p in probes],
            ["other-01", "other-03", "target", "without-01", "without-03", "alone", "revoked"],
        )
        expected = {
            "without-01": ["private-a", "private-c"],
            "without-03": ["private-a", "private-b"],
            "alone": ["private-a"],
        }
        self.assertTrue(all(p["kind"] == "invariant" for p in probes if p["id"] in expected))
        # This handler fetches all rows, so its private capture reveals the actual remaining keys.
        events = trial.capture("probe", filtered)["events"]
        for attempt in (1, 2):
            found = {
                e["probe"]: e["result"]["fetch"]["keys"]
                for e in events
                if e["attempt"] == attempt and e["probe"] in expected
            }
            self.assertEqual(found, expected)

    def test_projection_without_a_unique_key_needs_review(self):
        for sql in (
            "SELECT state FROM records WHERE ticket=:ticket",
            "SELECT state, row_key, row_key FROM records WHERE ticket=:ticket",
        ):

            def projected(db, request, query=sql):
                if not request["allowed"]:
                    raise LookupRefused()
                return {"state": db.execute(query, request).fetchone()[0]}

            with self.subTest(query=sql):
                report = check(projected)
                self.assertEqual(report["verdict"], "review")
                self.assertEqual(condition(report)["codes"], ["SOURCE_MISSING"])
                self.assertEqual([s["unknown"] for s in condition(report)["fetches"]], [1, 1])

    def test_denied_request_counts_a_fetched_aggregate_but_not_its_inputs(self):
        def late(db, request):
            if not request["allowed"]:
                db.execute("SELECT COUNT(*) FROM records").fetchone()
                raise LookupRefused()
            return exact(db, request)

        refusal = condition(check(late), "revoked")
        self.assertEqual(refusal["value"], "match")
        self.assertEqual(refusal["codes"], ["SOURCE_MISMATCH"])
        self.assertEqual([(s["count"], s["unknown"]) for s in refusal["fetches"]], [(1, 1)] * 2)

    def test_dedicated_refusal_is_distinct_from_a_wrong_decision_or_fault(self):
        class Ineligible(Exception):
            pass

        def authorized(db, request):
            if not request["allowed"]:
                raise Ineligible("private-reason")
            return exact(db, request)

        def always_refuse(db, request):
            raise Ineligible("private-reason")

        def always_allow(db, request):
            return exact(db, {**request, "allowed": True})

        trial = SQLiteTrial(**fixture(refused=Ineligible))
        report = trial.compare(authorized, always_refuse)
        self.assertEqual(condition(report)["codes"], ["UNEXPECTED_DENIAL"])
        self.assertEqual(condition(report, "revoked")["verdict"], "pass")
        self.assertNotIn("private-", json.dumps(report))
        report = trial.compare(authorized, always_allow)
        self.assertIn("DENIAL_NOT_ENFORCED", condition(report, "revoked")["codes"])
        # The default exception is not this application's configured refusal.
        with self.assertRaises(InputError) as error:
            trial.capture("candidate", exact)
        self.assertNotIn("private-", str(error.exception))

    def test_application_fault_closes_the_database_and_omits_private_details(self):
        opened = []

        def failed(db, request):
            opened.append(db)
            raise ValueError(f"private-error on {request['ticket']}")

        with self.assertRaises(InputError) as error:
            check(failed)
        self.assertNotIn("private-", str(error.exception))
        (db,) = opened
        with self.assertRaises(sqlite3.ProgrammingError):
            db.cursor()

    def test_timeout_preserves_evidence_collected_before_it(self):
        for fetch, expected in ((False, "review"), (True, "fail")):

            def timeout(db, request, read=fetch):
                if request["allowed"]:
                    return exact(db, request)
                if read:
                    db.execute(ONE, request).fetchone()
                raise TimeoutError("private-timeout")

            with self.subTest(fetch=fetch):
                report = check(timeout)
                self.assertEqual(report["verdict"], expected)
                refusal = condition(report, "revoked")
                self.assertIn("UNAVAILABLE", refusal["codes"])
                self.assertEqual("SOURCE_MISMATCH" in refusal["codes"], fetch)
                self.assertEqual(
                    [(s["status"], s["count"]) for s in refusal["fetches"]],
                    [("unavailable", int(fetch))] * 2,
                )

    def test_replacing_a_row_factory_cannot_certify_an_empty_refusal(self):
        for where in ("connection", "cursor"):

            def replaced(db, request, scope=where):
                if request["allowed"]:
                    return exact(db, request)
                if scope == "connection":
                    db.row_factory = sqlite3.Row
                    cursor = db.execute(ONE, request)
                else:
                    cursor = db.execute(ONE, request)
                    cursor.row_factory = None
                cursor.fetchone()
                raise LookupRefused()

            with self.subTest(scope=where):
                report = check(replaced)
                self.assertEqual(report["verdict"], "review")
                refusal = condition(report, "revoked")
                self.assertEqual(refusal["codes"], ["SOURCE_MISSING"])
                self.assertEqual([slot["complete"] for slot in refusal["fetches"]], [False, False])

    def test_per_call_memory_databases_and_requests_are_isolated(self):
        args = fixture()
        args["request"]["meta"] = []
        args["denials"]["revoked"]["meta"] = ["revoked"]
        original = deepcopy(args)
        trial = SQLiteTrial(**args)
        trial.contract["cases"].clear()
        args["records"].clear()
        args["request"]["meta"].append("external")
        connections, requests = [], []

        def mutate(db, request):
            connections.append(db)
            requests.append(deepcopy(request))
            request["meta"].append("internal")
            return exact(db, request)

        with patch.object(sqlite3, "connect", wraps=sqlite3.connect) as connect:
            report = trial.compare(mutate, mutate)
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual(len(set(connections)), 20)
        self.assertEqual([call.args[0] for call in connect.call_args_list], [":memory:"] * 20)
        self.assertEqual(requests.count(original["request"]), 16)
        self.assertEqual(requests.count(original["denials"]["revoked"]), 4)
        for db in connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                db.cursor()

    def test_custom_schema_preserves_text_integer_boolean_and_nullable_cells(self):
        def read(db, request):
            cursor = db.execute(
                "SELECT code, stock, ready, note, TicketId AS TICKETID FROM inventory WHERE code=?",
                (request["code"],),
            )
            return {"values": list(cursor.fetchone()[:4])}

        row = {"code": "001", "stock": 7, "ready": False, "note": None}
        report = check_sqlite_handler(
            read,
            read,
            table="inventory",
            key="TicketId",
            records={"a": row, "b": {**row, "code": "002"}},
            target="a",
            request={"code": "001"},
            edits={"a": {"stock": -2, "ready": True, "note": "late"}, "b": {"stock": 8}},
            expected={"values": ["001", 7, 0, None]},
            changed={"values": ["001", -2, 1, "late"]},
        )
        self.assertEqual(report["verdict"], "pass")

    def test_invalid_schema_edits_and_requests_are_rejected_before_execution(self):
        data = fixture()
        for changes in (
            {"target": "missing"},
            {"key": "STATE"},
            {"key": "RowId"},
            {"table": "sqlite_test"},
            {"row_style": "dict"},
            {"rotate": 1},
            {"records": {**data["records"], "private-b": {"state": "private-open"}}},
            {"request": {"value": "x" * 65536}},
            {"edits": {}},
            {"denials": {"revoked": data["request"]}},
            {"denials": {"target": {}}},
            {"changed": data["expected"]},
            {"refused": Exception},
            {"refused": TimeoutError},
            {"refused": sqlite3.Error},
        ):
            with self.subTest(changes=changes.keys()), self.assertRaises(InputError):
                SQLiteTrial(**fixture(**changes))
        for edit in ({}, {"state": "private-open"}, {"absent": "x"}, {"state": 5}, {"state": []}):
            with self.subTest(edit=edit), self.assertRaises(InputError):
                SQLiteTrial(**fixture(edits={**data["edits"], "private-b": edit}))

    def test_private_captures_work_with_pin_review_and_report_exports(self):
        def surface(build):
            grant = {
                "role": "reader",
                "system": "desk",
                "feature": "ticket",
                "field": "state",
                "action": "read",
                "region": "east",
            }
            tool = {"id": "lookup", "definition": {"name": "private-tool"}, "grants": [grant]}
            return {"format": "rowprobekit/surface-v1", "build": build, "tools": [tool]}

        trial = SQLiteTrial(**fixture())
        before = trial.capture("reference", exact)
        after = trial.capture("candidate", filtered)
        self.assertIn("private-", json.dumps(after))
        lock = pin(trial.contract, before, surface("reference"))
        receipt = review(
            trial.contract, before, after, lock, surface("candidate"), expected_lock=fingerprint(lock)
        )
        validate_review(receipt)
        self.assertEqual(receipt["verdict"], "fail")
        self.assertEqual(receipt["behavior"], check(filtered))
        self.assertNotIn("private-", json.dumps(receipt))
        for text in documents(receipt["behavior"]).values():
            self.assertNotIn("private-", text)
