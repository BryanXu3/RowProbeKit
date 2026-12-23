"""Independent selection checks and privacy boundaries for the local pool CLI."""

import argparse
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from rowprobekit.cli import _private_file
from rowprobekit.pairing import add_pairs, execute_pairs, match_replies
from rowprobekit.spec import InputError, load

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/reply-pool.json"


def pool(values):
    return {
        "format": "rowprobekit/reply-pool-v1",
        "records": [{"id": f"obj{i}", "expect": {"value": v}} for i, v in enumerate(values)],
    }


class ReplyPairTests(TestCase):
    def test_example_first_seen_order_controls_and_no_mutation(self):
        source = load(EXAMPLE)
        original = deepcopy(source)
        expected = {
            "format": "rowprobekit/reply-pairs-v1",
            "summary": {
                "records": 8,
                "possible_pairs": 28,
                "equal_pairs": 5,
                "equal_groups": 3,
                "matched_pairs": 3,
                "rotated_pairs": 3,
            },
            "matched": [["b001", "b005"], ["b002", "b003"], ["b004", "b008"]],
            "rotated": [["b001", "b003"], ["b002", "b008"], ["b004", "b005"]],
        }
        actual = match_replies(source)
        self.assertEqual(actual, expected)
        self.assertTrue(all(type(n) is int for n in actual["summary"].values()))
        actual["matched"][0].reverse()
        self.assertEqual(source, original)
        self.assertEqual(match_replies(source), expected)
        source["records"][4]["expect"]["pence"] += 1
        changed = match_replies(source, limit=2)
        self.assertEqual(changed["matched"], [["b001", "b007"], ["b002", "b003"]])
        self.assertEqual(changed["rotated"], [["b001", "b003"], ["b002", "b007"]])
        self.assertEqual(changed["summary"]["equal_pairs"], 3)

    def test_small_pools_against_naive_pair_enumeration(self):
        for values in product(range(3), repeat=6):
            pairs = [(i, j) for i, j in combinations(range(6), 2) if values[i] == values[j]]
            first = {}
            for i, j in pairs:
                first.setdefault(values[i], [f"obj{i}", f"obj{j}"])
            result = match_replies(pool(values), limit=2)
            matched = list(first.values())[:2]
            self.assertEqual(result["matched"], matched)
            self.assertEqual(result["summary"]["equal_pairs"], len(pairs))
            self.assertEqual(result["summary"]["equal_groups"], len(first))
            controls = []
            if len(matched) == 2:
                (a, b), (c, d) = matched
                controls = [[a, d], [c, b]]
            self.assertEqual(result["rotated"], controls)

    def test_full_reply_equality_is_typed_and_keeps_array_order(self):
        replies = [
            {"b": {"x": 1, "y": None}, "a": [True, 0]},
            {"a": [1, 0], "b": {"y": None, "x": 1}},
            {"a": [0, True], "b": {"y": None, "x": 1}},
            {"a": [True, False], "b": {"y": None, "x": 1}},
            {"a": [True, 0], "b": {"y": None, "x": "1"}},
            {"a": [True, 0], "b": {"y": None, "x": 1}},
        ]
        result = match_replies(pool(replies))
        self.assertEqual(result["matched"], [["obj0", "obj5"]])
        self.assertEqual(result["summary"]["equal_pairs"], 1)
        self.assertEqual(result["rotated"], [])

    def test_empty_singleton_unique_and_one_selected_group(self):
        for values in ([], [0], [False, 0, "0", None, True, 1, "1"]):
            result = match_replies(pool(values))
            self.assertEqual(result["summary"]["records"], len(values))
            self.assertEqual(result["summary"]["equal_groups"], 0)
            self.assertEqual(result["matched"], [])
            self.assertEqual(result["rotated"], [])
        result = match_replies(pool([2, 1, 1, 2]), limit=1)
        self.assertEqual(result["matched"], [["obj0", "obj3"]])
        self.assertEqual(result["rotated"], [])
        self.assertEqual(result["summary"]["equal_groups"], 2)

    def test_limit_does_not_truncate_statistics_or_validation(self):
        source = pool(list(range(30)) * 2)
        alias = "A_-" + "9" * 45
        source["records"][0]["id"] = alias
        result = match_replies(source)
        self.assertEqual(result["summary"]["equal_groups"], 30)
        self.assertEqual(result["summary"]["matched_pairs"], 24)
        self.assertEqual(result["summary"]["rotated_pairs"], 24)
        self.assertEqual(result["matched"][0], [alias, "obj30"])
        self.assertEqual(result["rotated"][-1], ["obj23", "obj30"])
        self.assertEqual(len(match_replies(source, limit=100)["matched"]), 30)
        source["records"][-1]["id"] = alias
        with self.assertRaises(InputError):
            match_replies(source, limit=1)
        for bad in (True, False, 0, -1, None, 1.5, "2", []):
            with self.subTest(limit=bad), self.assertRaises(InputError):
                match_replies(pool([]), limit=bad)

    def test_large_single_group_counts_more_than_two_billion_pairs(self):
        size = 65_537
        result = match_replies(pool([1] * size))
        self.assertEqual(result["summary"]["possible_pairs"], 2_147_516_416)
        self.assertEqual(result["summary"]["equal_pairs"], 2_147_516_416)
        self.assertEqual(result["matched"], [["obj0", "obj1"]])
        self.assertEqual(result["rotated"], [])

    def test_malformed_documents_and_aliases(self):
        source = pool([])
        record = {"id": "privateAlias", "expect": {"privateField": "privateReply"}}
        bad_records = [
            None,
            [],
            {},
            {"id": "privateAlias"},
            {"expect": {}},
            {**record, "extra": "privateReply"},
            *[{**record, "id": key} for key in ("", "_a", "1", "a b", "a" * 49, "a\n", True, None, [])],
            *[{**record, "expect": reply} for reply in ({}, [], None, 1, "privateReply")],
        ]
        for bad in (
            None,
            [],
            {},
            {"records": []},
            {"format": source["format"]},
            {**source, "unexpected": "privateReply"},
            {**source, "format": "privateReply"},
            {**source, "records": {}},
            {**source, "records": None},
            {**source, "records": [record, {**record, "expect": {"different": True}}]},
            *[{**source, "records": [r]} for r in bad_records],
        ):
            with self.subTest(bad=bad), self.assertRaises(InputError) as ctx:
                match_replies(bad)
            self.assertNotIn("private", str(ctx.exception))

    def test_strict_json_applies_to_whole_pool(self):
        deep = []
        for _ in range(22):
            deep = [deep]
        cycle = []
        cycle.append(cycle)
        for value in (
            1.0,
            float("nan"),
            2**53,
            {0: 1},
            "\ud800",
            object(),
            deep,
            cycle,
            ["x" * 1024] * 8192,
        ):
            with self.assertRaises(InputError):
                match_replies(pool([value]))


class ReplyPairsCLITests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.src = self.root / "private-pool.json"
        self.dest = self.root / "private-pairs.json"
        self.data = pool(["privateReply", 910012, 910012, "privateReply"])
        for i, record in enumerate(self.data["records"]):
            record["id"] = f"privateAlias{i}"
            record["expect"] = {"privateField": record["expect"]}
        self.src.write_text(json.dumps(self.data), encoding="utf-8")
        self.parser = argparse.ArgumentParser(prog="rowprobekit", allow_abbrev=False)
        add_pairs(self.parser.add_subparsers(dest="command", required=True))
        self.writer = Mock(wraps=_private_file)

    def invoke(self, *flags, invalid=False):
        out, err = StringIO(), StringIO()
        error = ""
        with redirect_stdout(out), redirect_stderr(err):
            args = self.parser.parse_args(["pairs", str(self.src), *map(str, flags)])
            if invalid:
                with self.assertRaises(InputError) as ctx:
                    execute_pairs(args, self.writer)
                error = str(ctx.exception)
                self.assertEqual(out.getvalue(), "")
            else:
                self.assertEqual(execute_pairs(args, self.writer), 0)
        self.assertEqual(err.getvalue(), "")
        for token in ("privateAlias", "privateField", "privateReply", "910012", str(self.root)):
            self.assertNotIn(token, out.getvalue() + err.getvalue() + error)
        return out.getvalue()

    def test_bilingual_counts_only_by_default(self):
        self.assertIn("2 different-reply controls", self.invoke())
        self.assertIn("1 equal-reply pair and 0 different-reply controls", self.invoke("--limit", 1))
        self.assertIn("0 对异值对照", self.invoke("--limit", 1, "--lang", "zh"))
        for lang in ("zh", "en"):
            summary = json.loads(self.invoke("--lang", lang, "--json"))
            self.assertEqual(summary, match_replies(self.data)["summary"])
        self.writer.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [self.src])

    def test_explicit_private_file_contains_only_aliases_and_counts(self):
        summary = self.invoke("--out", self.dest, "--json", "--lang", "zh")
        self.writer.assert_called_once()
        result = load(self.dest)
        self.assertEqual(result, match_replies(self.data))
        self.assertEqual(json.loads(summary), result["summary"])
        for token in ("privateField", "privateReply", "910012"):
            self.assertNotIn(token, self.dest.read_text(encoding="utf-8"))
        if os.name == "posix":
            self.assertEqual(self.dest.stat().st_mode & 0o777, 0o600)
        self.assertEqual(load(self.src), self.data)

    def test_no_repeated_reply_is_a_success(self):
        for values in ([], [0, 1, 2]):
            self.src.write_text(json.dumps(pool(values)), encoding="utf-8")
            dest = self.root / f"empty-{len(values)}.json"
            counts = json.loads(self.invoke("--json", "--out", dest))
            self.assertEqual(counts["matched_pairs"], 0)
            self.assertEqual(load(dest)["rotated"], [])

    def test_refuse_overwrites_bad_suffix_and_dangling_symlinks(self):
        self.dest.write_bytes(b"keep")
        for dest in (self.dest, self.src, self.root / "new.txt", self.root / "missing-suffix"):
            self.invoke("--out", dest, invalid=True)
        if os.name == "posix":
            link = self.root / "link.json"
            missing = self.root / "missing.json"
            link.symlink_to(missing)
            self.invoke("--out", link, invalid=True)
            self.assertFalse(missing.exists())
            self.assertTrue(link.is_symlink())
        self.writer.assert_not_called()
        self.assertEqual(self.dest.read_bytes(), b"keep")
        self.assertEqual(load(self.src), self.data)

    def test_bad_input_never_prints_or_writes_aliases(self):
        self.invoke("--limit", 0, "--out", self.dest, invalid=True)
        for text in (
            b'{"privateField": "privateReply", "privateField": 2}',
            b'{"privateField": "\xff"}',
            b'{"privateField": "privateReply"',
            self.src.read_bytes().replace(b"privateAlias3", b"privateAlias1"),
            self.src.read_bytes().replace(b"910012", b"910012.0"),
        ):
            self.src.write_bytes(text)
            self.invoke("--json", "--out", self.dest, invalid=True)
        self.src.unlink()
        self.invoke("--out", self.dest, invalid=True)
        self.writer.assert_not_called()
        self.assertFalse(self.dest.exists())

    def test_invalid_flag_values_are_not_echoed(self):
        for flag in ("--limit", "--lang"):
            err = StringIO()
            with redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
                self.parser.parse_args(["pairs", str(self.src), flag, "privateReply"])
            self.assertEqual(ctx.exception.code, 2)
            self.assertNotIn("privateReply", err.getvalue())
            self.assertNotIn(str(self.src), err.getvalue())

    def test_private_file_rolled_back_if_summary_cannot_be_printed(self):
        with patch("builtins.print", side_effect=BrokenPipeError), self.assertRaises(BrokenPipeError):
            self.invoke("--out", self.dest)
        self.writer.assert_called_once()
        self.assertFalse(self.dest.exists())
