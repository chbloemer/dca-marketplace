"""The backlog a cleanup task is drafted into, and the open findings it is counted from."""

from __future__ import annotations

import typing

from ....building_blocks import OutputPort
from ...domain.model.cleanup import (CleanupCandidate, CleanupState, CleanupTask, FindingRow, OpenFinding,
                                     OpenFindings, instruction_lines, placed_lesson)
from ...domain.model.lesson import Decided
from ...domain.model.words import Count, Detail, Moment, StoryId
from .lesson_signals import LessonSignals


class CleanupBacklog(OutputPort, typing.Protocol):
    """The open findings with their class, the cleanup tasks already written, and where a new one is filed."""

    def open_findings(self) -> typing.Sequence[OpenFinding]:
        """Every finding row nobody closed yet that carries a class, counted in its story's context; a row of a story
        without a context is left out — a task names the one context it changes."""
        ...

    def tasks(self) -> typing.Sequence[CleanupState]:
        """Every cleanup task of the backlog — an item the factory marked with the class it cleans."""
        ...

    def claimed(self) -> typing.FrozenSet[FindingRow]:
        """The rows a task not yet delivered names under `closes:` — no second task closes them."""
        ...

    def after(self) -> Count:
        """How many open findings of one class in one context make a cleanup task."""
        ...

    def at_once(self) -> Count:
        """How many cleanup drafts stand at a time."""
        ...

    def once_lines(self) -> typing.Sequence[Detail]:
        """The project's agent instruction lines that say a thing lives once — in one place, whoever needs it reads
        it from there."""
        ...

    def taken(self, item: StoryId) -> bool:
        """Whether a backlog item by this id exists already, in any case."""
        ...

    def write(self, task: CleanupTask, at: Moment) -> str:
        """File the task as a draft under the cleanup epic — the epic written first where the backlog lacks it — and
        say where, as a person reads it."""
        ...

    def keep(self, items: typing.Sequence[StoryId]) -> None:
        """The drafts written now, committed — a draft never waits uncommitted in a person's checkout."""
        ...


#: A cleanup task's id: this prefix and the next free number.
PREFIX = "CLEANUP"


class CleanupDrafts:
    """The candidates the open findings make, and the tasks they become: one draft per class and context at the
    bound, at most `cleanup.open` at a time, under the next free `CLEANUP-<n>`."""

    def __init__(self, backlog: CleanupBacklog, signals: LessonSignals) -> None:
        self._backlog = backlog
        self._signals = signals

    def drawn(self) -> typing.Tuple[typing.Tuple[CleanupCandidate, ...], typing.Tuple[CleanupCandidate, ...]]:
        """(every candidate, the ones a write would draft now)."""
        tasks = self._backlog.tasks()
        found = OpenFindings(tuple(self._backlog.open_findings()))
        candidates = found.candidates(tasks, self._backlog.claimed(), self._backlog.after())
        return candidates, OpenFindings.bounded(candidates, tasks, self._backlog.at_once())

    def follows(self, candidate: CleanupCandidate) -> typing.Tuple[typing.Optional[Decided], typing.Tuple[Detail, ...]]:
        """What the code of a candidate's rows should follow: the lesson placed for its class, the instruction lines."""
        return (placed_lesson(self._signals.decided(), candidate.key),
                instruction_lines(candidate.key, self._backlog.once_lines()))

    def task(self, candidate: CleanupCandidate, item: StoryId) -> CleanupTask:
        """The task a candidate becomes under <item>."""
        return CleanupTask(item, candidate, *self.follows(candidate))

    def free(self) -> StoryId:
        """The next id no backlog item carries."""
        n = 1
        while self._backlog.taken(StoryId(f"{PREFIX}-{n}")):
            n += 1
        return StoryId(f"{PREFIX}-{n}")

    def write(self, at: Moment) -> typing.List[typing.Tuple[CleanupTask, str]]:
        """[(task, where)] of each draft written now."""
        written = []
        for candidate in self.drawn()[1]:
            task = self.task(candidate, self.free())
            written.append((task, self._backlog.write(task, at)))
        if written:
            self._backlog.keep([task.item for task, _ in written])
        return written
