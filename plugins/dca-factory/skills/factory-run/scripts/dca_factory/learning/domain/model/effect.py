"""What an answered lesson did: its findings per thousand changed lines in the stories before the answer and in the
stories begun after it, and the run of all findings over the stories in the order they began."""

from __future__ import annotations

import typing

from ....building_blocks import Value
from .lesson import Decided, LessonKind, Signal, SignalKey
from .words import Count, Moment, StoryId

#: Stories per step of the run of all findings.
WINDOW = Count(5)


class StoryRun(Value):
    """One delivered story as an effect is measured over: when its latest run began its plan, and how many lines of
    code its commits changed."""

    story: StoryId
    began: typing.Optional[Moment]
    changed: Count


class PerThousand(Value):
    """Findings per thousand changed lines."""

    value: float


class Rate(Value):
    """Findings over stories and their changed lines; per thousand lines where any changed."""

    stories: Count
    findings: Count
    lines: Count

    @property
    def per_thousand(self) -> typing.Optional[PerThousand]:
        return PerThousand(round(self.findings.value * 1000 / self.lines.value, 2)) if self.lines.value else None


class Effect(Value):
    """One answered lesson: the rate of its key before the answer and in the stories begun after it."""

    lesson: Decided
    before: Rate
    after: Rate


def rate(runs: typing.Sequence[StoryRun], counted: typing.Mapping[StoryId, Count]) -> Rate:
    return Rate(Count(len(runs)), Count(sum(counted.get(r.story, Count(0)).value for r in runs)),
                Count(sum(r.changed.value for r in runs)))


def findings_by_story(signals: typing.Sequence[Signal],
                      key: typing.Optional[SignalKey] = None) -> typing.Dict[StoryId, Count]:
    """{story: findings} — of one key, or of every finding row with a class (its coarse signal, counted once)."""
    found: typing.Dict[StoryId, Count] = {}
    for s in signals:
        if s.kind is not LessonKind.FINDING:
            continue
        if (key is None and s.within is None) or (key is not None and s.key == key):
            found[s.evidence.story] = Count(found.get(s.evidence.story, Count(0)).value + 1)
    return found


def effects(decided: typing.Sequence[Decided], signals: typing.Sequence[Signal],
            runs: typing.Sequence[StoryRun]) -> typing.Tuple[Effect, ...]:
    """Each finding lesson a person answered with its time: before is every measured story that began before the
    answer, after every one that began after it; a story whose start is not known counts in neither."""
    found = []
    timed = [r for r in runs if r.began is not None]
    for d in decided:
        if d.kind is not LessonKind.FINDING or d.answered is None or d.place is None:
            continue
        counted = findings_by_story(signals, d.key)
        before = [r for r in timed if r.began is not None and r.began.value <= d.answered.value]
        after = [r for r in timed if r.began is not None and r.began.value > d.answered.value]
        found.append(Effect(d, rate(before, counted), rate(after, counted)))
    return tuple(found)


def trend(signals: typing.Sequence[Signal], runs: typing.Sequence[StoryRun],
          window: Count = WINDOW) -> typing.Tuple[typing.Tuple[typing.Tuple[StoryId, ...], Rate], ...]:
    """Every finding with a class per thousand changed lines, over the stories in the order they began, <window> at a
    time."""
    ordered = sorted((r for r in runs if r.began is not None), key=lambda r: r.began.value if r.began else "")
    counted = findings_by_story(signals)
    step = window.value
    return tuple((tuple(r.story for r in ordered[i:i + step]), rate(ordered[i:i + step], counted))
                 for i in range(0, len(ordered), step))
