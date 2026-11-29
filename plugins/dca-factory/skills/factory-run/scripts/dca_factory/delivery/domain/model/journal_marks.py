"""What a story's journal says about its hand-overs, by the events' order alone (WP-94): which file was written, which
gate passed, held or refused, which file was marked an earlier pass's — each by the number of its latest event."""

from __future__ import annotations

import enum
import typing

from ....building_blocks import Value


class MarkKind(enum.Enum):
    """What an event did to a hand-over or a gate."""

    WROTE = "wrote"
    PASS = "pass"
    #: every check passed and a person is asked — the file holds, though the gate has not passed yet
    HELD = "held"
    FAIL = "fail"
    OUTDATED = "outdated"


class MarkName(Value):
    """What a mark is about: a hand-over's file name (`build.md`) or a gate's stage (`build`)."""

    value: str


class Seq(Value):
    """An event's number in the story's journal — 0 where no event says it."""

    value: int


class JournalMarks(Value):
    """The latest event's number for each kind and name the journal holds."""

    seqs: typing.Mapping[typing.Tuple[MarkKind, MarkName], Seq]

    def at(self, kind: MarkKind, name: MarkName) -> Seq:
        return self.seqs.get((kind, name), Seq(0))

    def has(self, kind: MarkKind, name: MarkName) -> typing.Optional[Seq]:
        return self.seqs.get((kind, name))


class Digest(Value):
    """A hand-over's content as a gate event names it — `gone` where there was none."""

    value: str

    def names(self, now: "Digest") -> bool:
        """Whether this recorded digest names the content <now>: the same, or the shorter stamp of an older gate its
        prefix; `gone` names only `gone`."""
        if GONE in (self.value, now.value):
            return self.value == now.value
        return self.value == now.value or (len(self.value) >= 12 and now.value.startswith(self.value))


#: The digest of a hand-over that was not there.
GONE = "gone"


class HandOverRead(Value):
    """One hand-over a gate read, and its content as the gate read it."""

    name: MarkName
    digest: Digest


class GateVerdict(Value):
    """A gate's verdict that let the story on — it passed, or every check passed and a person is asked —, as the journal
    keeps it: its stage, its number, and each hand-over it read."""

    stage: MarkName
    seq: Seq
    reads: typing.Tuple[HandOverRead, ...]

    def read(self, name: MarkName) -> typing.Optional[Digest]:
        """The content of <name> the gate read — None where it did not read it, or found none."""
        found = next((r.digest for r in self.reads if r.name == name), None)
        return None if found is None or found.value == GONE else found


class HandOverNow(Value):
    """A hand-over as it stands: its content, and the number of the event that first saw this content — 0 where none
    did."""

    name: MarkName
    digest: Digest
    seen: Seq
