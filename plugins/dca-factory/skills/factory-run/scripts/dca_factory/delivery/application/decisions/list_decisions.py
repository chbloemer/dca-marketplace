"""List the decisions: the inbox, what waits for a person first."""

from __future__ import annotations

import dataclasses
import re
import typing

from ....building_blocks import UseCase
from ..shared.pending import mark_pending
from ..shared.decision_inbox import DecisionInbox, Facts
from ..shared.requests import PENDING, RequestStore, place_of
from ..shared.story_repository import StoryRepository
from ..shared.actions import Action, make_action, NamesStory, offered, RUNNER
from ..status.texts import parse_time
from ...domain.model.decision_record import DecisionState, SETTLES_ALONE
from ...domain.model.story_words import Detail

Model = typing.Dict[str, typing.Any]

#: The order of the inbox: what needs a person first.
RANKS = {"open": 0, "draft": 1, "answered": 2, "applied": 3}


#: The state an inbox row shows for a record that cannot be read — no state of a record: a reading failed.
UNREADABLE = "unreadable"


def record_waits(state: str) -> bool:
    """An inbox row's record waits for a person — the record's own state decides; one that cannot be read waits for
    no answer, it is shown apart."""
    return state != UNREADABLE and DecisionState(state).waits


@dataclasses.dataclass(frozen=True)
class ListDecisionsQuery:
    """`story`: one story's records alone."""

    story: typing.Optional[str] = None


class ListDecisionsInputPort(UseCase[ListDecisionsQuery, Model], typing.Protocol):
    """The decision inbox."""


class ListDecisionsUseCase(ListDecisionsInputPort):
    """Every record, what waits for a person first — open, drafts, answered, applied — read from the files alone,
    each open one with what a person can answer to it."""

    def __init__(self, inbox: DecisionInbox, requests: RequestStore, stories: StoryRepository) -> None:
        self._inbox = inbox
        self._requests = requests
        self._stories = stories

    def execute(self, query: ListDecisionsQuery) -> Model:
        pending = [r for r in self._requests.all() if r["state"] in PENDING]
        records: typing.List[Model] = []
        for facts in self._inbox.records():
            if facts["error"] is not None:
                records.append(dict(rank=-1, id=facts["name"], state=UNREADABLE, kind="question", story="?",
                                    stage="?", asked=None, text=str(facts["error"]), options=[], recommended=None,
                                    path=facts["path"]))
                continue
            if query.story and facts["story"] != query.story:
                continue
            records.append(inbox_record(facts, self._stories.names_story, pending))
        records.sort(key=lambda r: (r["rank"], r["id"]))
        waiting = [r for r in records if (record_waits(r["state"]) or r["state"] == UNREADABLE)]
        # what a person does with the first record that waits: the inbox skill, or the verb in a shell
        how = make_action(self._stories.names_story, skill="/factory-decisions",
                          shell=f"{RUNNER} answer {waiting[0]['id']} <option> --why \"<your words>\"") if waiting else None
        return dict(project=self._inbox.project_name(), story=query.story, records=records, waiting=len(waiting),
                    store=self._inbox.where(), how=how)


def inbox_record(facts: Facts, names_story: NamesStory, pending: typing.Sequence[Facts]) -> Model:
    """One readable record as the inbox shows it — with the tab it is answered on and, an open one, what a person can
    answer to it."""
    state, answer = facts["state"], facts["answer"]
    given = f" → {answer.get('answer')} ({answer.get('by')})" if DecisionState(state).answered else ""
    if facts["kind"] == "lesson" and DecisionState(state).answered:
        given += lesson_written(facts["options"], answer)
    request = str(facts.get("request") or "")
    record: Model = dict(rank=RANKS[state], id=facts["id"], state=state, kind=facts["kind"],
                         story=facts["story"], stage=facts["stage"], asked=parse_time(facts["asked"]),
                         text=facts["title"] + given, options=facts["options"],
                         recommended=facts["recommended"], path=facts["path"], sections=facts["sections"],
                         place=place_of(request), request=request)
    record["actions"] = mark_pending(record_actions(record, names_story) if record_waits(state) else [], pending)
    return record


#: Whom a lesson's place waits for, as its option says it: `(written by <skill>)`, or an issue text a person sends.
WRITTEN_BY = re.compile(r"\(written by ([^)]*)\)")


def lesson_written(options: typing.Sequence[Facts], answer: typing.Mapping[str, str]) -> str:
    """What an answered lesson left: the file its owning skill wrote (`written:`), or whom it still waits for, as the
    chosen option names it — the record links what was written; the factory writes none of it."""
    given = str(answer.get("answer", "")).strip().lower()
    line = next((o["text"] for o in options if o["key"].lower() == given), given)
    words = line.strip().strip("`*").split()
    place = words[0].strip("`*").lower() if words else ""
    if not place or place in SETTLES_ALONE:
        return ""
    written = str(answer.get("written", "")).strip()
    if written:
        return f" — written: {written}"
    by = WRITTEN_BY.search(line)
    who = by.group(1).strip() if by else "an issue text a person sends" if "sent by a person" in line else "its skill"
    return f" — {place}, not written yet: waits for {who}"


def record_actions(record: Facts, names_story: NamesStory) -> typing.List[Action]:
    """What a person can answer to an open record: an acceptance is accepted or corrected (a reason code and their
    words); a question takes one of its options — the stage's recommendation first in weight — or their words."""
    story, rid = record["story"], record["id"]
    head = f"/factory-decisions {story} {rid}" if story else f"/factory-decisions {rid}"
    if record["kind"] == "acceptance":
        return offered(
            make_action(names_story, text="the story does what you wanted", skill=f"{head}: answer accepted",
                        label="accept", primary=True),
            make_action(names_story, text="What should be different?", skill=f"{head}: answer correction:",
                        label="correct"))
    return offered(*[dict(make_action(names_story, text=o["text"], skill=f"{head}: answer {o['key']}", label=o["key"],
                                      primary=o["key"] == record["recommended"]),
                          note=(("the factory's count recommends it" if record["kind"] == "lesson"
                                 else "the stage's recommendation") if o["key"] == record["recommended"] else ""))
                     for o in record["options"]],
                   make_action(names_story, text="Your answer — an option, or in your own words where none says it", skill=f"{head}: answer",
                               label="answer"))
