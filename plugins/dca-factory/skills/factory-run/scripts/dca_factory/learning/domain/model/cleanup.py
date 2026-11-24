"""Garbage collection: open findings of one class in one context, past a bound, become one draft task that closes them.

A lesson places the rule that stops new findings of a class; nothing removes the old ones, and left lying they are a
pattern the next change copies. Counted, never judged: the open rows of a class in a context are counted, a draft is
written where they reach the bound, the largest first, never more drafts at once than a person reads — and the person
releases it like any task."""

from __future__ import annotations

import enum
import typing

from ....building_blocks import Id, Value
from .lesson import Decided, LessonKind, SignalKey, Target
from .words import Count, Detail, StoryId

#: How many open findings of one class in one context make a cleanup task, and how many cleanup drafts stand at a
#: time — the profile's `cleanup.after` and `cleanup.open` where it names them.
CLEANUP_AFTER = Count(10)
CLEANUP_OPEN = Count(3)

#: The finding type whose instruction lines are the project's own "lives once": duplication.
DUPLICATION = Detail("duplication")
#: The finding target whose cleanup may move a test's helper or drop a duplicate test, every assertion kept.
TEST = Target("test")


class FindingRow(Id):
    """A finding row as a task's `closes:` names it: `<story>#<n>`."""

    value: str


class ContextName(Value):
    """The bounded context a finding is counted in — its story's `context:`."""

    value: str


class OpenFinding(Value):
    """A finding nobody closed yet, with its class, the context it is counted in and its words as a person reads
    them first — the plain sentence, else the defect."""

    row: FindingRow
    story: StoryId
    key: SignalKey
    context: ContextName
    where: Detail
    words: Detail


class Standing(enum.Enum):
    """Where a cleanup task in the backlog stands: a draft waits for a person; released, it is approved or running;
    done, it was delivered or superseded and stops nothing."""

    DRAFT = "draft"
    RELEASED = "released"
    DONE = "done"

    @classmethod
    def of(cls, status: Detail) -> Standing:
        """The standing a backlog item's status says: `draft` (or none) a draft, `delivered` and `superseded` done,
        every other status released."""
        said = status.value.strip().lower()
        if said in ("", "draft"):
            return cls.DRAFT
        return cls.DONE if said in ("delivered", "superseded") else cls.RELEASED


class CleanupState(Value):
    """A cleanup task already in the backlog: what it cleans, where, and where it stands."""

    item: StoryId
    key: SignalKey
    context: ContextName
    standing: Standing


class CleanupCandidate(Value):
    """One class in one context at the bound: the open rows a task would close, in story order."""

    key: SignalKey
    context: ContextName
    rows: typing.Tuple[OpenFinding, ...]

    @property
    def findings(self) -> Count:
        return Count(len(self.rows))

    @property
    def stories(self) -> Count:
        return Count(len({r.story for r in self.rows}))


class OpenFindings(Value):
    """Every open finding with a class, and the rows a standing task names already."""

    items: typing.Tuple[OpenFinding, ...]

    def candidates(self, tasks: typing.Sequence[CleanupState], claimed: typing.FrozenSet[FindingRow],
                   after: Count = CLEANUP_AFTER) -> typing.Tuple[CleanupCandidate, ...]:
        """One candidate per class and context whose open rows — those no standing task names under `closes:` — reach
        <after>; none where a cleanup task for that class and context still stands. The most rows first, then the
        class and the context, so the same files give the same order."""
        grouped: typing.Dict[typing.Tuple[SignalKey, ContextName], typing.List[OpenFinding]] = {}
        for finding in self.items:
            if finding.row not in claimed:
                grouped.setdefault((finding.key, finding.context), []).append(finding)
        standing = {(t.key, t.context) for t in tasks if t.standing is not Standing.DONE}
        drawn = [CleanupCandidate(key, context, tuple(rows)) for (key, context), rows in grouped.items()
                 if len(rows) >= after.value and (key, context) not in standing]
        return tuple(sorted(drawn, key=lambda c: (-c.findings.value, c.key.value, c.context.value)))

    @staticmethod
    def bounded(candidates: typing.Sequence[CleanupCandidate], tasks: typing.Sequence[CleanupState],
                at_once: Count = CLEANUP_OPEN) -> typing.Tuple[CleanupCandidate, ...]:
        """The candidates written now: at most <at_once> cleanup drafts stand at a time, the largest first; the rest
        wait, counted, and come in as one is released or dropped."""
        room = max(0, at_once.value - sum(1 for t in tasks if t.standing is Standing.DRAFT))
        return tuple(candidates[:room])


def placed_lesson(decided: typing.Sequence[Decided], key: SignalKey) -> typing.Optional[Decided]:
    """The lesson that placed a rule for this class in the project — its finding key, or the coarser `<target>/<type>`
    it lies in —, answered last; None where none was. A place the maintainers' (the factory, the rule suite, the
    knowledge: an issue text, nothing here) gives the code nothing to follow, and neither do `not now` and `never`."""
    parts = key.value.split("/")
    coarse = SignalKey("/".join(parts[1:3])) if len(parts) == 4 else None
    placed = [d for d in decided if d.kind is LessonKind.FINDING and d.placed and d.place is not None
              and not d.place.goes_up and (d.key == key or d.key == coarse)]
    last = None
    for d in placed:
        if last is None or d.later_than(last):
            last = d
    return last


class CleanupTask(Value):
    """A candidate as the task that closes it: its id in the backlog, the rows, and what the code should follow — the
    lesson placed for the class, and the project's instruction lines that say where a thing lives."""

    item: StoryId
    candidate: CleanupCandidate
    lesson: typing.Optional[Decided]
    lines: typing.Tuple[Detail, ...]

    @property
    def cleans_tests(self) -> bool:
        """Whether its class lies in the tests: a helper or a sample may move into the test support, a duplicate test
        may go — every assertion kept."""
        return self.candidate.key.target() == TEST


def instruction_lines(key: SignalKey, lines: typing.Sequence[Detail]) -> typing.Tuple[Detail, ...]:
    """The project's instruction lines a cleanup task of this class names: for duplication the lines that say a thing
    lives once; for every other type none."""
    return tuple(lines) if key.finding_type() == DUPLICATION else ()
