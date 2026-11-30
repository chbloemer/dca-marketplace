"""The runner's queue of requests: which one it works next, which it takes itself (`run`, `stop`), and what becomes of
one whose process ended without saying how."""

from __future__ import annotations

import dataclasses
import typing

from ..shared.request_records import RequestRecords
from ....building_blocks import DomainEventPublisher, TransactionBoundary
from ..shared.requests import (KIND, RequestFacts, RequestKeeping, RequestRefused, RequestRepository, RequestStore,
                               stories_of)
from ..shared.run_lines import RunLines
from ..shared.story_starts import StoryStarts
from ..delivery.pipeline_rules import decides
from ...domain.model.claim import Worker
from ...domain.model.decision_record import DecisionState, RecordId
from ...domain.model.moment import Moment
from ...domain.model.request import Request, RequestId, Why

#: The exits of a request's process that end it with no word of its own: a hang-up, an interrupt, a TERM.
STOPPED_EXITS = (129, 130, 143)


@dataclasses.dataclass(frozen=True)
class RunAsked:
    """A `run` request taken: its story starts next, from `start`; `named` when the request named the stage."""

    request: RequestFacts
    start: str
    named: bool


class RequestQueue:
    """The requests as the runner holding the claim works them: before the next story, between the stages of a running
    one, and in a slot of its own in a parallel run — oldest first."""

    def __init__(self, store: RequestStore, records: RequestRecords, starts: StoryStarts, worker: str,
                 lines: RunLines, *, requests: RequestRepository, events: DomainEventPublisher,
                 transactions: TransactionBoundary, now: typing.Callable[[], str]) -> None:
        self._store = store
        self._requests = requests
        self._keeping = RequestKeeping(requests, events, transactions)
        self._now = now
        self._records = records
        self._starts = starts
        self._worker = worker
        self._lines = lines

    def requeue_orphans(self) -> None:
        """A request a factory left `running` when it ended — crashed, killed — is queued again: this runner holds the
        claim now, so nobody else works it."""
        me = Worker(self._worker)
        for request in self._requests.every():
            if request.orphaned_by(me):
                left_by = request.worker
                request.requeue_orphan(me, self._at())
                self._keeping.keep(request)
                self._lines.out(f"factory: request {request.id.value} was left running by "
                                f"{left_by.value if left_by else 'a factory'} — queued again")

    @decides("RUN-REQUEST-2")
    def wake_waiting(self) -> None:
        """A waiting request whose records are all answered is queued again, with the answers to read."""
        for request in self._requests.every():
            if not request.waiting():
                continue
            records = self._records.asked(request.id.value)
            if not records:                     # its record was removed by hand: it runs again and asks again
                request.ask_again(self._at())
                self._keeping.keep(request)
                self._lines.out(f"factory: request {request.id.value} waited on a record that is gone — it runs again")
                continue
            if all(DecisionState(state).answered for _p, _id, state in records):
                request.wake(tuple(RecordId(rid) for _p, rid, _s in records), self._at())
                self._keeping.keep(request)
                self._lines.out(f"factory: request {request.id.value} — its question is answered; it runs again")

    @decides("RUN-REQUEST-1")
    def next(self, busy: typing.Iterable[str] = (),
             kinds: typing.Optional[typing.Sequence[str]] = None) -> typing.Optional[RequestFacts]:
        """The oldest queued request this runner may work now: of the kinds given (else every kind a skill works), and
        about no story in <busy>."""
        self.wake_waiting()
        busy = set(busy)
        for request in self._store.all():
            if request["state"] != "queued" or request.get("kind") not in KIND:
                continue
            kind = KIND[request["kind"]]
            if (kinds is not None and kind.name not in kinds) or (kinds is None and not kind.skill):
                continue
            if stories_of(request) & busy:
                continue
            return request
        return None

    def any_queued(self) -> bool:
        return any(request["state"] == "queued" for request in self._store.all())

    def take_run(self, busy: typing.Iterable[str] = ()) -> typing.Optional[RunAsked]:
        """The oldest `run` request whose story is not running — its story starts next — or a failed request said and
        set aside. None when there is none."""
        while True:
            request = self.next(busy, kinds=("run",))
            if not request:
                return None
            start, why = self._start_of(request)
            if start:
                self._settle(request)
                self._store.journal("request", "run", request["id"], request["story"], f"by={request.get('by', '')}",
                                    f"from={start}")
                self._lines.out(f"factory: request {request['id']} — {request.get('by') or 'a person'} runs "
                                f"{request['story']} from {start} now")
                return RunAsked(request, start, bool(request.get("from")))
            failed = self._requests.get(RequestId(request["id"]))
            failed.fail(Why(f"nothing runs: {why}"), self._at())
            self._keeping.keep(failed)
            self._store.journal("request", "run", request["id"], request["story"], f"by={request.get('by', '')}",
                                "exit=1", why)
            self._lines.err(f"factory: request {request['id']} — {why}; nothing runs.")

    def run_ended(self, request: RequestFacts, code: int) -> None:
        """A `run` request's story ended: the journal says how."""
        self._store.journal("request-end", "run", request["id"], f"exit={code}")

    @decides("RUN-REQUEST-3")
    def ended(self, request: RequestFacts, code: int) -> None:
        """After a request's process: one that ended without saying how — killed, a crash before its first line — is
        failed, so it is never taken again on its own; one stopped by a signal is queued for the next start."""
        if code in (0, 3):
            return
        try:
            now: typing.Optional[Request] = self._requests.get(RequestId(request["id"]))
        except RequestRefused:
            now = None
        if now is not None and now.in_hand():
            if code in STOPPED_EXITS or code < 0:
                now.requeue_stopped(self._at())
                self._keeping.keep(now)
                self._lines.err(f"factory: request {request['id']} was stopped — queued again for the next start.")
                return
            now.fail(Why(f"its process ended with exit {code} before it said how"), self._at())
            self._keeping.keep(now)
        self._lines.err(f"factory: request {request['id']} ended with exit {code} — `factory.sh requests` says why; "
                        "the factory goes on.")

    def _at(self) -> Moment:
        return Moment(self._now())

    def _settle(self, facts: RequestFacts) -> None:
        """A request the runner works itself — a stop, a story run now — is settled as it is taken: its file goes."""
        request = self._requests.get(RequestId(facts["id"]))
        request.settle(self._at())
        self._keeping.keep(request)

    def _start_of(self, request: RequestFacts) -> typing.Tuple[typing.Optional[str], str]:
        """(start stage or None, why not) — where a `run` request's story begins: the stage it names, else where its
        files say, as `run --story` decides it."""
        story, start = request["story"], request.get("from", "")
        if start:
            return start, ""
        found = self._starts.start(story)
        if found is None:
            return None, f"no story {story}"
        state, stage, detail = found
        if not stage:
            return None, f"{story} is {state}" + (f" — {detail}" if detail else "")
        return stage, ""
