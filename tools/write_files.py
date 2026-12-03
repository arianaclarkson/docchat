
"""Write or patch multiple files and commit the changes."""

from pathlib import Path

import git

from tools.path_utils import is_path_safe
from tools.doctests import doctests
from tools.patch_utils import prepare_patch


def write_files(files, commit_message):
    """Write or patch files in one Git commit."""

    prepared = {}
    resolved_paths = set()

    # Validate the entire batch before modifying anything.
    try:
        for entry in files:
            path = entry.get("path")

            if not isinstance(path, str) or not is_path_safe(path):
                return f"Error: unsafe path: {path}"

            target = Path(path)
            normalized = target.as_posix()
            resolved = target.resolve()

            if resolved in resolved_paths:
                return f"Error: duplicate path: {path}"

            resolved_paths.add(resolved)

            if target.is_symlink():
                return f"Error: symbolic link: {path}"

            if target.exists() and not target.is_file():
                return f"Error: not a file: {path}"

            has_contents = "contents" in entry
            has_diff = "diff" in entry

            if has_contents == has_diff:
                return (
                    f"Error: provide either contents or diff "
                    f"for {path}"
                )

            if has_diff:
                contents = prepare_patch(path, entry["diff"])
            else:
                contents = entry["contents"]

            if not isinstance(contents, str):
                return f"Error: invalid contents for {path}"

            # Check encoding before writing any file.
            contents.encode("utf-8")

            prepared[normalized] = contents

        # Reject incompatible paths, such as a file and its child.
        for path in resolved_paths:
            for parent in path.parents:
                if parent in resolved_paths:
                    return "Error: conflicting file paths"
                if parent.exists() and not parent.is_dir():
                    return f"Error: invalid parent: {parent}"

    except (ValueError, TypeError, OSError, AttributeError) as error:
        return f"Error: {error}"

    if not prepared:
        return "No files to write."

    repo = git.Repo(".")
    paths = list(prepared)

    # Every entry is valid; now make the real changes.
    for path, contents in prepared.items():
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(contents.encode("utf-8"))

    # Stage only requested files.
    repo.git.add("--", *paths)

    changes = repo.git.diff(
        "--cached", "--name-only", "--", *paths
    )

    if changes:
        repo.git.commit(
            "--only",
            "-m",
            f"[docchat] {commit_message}",
            "--",
            *paths,
        )

        reports = [
            f"Committed: [docchat] {commit_message}"
        ]
    else:
        reports = ["No changes to commit."]

    # Return every Python file's doctest report.
    for path in paths:
        if path.endswith(".py"):
            reports.append(
                f"Doctests for {path}:\n{doctests(path)}"
            )

    return "\n\n".join(reports)
