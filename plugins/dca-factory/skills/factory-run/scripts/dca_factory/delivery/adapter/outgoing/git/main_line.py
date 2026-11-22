"""A commit of what the pipeline wrote into a checkout outside a story's own commit."""

from __future__ import annotations

import os
import typing

from .repository import git, git_identity


def commit_on_main_line(home: str, paths: typing.Sequence[str], message: str) -> bool:
    """What the pipeline wrote into a checkout outside a story's own commit — a stamp, an answered line, a lesson —
    committed there at once, those paths only: left in the working tree, it would hold up a person's commit until a
    delivery took it. Whatever else the checkout holds, staged or not, stays as it is. False where nothing was
    committed: no repository, nothing changed, or git refused."""
    top = git(home, "rev-parse", "--show-toplevel")
    if top[0] != 0:
        return False
    root = top[1].strip()
    rels = []
    for path in dict.fromkeys(paths):
        rel = os.path.relpath(os.path.realpath(path), os.path.realpath(root)).replace("\\", "/")
        if not rel.startswith("../") and (os.path.exists(os.path.join(root, rel)) or git(root, "ls-files", "--", rel)[1]):
            rels.append(rel)
    if not rels or git(root, "add", "-A", "--", *rels)[0] != 0:
        return False
    if git(root, "diff", "--cached", "--quiet", "HEAD", "--", *rels)[0] == 0:
        return False
    return git(root, *git_identity(root), "commit", "--no-verify", "--quiet", "-m", message, "--", *rels)[0] == 0
