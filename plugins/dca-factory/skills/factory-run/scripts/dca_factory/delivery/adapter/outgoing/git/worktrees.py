"""The stories' worktrees: where they live, whether a story has one, and whether its file is on the main line."""

from __future__ import annotations

import os
import typing
from .....sharedkernel.adapter.outgoing.platform.paths import posix_join, relative
from .....sharedkernel.adapter.outgoing.profile.profile_files import DEFAULTS, factory_home, PLACES_REL
from .repository import git


def worktrees_dir() -> str:
    """Where the stories' worktrees live, relative to the main checkout: beside the run folder."""
    runs = (PLACES_REL.get("runs") or DEFAULTS["runs"]).rstrip("/")
    return posix_join(os.path.dirname(runs) or ".dca-factory", "worktrees")


def worktree_of(story_id: str, home: typing.Optional[str] = None) -> str:
    """The story's worktree in the main checkout (here, unless FACTORY_HOME names another)."""
    return os.path.join(home or factory_home() or os.getcwd(), worktrees_dir(), story_id)


def has_worktree(story_id: str, home: typing.Optional[str] = None) -> bool:
    """Whether the story has its worktree: a checkout with git's `.git` file in it."""
    return os.path.isfile(os.path.join(worktree_of(story_id, home), ".git"))


def uncommitted_story(home: str, path: str, ref: str = "HEAD", changed: bool = True) -> str:
    """Why a story's file is not on the main line as the checkout has it — not in `ref`'s tree, or (with `changed`)
    changed since —, or "". A story's worktree starts from the main line's commit and the integrate step tests that
    tree: a story only the checkout holds is missing there, and the tests that read the backlog go red on the main
    line (#162). Outside a repository, before its first commit, or for a file outside the checkout, nothing is
    compared."""
    return uncommitted_stories(home, [path], ref, changed)[path]


def uncommitted_stories(home: str, paths: typing.Sequence[str], ref: str = "HEAD",
                        changed: bool = True) -> typing.Dict[str, str]:
    """{path: why} — `uncommitted_story` for every one of <paths>, git asked once for all of them: which of them
    `ref`'s tree holds, and which changed since."""
    found = {path: "" for path in paths}
    if not paths or git(home, "rev-parse", "--verify", "--quiet", ref)[0] != 0:
        return found
    rels = {path: relative(os.path.abspath(path), os.path.abspath(home)) for path in paths}
    inside = sorted({rel for rel in rels.values() if not rel.startswith("../")})
    if not inside:
        return found
    held = _names(git(home, "--literal-pathspecs", "ls-tree", "-r", "-z", "--full-name", "--name-only", ref, "--", *inside))
    moved = _names(git(home, "--literal-pathspecs", "diff", "--name-only", "-z", ref, "--", *inside)) if changed else set()
    for path, rel in rels.items():
        if rel.startswith("../"):
            continue
        if rel not in held:
            found[path] = f"{rel} is not committed"
        elif rel in moved:
            found[path] = f"{rel} changed since its last commit"
    return found


def _names(answer: typing.Tuple[int, str]) -> typing.Set[str]:
    """The paths of a `-z` listing git gave, none where it failed."""
    code, out = answer
    return {name for name in out.split("\0") if name} if code == 0 else set()
