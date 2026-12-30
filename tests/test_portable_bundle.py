"""Tiny, synthetic sdist and wheel fixtures. No packaging tools or network required."""

import hashlib
import io
import stat
import subprocess
import sys
import tarfile
import zipfile
from base64 import urlsafe_b64encode
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "bundle.py"
SPEC = spec_from_file_location("bundle", SCRIPT)
bundle = module_from_spec(SPEC)
SPEC.loader.exec_module(bundle)

ROOT = "rowprobekit-1.2.3"
INFO = ROOT + ".dist-info/"
META = b"Metadata-Version: 2.4\nName: rowprobekit\nVersion: 1.2.3\nLicense-Expression: MIT\nLicense-File: LICENSE\n\n"
PROJECT = b"""
[project]
name = "rowprobekit"
dynamic = ["version"]
license = "MIT"
license-files = ["LICENSE"]
[project.scripts]
rowprobekit = "rowprobekit.cli:main"
[tool.hatch.version]
path = "src/rowprobekit/__init__.py"
[tool.hatch.build.targets.wheel]
packages = ["src/rowprobekit"]
"""


def zipped(files, extra=None):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as out:
        for name, data in files.items():
            out.writestr(name, data)
        if extra:
            out.writestr(extra, b"target")
    return buffer.getvalue()


def symlink(name):
    entry = zipfile.ZipInfo(name)
    entry.external_attr = (stat.S_IFLNK | 0o777) << 16
    return entry


class PortableBundleTests(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory(prefix="portable bundle ")))
        self.sdist = self.home / (ROOT + ".tar.gz")
        self.wheel = self.home / (ROOT + "-py3-none-any.whl")
        self.package = {
            "rowprobekit/__init__.py": b'__version__ = "1.2.3"\n',
            "rowprobekit/templates/index.html": b"Template",
        }
        self.source = {
            "PKG-INFO": META,
            "pyproject.toml": PROJECT,
            "README.md": b"Read me",
            "README.en.md": b"English",
            "README.zh-CN.md": b"Chinese",
            "LICENSE": b"MIT License",
            "THIRD_PARTY_NOTICES.md": b"Attribution",
            "run.py": b"pass",
            "index.html": b"Offline",
            "demo/index.html": b"Demo",
            "scripts/verify.py": b"pass",
            "scripts/bundle.py": b"pass",
            "examples/example.py": b"pass",
            "tests/test_sample.py": b"pass",
            "site/preview.en.png": b"preview",
            **{"src/" + name: data for name, data in self.package.items()},
        }
        self.write_source()
        self.write_wheel()

    def write_source(self, extra=None):
        with tarfile.open(self.sdist, "w:gz") as out:
            for name, data in self.source.items():
                entry = tarfile.TarInfo(ROOT + "/" + name)
                entry.size = len(data)
                out.addfile(entry, io.BytesIO(data))
            if extra:
                out.addfile(extra)

    def write_wheel(self, changes=None, extra=None):
        files = {
            **self.package,
            INFO + "METADATA": META,
            INFO + "licenses/LICENSE": b"MIT License",
            INFO + "WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
            INFO + "entry_points.txt": b"[console_scripts]\nrowprobekit = rowprobekit.cli:main\n",
            **(changes or {}),
        }
        rows = []
        for name, data in files.items():
            digest = urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            rows.append(f"{name},sha256={digest},{len(data)}\n")
        files[INFO + "RECORD"] = ("".join(rows) + INFO + "RECORD,,\n").encode()
        self.wheel.write_bytes(zipped(files, extra))

    def test_versioned_source_accepts_unreleased_builds_with_a_distinct_number(self):
        for version in ("0.5.0", "0.6.0.dev1", "1.0.1.dev23"):
            root = "rowprobekit-" + version
            self.assertEqual(bundle.split_root({root + "/a": b"a"}), (root, {"a": b"a"}))
        for version in ("0.6.0-dev", "0.6.0.dev", "0.6.0.dev03", "0.6.0.devil", "0.6.0.dev1.zip"):
            with self.assertRaises(ValueError):
                bundle.split_root({"rowprobekit-" + version + "/a": b"a"})

    def test_sales_replays_are_complete_and_only_pinned_ledgers_are_allowed(self):
        files = dict(self.source)
        files.pop("PKG-INFO")
        files["index.html"] = b'<a href="integrations/odoo_allocations/index.html">Cost centers</a>'
        with self.assertRaisesRegex(ValueError, "Incomplete offline"):
            bundle.check_source(files, ROOT)
        for names in bundle.SALES_FILES.values():
            for name in names:
                files[name] = (
                    (SCRIPT.parents[1] / name).read_bytes()
                    if name.endswith(".csv")
                    else b"{}"
                    if name.endswith(".json")
                    else b"ok"
                )
        bundle.check_source(files, ROOT)
        for names in bundle.SALES_FILES.values():
            for name in names:
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Incomplete offline"):
                    bundle.check_source({k: v for k, v in files.items() if k != name}, ROOT)
                if name.endswith(".csv"):
                    with self.assertRaisesRegex(ValueError, "Changed public fixture"):
                        bundle.check_source({**files, name: b"edited"}, ROOT)
        for filename in ("extra.js", "another.csv", "index2.html"):
            with self.assertRaisesRegex(ValueError, "Unexpected source file"):
                bundle.check_source({**files, "integrations/odoo_sales/" + filename: b"extra"}, ROOT)

    def test_linked_study_is_complete_and_explicitly_bounded(self):
        files = dict(self.source)
        files.pop("PKG-INFO", None)
        files["index.html"] = b'<a href="research/trigger_sets/index.html#v05">Try it</a>'
        with self.assertRaisesRegex(ValueError, "Incomplete offline"):
            bundle.check_source(files, ROOT)
        files.update({f: b"{}" if f.endswith(".json") else b"ok" for f in bundle.REPLAY_FILES})
        bundle.check_source(files, ROOT)
        for missing in bundle.REPLAY_FILES:
            with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, "Incomplete offline"):
                bundle.check_source({k: v for k, v in files.items() if k != missing}, ROOT)
        files["research/trigger_sets/operator.json"] = b"{}"
        with self.assertRaisesRegex(ValueError, "Unexpected source file"):
            bundle.check_source(files, ROOT)

    def test_reproducible_single_root_and_independent_manifest(self):
        data = bundle.build(self.sdist, self.wheel)
        self.source = dict(reversed(self.source.items()))
        self.write_source()
        self.assertEqual(data, bundle.build(self.sdist, self.wheel))
        with zipfile.ZipFile(io.BytesIO(data)) as out:
            payload = {name: content for name, content in self.source.items() if name != "PKG-INFO"}
            payload["dist/" + self.wheel.name] = self.wheel.read_bytes()
            self.assertCountEqual(out.namelist(), [ROOT + "/" + n for n in [*payload, "SHA256SUMS"]])
            listing = out.read(ROOT + "/SHA256SUMS").decode().splitlines()
            self.assertEqual(
                listing, [f"{hashlib.sha256(payload[n]).hexdigest()}  {n}" for n in sorted(payload)]
            )
            for name, content in payload.items():
                self.assertEqual(out.read(ROOT + "/" + name), content)

    def test_cli_rechecks_with_no_build_inputs_or_project_imports(self):
        out = self.home / "kit.zip"
        command = [sys.executable, "-I", "-B", SCRIPT]
        kwargs = {"cwd": self.home, "capture_output": True, "text": True, "timeout": 20}
        built = subprocess.run([*command, self.sdist, self.wheel, "--out", out], check=False, **kwargs)
        self.assertEqual(built.returncode, 0, built.stderr)
        self.assertEqual(built.stdout.strip(), f"{hashlib.sha256(out.read_bytes()).hexdigest()}  kit.zip")
        self.sdist.unlink()
        self.wheel.unlink()
        checked = subprocess.run([*command, "--check", out], check=False, **kwargs)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(checked.stdout, built.stdout)

    def test_check_detects_mutation_deletion_additions_and_edited_hashes(self):
        files = bundle.read_zip(bundle.build(self.sdist, self.wheel))
        for path, change in [
            ("README.md", b"altered"),
            ("examples/example.py", None),
            ("site/new.js", b"extra"),
            ("SHA256SUMS", b""),
        ]:
            changed = files.copy()
            if change is None:
                changed.pop(ROOT + "/" + path)
            else:
                changed[ROOT + "/" + path] = change
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "SHA256SUMS"):
                bundle.check(zipped(changed))

    def test_rejects_private_material_and_unrelated_files(self):
        for name, data in [
            ("dist/old.whl", b""),
            ("tests/__pycache__/module.py", b""),
            ("scripts/.venv/module.py", b""),
            ("experiments/captures/run.json", b"{}"),
            ("examples/fixture.py", b'"""Private SQLite sequence test. Sensitive"""'),
            ("tests/extra.py", b'"""Private test file for a controlled lookup."""'),
            ("examples/inputs.lock.json", b'{"format":"rowprobekit/history-inputs-v1"}'),
            ("examples/lookup.json", b'{"format":"rowprobekit/history-plan-v1"}'),
            ("experiments/history/data.json", b'{"nested":{"format":"rowprobekit/history-log-v1"}}'),
            ("experiments/histories/plan.json", b'{"format":"rowprobekit/history-plan-v1"}'),
            ("experiments/study/results.json", b'{"runs":[{"events":[]}]}'),
            ("examples/export.json", b'{"format":"rowprobekit/snapshot-output-v1"}'),
            ("examples/policy.json", b'{"format":"rowprobekit/snapshot-policy-v1"}'),
            ("demo/v1.json", b'{"format":"rowprobekit/capture-v1"}'),
            ("project-docs/note.md", b"/" + b"Users/" + b"someone/work"),
            ("project-docs/work.md", b"D" + b":/work/someone"),
            ("src/other_project/__init__.py", b""),
            ("site/other.png", b""),
            ("examples/dump.db", b""),
        ]:
            self.source[name] = data
            self.write_source()
            with self.subTest(name=name), self.assertRaises(ValueError):
                bundle.build(self.sdist, self.wheel)
            del self.source[name]

    def test_rejects_traversal_duplicates_links_and_nonportable_names(self):
        for path in (
            "../outside",
            "/absolute",
            "C" + ":/drive",
            r"a\b",
            "CON.py",
            "README.md",
            "readme.md",
        ):
            self.write_source(tarfile.TarInfo(ROOT + "/" + path))
            with self.subTest(path=path), self.assertRaises(ValueError):
                bundle.build(self.sdist, self.wheel)
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
            entry = tarfile.TarInfo(ROOT + "/tests/test_link.py")
            entry.type, entry.linkname = kind, "README.md"
            self.write_source(entry)
            with self.assertRaises(ValueError):
                bundle.build(self.sdist, self.wheel)
        self.write_source()
        self.write_wheel(extra=symlink("rowprobekit/link.py"))
        with self.assertRaisesRegex(ValueError, "link"):
            bundle.build(self.sdist, self.wheel)
        with self.assertRaisesRegex(ValueError, "link"):
            bundle.check(zipped({}, symlink(ROOT + "/index.html")))

    def test_wheel_must_match_even_with_fresh_record_and_manifest(self):
        for name, value in [
            ("rowprobekit/templates/index.html", b"changed"),
            ("rowprobekit/extra.py", b"extra"),
            (INFO + "METADATA", META.replace(b"1.2.3", b"1.2.4")),
            (INFO + "licenses/LICENSE", b"changed"),
            (INFO + "METADATA", META.replace(b"MIT", b"changed")),
            (INFO + "entry_points.txt", b"[console_scripts]\nrowprobekit = other:main\n"),
        ]:
            self.write_wheel({name: value})
            with self.subTest(name=name), self.assertRaises(ValueError):
                bundle.build(self.sdist, self.wheel)

    def test_rejects_wrong_source_version_and_inconsistent_record(self):
        self.source["src/rowprobekit/__init__.py"] = b'__version__ = "2.0.0"\n'
        self.write_source()
        with self.assertRaisesRegex(ValueError, "version"):
            bundle.build(self.sdist, self.wheel)
        self.source["src/rowprobekit/__init__.py"] = self.package["rowprobekit/__init__.py"]
        self.write_source()
        files = bundle.read_zip(self.wheel.read_bytes())
        files[INFO + "RECORD"] = b""
        self.wheel.write_bytes(zipped(files))
        with self.assertRaisesRegex(ValueError, "RECORD"):
            bundle.build(self.sdist, self.wheel)
