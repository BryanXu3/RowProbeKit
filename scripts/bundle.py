"""Build or check an offline RowProbeKit ZIP from a matching Hatch sdist and wheel.

Use trusted local builds. SHA256SUMS detects changes but cannot authenticate the publisher.
No archived Python is imported or executed, and no archive is extracted to disk.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import stat
import tarfile
import tomllib
import zipfile
import zlib
from base64 import urlsafe_b64encode
from email.parser import BytesHeaderParser
from pathlib import Path

MANIFEST = "SHA256SUMS"
LIMIT = 64 * 1024 * 1024
ROOT_FILES = {
    ".gitignore",
    "README.md",
    "README.en.md",
    "README.zh-CN.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "index.html",
    "pyproject.toml",
    "run.py",
}
# This one linked study is part of the offline workbench. Other research trees
# can contain local results and stay outside the portable source distribution.
REPLAY_FILES = {
    "research/session_boundaries/design.py",
    "research/trigger_sets/index.html",
    "research/trigger_sets/study.css",
    "research/trigger_sets/study.js",
    "research/trigger_sets/evidence.js",
    "research/trigger_sets/run.py",
    "research/trigger_sets/audit.py",
    "research/trigger_sets/results.json",
    "research/trigger_sets/export_view.py",
    "research/trigger_sets/oscar.json",
    "research/trigger_sets/oscar_replay.py",
    "research/trigger_sets/README.md",
    "research/trigger_sets/mcp/results.json",
    "research/trigger_sets/mcp/session.py",
    "research/trigger_sets/mcp/run.py",
    "research/trigger_sets/mcp/README.md",
    "research/trigger_sets/transfer/README.md",
    "research/trigger_sets/transfer/oracle.py",
    "research/trigger_sets/transfer/results.json",
    "research/trigger_sets/transfer/run.py",
    "research/trigger_sets/transfer/test_transfer.py",
    "research/trigger_sets/visibility/README.md",
    "research/trigger_sets/visibility/run.py",
    "research/trigger_sets/visibility/results.json",
    "research/trigger_sets/visibility/test_visibility.py",
    "research/trigger_sets/visibility/lookup.py",
    "research/trigger_sets/visibility/postgres/README.md",
    "research/trigger_sets/visibility/postgres/boundaries.py",
    "research/trigger_sets/visibility/postgres/cluster.py",
    "research/trigger_sets/visibility/postgres/measure.py",
    "research/trigger_sets/visibility/postgres/model.py",
    "research/trigger_sets/visibility/postgres/run.py",
    "research/trigger_sets/visibility/postgres/test_model.py",
    "research/trigger_sets/visibility/postgres/results.json",
    "research/trigger_sets/visibility/postgres/requirements.txt",
}
# Keep the static replay allowlist narrow. The other integration folders
# still accept only source, documentation and checked public JSON.
SALES_FILES = {
    name: {
        f"integrations/{name}/{filename}"
        for filename in (
            "index.html",
            "evidence.js",
            "ledger.csv",
            "README.md",
            "PROTOCOL.md",
            "observations.json",
            "results.json",
            "audit.py",
            "native.py",
            "design.py",
            "run.py",
            "test_audit.py",
            *assets,
        )
    }
    for name, assets in (
        ("odoo_sales", ("sales.js", "sales.css", "writer.py", "score.py")),
        ("odoo_allocations", ("allocations.js", "allocations.css", "consumer.py")),
        ("odoo_snapshots", ("snapshots.js", "snapshots.css", "consumer.py")),
    )
}
TYPES = {
    "demo": (".json", ".xml", ".html"),
    "examples": (".py", ".md", ".csv", ".json"),
    "experiments": (".py", ".md", ".json", ".txt"),
    "integrations": (".py", ".md", ".json", ".txt"),
    "project-docs": (".md",),
    "scripts": (".py", ".mjs"),
    "site": (".js", ".css", ".json", ".py.txt"),
    "src/rowprobekit": (".py", ".py.txt", ".js", ".css", ".html", ".json"),
    "tests": (".py",),
}
OMIT = re.compile(
    r"(^|/)(?:build|dist|inputs|node_modules|venv|__pycache__|__MACOSX)/|"
    r"(^|/)(?:contract|v[0-9]+(?:-fixed)?)\.json$|"
    r"(^|[./_-])(?:artifacts?|cache|captures?|credentials?|egg-info|private|raw|scratch|secrets?)(?=[./_-]|$)",
    re.I,
)
LOCAL_PATH = re.compile(rb"[/\\](?:Users|home|root|Volumes|tmp|private|var[/\\]folders)[/\\]", re.I)
PREVIEW = re.compile(r"site/preview\.[\w.-]+\.png")


def read_input(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError("Expected a regular local archive up to 64 MiB")
    return path.read_bytes()


def portable_path(name):
    if len(name) > 240:
        return False
    for part in name.split("/"):
        if part == ".gitignore" and name.endswith("/.gitignore") and name.count("/") == 1:
            continue
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", part) or part.endswith("."):
            return False
        if re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)\d", part.partition(".")[0], re.I):
            return False
    return True


def read_files(archive):
    """Read bounded, regular files with unique portable paths, including inside the wheel."""
    files, names, directories = {}, set(), set()
    total = 0
    is_tar = isinstance(archive, tarfile.TarFile)
    if not is_tar and archive.comment:
        raise ValueError("Unexpected ZIP comment")
    for entry in archive if is_tar else archive.infolist():
        if is_tar:
            name, size = entry.name, entry.size
            valid = entry.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and not entry.issparse()
        else:
            name, size = entry.filename, entry.file_size
            valid = (
                name == entry.orig_filename
                and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG)
                and not (entry.external_attr & 0x10 or entry.extra or entry.comment or entry.flag_bits & 1)
            )
        if not valid or not portable_path(name):
            raise ValueError("Unsafe archive entry or link")
        key = name.lower()
        parts = key.split("/")
        parents = {"/".join(parts[:i]) for i in range(1, len(parts))}
        if key in names or key in directories or names.intersection(parents):
            raise ValueError("Duplicate or conflicting path")
        names.add(key)
        directories.update(parents)
        total += size
        if size < 0 or total > LIMIT or len(names) > 4096:
            raise ValueError("Archive exceeds portable bundle limits")
        files[name] = archive.extractfile(entry).read() if is_tar else archive.read(entry)
    return files


def read_zip(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return read_files(archive)


def split_root(files):
    roots = {name.partition("/")[0] for name in files}
    if len(roots) != 1 or not re.fullmatch(
        r"rowprobekit-[0-9]+\.[0-9]+\.[0-9]+(?:\.dev[1-9][0-9]*)?", root := roots.pop()
    ):
        raise ValueError("Expected a single versioned RowProbeKit directory")
    return root, {name.partition("/")[2]: data for name, data in files.items()}


# Only these fixed public examples and public derivatives may contain fixture inputs.
PUBLIC_FIXTURES = {
    "integrations/odoo_sales/ledger.csv": "967c757230bac35acb92eaa2fc87c6d8c1aa115769e7408af930cfb2aea58f53",
    "integrations/odoo_snapshots/ledger.csv": "5d26f947a8e03c433e7470c2ce546d8228c2de4f223b279f660c60cb647bc2f4",
    "integrations/odoo_allocations/ledger.csv": "cf2439c800099bb277b5ed501c08aac42ce66ce867ae4bd87378ab233510f391",
    "experiments/histories/plan.json": "08c8d6bfa5b0a45cb9bc80678da83ae8fbe28fb766112236d1447e7cb65f48ac",
    "examples/reply-pool.json": "f2c4c20d1135d9b512fc390dfe7f5d3a2a2cfef73051c34c5d35a911c1e101aa",
    "integrations/oscar_page/units.json": "6601b9f8a4d3ff11ffe25cf1da5a349e4486ec7f7fffe7360859555139e3b2a5",
    "integrations/oscar_orders/sample.json": "08e877d4ea1eaadb82bba377b3c95cff5eba760029b1603cab42d783d59d7f7a",
    "integrations/oscar_freshness/windows.json": "d900dceeb05c2442e48df5dd60aedbbd80175b4da74ca951cbf0b0c096b2ef80",
}


def public_json(obj):
    if "events" in obj or obj.get("format") in (
        "rowprobekit/snapshot-policy-v1",
        "rowprobekit/snapshot-output-v1",
        "rowprobekit/capture-v1",
        "rowprobekit/v1",
        "rowprobekit/history-log-v1",
        "rowprobekit/history-inputs-v1",
        "rowprobekit/history-plan-v1",
        "rowprobekit/reply-pool-v1",
        "rowprobekit/reply-pairs-v1",
    ):
        raise ValueError("Raw captures and private fixture definitions cannot be bundled")
    return obj


GENERATED_INPUTS = (
    b'"""A private, editable SQLite test generated by RowProbeKit.',
    b'"""Private test file for a controlled lookup.',
    b'"""Private SQLite sequence test.',
)


def check_source(files, root):
    for name, data in files.items():
        allowed = (
            name in ROOT_FILES
            or name in REPLAY_FILES
            or any(name in paths for paths in SALES_FILES.values())
            or name == "project-docs/index.html"
            or PREVIEW.fullmatch(name)
        )
        if OMIT.search(name) or not (
            allowed
            or any(name.startswith(folder + "/") and name.endswith(ext) for folder, ext in TYPES.items())
        ):
            raise ValueError(f"Unexpected source file: {name}")
        if name.endswith(".py") and data.lstrip().startswith(GENERATED_INPUTS):
            raise ValueError(f"Keep generated private tests outside releases: {name}")
        if LOCAL_PATH.search(data) or (
            not name.endswith(".png") and re.search(rb"(?<![a-z])[a-z]:[/\\]", data, re.I)
        ):
            raise ValueError(f"Machine-local path in {name}")
        if name in PUBLIC_FIXTURES:
            if hashlib.sha256(data).hexdigest() != PUBLIC_FIXTURES[name]:
                raise ValueError(f"Changed public fixture: {name}")
        elif name.endswith(".json"):
            json.loads(data.decode(), object_hook=public_json)
    required = ROOT_FILES - {".gitignore"} | {"scripts/bundle.py", "scripts/verify.py", "demo/index.html"}
    # Earlier bundles predate the interactive study and remain verifiable.
    if b"research/trigger_sets/index.html" in files.get("index.html", b"") or REPLAY_FILES & files.keys():
        required |= REPLAY_FILES
    for name, paths in SALES_FILES.items():
        if (
            f"integrations/{name}/index.html".encode() in files.get("index.html", b"")
            or paths & files.keys()
        ):
            required |= paths
            if name == "odoo_snapshots":
                required |= SALES_FILES["odoo_allocations"] | SALES_FILES["odoo_sales"]
            if name == "odoo_allocations":
                required |= SALES_FILES["odoo_sales"]
    if not (
        required <= files.keys()
        and any(name.startswith("tests/test_") for name in files)
        and any(name.startswith("examples/") for name in files)
        and any(PREVIEW.fullmatch(name) for name in files)
    ):
        raise ValueError("Incomplete offline sources, examples, tests or preview")

    config = tomllib.loads(files["pyproject.toml"].decode())
    project, hatch = config["project"], config["tool"]["hatch"]
    version_path = "src/rowprobekit/__init__.py"
    versions = re.findall(rb"""^__version__\s*=\s*["']([^"']+)["']\s*$""", files[version_path], re.M)
    if (
        project["name"] != "rowprobekit"
        or project.get("license") != "MIT"
        or project.get("license-files") != ["LICENSE"]
        or "version" in project
        or "version" not in project["dynamic"]
        or not isinstance(project["scripts"], dict)
        or hatch["version"]["path"] != version_path
        or hatch["build"]["targets"]["wheel"]["packages"] != ["src/rowprobekit"]
        or versions != [root.removeprefix("rowprobekit-").encode()]
    ):
        raise ValueError("Source package name, layout or version mismatch")
    return project


def check_wheel(files, root, blob, pkg_info):
    wheel = read_zip(blob)
    prefix = root + ".dist-info/"
    record = prefix + "RECORD"
    rows = wheel.pop(record).decode().splitlines()
    expected = [record + ",,"]
    for name, data in wheel.items():
        digest = urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        expected.append(f"{name},sha256={digest},{len(data)}")
    if sorted(rows) != sorted(expected):
        raise ValueError("Invalid wheel RECORD")

    metadata = wheel.pop(prefix + "METADATA")
    headers = BytesHeaderParser().parsebytes(metadata)
    if (
        headers.get_all("Name") != ["rowprobekit"]
        or headers.get_all("Version") != [root.removeprefix("rowprobekit-")]
        or (pkg_info is not None and metadata != pkg_info)
        or LOCAL_PATH.search(metadata)
    ):
        raise ValueError("Wheel metadata differs from source distribution")
    if (
        headers.get_all("License-Expression") != ["MIT"]
        or headers.get_all("License-File") != ["LICENSE"]
        or wheel.pop(prefix + "licenses/LICENSE", None) != files.get("LICENSE")
    ):
        raise ValueError("Wheel license differs from the source distribution")
    wheel_info = wheel.pop(prefix + "WHEEL")
    if BytesHeaderParser().parsebytes(wheel_info).get_all("Tag") != ["py3-none-any"] or LOCAL_PATH.search(
        wheel_info
    ):
        raise ValueError("Unexpected wheel metadata")

    project = check_source(files, root)
    scripts = "".join(f"{name} = {target}\n" for name, target in project["scripts"].items())
    if wheel.pop(prefix + "entry_points.txt") != ("[console_scripts]\n" + scripts).encode():
        raise ValueError("Wheel console scripts differ from pyproject.toml")
    sources = {name[4:]: data for name, data in files.items() if name.startswith("src/")}
    if wheel != sources:
        raise ValueError("Wheel package files differ from source distribution")


def manifest(files):
    return "".join(f"{hashlib.sha256(files[n]).hexdigest()}  {n}\n" for n in sorted(files)).encode()


def check(data, pkg_info=None):
    root, files = split_root(read_zip(data))
    listing = files.pop(MANIFEST, None)
    if listing != manifest(files):
        raise ValueError("Missing or mismatched SHA256SUMS")
    wheel = files.pop(f"dist/{root}-py3-none-any.whl")
    check_wheel(files, root, wheel, pkg_info)


def build(sdist, wheel):
    with tarfile.open(fileobj=io.BytesIO(read_input(sdist)), mode="r:gz") as archive:
        root, files = split_root(read_files(archive))
    if sdist.name != root + ".tar.gz" or wheel.name != root + "-py3-none-any.whl":
        raise ValueError("Expected matching sdist and wheel filenames")
    if MANIFEST in files or any(name.startswith("dist/") for name in files):
        raise ValueError("Source distribution already contains release artifacts")
    pkg_info = files.pop("PKG-INFO")
    files["dist/" + wheel.name] = read_input(wheel)
    files[MANIFEST] = manifest(files)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name in sorted(files):
            entry = zipfile.ZipInfo(f"{root}/{name}")  # fixed time, permissions and order
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(entry, files[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    data = output.getvalue()
    check(data, pkg_info)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("sdist", nargs="?", type=Path)
    parser.add_argument("wheel", nargs="?", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, metavar="NEW.zip", help="Create a new portable archive")
    mode.add_argument("--check", type=Path, metavar="BUNDLE.zip", help="Verify without source archives")
    args = parser.parse_args()
    try:
        if args.check:
            if args.sdist or args.wheel:
                parser.error("--check accepts only a ZIP")
            data = read_input(args.check)
            check(data)
        else:
            if not args.sdist or not args.wheel or args.out.suffix != ".zip":
                parser.error("Expected SDIST WHEEL --out NEW.zip")
            data = build(args.sdist, args.wheel)
            with args.out.open("xb") as output:
                output.write(data)
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        EOFError,
        tarfile.TarError,
        zipfile.BadZipFile,
        zlib.error,
        NotImplementedError,
    ) as exc:
        parser.error(f"Bundle verification failed: {exc}")
    print(f"{hashlib.sha256(data).hexdigest()}  {(args.out or args.check).name}")


if __name__ == "__main__":
    main()
