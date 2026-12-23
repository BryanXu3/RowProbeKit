"""Run real, isolated SQLite lookups over synthetic fixtures."""

import sqlite3
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from rowprobekit import InputError, check_sqlite, ok
from rowprobekit.output import documents

EXACT = "SELECT status FROM records WHERE row_key = :target AND depot = :depot"
LAST = "SELECT status FROM records WHERE depot = :depot ORDER BY rowid DESC LIMIT 1"
RECORDS = {
    "fixtureA": {"depot": "north14", "status": "ready14"},
    "fixtureB": {"status": "ready14", "depot": "north14"},
    "fixtureC": {"depot": "north14", "status": "ready14"},
}
EDITS = {k: {"status": "new" + k} for k in RECORDS}
ARGS = {
    "records": RECORDS,
    "target": "fixtureA",
    "columns": ("status",),
    "edits": EDITS,
    "params": {"depot": "north14"},
}


def check(candidate=EXACT, *, reference=EXACT, **updates):
    return check_sqlite(reference, candidate, **{**ARGS, **updates})


class SQLiteLookupTests(TestCase):
    def test_rotation_and_independent_edits(self):
        original = deepcopy(ARGS)
        report = check(LAST)
        self.assertEqual(ARGS, original)
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual([c["gate"] for c in report["cases"]], ["fail", "pass", "fail"])
        self.assertEqual(report["summary"]["candidate_calls"], 24)
        evidence = report["summary"]["evidence"]
        self.assertEqual(evidence["before"]["rows"]["match"], 12)
        self.assertEqual(evidence["after"]["rows"]["mismatch"], 8)
        self.assertEqual(evidence["after"]["eligible"]["mismatch"], 4)
        for position, neighbor in [(0, "other-03"), (2, "other-02")]:
            case = report["cases"][position]
            checks = {w["id"]: w for w in case["after"]["worlds"]}
            self.assertEqual(checks["base"]["codes"], ["SOURCE_MISMATCH"])
            self.assertIn("INVARIANT_CHANGED", checks[neighbor]["codes"])
            self.assertIn("RESPONSIVE_STUCK", checks["target"]["codes"])
        self.assertEqual(check()["verdict"], "pass")

    def test_wrong_source_can_be_the_only_evidence(self):
        # Each patch moves the target ahead of the other record. The unedited
        # lookup selects the wrong row with an identical output.
        report = check(
            "SELECT status FROM records WHERE depot = :depot ORDER BY priority ASC LIMIT 1",
            records={
                "fixtureA": {**RECORDS["fixtureA"], "priority": 2},
                "fixtureB": {**RECORDS["fixtureB"], "priority": 1},
            },
            edits={
                "fixtureA": {"priority": 0, "status": "collected"},
                "fixtureB": {"priority": 3, "status": "lost"},
            },
            rotate=False,
        )
        (case,) = report["cases"]
        self.assertEqual(set(case["output_delta"].values()), {"same"})
        self.assertEqual(case["after"]["findings"], [{"probe": "base", "code": "SOURCE_MISMATCH"}])
        self.assertEqual(case["transition"], "regression")

    def test_reference_does_not_determine_correctness(self):
        broken = check(LAST, reference=LAST, rotate=False)
        self.assertEqual(broken["verdict"], "fail")
        self.assertEqual(broken["cases"][0]["transition"], "persistent")
        repaired = check(reference=LAST, rotate=False)
        self.assertEqual(repaired["verdict"], "pass")
        self.assertEqual(repaired["cases"][0]["transition"], "fixed")

    def test_zero_or_multiple_rows_never_pick_an_arbitrary_first(self):
        for predicate, bindings in (("depot = :missing", {"missing": "absent"}), ("depot = :depot", {})):
            with self.subTest(predicate=predicate):
                result = check(
                    "SELECT status FROM records WHERE " + predicate, params={**ARGS["params"], **bindings}
                )
                self.assertEqual(result["verdict"], "fail")
                for world in result["cases"][0]["after"]["worlds"]:
                    expected = {"SOURCE_MISMATCH", "MISSING_FIELDS"}
                    if world["id"] == "target":
                        expected.add("RESPONSIVE_STUCK")
                    self.assertEqual(set(world["codes"]), expected)
                documents(result)

    def test_incomplete_instrumentation_requires_review(self):
        with patch("rowprobekit.sqlite_lookup.ok", side_effect=lambda data, _sources: ok(data)):
            result = check()
        self.assertEqual(result["verdict"], "review")
        self.assertEqual(result["summary"]["evidence"]["after"]["rows"]["unknown"], 12)
        self.assertEqual(result["cases"][0]["after"]["worlds"][0]["codes"], ["SOURCE_MISSING"])

    def test_multiple_columns_type_preservation_and_literal_bindings(self):
        value = "synthetic ' OR 1=1 --"
        sql = "select status, count_2 from records\n where depot=:depot AND row_key=:target;"
        rows = {
            "a": {"status": "1", "count_2": None, "depot": value},
            "b": {"status": 1, "count_2": 3, "depot": "another"},
        }
        report = check_sqlite(
            sql,
            sql,
            records=rows,
            target="a",
            columns=("status", "count_2"),
            params={"depot": value},
            edits={"a": {"status": 1, "count_2": 0}, "b": {"count_2": None}},
        )
        self.assertEqual(report["verdict"], "pass")
        simple = "SELECT status FROM records WHERE row_key=:target"
        self.assertEqual(check(simple, reference=simple, params=None)["verdict"], "pass")

    def test_order_edits_and_bindings_are_bound_to_the_fixture(self):
        hashes = [
            check()["contract_sha256"],
            check(records=dict(reversed(RECORDS.items())))["contract_sha256"],
            check(edits={**EDITS, "fixtureC": {"status": "different"}})["contract_sha256"],
            check(params={"depot": "absent"})["contract_sha256"],
            check(rotate=False)["contract_sha256"],
        ]
        self.assertEqual(len(set(hashes)), len(hashes))
        self.assertEqual(check()["contract_sha256"], hashes[0])

    def test_every_call_uses_a_fresh_closed_memory_database(self):
        connect = sqlite3.connect
        opened = []

        def fresh(path):
            self.assertEqual(path, ":memory:")
            db = connect(path)
            opened.append(db)
            return db

        with patch("rowprobekit.sqlite_lookup.sqlite3.connect", side_effect=fresh):
            result = check(rotate=False)
        self.assertEqual(len(opened), 2 * result["summary"]["expected_calls_per_build"])
        for db in opened:
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute("SELECT 1")

    def test_reject_unsupported_sql_before_opening_a_database(self):
        with patch("rowprobekit.sqlite_lookup.sqlite3.connect") as connect:
            for invalid in (
                None,
                b"select",
                "example.db",
                "file:example.db?mode=ro",
                "ATTACH DATABASE ':memory:' AS other",
                "DELETE FROM records",
                "PRAGMA database_list",
                EXACT + "; DROP TABLE records",
                EXACT + " -- comment",
                EXACT + " UNION SELECT :target",
                EXACT + " GROUP BY status",
                EXACT + " LIMIT 2",
                EXACT + " ORDER BY random()",
                EXACT + " ORDER BY absent",
                EXACT + " " * 2049,
                EXACT + " AND depot = :depot" * 15,
                EXACT.replace("records", "sqlite_schema"),
                EXACT.replace("records", "records JOIN records"),
                EXACT.replace(":target", "'fixtureA'"),
                EXACT.replace(":target", "?"),
                EXACT.replace("row_key", "missing"),
                EXACT.replace("row_key", "rowid"),
                EXACT.replace("status", "*"),
                EXACT.replace("status", "row_key"),
                EXACT.replace("status", "rowid, status"),
                EXACT.replace("status", "depot AS status"),
                EXACT.replace("status", ":target AS rowid, status"),
                EXACT.replace("status", "max(status)"),
                EXACT.replace("status", "coalesce(status, :target)"),
                EXACT.replace("status", "DISTINCT status"),
            ):
                with self.subTest(invalid=invalid), self.assertRaises(InputError):
                    check(invalid)
            with self.assertRaises(InputError):
                check(reference="SELECT count(*) FROM records")
            connect.assert_not_called()

    def test_reject_bad_schema_and_bindings(self):
        for updates in (
            {"target": "missing"},
            {"target": []},
            {"name": "not public"},
            {"rotate": 1},
            {"records": {}},
            {"records": {"a": {}}},
            {"records": {f"k{k}": {} for k in range(32)}},
            {"records": {**RECORDS, "fixtureB": {"status": "ready14"}}},
            {"columns": "status"},
            {"columns": ()},
            {"columns": ("status", "status")},
            {"columns": ("absent",)},
            {"params": {}},
            {"params": []},
            {"params": {"target": "fixtureB", "depot": "north14"}},
            {"params": {"depot": "north14", "unused": 1}},
            {"params": {"depot": False}},
            {"params": {"depot": "x" * 65_536}},
            {"params": {"depot": 1 << 54}},
            {"edits": {}},
            {"edits": {**EDITS, "fixtureB": {}}},
            {"edits": {**EDITS, "fixtureA": {"depot": "south"}}},
            {"edits": {**EDITS, "fixtureB": {"status": "ready14"}}},
            {"edits": {**EDITS, "fixtureB": {"missing": 1}}},
            {"edits": {**EDITS, "fixtureB": {"status": []}}},
            {"edits": {**EDITS, "fixtureA": {"status": True}}},
        ):
            with self.subTest(updates=tuple(updates)), self.assertRaises(InputError):
                check(**updates)
        for field in ("ROWID", "oid", "_rowid_", "Row_Key", "status;", "Status", 'x" TEXT', "a" * 49):
            with self.subTest(field=field), self.assertRaises(InputError):
                check(records={k: {**row, field: "x"} for k, row in RECORDS.items()})

    def test_reports_and_errors_omit_data_and_sql(self):
        for text in documents(check(LAST)).values():
            for marker in (*RECORDS, "ready14", "north14", "newfixtureA", EXACT, LAST):
                self.assertNotIn(marker, text)
        with self.assertRaises(InputError) as raised:
            check(EXACT + " /* private-marker */")
        self.assertNotIn("private-marker", str(raised.exception))
        with patch(
            "rowprobekit.sqlite_lookup.sqlite3.connect",
            side_effect=sqlite3.OperationalError("private-marker"),
        ):
            with self.assertRaises(InputError) as raised:
                check()
        self.assertNotIn("private-marker", str(raised.exception))
