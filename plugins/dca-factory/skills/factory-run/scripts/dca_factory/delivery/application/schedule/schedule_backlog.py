"""The schedule over the backlog — every story's state, the order and the next to run — read through the port,
decided by the domain, returned as the read model `schedule` prints for the runner and `status` shows a person."""

from __future__ import annotations

import datetime
import typing

from ...domain.model.schedule import Entry, Holding, Liveness, Running, Slots
from ...domain.model.stage import StageName
from ...domain.model.story import StoryId
from ...domain.model.story_state import Detail
from ...domain.service.scheduling import Scheduling
from ..shared.backlog_facts import BacklogFacts
from ..status.texts import parse_time
from .stand_story import stand_story
from ...domain.model.story_state import ENDED
from ..delivery.pipeline_rules import decides

Model = typing.Dict[str, typing.Any]


#: Between a skipped story and the digest it stopped on, in `--skip`: `<story>@<digest>`.
SKIP_ON = "@"


def skipped_on(skip: typing.Iterable[str]) -> typing.Dict[StoryId, Detail]:
    """{story: the digest it stopped on} from `--skip`'s `<story>@<digest>` — no digest: "" (stays set aside)."""
    found: typing.Dict[StoryId, Detail] = {}
    for entry in skip:
        story, _, digest = entry.partition(SKIP_ON)
        if story.strip():
            found[StoryId(story.strip())] = Detail(digest.strip())
    return found


def liveness(alive: typing.Optional[bool], since: typing.Optional[datetime.datetime], now: datetime.datetime,
             stale_after: int) -> Liveness:
    """An open stage's liveness: its holder's process where it can be observed (<alive>); only where it cannot, the
    age of its start against <stale_after> seconds."""
    if alive is not None:
        return Liveness.ALIVE if alive else Liveness.ENDED
    return Liveness.RECENT if since and (now - since).total_seconds() <= stale_after else Liveness.SILENT


@decides(
    "RUN-SCHEDULE-1",
    "RUN-SCHEDULE-2",
    "RUN-SCHEDULE-3",
    "RUN-SCHEDULE-4",
    "RUN-SCHEDULE-5",
    "RUN-SCHEDULE-6",
    "RUN-SCHEDULE-7",
)
def schedule_backlog(backlog: BacklogFacts, now: datetime.datetime, slots: typing.Optional[int] = None,
                     busy: typing.Iterable[str] = (), skip: typing.Iterable[str] = ()) -> Model:
    """The read model: `stories` by key (state, start, detail and the story's fields), `order`, `next` (and `also`
    with slots), `reason`, `wait`, `counts` and the layout `hint`."""
    hint = backlog.hint()
    rows = list(backlog.stories())
    running = {stage.story: stage for stage in backlog.open_stages()}
    stale_after = backlog.stale_after()
    entries: typing.Dict[StoryId, Entry] = {}
    for row in rows:
        standing = row.standing or stand_story(row.facts) if row.facts else row.standing
        assert standing is not None, row.key
        holds = set()
        if row.worktree:
            holds.add(Holding.WORKTREE)
        elif row.standing is None and standing.state not in ENDED and row.tests_written:
            holds.add(Holding.CHECKOUT)
        open_stage = running.get(row.key)
        since = parse_time(open_stage.since) if open_stage else None
        entries[row.story.id] = Entry(
            standing, frozenset(holds),
            Running(StageName(open_stage.stage), Detail(open_stage.since),
                    liveness(backlog.holder_alive(open_stage.holder) if open_stage.holder else None, since, now,
                             stale_after))
            if open_stage else None, Detail(row.digest))
    schedule = Scheduling.schedule([row.story for row in rows], entries, backlog.epics(), backlog.main_line(rows),
                                   Slots(slots) if slots else None, tuple(StoryId(s) for s in busy),
                                   skipped_on(skip))
    stories: Model = {}
    for row in rows:
        standing, entry = schedule.standings[row.story.id], entries[row.story.id]
        story: Model = dict(state=standing.state.value, start=standing.start.value if standing.start else None,
                            detail=standing.detail.value, deps=list(row.depends_on), path=row.path, epic=row.epic,
                            front=row.front, body=row.body, title=row.title, worktree=row.worktree)
        if row.kind is not None:
            story.update(kind=row.kind, holds=Holding.CHECKOUT in entry.holds)
        stories[row.key] = story
    counts: typing.Dict[str, int] = {}
    for shown in stories.values():
        counts[shown["state"]] = counts.get(shown["state"], 0) + 1
    starts = [s.value for s in schedule.starts]
    data = dict(stories=stories, order=[s.value for s in schedule.order], next=starts[0] if starts else None,
                reason=schedule.reason.value, wait=schedule.waits, counts=counts, hint=hint)
    if slots:
        data["also"] = starts[1:]
    return data
