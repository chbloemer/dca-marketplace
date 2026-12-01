"""Git as the factory runs it: UTF-8 always, an answer on stdout alone where git succeeds, a blob exactly as git
holds it, a committer where the repository names none."""

from __future__ import annotations

import typing

from .....sharedkernel.adapter.outgoing.platform.processes import run, run_raw


def git(cwd: str, *args: str, env: typing.Optional[typing.Mapping[str, str]] = None) -> typing.Tuple[int, str]:
    try:
        completed = run(["git", *args], cwd, env=env)
    except OSError as error:
        return 1, str(error)
    # A success answers on stdout alone: git warns on stderr while it succeeds — on Windows "LF will be replaced by
    # CRLF" beside the hash of `hash-object` — and a warning read as the answer is a blob that does not exist.
    if completed.code == 0:
        return 0, completed.out.strip()
    return completed.code, completed.both.strip()


def git_blob(cwd: str, spec: str) -> typing.Tuple[int, str]:
    """(code, text) of one object — `<blob hash>` or `<ref>:<path>` — exactly as git holds it. `git` strips its
    answer, which would take a first line's indentation with it; a file's content is read here, never there."""
    try:
        completed = run(["git", "cat-file", "blob", spec], cwd)
    except OSError as error:
        return 1, str(error)
    if completed.code == 0:
        return 0, completed.out
    return completed.code, completed.both.strip()


def head_blobs(cwd: str, paths: typing.Sequence[str]) -> typing.Dict[str, str]:
    """{path: blob} of those <paths> HEAD holds as files — paths from the checkout's top, as `HEAD:<path>` reads them —
    asked of git once for all of them, not once per path."""
    if not paths:
        return {}
    try:
        completed = run_raw(["git", "ls-tree", "-z", "--full-tree", "HEAD", "--", *paths], cwd)
    except OSError:
        return {}
    if completed.code != 0:
        return {}
    found: typing.Dict[str, str] = {}
    for entry in completed.out.decode("utf-8", "replace").split("\0"):
        head, _, path = entry.partition("\t")
        fields = head.split()
        if len(fields) == 3 and fields[1] == "blob":
            found[path] = fields[2]
    return found


def git_identity(cwd: str) -> typing.List[str]:
    """`-c user.name=… -c user.email=…` where the repository names no committer — a factory commit must not
    fail on a machine that never committed."""
    if git(cwd, "config", "user.email")[1].strip():
        return []
    return ["-c", "user.name=dca-factory", "-c", "user.email=dca-factory@localhost"]
