"""Answer an open record with one of its options — the verb `factory.sh answer`, a stage's question as well as a
request's: the skill weighs with the person, the verb writes."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import DomainEventPublisher, TransactionBoundary, UseCase
from ...domain.model.decision_record import (ANSWERED_STATES, NotOpen, OptionKey, OptionNotOffered, OwnWordsEmpty,
                                             OwnWordsNotForAcceptance, RecordId)
from ...domain.model.moment import Moment
from ...domain.model.person import Person
from ...domain.model.stage import StageName
from ...domain.model.story_words import Detail
from ..shared.backlog_changes import BacklogChanges
from ..shared.commit_written import commit_written
from ..shared.decision_record_repository import DecisionRecordRepository, RecordNotFound


@dataclasses.dataclass(frozen=True)
class AnswerRecordCommand:
    record: RecordId
    #: the option chosen — None where the person answers in their own words
    option: typing.Optional[OptionKey]
    by: Person
    at: Moment
    why: typing.Optional[Detail] = None
    applies: typing.Optional[StageName] = None
    #: the person's own words as the answer, in place of an option
    own: typing.Optional[Detail] = None


@dataclasses.dataclass(frozen=True)
class RecordAnswered:
    record: RecordId
    #: the commit's short id, or "" with `refusal` where the commit hook refused it
    commit: str
    refusal: str


@dataclasses.dataclass(frozen=True)
class AnswerRefused:
    """Why nothing was written — the line the verb prints after `refused: `."""

    why: str


AnswerRecordResult = typing.Union[RecordAnswered, AnswerRefused]


class AnswerRecordInputPort(UseCase[AnswerRecordCommand, AnswerRecordResult], typing.Protocol):
    """Answer a record with an option it offers, once."""


class AnswerRecordUseCase(AnswerRecordInputPort):
    """The record's `## Answer` takes the option, who, when, and — where given — why and the stage it applies at; the
    record is committed alone and its event lands in the journal. An answered record, an option it does not offer and
    a record nobody keeps are refused, and nothing is written."""

    def __init__(self, records: DecisionRecordRepository, changes: BacklogChanges, events: DomainEventPublisher,
                 transactions: TransactionBoundary) -> None:
        self._records = records
        self._changes = changes
        self._events = events
        self._transactions = transactions

    def execute(self, command: AnswerRecordCommand) -> AnswerRecordResult:
        rid = command.record.value
        try:
            record = self._records.get(command.record)
        except RecordNotFound:
            return AnswerRefused(f"{rid} — no such record")
        try:
            if command.option is None:
                record.answer_in_own_words(command.own or Detail(""), command.by, command.at, command.applies)
            else:
                record.choose(command.option, command.by, command.at, command.why, command.applies)
        except (OwnWordsEmpty, OwnWordsNotForAcceptance) as refused:
            return AnswerRefused(str(refused))
        except NotOpen as refused:
            if record.state in ANSWERED_STATES:
                return AnswerRefused(f"{rid} is answered already")
            return AnswerRefused(str(refused))
        except OptionNotOffered:
            return AnswerRefused(f"{rid} offers {', '.join(o.value for o in record.options)} — not "
                                 f"{command.option.value if command.option else ''}")

        def save() -> None:
            self._records.save(record)
            self._events.publish_and_clear_events(record)

        _, committed = commit_written(self._changes, lambda: self._transactions.in_transaction(save),
                                      f"chore(decisions): {rid} answered {command.option.value if command.option else 'in own words'}\n\nBy: {command.by.value}\n")
        return RecordAnswered(record.id, committed.head, committed.refusal)
