
"""Automatically repair failing doctests."""

import ast
import doctest
import subprocess
import sys

from collections import Counter
from pathlib import Path

from tools.path_utils import is_path_safe


def get_examples(contents):
    """Extract original doctest examples and expected answers."""
    tree = ast.parse(contents)
    parser = doctest.DocTestParser()
    examples = []

    for node in ast.walk(tree):
        if isinstance(
            node,
            (
                ast.Module,
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.ClassDef,
            ),
        ):
            docstring = ast.get_docstring(node)

            if docstring:
                for example in parser.get_examples(docstring):
                    examples.append(
                        (
                            example.source,
                            example.want,
                            example.exc_msg,
                            tuple(sorted(example.options.items())),
                        )
                    )

    return Counter(examples)


def run_tests(path):
    """Run verbose doctests and return the subprocess result."""
    return subprocess.run(
        [sys.executable, "-m", "doctest", "--verbose", path],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def repair(chat, path, max_rounds=5):
    """Repair failing doctests while preserving original tests."""

    if not is_path_safe(path):
        return False

    file = Path(path)

    try:
        original_examples = get_examples(
            file.read_text(encoding="utf-8")
        )
    except (OSError, SyntaxError, ValueError):
        return False

    result = run_tests(path)

    if result.returncode == 0:
        return True

    for _ in range(max_rounds):
        before = file.read_bytes()
        report = result.stdout + result.stderr

        chat.send_message(
            f"Fix the failing doctests in {path}.\n"
            f"Preserve all original doctests and answers.\n\n"
            f"{report}"
        )

        try:
            current_examples = get_examples(
                file.read_text(encoding="utf-8")
            )

            preserved = all(
                current_examples[example] >= count
                for example, count in original_examples.items()
            )

        except (OSError, SyntaxError, ValueError):
            preserved = False

        if not preserved:
            file.write_bytes(before)
            return False

        result = run_tests(path)

        if result.returncode == 0:
            return True

    return False
