
"""Validate and prepare unified diff patches."""

import subprocess
import tempfile

from pathlib import Path

from tools.path_utils import is_path_safe


def prepare_patch(path, diff):
    """Return patched contents without changing the real file."""

    if not is_path_safe(path):
        raise ValueError(f"Unsafe path: {path}")

    target = Path(path)

    if not target.is_file() or target.is_symlink():
        raise ValueError("Patch requires an existing text file")

    if not isinstance(diff, str):
        raise ValueError("Invalid diff")

    original = target.read_bytes()
    original.decode("utf-8")

    name = target.as_posix()
    lines = diff.splitlines()

    # Find the unified diff file headers.
    header = next(
        (i for i, line in enumerate(lines)
         if line.startswith("--- ")),
        None,
    )

    if header is None or header + 1 >= len(lines):
        raise ValueError("Missing patch headers")

    old_name = lines[header][4:].split("\t")[0]
    new_name = lines[header + 1][4:].split("\t")[0]

    if old_name == f"a/{name}" and new_name == f"b/{name}":
        strip = "-p1"
    elif old_name == name and new_name == name:
        strip = "-p0"
    else:
        raise ValueError("Patch filenames do not match target")

    # Reject unsupported file operations.
    for line in lines[:header]:
        if line.startswith((
            "new file mode",
            "deleted file mode",
            "old mode",
            "new mode",
            "rename from",
            "rename to",
            "copy from",
            "copy to",
            "GIT binary patch",
            "Binary files",
        )):
            raise ValueError("Unsupported patch operation")

    if not any(line.startswith("@@ ") for line in lines):
        raise ValueError("Patch contains no hunks")

    # Use a temporary directory to avoid partial real edits.
    with tempfile.TemporaryDirectory() as directory:
        temporary = Path(directory) / name
        temporary.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_bytes(original)

        def run_git(options):
            return subprocess.run(
                ["git", "apply", strip, *options, "-"],
                input=diff.encode("utf-8"),
                capture_output=True,
                cwd=directory,
            )

        # Confirm that exactly one requested file is affected.
        stats = run_git(["--numstat", "-z"])

        if stats.returncode != 0:
            raise ValueError(
                stats.stderr.decode("utf-8", errors="replace")
            )

        entries = stats.stdout.rstrip(b"\0").split(b"\0")

        if len(entries) != 1:
            raise ValueError("Patch must affect exactly one file")

        fields = entries[0].split(b"\t", 2)

        if (
            len(fields) != 3
            or fields[2].decode("utf-8") != name
            or not fields[0].isdigit()
            or not fields[1].isdigit()
        ):
            raise ValueError("Invalid patch target")

        # Check patch context before applying.
        checked = run_git(["--check", "--whitespace=nowarn"])

        if checked.returncode != 0:
            raise ValueError(
                checked.stderr.decode("utf-8", errors="replace")
            )

        # Apply only to the temporary copy.
        applied = run_git(["--whitespace=nowarn"])

        if applied.returncode != 0:
            raise ValueError(
                applied.stderr.decode("utf-8", errors="replace")
            )

        if not temporary.is_file() or temporary.is_symlink():
            raise ValueError("Patch removed or replaced the file")

        return temporary.read_bytes().decode("utf-8")
