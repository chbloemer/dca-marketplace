"""Take a story out of the backlog — the verb `factory.sh backlog supersede`."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import DomainEventPublisher, TransactionBoundary, UseCase
from ...domain.model.moment import Moment
from ...domain.model.story import DeliveredNotSuperseded, StoryId, StoryStatus
from ..shared.backlog_changes import BacklogChanges
from ..shared.commit_written import commit_written
from ..shared.story_repository import StoryNotFound, StoryRepository


@dataclasses.dataclass(frozen=True)
class SupersedeStoryCommand:
    story: StoryId
    replacement: typing.Optional[StoryId]
    at: Moment


@dataclasses.dataclass(frozen=True)
class Superseded:
    story: StoryId
    #: the approved stories that depend on it — they wait on a story that runs no more
    dependents: typing.Tuple[StoryId, ...]
    commit: str
    refusal: str


@dataclasses.dataclass(frozen=True)
class SupersedeRefused:
    why: str


SupersedeStoryResult = typing.Union[Superseded, SupersedeRefused]


class SupersedeStoryInputPort(UseCase[SupersedeStoryCommand, SupersedeStoryResult], typing.Protocol):
    """Supersede a story that is not delivered."""


class SupersedeStoryUseCase(SupersedeStoryInputPort):
    """The story says `status: superseded` (and `superseded_by:` where a replacement is named), its records stay as
    they are, `StorySuperseded` lands, the story is committed alone; the open stories depending on it are named. A
    delivered story and an unknown replacement are refused, and nothing is written."""

    def __init__(self, stories: StoryRepository, changes: BacklogChanges, events: DomainEventPublisher,
                 transactions: TransactionBoundary) -> None:
        self._stories = stories
        self._changes = changes
        self._events = events
        self._transactions = transactions

    def execute(self, command: SupersedeStoryCommand) -> SupersedeStoryResult:
        sid = command.story.value
        try:
            story = self._stories.get(command.story)
        except StoryNotFound:
            return SupersedeRefused(f"{sid} — no such story")
        if command.replacement is not None and command.replacement not in set(self._stories.ids()):
            return SupersedeRefused(f"{command.replacement.value} — no such story; {sid} stays as it was")
        try:
            story.supersede(command.replacement, command.at)
        except DeliveredNotSuperseded as refused:
            return SupersedeRefused(str(refused))

        def save() -> None:
            self._stories.save(story)
            self._events.publish_and_clear_events(story)

        _, committed = commit_written(self._changes, lambda: self._transactions.in_transaction(save),
                                      f"chore(backlog): supersede {sid}")
        dependents = []
        for other in self._stories.ids():
            if other == command.story:
                continue
            try:
                found = self._stories.get(other)
            except StoryNotFound:
                continue
            if command.story in found.content.depends_on and found.status not in (
                    StoryStatus.DELIVERED, StoryStatus.SUPERSEDED):
                dependents.append(other)
        return Superseded(command.story, tuple(dependents), committed.head, committed.refusal)
