"""A stage's brief as the runner hands it over: files in the story's evidence folder — what every stage is told once,
each stage's own beside it with the digest its hand-over's block names (`brief: <digest>`), so the gate sees which brief
the stage worked from."""

from __future__ import annotations

import hashlib
import os
import typing

from .....sharedkernel.adapter.outgoing.platform.files import write_utf8
from .....sharedkernel.adapter.outgoing.markdown.front_matter import GateError, read_text
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir
from ..pipeline.stage_rows import stage_files
from ....domain.model.stage import HandOverField, StageName
from .hand_over_files import skeleton_block, with_field

BRIEF = "brief"
EVERY_STAGE = "every-stage.md"
DIGEST = ".digest"


def brief_dir(runs: str, story: str) -> str:
    return os.path.join(evidence_dir(runs, story), BRIEF)


def digest_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def write_file(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_utf8(path, text)


def write_brief(runs: str, story: str, stage: str, text: str) -> typing.Tuple[str, str]:
    """<text> as <stage>'s brief, ending with the line its hand-over repeats; the file and the digest."""
    digest = digest_of(text)
    path = os.path.join(brief_dir(runs, story), f"{stage}.md")
    write_file(path, f"{text.rstrip()}\n\n## Your hand-over names this brief\n\nIn your hand-over's block: `brief: "
                     f"{digest}` — the gate refuses a hand-over that names another brief or none.\n")
    write_file(os.path.join(brief_dir(runs, story), f"{stage}{DIGEST}"), f"{digest}\n")
    # the stage's hand-over the pipeline wrote before this brief (a skeleton) or an earlier round left, and the
    # skeleton kept aside to tell an untouched file: both carry this brief in their block, so a stage that keeps the
    # pipeline's block names the brief it was given
    hand_over = stage_files().get(stage)
    if hand_over:
        stamp(os.path.join(runs, story, hand_over), stage, digest)
    stamp(os.path.join(evidence_dir(runs, story), f"{stage}.skeleton"), stage, digest)
    return path, digest


def skeleton_head(runs: str, story: str, stage: str) -> str:
    """The block a skeleton of <stage>'s hand-over begins with — every field the stage carries empty, the brief the
    runner gave the stage filled in where it gave one (`write_brief` stamps the file when it does later)."""
    return skeleton_block(StageName(stage), given_digest(runs, story, stage) or "")


def stamp(path: str, stage: str, digest: str) -> None:
    """The file at <path>, where it exists, with its block naming the brief <digest> — left as it is where it does
    already."""
    if not os.path.isfile(path):
        return
    try:
        text = read_text(path)
    except GateError:
        return
    named = with_field(text, StageName(stage), HandOverField.BRIEF, digest)
    if named != text:
        write_file(path, named)


def write_every_stage(runs: str, story: str, text: str) -> str:
    path = os.path.join(brief_dir(runs, story), EVERY_STAGE)
    write_file(path, text.rstrip() + "\n")
    return path


def write_told_everywhere(runs: str, text: str) -> str:
    """What every stage is told, for a session that works no stage — a request —, beside the stories' evidence."""
    path = os.path.join(evidence_dir(runs), EVERY_STAGE)
    write_file(path, text.rstrip() + "\n")
    return path


def given_digest(runs: str, story: str, stage: str) -> typing.Optional[str]:
    """The digest of the brief the runner gave <stage> — None where it gave none (a stage run by hand)."""
    path = os.path.join(brief_dir(runs, story), f"{stage}{DIGEST}")
    try:
        return read_text(path).strip() or None if os.path.isfile(path) else None
    except GateError:
        return None
