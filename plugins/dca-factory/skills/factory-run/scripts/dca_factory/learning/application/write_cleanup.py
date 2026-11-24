"""Write the cleanup tasks: each class of open findings in one context at the bound becomes one draft task that
closes its rows — a person releases it like any task."""

from __future__ import annotations

import dataclasses
import typing

from ...building_blocks import UseCase
from ..domain.model.words import Moment
from .shared.cleanup_backlog import CleanupBacklog, CleanupDrafts
from .shared.lesson_signals import LessonSignals

Model = typing.Dict[str, typing.Any]


@dataclasses.dataclass(frozen=True)
class WriteCleanupCommand:
    at: Moment


class WriteCleanupInputPort(UseCase[WriteCleanupCommand, Model], typing.Protocol):
    """`written`: [{id, key, context, closes, depends_on, path}] of the drafts written now — `depends_on` the earlier
    cleanup task whose rows' files overlap, [] where none does; none where no class reached the bound,
    a cleanup task for it still stands, or `cleanup.open` drafts wait already."""


class WriteCleanupUseCase(WriteCleanupInputPort):
    def __init__(self, backlog: CleanupBacklog, signals: LessonSignals) -> None:
        self._drafts = CleanupDrafts(backlog, signals)

    def execute(self, command: WriteCleanupCommand) -> Model:
        return dict(written=[dict(id=task.item.value, key=task.candidate.key.value,
                                  context=task.candidate.context.value,
                                  closes=[r.row.value for r in task.candidate.rows],
                                  depends_on=[task.after.value] if task.after else [], path=path)
                             for task, path in self._drafts.write(command.at)])
