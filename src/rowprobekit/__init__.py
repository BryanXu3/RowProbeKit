"""RowProbeKit — paired data checks for tool releases."""

from .aliasing import alias_pair
from .allocations import check_allocations
from .brief import format_brief
from .django_visibility import check_visibility, selected_row
from .engine import EXIT, compare
from .fetches import observed
from .grants import check_grants
from .history import HistoryTrial
from .history_coverage import extend_history, history_coverage
from .history_report import history_findings, validate_history
from .isolate import Reproduction, isolate_history, isolate_history_async
from .key_audit import audit_keys
from .latest import check_latest, check_latest_version
from .lookup_sequence import LookupSequence
from .pairing import match_replies
from .query import QueryExample
from .read_scope import check_read_scope
from .receipts import save_access, save_review
from .record import capture, capture_async, denied, ok, unavailable
from .recordings import review_recordings
from .release import fingerprint, pin, review, validate_review
from .schedule import schedule_history
from .schedule_cli import extend_schedule
from .scope import diff_grants, parse_grants
from .snapshots import check_allocation_snapshots
from .spec import InputError, bind_fixture, canonical, load, loads, validate
from .sqlite_handler import LookupRefused, LookupUnavailable, SQLiteTrial, check_sqlite_handler
from .sqlite_lookup import check_sqlite
from .triggers import TriggerSets, trigger_sets, trigger_sets_async
from .twins import check_pair, check_records

__version__ = "0.6.0.dev1"


def save_report(report, out_dir):
    """Write a redacted local HTML, JSON and JUnit report."""
    from .output import save_report as write

    return write(report, out_dir)


def save_history(report, out_dir):
    """Write a redacted history receipt and its offline viewer."""
    from .history_output import save_history as write

    return write(report, out_dir)


__all__ = [
    "EXIT",
    "HistoryTrial",
    "InputError",
    "LookupRefused",
    "LookupSequence",
    "LookupUnavailable",
    "QueryExample",
    "Reproduction",
    "SQLiteTrial",
    "TriggerSets",
    "alias_pair",
    "audit_keys",
    "bind_fixture",
    "canonical",
    "capture",
    "capture_async",
    "check_allocation_snapshots",
    "check_allocations",
    "check_grants",
    "check_latest",
    "check_latest_version",
    "check_pair",
    "check_read_scope",
    "check_records",
    "check_sqlite",
    "check_sqlite_handler",
    "check_visibility",
    "compare",
    "denied",
    "diff_grants",
    "fingerprint",
    "format_brief",
    "extend_history",
    "extend_schedule",
    "history_coverage",
    "history_findings",
    "isolate_history",
    "isolate_history_async",
    "load",
    "loads",
    "match_replies",
    "observed",
    "ok",
    "parse_grants",
    "pin",
    "review",
    "review_recordings",
    "save_access",
    "save_history",
    "save_report",
    "save_review",
    "schedule_history",
    "selected_row",
    "trigger_sets",
    "trigger_sets_async",
    "unavailable",
    "validate",
    "validate_history",
    "validate_review",
]
