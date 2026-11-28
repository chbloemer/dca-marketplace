"""The backlog a cleanup task is drafted into, and the open findings it is counted from."""

from __future__ import annotations

import typing

from ....building_blocks import OutputPort, UseCaseException
from ...domain.model.cleanup import (CleanupCandidate, CleanupState, CleanupTask, Earlier, FindingRow, OpenFinding,
                                     OpenFindings, earlier_tasks, instruction_lines, placed_lesson, waits_for)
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

    def fitting_lines(self, kind: Detail) -> typing.Sequence[Detail]:
        """The project's agent instruction lines that fit a finding type, by its general words — for duplication the
        lines that say a thing lives once, for naming what a name says, for an interface what a port or a signature
        carries, for a domain concept where a domain decision is made and what a concept is; none for another type."""
        ...

    def taken(self, item: StoryId) -> bool:
        """Whether a backlog item by this id exists already, in any case."""
        ...

    def write(self, task: CleanupTask, at: Moment) -> str:
        """File the task as a draft under the cleanup epic — the epic written first where the backlog lacks it — and
        say where, as a person reads it."""
        ...

    def keep(self, items: typing.Sequence[StoryId]) -> typing.Optional[Detail]:
        """The drafts written now, committed — a draft never waits uncommitted in a person's checkout. None when they
        are; else why not, with the drafts taken back."""
        ...


class DraftsNotKept(UseCaseException):
    """The cleanup drafts were written, but their commit was refused and they were taken back; the message says
    why."""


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
        lesson = placed_lesson(self._signals.decided(), candidate.key)
        return lesson, instruction_lines(candidate.key, lesson,
                                         self._backlog.fitting_lines(candidate.key.finding_type()))

    def task(self, candidate: CleanupCandidate, item: StoryId,
             after: typing.Optional[StoryId] = None) -> CleanupTask:
        """The task a candidate becomes under <item>, waiting for <after> where it names one."""
        return CleanupTask(item, candidate, *self.follows(candidate), after=after)

    def free(self) -> StoryId:
        """The next id no backlog item carries."""
        n = 1
        while self._backlog.taken(StoryId(f"{PREFIX}-{n}")):
            n += 1
        return StoryId(f"{PREFIX}-{n}")

    def write(self, at: Moment) -> typing.List[typing.Tuple[CleanupTask, str]]:
        """[(task, where)] of each draft written now. A draft whose rows' files overlap an earlier cleanup task not yet
        delivered depends on the latest such one — those written now in the order written, the largest first —, so
        two tasks that change the same files form a chain and never run side by side."""
        written = []
        earlier = earlier_tasks(self._backlog.tasks(), self._backlog.open_findings())
        for candidate in self.drawn()[1]:
            task = self.task(candidate, self.free(), waits_for(candidate, earlier))
            written.append((task, self._backlog.write(task, at)))
            earlier.append(Earlier(task.item, candidate.files))
        if written:
            refused = self._backlog.keep([task.item for task, _ in written])
            if refused is not None:
                raise DraftsNotKept(f"the cleanup drafts {', '.join(t.item.value for t, _ in written)} could not be "
                                    f"committed and were taken back: {refused.value}")
        return written
