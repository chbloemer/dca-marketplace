"""Show the cleanup candidates: each class of open findings in one context at the bound, with its rows and what the
code should follow — read only."""

from __future__ import annotations

import dataclasses
import typing

from ...building_blocks import UseCase
from ..domain.model.cleanup import CleanupCandidate
from ..domain.model.lesson import Decided
from ..domain.model.words import Detail
from .shared.cleanup_backlog import CleanupBacklog, CleanupDrafts
from .shared.lesson_signals import LessonSignals

Model = typing.Dict[str, typing.Any]


@dataclasses.dataclass(frozen=True)
class ShowCleanupQuery:
    pass


class ShowCleanupInputPort(UseCase[ShowCleanupQuery, Model], typing.Protocol):
    """`candidates` (key, context, findings, stories, rows — row, where, words —, lesson, lines, writes), `after`,
    `open_at_once`, and how many candidates `wait` beyond it."""


def candidate_model(candidate: CleanupCandidate, lesson: typing.Optional[Decided],
                    lines: typing.Sequence[Detail]) -> Model:
    """A cleanup candidate as the views read it."""
    return dict(key=candidate.key.value, context=candidate.context.value, findings=candidate.findings.value,
                stories=candidate.stories.value,
                rows=[dict(row=r.row.value, where=r.where.value, words=r.words.value) for r in candidate.rows],
                lesson=(dict(record=lesson.record.value if lesson.record else "",
                             place=lesson.place.value if lesson.place else "")
                        if lesson is not None else None),
                lines=[line.value for line in lines])


class ShowCleanupUseCase(ShowCleanupInputPort):
    """Every class of open findings in a context at the bound that no standing cleanup task covers — what a write
    would draft next, and what waits beyond `cleanup.open`."""

    def __init__(self, backlog: CleanupBacklog, signals: LessonSignals) -> None:
        self._backlog = backlog
        self._drafts = CleanupDrafts(backlog, signals)

    def execute(self, query: ShowCleanupQuery) -> Model:
        candidates, now = self._drafts.drawn()
        return dict(schema="cleanup/1",
                    candidates=[dict(candidate_model(c, *self._drafts.follows(c)), writes=c in now)
                                for c in candidates],
                    after=self._backlog.after().value, open_at_once=self._backlog.at_once().value,
                    wait=len(candidates) - len(now))
