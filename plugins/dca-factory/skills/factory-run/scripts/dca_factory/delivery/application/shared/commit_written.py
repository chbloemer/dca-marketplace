"""A verb's write committed alone: what it changed in the backlog and the records, nothing a person left beside it."""

from __future__ import annotations

import typing

from .backlog_changes import BacklogChanges, Committed

T = typing.TypeVar("T")


def commit_written(changes: BacklogChanges, work: typing.Callable[[], T], message: str) -> typing.Tuple[T, Committed]:
    """<work> run, then the people's files it changed — and only those — committed with <message>. A file a person had
    changed before is theirs: it stays uncommitted, and the refusal names it."""
    before = changes.dirty()
    done = work()
    after = changes.dirty()
    changed = changes.people(path for path, digest in after.items() if before.get(path) != digest)
    mine = sorted(path for path in changed if path not in before)
    theirs = sorted(path for path in changed if path in before)
    committed = changes.commit(mine, message) if mine else Committed("", "")
    if theirs:
        left = f"changed by hand before, left uncommitted: {', '.join(theirs)}"
        return done, Committed(committed.head, f"{committed.refusal}; {left}" if committed.refusal else left)
    return done, committed
