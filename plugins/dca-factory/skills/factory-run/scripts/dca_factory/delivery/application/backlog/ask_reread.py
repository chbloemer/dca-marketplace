"""Ask the fresh readers to read a released story again whose review is stale — on an earlier text of the story, or of
a source it cites by a line the cited word has moved from. The readers are the backlog skill's; the factory works them
headless, as it works any request, before the story runs again."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import DomainEventPublisher, TransactionBoundary, UseCase
from ...domain.model.moment import Moment
from ...domain.model.request import Request, RequestId
from ...domain.model.story import StoryId
from ...domain.model.story_words import Detail
from ..shared.reread_journal import Reread, RereadAsked, RereadJournal
from ..shared.requests import FACTORY_ASKS, PENDING, RequestStore

#: The request kind a re-read is.
REREAD = "reread"


@dataclasses.dataclass(frozen=True)
class AskRereadCommand:
    story: StoryId
    #: the digest the story's review must name — the story as it stands
    digest: Detail


class AskRereadInputPort(UseCase[AskRereadCommand, RereadAsked], typing.Protocol):
    """Ask the readers to read a released story again."""


class AskRereadUseCase(AskRereadInputPort):
    """One re-read per text of the story: asked as a `reread` request where none was asked on the digest its review must
    name, journaled with it; one asked on it that is not done yet is waited for; one that ended and left the review stale
    is a person's to look at — never asked twice on the same text."""

    def __init__(self, store: RequestStore, journal: RereadJournal, events: DomainEventPublisher,
                 transactions: TransactionBoundary, now: typing.Callable[[], str]) -> None:
        self._store = store
        self._journal = journal
        self._events = events
        self._transactions = transactions
        self._now = now

    def execute(self, command: AskRereadCommand) -> RereadAsked:
        pending = {r["id"] for r in self._store.all() if r.get("kind") == REREAD and r["state"] in PENDING
                   and str(r.get("story", "")) == command.story.value}
        on_this = [request for digest, request in self._journal.asked(command.story) if digest == command.digest]
        if on_this:
            return RereadAsked(Reread.QUEUED if on_this[-1] in pending else Reread.READ, on_this[-1])
        if pending:
            # asked on an earlier text and not worked yet: the readers read the story as it stands when they run
            request = sorted(pending)[-1]
            self._journal.record(command.story, command.digest, request)
            return RereadAsked(Reread.QUEUED, request)
        request, _path = self._store.add(REREAD, {"story": command.story.value}, "", FACTORY_ASKS)
        written = Request.written(RequestId(request), Moment(self._now()))
        self._transactions.in_transaction(lambda: self._events.publish_and_clear_events(written))
        self._journal.record(command.story, command.digest, request)
        return RereadAsked(Reread.ASKED, request)
