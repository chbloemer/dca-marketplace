"""Show what the lessons did: per answered lesson, its findings per thousand changed lines before the answer and in the
stories begun after it, and the run of all findings over the stories — read only."""

from __future__ import annotations

import dataclasses
import typing

from ...building_blocks import UseCase
from ..domain.model.effect import Rate, effects, trend
from .shared.lesson_signals import LessonSignals

Model = typing.Dict[str, typing.Any]


@dataclasses.dataclass(frozen=True)
class ShowEffectQuery:
    pass


class ShowEffectInputPort(UseCase[ShowEffectQuery, Model], typing.Protocol):
    """`lessons` (record, key, place, answered, before, after — each stories, findings, lines, per_thousand) and
    `trend` (stories, findings, lines, per_thousand per window)."""


def rate_model(r: Rate) -> Model:
    per = r.per_thousand
    return dict(stories=r.stories.value, findings=r.findings.value, lines=r.lines.value,
                per_thousand=per.value if per is not None else None)


class ShowEffectUseCase(ShowEffectInputPort):
    """What each answer changed, measured, never judged."""

    def __init__(self, signals: LessonSignals) -> None:
        self._signals = signals

    def execute(self, query: ShowEffectQuery) -> Model:
        signals = tuple(self._signals.signals())
        runs = tuple(self._signals.runs())
        found = effects(self._signals.decided(), signals, runs)
        return dict(
            schema="lesson-effect/1",
            lessons=sorted([dict(record=e.lesson.record.value if e.lesson.record else "", key=e.lesson.key.value,
                          place=e.lesson.place.value if e.lesson.place else "",
                          answered=e.lesson.answered.value if e.lesson.answered else "",
                          before=rate_model(e.before), after=rate_model(e.after)) for e in found],
                           key=lambda m: (m["key"], m["answered"])),
            trend=[dict(rate_model(r), ids=[s.value for s in ids]) for ids, r in trend(signals, runs)])
