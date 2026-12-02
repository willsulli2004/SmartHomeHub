"""Lets pytest import jarvis_core when run from the repo folder."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
