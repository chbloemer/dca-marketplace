"""What a run reads from a project's files the way the gate does: a story's verdict, the questions a hand-over's block
asks, the decision records still open beside a story."""

from __future__ import annotations

import os
import re
import typing
from .....sharedkernel.adapter.outgoing.markdown.front_matter import GateError
from .....sharedkernel.adapter.outgoing.profile.profile_files import place, shown
from .decision_record_files import decisions_store, record_path
from .hand_over_files import hand_over_at, story_hand_over
from .story_layout import find_story
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_front_matter, read_text
from ..pipeline.stage_rows import stage_files, stage_of
from ....domain.model.hand_over import HandOverBlock
from ....domain.model.stage import Role, StageName


def hand_over_in(path: str, story_id: typing.Optional[str] = None) -> typing.Optional[HandOverBlock]:
    """The hand-over at <path> — `<runs>/<story>/<file>`, the stage the one whose file it is — as the one parser reads
    it; None where there is none or no stage writes such a file."""
    stage = next((name for name, file in stage_files().items() if file == os.path.basename(path)), None)
    if stage is None:
        return None
    return hand_over_at(path, StageName(stage), story_id or os.path.basename(os.path.dirname(path)))


def verdict_of_story(runs: str, story_id: str) -> str:
    block = story_hand_over(runs, story_id, stage_of(Role.JUDGES))
    return block.verdict.value if block is not None else ""


def needs_human_lines(path: str, story_id: typing.Optional[str] = None) -> typing.Optional[typing.List[str]]:
    """`<id>\t<stage>\t<record path>` for every decision the hand-over's block asks (`needs_human:`); None when it
    asks nobody. The record lives beside the story, so the story's id says where to look."""
    block = hand_over_in(path, story_id)
    if block is None or block.asks is None:
        return None
    lines: typing.List[str] = []
    for asked in block.asks:
        decision_id = asked.value
        record, stage = "", ""
        try:
            record = record_path(story_id, decision_id) if story_id else ""
        except GateError:
            record = ""
        if record and os.path.isfile(record):
            try:
                stage = str(read_front_matter(record)[0].get("stage", "") or "")
            except GateError:
                stage = ""
        lines.append(f"{decision_id}\t{stage or '-'}\t{shown(record) if record else '-'}")
    return lines


def contradiction_in(path: str) -> typing.Optional[str]:
    """What the hand-over's block says cannot all hold (`contradiction:`) — None where it names none."""
    block = hand_over_in(path)
    return block.contradiction.value if block is not None and block.contradiction is not None else None


def open_decision_files(cwd: str, story_id: str) -> typing.List[str]:
    """The records beside the story that carry no `## Answer` yet — the cheap check a run makes
    before a stage; the gate does the fine reading (a draft without a name is still open)."""
    try:
        store = decisions_store(find_story(place("epics"), story_id))
    except GateError:
        return []
    if not os.path.isdir(store):
        return []
    found: typing.List[str] = []
    for name in sorted(os.listdir(store)):
        if not name.endswith(".md"):
            continue
        text = read_text(os.path.join(store, name))
        if not re.search(r"^## Answer", text, re.M):
            found.append(shown(os.path.join(store, name)))
    return found
