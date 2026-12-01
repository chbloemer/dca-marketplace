"""The guarded set as files: the profile's `guarded:` key beside the profile itself, the plan's `## Guarded changes`,
what the story changed of the project (its stages' records, still different from its base), the story diff's sections
of the announced paths, and the project's files under a glob — for the gate, the acceptance and the runner's wall."""

from __future__ import annotations

import glob
import os
import re
import typing

from .....sharedkernel.adapter.outgoing.platform.paths import posix, relative
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.markdown.sections import section_of
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir, PROFILE_FILE
from ....domain.model.guarded import GuardedChange, GuardedPattern, GuardedSet
from ....domain.model.story_state import Detail
from ....domain.model.story_words import Place
from .change_sets import story_change, windows_change

#: A line of the plan's `## Guarded changes`: `- \`<path>\` — <reason>`.
GUARDED_LINE = re.compile(r"^\s*[-*]\s*`([^`]+)`\s*(?:[—–:-]+\s*(.*))?$")

#: Folders a walk for the files under a guarded glob never enters.
UNWALKED = {".git", ".gradle", ".idea", ".vs", "build", "bin", "obj", "target", "dist", "out", "node_modules",
            ".dca-factory", ".venv", "venv", "__pycache__"}


def plain(path: str) -> str:
    """A path as the records write it: `/` between segments, no leading `./`."""
    path = posix(path.strip().strip("`"))
    return path[2:] if path.startswith("./") else path


def guarded_set(profile: typing.Mapping[str, typing.Any]) -> GuardedSet:
    """The profile file and the globs of its `guarded:`."""
    return GuardedSet.of(Place(PROFILE_FILE), Detail(str(profile.get("guarded") or "")))


def announced_changes(runs: str, story_id: str) -> typing.Optional[typing.Tuple[GuardedChange, ...]]:
    """The plan's `## Guarded changes`, path and reason per line — None where the plan or the section is missing."""
    path = os.path.join(runs, story_id, "plan.md")
    if not os.path.isfile(path):
        return None
    lines = section_of(read_text(path), "guarded changes")
    if lines is None:
        return None
    changes = []
    for line in lines:
        match = GUARDED_LINE.match(line)
        if match and not any(c in match.group(1) for c in "<>{}"):
            changes.append(GuardedChange(Place(plain(match.group(1))), Detail((match.group(2) or "").strip())))
    return tuple(changes)


def story_changed(cwd: str, runs: str, story_id: str, checkouts: typing.Any = None) -> typing.Optional[typing.List[str]]:
    """The paths a window of the story changed that still differ from the story's base — a path a window put back drops
    out, and one a pipeline update changed between windows was no window's. Both from `change_sets`; None where
    nothing was observed."""
    made = windows_change(cwd, runs, story_id, checkouts)
    if made is None:
        return None
    story = story_change(cwd, runs, story_id, checkouts).change
    places = {p.value for p in made.places()}
    return sorted(places if story is None else places & {p.value for p in story.places()})


def diff_sections(runs: str, story_id: str, paths: typing.Iterable[str]) -> typing.Dict[str, str]:
    """The story diff's section of each of <paths> — none for a path the diff does not hold."""
    path = os.path.join(evidence_dir(runs, story_id), "story.diff")
    if not os.path.isfile(path):
        return {}
    wanted = {plain(p) for p in paths}
    sections: typing.Dict[str, str] = {}
    current: typing.Optional[str] = None
    for line in read_text(path).splitlines():
        if line.startswith("diff --git "):
            named = line.split(" b/", 1)[-1].strip()
            current = named if named in wanted else None
            if current:
                sections[current] = ""
        if current:
            sections[current] += line + "\n"
    return sections


def present_files(cwd: str, patterns: typing.Iterable[GuardedPattern]) -> typing.Tuple[Place, ...]:
    """The project's files under <patterns>, relative to <cwd>."""
    patterns = list(patterns)
    if not patterns:
        return ()
    found: typing.List[Place] = []
    for root, dirs, names in os.walk(cwd):
        dirs[:] = sorted(d for d in dirs if d not in UNWALKED)
        rel = relative(root, cwd)
        for name in sorted(names):
            place = Place(name if rel == "." else f"{rel}/{name}")
            if any(p.covers(place) for p in patterns):
                found.append(place)
    return tuple(found)
