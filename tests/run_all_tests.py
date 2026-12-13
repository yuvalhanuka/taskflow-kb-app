"""Run the whole test suite: `uv run python tests/run_all_tests.py`."""

import sys
from pathlib import Path

import pytest


def main() -> int:
    """Run every test under the tests folder."""
    return pytest.main([str(Path(__file__).parent), "-q"])


if __name__ == "__main__":
    sys.exit(main())
