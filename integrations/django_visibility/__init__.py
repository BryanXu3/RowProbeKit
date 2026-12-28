"""Compatibility import for the source-checkout studies, including isolated Python runs."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
try:
    from rowprobekit.django_visibility import check_visibility
finally:
    sys.path.pop(0)

__all__ = ["check_visibility"]
