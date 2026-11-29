"""A gate's verdict as the journal keeps it: one `gate` event per run, with what it judged — `inputs=` the digest of
every input the gate reads (the gate's version, the stage, the story's folder with its decisions and review, its epic,
the hand-overs up to the stage's own, the project's tree without the run's protocol) and `hand_over=` the digest of
the stage's own hand-over as it was judged. A verdict is a verdict on those inputs: while they hold it stands, and a
pass is never re-judged on the same inputs; the stage's hand-over holds for the pass only as the pass judged it."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
import typing

from .....contract import VERSION
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_rel, worktree_places
from ..git.checkout import Checkouts
from ..pipeline.stage_rows import stage_files, stage_order
from .journal_files import journal_events
from .story_layout import EPIC_FILE, epic_folder, story_folder

#: A hand-over the gate did not find: the stage had written none when it was judged.
GONE = "gone"


def hand_over_digest(runs: str, story_id: str, stage: str) -> str:
    """The stage's own hand-over now, as a gate event names it — `gone` where there is none."""
    name = stage_files().get(stage)
    path = os.path.join(runs, story_id, name) if name else ""
    if not path or not os.path.isfile(path):
        return GONE
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()[:16]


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


def inputs_digest(cwd: str, runs: str, story_id: str, stage: str, story_path: typing.Optional[str],
                  checkouts: typing.Optional[Checkouts] = None) -> str:
    """The digest of everything a gate over <stage> reads — "" where the tree has no identity."""
    tree = inputs_tree(cwd, checkouts)
    if tree is None:
        return ""
    digest = hashlib.sha256(f"version={VERSION}\0stage={stage}\0tree={tree}\0".encode("utf-8"))
    files: typing.List[typing.Tuple[str, str]] = []
    if story_path and os.path.isfile(story_path):
        folder = story_folder(story_path)
        for root, dirs, names in os.walk(folder):
            dirs.sort()
            files += [(os.path.relpath(os.path.join(root, n), folder).replace(os.sep, "/"), os.path.join(root, n))
                      for n in sorted(names)]
        files.append((EPIC_FILE, os.path.join(epic_folder(story_path), EPIC_FILE)))
    order = stage_order()
    for earlier in order[:order.index(stage) + 1] if stage in order else [stage]:
        name = stage_files().get(earlier)
        if name:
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
                   checkouts: typing.Optional[Checkouts] = None) -> typing.List[str]:
    """What a gate event records it judged: `inputs=<digest>` (left out without an identity) and `hand_over=`."""
    inputs = inputs_digest(cwd, runs, story_id, stage, story_path, checkouts)
    return ([f"inputs={inputs}"] if inputs else []) + [f"hand_over={hand_over_digest(runs, story_id, stage)}"]


def standing_pass(runs: str, story_id: str, stage: str, inputs: str) -> typing.Optional[int]:
    """The journal number of the gate's pass on exactly <inputs>, where the newest verdict on them is a pass — None
    where it judged them otherwise or never."""
    if not inputs:
        return None
    on = [e for e in journal_events(runs, story_id)
          if e["kind"] == "gate" and e["name"] == stage and e["fields"].get("inputs") == inputs]
    return on[-1]["seq"] if on and on[-1]["fields"].get("exit") == "0" else None
