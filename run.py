"""Use a checkout directly, with no install and no runtime dependencies."""

import sys
from pathlib import Path

if sys.version_info < (3, 11):  # noqa: UP036 - a checkout may run with the OS Python
    raise SystemExit("Please use Python 3.11 or newer.")

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from rowprobekit.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
