
"""Delete files and record the deletions in Git."""

import glob
from pathlib import Path

import git

from tools.path_utils import is_path_safe


def rm(path):
    """Delete matching files and commit the deletions."""

    if not is_path_safe(path):
        return f"Error: unsafe path: {path}"

    matches = [
        name
        for name in glob.glob(path, recursive=True)
        if Path(name).is_file() or Path(name).is_symlink()
    ]

    matches = list(dict.fromkeys(matches))

    # Validate every matched path before deleting anything.
    for name in matches:
        if not is_path_safe(name):
            return f"Error: unsafe path: {name}"

    if not matches:
        return f"No files matched: {path}"

    repo = git.Repo(".")
    tracked = []

    # Identify files already tracked by Git.
    for name in matches:
        if repo.git.ls_files("--", name):
            tracked.append(name)

    # Delete matching files.
    for name in matches:
        Path(name).unlink()

    # Commit only the tracked deletions.
    if tracked:
        repo.git.add("-u", "--", *tracked)

        repo.git.commit(
            "--only",
            "-m",
            f"[docchat] rm {path}",
            "--",
            *tracked,
        )

    return f"Deleted: {', '.join(matches)}"
