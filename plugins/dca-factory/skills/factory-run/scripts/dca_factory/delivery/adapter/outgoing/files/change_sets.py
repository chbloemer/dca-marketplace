"""What a window changed (WP-243 #24): one function — the window's tree after minus its tree before, a move resolved as
one rename — and every answer to "what changed" built on it.

A stage's window, the shared builder's, the story since its base tree, the formatter's run: each is a pair of git tree
objects, and `change_set` is the only reader of the difference. `changed-<window>.txt` and the story's `changed.txt`
are views written from it at a window's end; a check asks `stage_change`, `story_change` or `windows_change`, never
the views, and never git's index, HEAD or a commit's time."""

from __future__ import annotations

import os
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.platform.files import write_utf8
from .....sharedkernel.adapter.outgoing.platform.processes import run, run_raw
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir
from ..git.checkout import Checkouts
from ..pipeline.stage_rows import stage_windows
from .owned_files import run_owned
from .run_marks import last_ended, window_open
from .snapshots import (
    BASE_TREE, Edge, NOT_OBSERVED, observation_path, read_observation, snapshot_reason, STAGES_MADE, take_tree)
from ....domain.model.delivery_facts import Unobserved
from ....domain.model.project_path import ProjectPath
from ....domain.model.tree_observation import ChangedFile, ChangeSet, TreeChange

#: git's one-letter states of a raw diff line, as a change.
KINDS = {"A": TreeChange.ADDED, "D": TreeChange.REMOVED, "M": TreeChange.MODIFIED, "T": TreeChange.MODIFIED}


class WindowChange(typing.NamedTuple):
    """What one window changed, or why it cannot be said: the window that answers, the change, and the reason."""

    window: str
    change: typing.Optional[ChangeSet]
    unobserved: typing.Optional[Unobserved] = None
    reason: str = ""


def change_set(cwd: str, before: str, after: str, runs: typing.Optional[str] = None) -> typing.Optional[ChangeSet]:
    """The one difference of two trees, relative to <cwd>: a row per path, a rename one row with its origin (git's
    rename detection, `-M`, set here and never left to the configuration). With <runs>, the paths the pipeline writes
    itself are left out — a rename out of them is an addition, into them a removal. None where git cannot answer."""
    done = run_raw(["git", "-c", "core.quotePath=false", "diff", "--raw", "-z", "-M", "--relative",
                    "--no-ext-diff", before, after, "--", "."], cwd)
    if done.code != 0:
        return None
    owned = (lambda path: run_owned(path, runs)) if runs is not None else (lambda path: False)
    fields = iter(done.out.decode("utf-8", "surrogateescape").split("\0"))
    rows: typing.List[ChangedFile] = []
    for meta in fields:
        if not meta.startswith(":"):
            continue
        state = meta.split()[-1]
        if state[:1] in "RC":
            origin, place = next(fields, ""), next(fields, "")
            if state[:1] == "R" and not owned(origin) and not owned(place):
                rows.append(ChangedFile(TreeChange.RENAMED, ProjectPath(place), ProjectPath(origin)))
            elif state[:1] == "R" and not owned(origin):
                rows.append(ChangedFile(TreeChange.REMOVED, ProjectPath(origin)))
            elif not owned(place):
                rows.append(ChangedFile(TreeChange.ADDED, ProjectPath(place)))
            continue
        place = next(fields, "")
        if place and not owned(place):
            rows.append(ChangedFile(KINDS.get(state[:1], TreeChange.MODIFIED), ProjectPath(place)))
    return ChangeSet(tuple(sorted(rows, key=lambda row: row.place.value)))


def windows_of(runs: str, story_id: str) -> typing.List[str]:
    """Every window the story's evidence holds an observation of the start for."""
    folder = evidence_dir(runs, story_id)
    prefix = f"tree-{Edge.START.value}-"
    return sorted(name[len(prefix):-len(".txt")] for name in (os.listdir(folder) if os.path.isdir(folder) else ())
                  if name.startswith(prefix) and name.endswith(".txt"))


def window_change(cwd: str, runs: str, story_id: str, window: str,
                  checkouts: typing.Optional[Checkouts] = None) -> WindowChange:
    """What <window> changed: its start's tree against its end's — against the tree now while the window is open."""
    folder = evidence_dir(runs, story_id)
    start_path = observation_path(folder, Edge.START, window)
    if not os.path.isfile(start_path):
        return WindowChange(window, None, Unobserved.NO_RECORD)
    start = read_observation(start_path)
    if start is None:
        return WindowChange(window, None, Unobserved.NOT_OBSERVED, snapshot_reason(start_path) or "no observation")
    if start.tree is None:
        return WindowChange(window, None, Unobserved.NOT_OBSERVED,
                            f"the {window} window's start carries no tree — an older release observed it")
    if window_open(runs, story_id, window):
        after = take_tree(cwd, checkouts)
    else:
        end_path = observation_path(folder, Edge.END, window)
        end = read_observation(end_path)
        if end is None:
            reason = snapshot_reason(end_path)
            return WindowChange(window, None, Unobserved.NOT_OBSERVED if reason else Unobserved.NO_RECORD,
                                reason or "")
        after = end.tree.value if end.tree else None
    if after is None:
        return WindowChange(window, None, Unobserved.NOT_OBSERVED, "the tree cannot be taken")
    change = change_set(cwd, start.tree.value, after, runs)
    if change is None:
        return WindowChange(window, None, Unobserved.NOT_OBSERVED, "git cannot compare the window's trees")
    return WindowChange(window, change)


def answering_window(runs: str, story_id: str, stage: str) -> str:
    """The window that holds a stage's changes: a shared window running it, the stage's own while it runs, else the
    one of the two that ended last."""
    shared = tuple(window for window, stages in stage_windows().items() if stage in stages)
    for window in shared:
        if window_open(runs, story_id, window):
            return window
    if window_open(runs, story_id, stage):
        return stage
    return last_ended(runs, story_id, (stage,) + shared) or stage


def stage_change(cwd: str, runs: str, story_id: str, stage: str,
                 checkouts: typing.Optional[Checkouts] = None) -> WindowChange:
    """What a stage changed — the change of the window that answers for it."""
    return window_change(cwd, runs, story_id, answering_window(runs, story_id, stage), checkouts)


def base_tree(runs: str, story_id: str) -> typing.Optional[str]:
    """The tree the story's change is taken against, or None."""
    path = os.path.join(evidence_dir(runs, story_id), BASE_TREE)
    base = read_text(path).strip() if os.path.isfile(path) else ""
    return base if base and base != "none" else None


def left_tree(runs: str, story_id: str) -> typing.Optional[str]:
    """The tree the story's windows left: the end of the window that ended last — None while one is open, or where
    none ended (then the tree as it is now stands for it)."""
    windows = windows_of(runs, story_id)
    if any(window_open(runs, story_id, window) for window in windows):
        return None
    last = last_ended(runs, story_id, windows)
    end = read_observation(observation_path(evidence_dir(runs, story_id), Edge.END, last)) if last else None
    return end.tree.value if end is not None and end.tree else None


def story_change(cwd: str, runs: str, story_id: str, checkouts: typing.Optional[Checkouts] = None,
                 after: typing.Optional[str] = None) -> WindowChange:
    """What the story changed: its base tree against <after> — the tree its windows left where none is given, the tree
    now while a window is open."""
    base = base_tree(runs, story_id)
    if base is None:
        return WindowChange("story", None, Unobserved.NO_RECORD,
                            "the project is not a git repository, or no base tree was recorded")
    now = after or left_tree(runs, story_id) or take_tree(cwd, checkouts)
    change = change_set(cwd, base, now, runs) if now else None
    if change is None:
        return WindowChange("story", None, Unobserved.NOT_OBSERVED, "git cannot compare the story's trees")
    return WindowChange("story", change)


def windows_change(cwd: str, runs: str, story_id: str,
                   checkouts: typing.Optional[Checkouts] = None) -> typing.Optional[ChangeSet]:
    """Every path a window of the story changed — each window's change as `window_change` answers it, and what an
    earlier round's window changed as its record kept it (`stages-made.txt`). None where no window was observed."""
    rows: typing.Dict[ProjectPath, ChangedFile] = {}
    seen = False
    for window in windows_of(runs, story_id):
        found = window_change(cwd, runs, story_id, window, checkouts)
        if found.change is not None:
            seen = True
            rows.update({row.place: row for row in found.change.rows})
    made = os.path.join(evidence_dir(runs, story_id), STAGES_MADE)
    for line in (read_text(made).splitlines() if os.path.isfile(made) else ()):
        if line.strip() and ProjectPath(line.strip()) not in rows:
            seen = True
            rows[ProjectPath(line.strip())] = ChangedFile(TreeChange.MODIFIED, ProjectPath(line.strip()))
    return ChangeSet(tuple(rows[p] for p in sorted(rows, key=lambda place: place.value))) if seen else None


def write_view(path: str, found: WindowChange) -> None:
    """A change as its record writes it — `<change>\\t<path>`, a rename `renamed\\t<path>\\t<origin>` — or the reason
    nothing was observed, on the first line."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if found.change is None:
        write_utf8(path, NOT_OBSERVED + (found.reason or "nothing observed") + "\n")
        return
    write_utf8(path, "".join(f"{row.change.value}\t{row.place.value}"
                             + (f"\t{row.origin.value}" if row.origin is not None else "") + "\n"
                             for row in found.change.rows))


def read_view(path: str) -> typing.Optional[ChangeSet]:
    """A record `write_view` wrote, as the change it is a view of — None where there is none or it observed nothing.
    For a reader after the story's trees are gone (status, history); a check asks the change itself."""
    if not os.path.isfile(path):
        return None
    text = read_text(path)
    if text.startswith(NOT_OBSERVED) or snapshot_reason(path):
        return None
    rows = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 2 or not parts[1]:
            continue
        try:
            change = TreeChange(parts[0])
        except ValueError:
            continue
        origin = ProjectPath(parts[2]) if change is TreeChange.RENAMED and len(parts) > 2 else None
        if change is TreeChange.RENAMED and origin is None:
            change = TreeChange.ADDED
        rows.append(ChangedFile(change, ProjectPath(parts[1]), origin))
    return ChangeSet(tuple(rows))


def record_changes(cwd: str, runs: str, story_id: str, stage: str) -> None:
    """At a window's end, its views: `changed-<window>.txt`, the story's `changed.txt` and `story.diff` — each written
    from `change_set` over the window's and the story's trees, with no reading of its own."""
    folder = evidence_dir(runs, story_id)
    found = window_change(cwd, runs, story_id, stage)
    if found.change is None and found.unobserved is not Unobserved.NOT_OBSERVED:
        return
    write_view(os.path.join(folder, f"changed-{stage}.txt"), found)
    if found.change is None:
        # The record repeats why nothing was observed, so the gate skips the files check and names the reason instead
        # of passing an empty record as "nothing changed".
        write_view(os.path.join(folder, "changed.txt"), found)
        write_utf8(os.path.join(folder, "story.diff"), f"# no diff: {found.reason}\n")
        return
    # Every path a window of this pass touched, kept across rounds: a later round's record of the same window replaces
    # the earlier one, and a file the first round made would drop out of the story's commit with it.
    made = os.path.join(folder, STAGES_MADE)
    known = set(read_text(made).splitlines()) if os.path.isfile(made) else set()
    write_utf8(made, "".join(f"{path}\n" for path in sorted(known | {p.value for p in found.change.touched()})))
    end = read_observation(observation_path(folder, Edge.END, stage))
    story = story_change(cwd, runs, story_id, after=end.tree.value if end is not None and end.tree else None)
    write_view(os.path.join(folder, "changed.txt"), story)
    diff = ""
    if story.change is not None and story.change.rows:
        base, now = base_tree(runs, story_id), end.tree.value if end is not None and end.tree else ""
        done = run(["git", "-c", "core.quotePath=false", "diff", "--no-color", "-M", "--relative", "--no-ext-diff",
                    base or "", now, "--"] + [p.value for p in story.change.touched()], cwd)
        diff = done.out if done.code == 0 else ""
    write_utf8(os.path.join(folder, "story.diff"),
               diff if story.change is not None else f"# no diff: {story.reason} — changed.txt says why\n")
