"""A gate's verdict as the journal keeps it: one `gate` event per run, with what it judged — `inputs=` the digest of
every input the gate reads (the gate's version, the stage, the story's folder with its decisions and review, its epic,
the hand-overs it reads, the project's tree without the run's protocol), `read=` the digest of each hand-over it read
(`plan.md@<digest>,tests.md@<digest>,…`), the stage's own among them. A gate after a stage reads the
hand-overs of the stages up to its own and, after the plan, the plan's amendments; the gate before a stage (`before=1`)
reads none of the stage's own — its hand-over is the stage's output, not its input — and of the tree only what the
project describes (the description, the spec, the profiles, the context map, the instruction files). A verdict is a
verdict on those inputs: while they hold it stands, and a pass is never re-judged on the same inputs; a stage holds
while the hand-overs its passing gate read are unchanged (`Workflow.holding_by_verdicts`)."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
import typing

from .....contract import VERSION
from .....sharedkernel.adapter.outgoing.profile.profile_files import (
    CONTEXT_MAP_CANDIDATES, evidence_rel, INSTRUCTION_FILES, METHOD_PROFILE, PLACES_REL, DEFAULTS, PROFILE_FILE,
    worktree_places)
from ....domain.model.plan_facts import AMENDMENTS_FILE
from ....domain.model.stage import Role
from ..git.checkout import Checkouts
from ..pipeline.stage_rows import stage_files, stage_of, stage_order
from .journal_files import journal_events
from .story_layout import EPIC_FILE, epic_folder, story_folder

#: A hand-over the gate did not find: the stage had written none when it was judged.
GONE = "gone"


def digest_of(path: str) -> str:
    """A hand-over's digest as a gate event names it — `gone` where there is none."""
    if not path or not os.path.isfile(path):
        return GONE
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()[:16]


def hand_over_digest(runs: str, story_id: str, stage: str) -> str:
    """The stage's own hand-over now, as a gate event names it — `gone` where there is none."""
    name = stage_files().get(stage)
    return digest_of(os.path.join(runs, story_id, name) if name else "")


def read_hand_overs(stage: str, before: bool = False) -> typing.List[str]:
    """The hand-overs a gate of <stage> reads: the stages' up to its own in the run order — before its own where it
    runs before the stage —, and after the plan the plan's amendments."""
    order = list(stage_order())
    if stage in order:
        upto = order[:order.index(stage) + (0 if before else 1)]
    else:
        upto = [] if before else [stage]
    names = [stage_files()[s] for s in upto if stage_files().get(s)]
    plans = stage_of(Role.PLANS)
    if not before and plans in order and (stage not in order or order.index(stage) > order.index(plans)):
        names.append(AMENDMENTS_FILE.value)
    return names


def hand_over_reads(runs: str, story_id: str, stage: str, before: bool = False) -> typing.Dict[str, str]:
    """{hand-over: digest} of what a gate of <stage> reads, as it stands now."""
    return {name: digest_of(os.path.join(runs, story_id, name)) for name in read_hand_overs(stage, before)}


def reads_field(reads: typing.Mapping[str, str]) -> str:
    """`read=<name>@<digest>,…` — the hand-overs a gate event judged."""
    return "read=" + ",".join(f"{name}@{digest}" for name, digest in reads.items())


def recorded_reads(event: typing.Mapping[str, typing.Any]) -> typing.Dict[str, str]:
    """{hand-over: digest} a gate event says it read: its `read=`; an event of a gate from before it names its own
    hand-over (`hand_over=`), and a plan gate's from before that its stamp (`plan=`)."""
    fields = event["fields"]
    if "read" in fields:
        return dict(part.rsplit("@", 1) for part in fields["read"].split(",") if "@" in part)
    name = stage_files().get(event["name"])
    if "hand_over" in fields and name:
        return {name: fields["hand_over"]}
    if event["name"] == stage_of(Role.PLANS) and fields.get("plan"):
        return {stage_files()[stage_of(Role.PLANS)]: fields["plan"]}
    return {}


def same_digest(recorded: str, now: str) -> bool:
    """Whether a recorded digest names the content now: the same, or the shorter stamp of an older gate a prefix."""
    if recorded == GONE or now == GONE:
        return recorded == now
    return recorded == now or (len(recorded) >= 12 and now.startswith(recorded))


def protocol_places() -> typing.List[str]:
    """What the tree of a verdict leaves out: the places the run keeps — the epics (the story is its own input), the run
    folder, the evidence, and what a worktree links from the main checkout."""
    folders = worktree_places()[0]
    return sorted(set(folders) | {evidence_rel()})


def inputs_tree(cwd: str, checkouts: typing.Optional[Checkouts] = None) -> typing.Optional[str]:
    """The project's tree as a gate reads it — `git add -A` into a throwaway index, the protocol places taken out —,
    None outside a repository: no identity, no verdict that could stand."""
    place = (checkouts or Checkouts()).at(cwd)
    if place is None:
        return None
    with tempfile.TemporaryDirectory() as scratch:
        index = os.path.join(scratch, "index")
        env = dict(os.environ, GIT_INDEX_FILE=index)
        try:
            shutil.copyfile(place.index_file, index)
        except OSError:
            subprocess.run(["git", "read-tree", "HEAD"], cwd=cwd, env=env, capture_output=True)
        if subprocess.run(["git", "add", "-A", "--", "."], cwd=cwd, env=env, capture_output=True).returncode != 0:
            return None
        subprocess.run(["git", "rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", *protocol_places()],
                       cwd=cwd, env=env, capture_output=True)
        tree = subprocess.run(["git", "write-tree"], cwd=cwd, env=env, capture_output=True, text=True)
        return tree.stdout.strip() if tree.returncode == 0 and tree.stdout.strip() else None


def described_tree(cwd: str, checkouts: typing.Optional[Checkouts] = None) -> typing.Optional[str]:
    """What the project describes, as a gate before a stage reads it: the description, the spec, the profiles, the
    context map and the instruction files — `git add` into a throwaway empty index, written as a tree. None outside a
    repository."""
    place = (checkouts or Checkouts()).at(cwd)
    if place is None:
        return None
    def rel(key: str) -> str:
        return (PLACES_REL.get(key) or DEFAULTS[key]).rstrip("/")
    paths = sorted({rel("product"), rel("tech"), rel("domain"), rel("spec"), PROFILE_FILE, METHOD_PROFILE,
                    *CONTEXT_MAP_CANDIDATES, *INSTRUCTION_FILES})
    present = [p for p in paths if os.path.exists(os.path.join(cwd, p))]
    with tempfile.TemporaryDirectory() as scratch:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(scratch, "index"))
        if subprocess.run(["git", "read-tree", "--empty"], cwd=cwd, env=env, capture_output=True).returncode != 0:
            return None
        if present and subprocess.run(["git", "add", "-f", "--", *present], cwd=cwd, env=env,
                                      capture_output=True).returncode != 0:
            return None
        tree = subprocess.run(["git", "write-tree"], cwd=cwd, env=env, capture_output=True, text=True)
        return tree.stdout.strip() if tree.returncode == 0 and tree.stdout.strip() else None


def inputs_digest(cwd: str, runs: str, story_id: str, stage: str, story_path: typing.Optional[str],
                  checkouts: typing.Optional[Checkouts] = None, before: bool = False) -> str:
    """The digest of everything a gate over <stage> reads — "" where the tree has no identity. A gate before its
    stage reads what the project describes, never the code nor the stage's own hand-over."""
    tree = described_tree(cwd, checkouts) if before else inputs_tree(cwd, checkouts)
    if tree is None:
        return ""
    digest = hashlib.sha256(f"version={VERSION}\0stage={stage}\0before={int(before)}\0tree={tree}\0".encode("utf-8"))
    files: typing.List[typing.Tuple[str, str]] = []
    if story_path and os.path.isfile(story_path):
        folder = story_folder(story_path)
        for root, dirs, names in os.walk(folder):
            dirs.sort()
            files += [(os.path.relpath(os.path.join(root, n), folder).replace(os.sep, "/"), os.path.join(root, n))
                      for n in sorted(names)]
        files.append((EPIC_FILE, os.path.join(epic_folder(story_path), EPIC_FILE)))
    for name in read_hand_overs(stage, before):
        files.append((f"hand-over/{name}", os.path.join(runs, story_id, name)))
    for label, path in files:
        digest.update(label.encode("utf-8") + b"\0")
        if os.path.isfile(path):
            with open(path, "rb") as handle:
                digest.update(hashlib.sha256(handle.read()).digest())
        else:
            digest.update(GONE.encode("utf-8"))
    return digest.hexdigest()


def verdict_fields(cwd: str, runs: str, story_id: str, stage: str, story_path: typing.Optional[str],
                   checkouts: typing.Optional[Checkouts] = None, before: bool = False) -> typing.List[str]:
    """What a gate event records it judged: `before=1` for a gate before its stage, `inputs=<digest>` (left out without
    an identity) and `read=` each hand-over it read."""
    inputs = inputs_digest(cwd, runs, story_id, stage, story_path, checkouts, before)
    return (["before=1"] if before else []) + ([f"inputs={inputs}"] if inputs else []) \
        + [reads_field(hand_over_reads(runs, story_id, stage, before))]


def standing_pass(runs: str, story_id: str, stage: str, inputs: str) -> typing.Optional[int]:
    """The journal number of the gate's pass on exactly <inputs>, where the newest verdict on them is a pass — None
    where it judged them otherwise or never."""
    if not inputs:
        return None
    on = [e for e in journal_events(runs, story_id)
          if e["kind"] == "gate" and e["name"] == stage and e["fields"].get("inputs") == inputs]
    return on[-1]["seq"] if on and on[-1]["fields"].get("exit") == "0" else None
