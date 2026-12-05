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
from ...domain.model.story import AlreadyDelivered, CriterionNotRemovable, Story
from ...domain.model.story_words import Detail
from ..shared.backlog_changes import BacklogChanges
from ..shared.commit_written import commit_written
from ..shared.decision_record_repository import DecisionRecordRepository, RecordNotFound
from ..shared.pipeline_workflow import workflow
from ..shared.story_repository import StoryNotFound, StoryRepository
from ...domain.model.workflow import NotInRoute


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
    record is committed alone and its event lands in the journal. An answered record, an option it does not offer, a
    stage to apply at the story's kind does not run and a record nobody keeps are refused, and nothing is written. An
    option that names a change to its story (`remove-criterion <key>`) is applied to the story in the same commit —
    or, where the story cannot take it, the answer is refused with the reason."""

    def __init__(self, records: DecisionRecordRepository, changes: BacklogChanges, events: DomainEventPublisher,
                 transactions: TransactionBoundary, stories: StoryRepository) -> None:
        self._records = records
        self._changes = changes
        self._events = events
        self._transactions = transactions
        self._stories = stories

    def execute(self, command: AnswerRecordCommand) -> AnswerRecordResult:
        rid = command.record.value
        try:
            record = self._records.get(command.record)
        except RecordNotFound:
            return AnswerRefused(f"{rid} — no such record")
        if command.applies is not None and record.story is not None:
            # the story's route in the stage table says whether the stage exists for it — never mapped onto another
            try:
                workflow().target(self._stories.get(record.story).kind, command.applies)
            except NotInRoute as refused:
                return AnswerRefused(f"{rid}: --applies {command.applies.value} — {refused}")
            except StoryNotFound:
                return AnswerRefused(f"{rid}: its story {record.story.value} is no story of the backlog")
        changed: typing.Optional[Story] = None
        removes = next((o.removes_criterion() for o in record.content.option_lines
                        if command.option is not None and o.key == command.option), None)
        if removes and record.story is not None:
            # the option names the change it makes to its story: applied here, in the answer's commit, or nothing
            try:
                changed = self._stories.get(record.story)
                changed.remove_criterion(removes, Detail(rid))
            except StoryNotFound:
                return AnswerRefused(f"{rid}: its story {record.story.value} is no story of the backlog")
            except (CriterionNotRemovable, AlreadyDelivered) as refused:
                return AnswerRefused(f"{rid}: option {command.option.value if command.option else ''} — {refused}")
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
            if changed is not None:
                self._stories.save(changed)
            self._records.save(record)
            self._events.publish_and_clear_events(record)

        _, committed = commit_written(self._changes, lambda: self._transactions.in_transaction(save),
                                      f"chore(decisions): {rid} answered {command.option.value if command.option else 'in own words'}\n\nBy: {command.by.value}\n")
        return RecordAnswered(record.id, committed.head, committed.refusal)
