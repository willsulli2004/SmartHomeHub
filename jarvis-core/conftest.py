"""Lets pytest import jarvis_core when run from the repo folder."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def pytest_sessionfinish(session, exitstatus):
    """Close test conversations left open, while Python is still fully up."""
    from jarvis_core import testing

    testing._close_all()
