"""Accept a delivered story, or send it back with a correction — the verb `factory.sh accept`."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import DomainEventPublisher, TransactionBoundary, UseCase
from ...domain.model.decision_record import RecordId
from ...domain.model.moment import Moment
from ...domain.model.person import Person
from ...domain.model.story import StoryId
from ...domain.model.story_words import Detail
from ..shared.backlog_changes import BacklogChanges
from ..shared.commit_written import commit_written
from ..shared.decision_record_repository import DecisionRecordRepository
from ..shared.story_repository import StoryNotFound, StoryRepository


@dataclasses.dataclass(frozen=True)
class AcceptOrCorrectCommand:
    story: StoryId
    by: Person
    at: Moment
    #: the person's correction — None where they accept the delivery
    correction: typing.Optional[Detail] = None


@dataclasses.dataclass(frozen=True)
class AcceptanceAnswered:
    record: RecordId
    commit: str
    refusal: str


@dataclasses.dataclass(frozen=True)
class AcceptanceRefused:
    why: str


AcceptOrCorrectResult = typing.Union[AcceptanceAnswered, AcceptanceRefused]


class AcceptOrCorrectInputPort(UseCase[AcceptOrCorrectCommand, AcceptOrCorrectResult], typing.Protocol):
    """Answer a story's open acceptance: accepted, or a correction."""


class AcceptOrCorrectUseCase(AcceptOrCorrectInputPort):
    """The story's open acceptance takes `answer: accepted` — the next run delivers the story — or the correction as
    `answer: correction: <words>` (the words may open with the reason code, `behavioural: …`), which
    the story also carries as `- answered: correction — <words> (<record>)` so its next run starts from plan. Both
    files are committed at once, alone."""

    def __init__(self, stories: StoryRepository, records: DecisionRecordRepository, changes: BacklogChanges,
                 events: DomainEventPublisher, transactions: TransactionBoundary) -> None:
        self._stories = stories
        self._records = records
        self._changes = changes
        self._events = events
        self._transactions = transactions

    def execute(self, command: AcceptOrCorrectCommand) -> AcceptOrCorrectResult:
        sid = command.story.value
        try:
            story = self._stories.get(command.story)
        except StoryNotFound:
            return AcceptanceRefused(f"{sid} — no such story")
        record = self._records.open_acceptance_of(command.story)
        if record is None:
            return AcceptanceRefused(f"{sid} waits for no acceptance")
        correction = command.correction
        if correction is not None:
            words = " ".join(correction.value.split())
            if not words.lower().startswith("correction:"):
                words = f"correction: {words}"
            try:
                record.correct(Detail(words), command.by, command.at)
            except ValueError as refused:
                return AcceptanceRefused(str(refused))
            story.take_answer(Detail(f"correction — {words.split(':', 1)[1].strip()}"), Detail(record.id.value),
                              command.at)
        else:
            record.accept(command.by, command.at)

        def save() -> None:
            self._records.save(record)
            self._events.publish_and_clear_events(record)
            if correction is not None:
                self._stories.save(story)
                self._events.publish_and_clear_events(story)

        word = "corrected" if correction is not None else "accepted"
        _, committed = commit_written(self._changes, lambda: self._transactions.in_transaction(save),
                                      f"chore(decisions): {sid} {word} ({record.id.value})\n\nBy: {command.by.value}\n")
        return AcceptanceAnswered(record.id, committed.head, committed.refusal)
