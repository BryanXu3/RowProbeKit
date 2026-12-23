"""Check that pair-local substitution preserves exact grants without exporting their labels."""

from pathlib import Path
from unittest import TestCase

from rowprobekit import InputError, canonical
from rowprobekit.aliasing import alias_pair
from rowprobekit.scope import DIMENSIONS, diff_grants, parse_grants

EN = "role,system,feature,field,action,region"
ZH = "角色,系统,功能,字段,操作,地区"
EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "scope"


def roles(*labels):
    return "\n".join([ZH, *(f"{label},服务门户,客户联系,手机尾号,查看,华东" for label in labels)])


class AliasingTests(TestCase):
    def test_chinese_examples_keep_the_original_action_swap(self):
        approved = (EXAMPLES / "approved.zh.csv").read_bytes()
        candidate = (EXAMPLES / "candidate.zh.csv").read_bytes()
        with self.assertRaises(InputError):
            parse_grants(approved)
        pair = alias_pair(approved, candidate)
        self.assertEqual(set(pair), {"approved", "candidate", "aliases"})
        report = diff_grants(pair["approved"], pair["candidate"])
        self.assertTrue(canonical([pair["approved"], pair["candidate"], report]).isascii())
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual((report["approved"], report["candidate"], report["retained"]), (4, 4, 2))
        self.assertEqual(report["added"], report["recombined"])
        self.assertEqual(len(report["removed"]), 2)
        decoded = [tuple(pair["aliases"][k][row[k]] for k in DIMENSIONS) for row in report["added"]]
        self.assertEqual(
            decoded,
            [
                ("审计专员", "服务门户", "客户联系", "手机尾号", "核验", "华西"),
                ("客服专员", "服务门户", "客户联系", "手机尾号", "查看", "华东"),
            ],
        )

    def test_each_file_can_reorder_and_quote_its_own_header(self):
        label = "2组  甲乙-02/A_B.C (东)（审核）"
        left = (
            f'\ufeff地区,操作,字段,功能,"系统",角色\r\n华东,查看,手机尾号,客户联系,服务门户,"{label}"\r\n'
        )
        right = roles(label).replace(ZH, EN)
        pair = alias_pair(left.encode(), right)
        self.assertEqual(pair["approved"], pair["candidate"])
        self.assertEqual(pair["aliases"]["role"], {"role-0001": label})
        self.assertEqual(diff_grants(pair["approved"], pair["candidate"])["verdict"], "pass")
        with self.assertRaises(InputError):
            parse_grants(right)

    def test_codes_follow_the_joint_sorted_vocabulary_in_each_column(self):
        left = roles("Z", "A")
        right = roles("a", "华东", "A", "A A", "A  A", "1")
        pair = alias_pair(left, right)
        expected = ["1", "A", "A  A", "A A", "Z", "a", "华东"]
        self.assertEqual(pair["aliases"]["role"], {f"role-{i:04d}": v for i, v in enumerate(expected, 1)})
        self.assertEqual(pair["aliases"]["region"], {"region-0001": "华东"})
        self.assertEqual([row["role"] for row in pair["approved"]], ["role-0002", "role-0005"])
        self.assertEqual(pair["aliases"], alias_pair(right, roles("A", "Z"))["aliases"])
        self.assertEqual(alias_pair(left, EN)["aliases"]["role"]["role-0001"], "A")
        self.assertEqual(diff_grants(pair["approved"], pair["candidate"])["retained"], 1)

    def test_empty_and_maximum_size_vocabularies(self):
        pair = alias_pair(EN, ZH)
        self.assertEqual(pair, {"approved": [], "candidate": [], "aliases": {k: {} for k in DIMENSIONS}})
        left = roles(*(f"{i:04}" for i in range(4096)))
        right = roles(*(f"{i:04}" for i in range(4096, 8192)))
        pair = alias_pair(left, right)
        self.assertEqual(pair["aliases"]["role"]["role-8192"], "8191")
        self.assertEqual(pair["candidate"][-1]["role"], "role-8192")
        with self.assertRaisesRegex(InputError, "4096"):
            alias_pair(left + "\n" + roles("other").splitlines()[-1], ZH)
        for oversized in (b"x" * 2097153, "甲" * 699051):
            with self.assertRaisesRegex(InputError, "2 MiB"):
                alias_pair(EN, oversized)

    def test_label_boundaries_and_redacted_errors_on_either_side(self):
        valid = ["0", "a" * 64, "\u4e00", "\u9fff" * 64]
        self.assertEqual(list(alias_pair(roles(*valid), EN)["aliases"]["role"].values()), valid)
        invalid = [
            None,
            b"\xffSecret",
            "Secret\ud800",
            "",
            EN + "\n\n",
            ZH + "\r",
            ZH + ",",
            "\ufeff\ufeff" + ZH,
            ZH.replace("角色", "role"),
            ZH.replace("地区", "系统"),
            EN.replace("role", "Role"),
            roles("Secret", '"Secret"'),
            roles("Secret") + ",",
            roles("Secret") + "\n\n",
        ]
        labels = (
            "",
            "甲" * 65,
            "\u4dff",
            "\ua000",
            "😀",
            "é",
            "１２",
            "Secret*",
            "Secret?",
            "Secret\nA",
            "Secret\x00",
            "Secret\t",
            "Secret\u3000",
            " Secret",
            "Secret ",
            "@Secret",
            "-Secret",
            "=Secret",
            "+Secret",
            "_Secret",
            "/Secret",
            "(Secret)",
            ".Secret",
            '"Secret,2"',
            '"Secret',
            '"Secret""2"',
            '"Secret"2',
            '""',
            '"=Secret"',
        )
        invalid.extend(roles(value) for value in labels)
        for bad in invalid:
            for inputs in ((bad, EN), (ZH, bad)):
                with self.assertRaises(InputError) as caught:
                    alias_pair(*inputs)
                self.assertNotIn("Secret", str(caught.exception))
