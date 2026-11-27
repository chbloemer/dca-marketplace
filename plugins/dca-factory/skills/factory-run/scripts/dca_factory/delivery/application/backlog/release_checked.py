"""Release drafts that hold the backlog's check and leave no question open — the verb `factory.sh backlog release`."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import DomainEventPublisher, TransactionBoundary, UseCase
from ...domain.model.moment import Moment
from ...domain.model.person import Person
from ...domain.model.story import Story, StoryId, StoryStatus
from ...domain.model.story_words import Detail
from ..shared.backlog_changes import BacklogChanges
from ..shared.commit_written import commit_written
from ..shared.decision_record_repository import DecisionRecordRepository
from ..shared.story_repository import StoryNotFound, StoryRepository


@dataclasses.dataclass(frozen=True)
class ReleaseCheckedCommand:
    stories: typing.Tuple[StoryId, ...]
    by: Person
    at: Moment


@dataclasses.dataclass(frozen=True)
class ReleaseLine:
    """One story's outcome: released, or the line that says why not — and whether that is a refusal (exit 1)."""

    story: StoryId
    released: bool
    said: str
    refused: bool


@dataclasses.dataclass(frozen=True)
class ReleasesDone:
    lines: typing.Tuple[ReleaseLine, ...]
    commit: str
    refusal: str


class ReleaseCheckedInputPort(UseCase[ReleaseCheckedCommand, ReleasesDone], typing.Protocol):
    """Release each draft that may be released; name each that may not."""


#: the check a release asks of a draft — the gate's backlog check and the review the contract asks for: the problems
#: it names for one story
Checked = typing.Callable[[StoryId], typing.Sequence[str]]
#: what a release stamps beside the status: the contract the story was released under
Stamp = typing.Callable[[StoryId], None]


class ReleaseCheckedUseCase(ReleaseCheckedInputPort):
    """Each named draft that holds the backlog check, carries no `- open:` line under `## Assumptions` and no open
    record is approved, its release an answered line, `StoryReleased` published; the stories released are committed
    at once. An approved story is released already (no refusal), a delivered one is refused, as is a draft that fails
    the check — the review its contract asks for among it — or leaves a question open. A released story carries
    `approved_contract:` as the backlog skill's release writes it."""

    def __init__(self, stories: StoryRepository, records: DecisionRecordRepository, check: Checked, stamp: Stamp,
                 changes: BacklogChanges, events: DomainEventPublisher, transactions: TransactionBoundary) -> None:
        self._stamp = stamp
        self._stories = stories
        self._records = records
        self._check = check
        self._changes = changes
        self._events = events
        self._transactions = transactions

    def execute(self, command: ReleaseCheckedCommand) -> ReleasesDone:
        lines: typing.List[ReleaseLine] = []
        drafts: typing.List[Story] = []
        for story_id in command.stories:
            sid = story_id.value
            try:
                story = self._stories.get(story_id)
            except StoryNotFound:
                lines.append(ReleaseLine(story_id, False, f"refused: {sid} — no such story", True))
                continue
            if story.status is StoryStatus.DELIVERED:
                lines.append(ReleaseLine(story_id, False, f"refused: {sid} is delivered — nothing to release", True))
                continue
            if story.status is not StoryStatus.DRAFT and story.content.written_status.value:
                lines.append(ReleaseLine(story_id, False, f"{sid} is released already ({story.status.value})", False))
                continue
            problems = list(self._check(story_id))
            problems += [f"open question: {a.value.strip().lstrip('-* ').removeprefix('open:').strip()}"
                         for a in story.assumptions if a.value.strip().lstrip("-* ").startswith("open:")]
            problems += [f"open record {r.id.value}" for r in self._records.open_records_of(story_id) if r.waits()]
            if problems:
                lines.append(ReleaseLine(story_id, False, f"refused: {sid} stays a draft — {'; '.join(problems)}",
                                         True))
                continue
            drafts.append(story)

        def release() -> None:
            for story in drafts:
                story.release(command.by, Detail("factory.sh backlog release"), command.at)
                self._stories.save(story)
                self._stamp(story.id)
                self._events.publish_and_clear_events(story)

        committed_head = refusal = ""
        if drafts:
            ids = " ".join(s.id.value for s in drafts)
            _, committed = commit_written(self._changes, lambda: self._transactions.in_transaction(release),
                                          f"chore(backlog): release {ids}\n\nBy: {command.by.value}\n")
            committed_head, refusal = committed.head, committed.refusal
            lines += [ReleaseLine(s.id, True, f"released: {s.id.value} — status: approved", False) for s in drafts]
        order = {story_id: n for n, story_id in enumerate(command.stories)}
        return ReleasesDone(tuple(sorted(lines, key=lambda line: order.get(line.story, 0))), committed_head,
                                    refusal)
