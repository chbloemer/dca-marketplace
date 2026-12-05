"""The decision record a story leaves where its rounds did not converge (WP-243 row 51): the judge's open findings
and the two ways on — one more round, or the story corrected. Written beside the story, committed on the main line."""

from __future__ import annotations

import os
import re
import typing

from ....domain.model.story import StoryId
from ....domain.model.decision_record import RecordId
from ..git.record_commits import MainLineRecordCommits
from .decision_record_files import decisions_store
from .judge_record import open_findings
from .story_layout import find_story
from .....sharedkernel.adapter.outgoing.platform.files import write_utf8

NUMBERED = re.compile(r"^(\d+)\.md$")


def next_number(store: str) -> str:
    """The next free `<nn>` of the story's numbered records."""
    taken = [int(m.group(1)) for name in (os.listdir(store) if os.path.isdir(store) else ())
             for m in [NUMBERED.match(name)] if m]
    return f"{max(taken, default=0) + 1:02d}"


def how_on_record(epics: str, runs: str, story_id: str, stage: str, why: str, at: str) -> typing.Tuple[str, str]:
    """The record written and committed: (its id, the commit's refusal or "")."""
    story_path = find_story(epics, story_id)
    store = decisions_store(story_path)
    os.makedirs(store, exist_ok=True)
    number = next_number(store)
    rid = f"{story_id}-{number}"
    findings = open_findings(runs, story_id)
    listed = "\n".join(f"- {line}" for line in findings) or "- (the newest verdict names no blocking finding)"
    write_utf8(os.path.join(store, f"{number}.md"),
               f"---\nid: {rid}\nstory: {story_id}\nstage: {stage}\nasked: {at}\ntag: other\n---\n\n"
               f"# {story_id} did not converge — how on?\n\n## Question\n"
               f"The run stopped: {why}. What the judge still finds blocking:\n\n{listed}\n\n"
               "## Options\n"
               f"- a: one more go — `factory.sh run --story {story_id} --from build` starts a new count of rounds\n"
               "- c: correct the story — what should be different, written into the story through the decisions "
               "skill; the story runs again from plan\n\n"
               "## Recommendation\n"
               "c — rounds that do not converge usually mean the story asks something its criteria do not say.\n")
    kept = MainLineRecordCommits(epics).keep(StoryId(story_id), RecordId(rid))
    return rid, kept.refusal
