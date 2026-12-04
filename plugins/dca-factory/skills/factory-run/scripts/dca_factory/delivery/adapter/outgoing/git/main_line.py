"""A commit of what the pipeline wrote into a checkout outside a story's own commit."""

from __future__ import annotations

import os
import typing

from .....sharedkernel.adapter.outgoing.platform.paths import relative
from .....sharedkernel.adapter.outgoing.profile.profile_files import place
from ....application.shared.backlog_changes import Committed
from ....application.shared.main_line_lock import MainLineHeld
from .checkout import checkout_of
from .main_line_lock import MainLineLockFolder, lock_path
from .repository import git, git_identity


def main_checkout(root: str) -> str:
    """The main checkout <root> belongs to — itself, or the one whose worktree it is."""
    checkout = checkout_of(root)
    if checkout is None:
        return root
    folder = checkout.common_dir
    return os.path.dirname(folder) if os.path.basename(folder) == ".git" else root


def main_line_lock(root: str, holder: str, wait: typing.Optional[float] = None) -> MainLineLockFolder:
    """The main line's lock of the checkout <root>, beside its main checkout's run folder."""
    return MainLineLockFolder(lock_path(main_checkout(root), place("runs")), holder, wait)


def commit_on_main_line(home: str, paths: typing.Sequence[str], message: str) -> Committed:
    """What the pipeline wrote into a checkout outside a story's own commit — a stamp, an answered line, a question, a
    lesson — committed there at once under the main line's lock, those paths only: left in the working tree, it would
    hold up a person's commit until a delivery took it. Whatever else the checkout holds, staged or not, stays as it
    is. No head and no refusal where nothing was committed because there was nothing to commit (no repository,
    nothing changed); a refusal where git refused or the lock stayed with another writer."""
    checkout = checkout_of(home)
    if checkout is None:
        return Committed("", "")
    root = checkout.top
    rels = []
    for path in dict.fromkeys(paths):
        rel = relative(os.path.realpath(path), os.path.realpath(root))
        if not rel.startswith("../") and (os.path.exists(os.path.join(root, rel)) or git(root, "ls-files", "--", rel)[1]):
            rels.append(rel)
    if not rels:
        return Committed("", "")
    try:
        with main_line_lock(root, f"the commit {message.splitlines()[0]!r}").held():
            added = git(root, "add", "-A", "--", *rels)
            if added[0] != 0:
                return Committed("", f"git add refused: {added[1][:300]}")
            if git(root, "diff", "--cached", "--quiet", "HEAD", "--", *rels)[0] == 0:
                return Committed("", "")
            done = git(root, *git_identity(root), "commit", "--no-verify", "--quiet", "-m", message, "--", *rels)
            if done[0] != 0:
                git(root, "reset", "--quiet", "--", *rels)
                return Committed("", f"git commit refused: {done[1][:300]}")
            return Committed(git(root, "rev-parse", "--short", "HEAD")[1].strip(), "")
    except MainLineHeld as held:
        return Committed("", str(held))


def tracked_file(path: str) -> bool:
    """Whether git tracks the file in its checkout — committed evidence, not a working file."""
    folder = os.path.dirname(os.path.abspath(path))
    return git(folder, "ls-files", "--error-unmatch", "--", os.path.basename(path))[0] == 0


def take_back(paths: typing.Sequence[str]) -> None:
    """What a refused commit leaves of the pipeline's own writes, taken back: a file it made is removed, a tracked
    file it removed is restored — nothing is left that reads as a person's change."""
    for path in dict.fromkeys(paths):
        folder, name = os.path.dirname(path) or ".", os.path.basename(path)
        while folder and not os.path.isdir(folder):
            name, folder = os.path.join(os.path.basename(folder), name), os.path.dirname(folder)
        if not folder:
            continue
        tracked = bool(git(folder, "ls-files", "--", name)[1])
        if os.path.isfile(path) and not tracked:
            os.remove(path)
        elif not os.path.exists(path) and tracked:
            git(folder, "checkout", "HEAD", "--", name)
