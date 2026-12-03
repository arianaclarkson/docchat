
"""Write or patch one file and commit the change."""

from tools.write_files import write_files


def write_file(
    path,
    contents=None,
    commit_message="",
    diff=None,
):
    """Write or patch one file and report doctests."""

    if contents is not None and diff is not None:
        return "Error: provide either contents or diff"

    if diff is not None:
        entry = {
            "path": path,
            "diff": diff,
        }

    elif contents is not None:
        entry = {
            "path": path,
            "contents": contents,
        }

    else:
        return "Error: missing contents or diff"

    return write_files([entry], commit_message)
