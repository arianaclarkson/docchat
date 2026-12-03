
"""Run verbose doctests on a file."""

import subprocess
import sys

from tools.path_utils import is_path_safe


def doctests(path):
    """Run verbose doctests and return their output."""
    if not is_path_safe(path):
        return f"Error: unsafe path: {path}"

    result = subprocess.run(
        [sys.executable, "-m", "doctest", "--verbose", path],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    return result.stdout + result.stderr
