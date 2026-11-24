"""Learning's use cases, wired to delivery's open host service and to learning's own issue folder."""

from __future__ import annotations

import typing

from ..learning.adapter.outgoing.delivery.delivery_cleanup import DeliveryCleanup
from ..learning.adapter.outgoing.delivery.delivery_lessons import DeliveryLessons
from ..learning.adapter.outgoing.delivery.delivery_signals import DeliverySignals
from ..learning.adapter.outgoing.files.issue_files import LessonIssueFiles
from ..learning.application.shared.lesson_records import LessonProposals
from ..learning.application.shared.cleanup_backlog import CleanupDrafts
from ..learning.application.show_cleanup import ShowCleanupUseCase
from ..learning.application.show_effect import ShowEffectUseCase
from ..learning.application.show_lessons import ShowLessonsUseCase
from ..learning.application.write_cleanup import WriteCleanupUseCase
from ..learning.application.write_issue import WriteIssueUseCase
from ..learning.application.write_lessons import WriteLessonsUseCase
from ..learning.domain.model.words import Moment


def show_lessons(cwd: str, epics: typing.Optional[str] = None) -> ShowLessonsUseCase:
    return ShowLessonsUseCase(DeliverySignals(cwd, epics))


def show_effect(cwd: str, epics: typing.Optional[str] = None) -> ShowEffectUseCase:
    return ShowEffectUseCase(DeliverySignals(cwd, epics))


def write_lessons(cwd: str) -> WriteLessonsUseCase:
    return WriteLessonsUseCase(DeliverySignals(cwd), DeliveryLessons(cwd))


def show_cleanup(cwd: str, epics: typing.Optional[str] = None) -> ShowCleanupUseCase:
    return ShowCleanupUseCase(DeliveryCleanup(cwd, epics), DeliverySignals(cwd, epics))


def write_cleanup(cwd: str) -> WriteCleanupUseCase:
    return WriteCleanupUseCase(DeliveryCleanup(cwd), DeliverySignals(cwd))


def write_issue(cwd: str) -> WriteIssueUseCase:
    return WriteIssueUseCase(LessonIssueFiles(cwd))


def propose_lessons(cwd: str) -> typing.Callable[[str], typing.List[typing.Tuple[str, str, str]]]:
    """What the backlog run calls when nothing more can run: each candidate nobody was asked yet becomes a lesson
    record, and each class of open findings in a context at `cleanup.after` a draft task that closes them —
    [(record or task id, kind — a lesson's kind, or `task` —, where)]. Delivery calls it by the moment it reads,
    knowing no lesson."""
    proposals = LessonProposals(DeliverySignals(cwd), DeliveryLessons(cwd))
    cleanup = CleanupDrafts(DeliveryCleanup(cwd), DeliverySignals(cwd))
    return lambda at: [(rid, kind.value, where) for rid, kind, where in proposals.propose(Moment(at))] + \
        [(task.item.value, "task", where) for task, where in cleanup.write(Moment(at))]
