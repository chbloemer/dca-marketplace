"""What the working tree looked like at one edge of a stage window (WP-202), and what a window changed (WP-243 #24).

Taken once when a window starts and once when it ends: the files that differ from HEAD with the digest of their
bytes, which of them git tracks, HEAD itself, and the tree object of everything as it is. What a window changed is one
answer — its tree after minus its tree before, a move resolved as one rename (`ChangeSet`); a stage's record, the
story's record and every check that asks read that answer."""

from __future__ import annotations

import enum
import typing

from ....building_blocks import Value
from .project_path import ProjectPath


class Digest(Value):
    """A file's content as an observation saw it: the sha256 of its bytes, `deleted`, or `-` where nothing hashed it."""

    value: str


#: A file that HEAD has and the working tree no longer does.
DELETED = Digest("deleted")
#: A file observed without its content (no hashing on that machine): names only.
UNHASHED = Digest("-")
#: A path an observation does not list, as HEAD has it.
AS_HEAD = Digest("head")


class Hashing(enum.Enum):
    """Whether the observation carries content digests, or names only."""

    HASHED = "hashed"
    NAMES_ONLY = "names only"


class ObjectName(Value):
    """A git object's name — a tree's or a commit's."""

    value: str


class TreeChange(enum.Enum):
    """What a window did to a path, as the changed-files records write it."""

    ADDED = "added"
    MODIFIED = "modified"
    REMOVED = "removed"
    #: moved from `origin`, its content kept or changed — one change, never a removal beside an addition
    RENAMED = "renamed"


class ObservedFile(Value):
    """One path that differs from HEAD at the edge: its digest, and whether git tracks it."""

    place: ProjectPath
    digest: Digest
    _tracked: bool

    @property
    def tracked(self) -> bool:
        """Whether git tracks the path."""
        return self._tracked


class ChangedFile(Value):
    """One row of a window's changes: what happened, the path as it is after it — and where a rename came from."""

    change: TreeChange
    place: ProjectPath
    origin: typing.Optional[ProjectPath] = None

    def __post_init__(self) -> None:
        if (self.change is TreeChange.RENAMED) != (self.origin is not None):
            raise ValueError("a rename names where it came from, and nothing else does")

    def present(self) -> bool:
        """Whether the path is there after the change — added, modified or the rename's destination."""
        return self.change is not TreeChange.REMOVED


class ChangeSet(Value):
    """What a window changed: its tree after minus its tree before, one row per path the change leaves, a rename one
    row with its origin. The one answer to "what changed" — every record of it is a view."""

    rows: typing.Tuple[ChangedFile, ...]

    def places(self) -> typing.Tuple[ProjectPath, ...]:
        """Every path the change leaves changed: added, modified, removed, a rename's destination — never its origin,
        a move is one change at the place it went to."""
        return tuple(row.place for row in self.rows)

    def present(self) -> typing.Tuple[ProjectPath, ...]:
        """The paths there after the change."""
        return tuple(row.place for row in self.rows if row.present())

    def touched(self) -> typing.Tuple[ProjectPath, ...]:
        """Every path the change touched — a rename's origin too: what a commit has to take."""
        return tuple(sorted({p for row in self.rows for p in (row.place, row.origin) if p is not None},
                            key=lambda place: place.value))

    def within(self, places: typing.AbstractSet[ProjectPath]) -> ChangeSet:
        """The rows at <places> — the part of this change another one also made."""
        return ChangeSet(tuple(row for row in self.rows if row.place in places))


class TreeObservation(Value):
    """The working tree at one edge of a window."""

    files: typing.Tuple[ObservedFile, ...]
    head: typing.Optional[ObjectName]
    tree: typing.Optional[ObjectName]
    hashing: Hashing

    def digests(self) -> typing.Dict[ProjectPath, Digest]:
        """{path: digest} — the snapshot's view."""
        return {f.place: f.digest for f in self.files}

    def head_moved_from(self, earlier: TreeObservation) -> bool:
        return self.head != earlier.head
