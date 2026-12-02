"""A story's place and its fields as written: a story is a folder of its own under its epic,
`<epics>/<epic>/<story>/` with its `story.md`, its decision records and its findings inside; the epic is
`<epics>/<epic>/epic.md` beside its story folders. Its id, its kind, its dependencies, where it stands in its front
matter, and its digest — what is the person's, the state the gate writes left out."""

from __future__ import annotations

import hashlib
import os
import re
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import (
    MarkdownError as GateError, read_front_matter, read_text, split_front)
from .....sharedkernel.adapter.outgoing.profile.profile_files import shown
from .....sharedkernel.adapter.outgoing.platform.files import read_raw
from ....application.shared.front import CREATED_KEY
from ....domain.model.story import BY_GATE, BY_NOBODY_KNOWN, DeliveredBy, NamedKind, StoryStatus
from ....domain.model.person import Person
from ....domain.model.stage import SpecHome, StoryKind

#: The epic is `<epics>/<epic>/epic.md` beside its story folders — one shape for both, a folder and its file.
EPIC_FILE = "epic.md"


#: A story's decision records: `<story>/decisions/` beside its `story.md`.
DECISIONS_DIR = "decisions"


#: A story is a folder of its own under its epic, `<epics>/<epic>/<story>/`, with everything that belongs to it
#: inside: the story itself, its decision records and acceptances, the judge's findings that did not block.
#: The epic is `<epics>/<epic>/epic.md` beside its story folders — one shape for both, a folder and its file.
STORY_FILE = "story.md"


def story_files(epics: str) -> typing.List[str]:
    """Every story under the epics, sorted: `<epics>/<epic>/<story>/story.md`. A file beside the epics (a
    README) or beside the story folders (`epic.md`) is not a story; a story file of the older flat layout
    (`<epic>/<story>.md`) is not read — `layout_hint` names it and `factory.sh update` moves it."""
    found: typing.List[str] = []
    if not os.path.isdir(epics):
        return found
    for epic in sorted(os.listdir(epics)):
        folder = os.path.join(epics, epic)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name, STORY_FILE)
            if os.path.isfile(path):
                found.append(path)
    return found


def story_folder(story_path: str) -> str:
    """The story's own folder: where its decisions and findings live, and the name its id defaults to."""
    return os.path.dirname(story_path)


def epic_folder(story_path: str) -> str:
    """The folder of the epic a story lies in: the parent of the story's folder."""
    return os.path.dirname(story_folder(story_path))


def flat_stories(epics: str) -> typing.List[str]:
    """Story files of the older flat layout — `<epics>/<epic>/<story>.md` beside `epic.md` — which this gate
    no longer reads."""
    found: typing.List[str] = []
    if not os.path.isdir(epics):
        return found
    for epic in sorted(os.listdir(epics)):
        folder = os.path.join(epics, epic)
        if os.path.isdir(folder):
            found += [os.path.join(folder, name) for name in sorted(os.listdir(folder))
                      if name.endswith(".md") and name != EPIC_FILE and not name.endswith(".findings.md")
                      and os.path.isfile(os.path.join(folder, name))]
    return found


def story_id_of(path: str, front: typing.Optional[typing.Mapping[str, typing.Any]] = None) -> str:
    """A story's id: its front matter's `id:`, else its folder's name."""
    if front is None:
        try:
            front, _ = read_front_matter(path)
        except GateError:
            front = {}
    return str(front.get("id", "")).strip() or os.path.basename(story_folder(path))


class StoryIndex:
    """The stories under the epics, listed once, for a command that looks up many: a story's folder is its id
    (`<epics>/<epic>/<id>/story.md`), so a lookup is a name among the listed folders and reads no file. Only an id no
    folder carries is looked for among the front matters' `id:` — read once, for every story, on the first such
    lookup. Built once per command and handed to every lookup it makes; a lookup never lists the backlog again."""

    def __init__(self, epics: str) -> None:
        self.epics = epics
        self._by_folder: typing.Dict[str, typing.List[str]] = {}
        for path in story_files(epics):
            self._by_folder.setdefault(os.path.basename(story_folder(path)).lower(), []).append(path)
        self._by_front: typing.Optional[typing.Dict[str, typing.List[str]]] = None

    def _front_ids(self) -> typing.Dict[str, typing.List[str]]:
        """{id: [paths]} of the stories whose front matter names an id other than their folder's."""
        if self._by_front is None:
            self._by_front = {}
            for paths in self._by_folder.values():
                for path in paths:
                    named = story_id_of(path).lower()
                    if named != os.path.basename(story_folder(path)).lower():
                        self._by_front.setdefault(named, []).append(path)
        return self._by_front

    def matches(self, story_id: str) -> typing.List[str]:
        """The story files with this id: the folders named so, else the stories whose `id:` names it."""
        wanted = story_id.lower()
        return list(self._by_folder.get(wanted) or self._front_ids().get(wanted, []))

    def find(self, story_id: str) -> str:
        """The one story file with this id — `find_story`."""
        matches = self.matches(story_id)
        if len(matches) > 1:
            raise GateError(f"story id {story_id!r} is not unique — {' and '.join(shown(m) for m in matches)}; "
                            f"an id names one story in the whole project, give one of them another")
        if matches:
            return matches[0]
        wanted, epics = story_id.lower(), self.epics
        flat = [p for p in flat_stories(epics) if os.path.splitext(os.path.basename(p))[0].lower() == wanted]
        if flat:
            raise GateError(f"{shown(flat[0])} is in the older flat layout — a story is a folder now, "
                            f"{epics}/<epic>/<story>/{STORY_FILE}; `factory.sh update` moves it")
        raise GateError(
            f"no story {story_id!r} under {epics}/ — a story is a folder {epics}/<epic>/<story>/ with its "
            f"{STORY_FILE} (front matter, see the backlog contract)"
        )


def find_story(epics: str, story_id: str, index: typing.Optional[StoryIndex] = None) -> str:
    """The one story file with this id — found by its folder, through <index> where the caller looks up many. Two
    files with one id are refused, naming both: the schedule keys stories by id, the run folder and the decisions are
    named after it, so a second one would silently replace the first."""
    return (index or StoryIndex(epics)).find(story_id)


def duplicate_ids(epics: str) -> typing.Dict[str, typing.List[str]]:
    """{id: [paths]} for every id more than one story carries."""
    by_id: typing.Dict[str, typing.List[str]] = {}
    for path in story_files(epics):
        by_id.setdefault(story_id_of(path).lower(), []).append(path)
    return {sid: paths for sid, paths in by_id.items() if len(paths) > 1}


def is_delivered(front: typing.Mapping[str, typing.Any]) -> bool:
    """Delivered is one state, written into the story: `status: delivered` — by the gate that delivered it, or by
    a person who delivered it by hand (`delivered_by: hand:<who>`). Built or adopted makes no difference once
    delivered (one end state)."""
    return str(front.get("status", "")).strip().lower() == StoryStatus.DELIVERED.value


def delivered_on(front: typing.Mapping[str, typing.Any]) -> str:
    value = front.get("delivered", "")
    return value.strip() if isinstance(value, str) else ""


def named_kind(front: typing.Mapping[str, typing.Any]) -> NamedKind:
    """The story's `kind:` — `journey`, `task`; any other word, or none, names none."""
    word = str(front.get("kind") or "").strip().lower()
    return next((kind for kind in NamedKind if kind.value == word), NamedKind.NONE)


def deliverer_of(front: typing.Mapping[str, typing.Any]) -> DeliveredBy:
    """Who the story's `delivered_by:` says claims the delivery — a word it does not know reads as nobody known."""
    line = delivered_by(front)
    if line == BY_GATE.line().value:
        return BY_GATE
    if line.startswith("hand:") and line[len("hand:"):].strip():
        return DeliveredBy.hand(Person(line[len("hand:"):]))
    return BY_NOBODY_KNOWN


def delivered_by(front: typing.Mapping[str, typing.Any]) -> str:
    """Who claims the delivery: `gate`, `hand:<who>`, or "" for a story delivered before the line existed."""
    value = front.get("delivered_by", "")
    return value.strip() if isinstance(value, str) else ""


#: The lines of a story's front matter the gate and a hand delivery write; a story's digest leaves them out, so
#: a delivery does not read as "the story changed after it was planned".
STATE_KEYS = ("status", "delivered", "delivered_by")


#: When a story or an epic was written: `created:` in its front matter, a UTC time (`2026-10-18T09:12:00Z`; a date
#: alone reads as well). The backlog skill writes it with the item, `update` fills it once from git for an item
#: without it (the commit that added the file). The views order the backlog by it, newest first; an item without it
#: comes last. It says nothing about what the story asks for, so the story's digest leaves it out too.


#: The front-matter lines a story's digest leaves out: its state and when it was written.
#: `approved_contract:` is written when the story is released, after its review was made on its digest.
APPROVED_CONTRACT_KEY = "approved_contract"
DIGEST_LEFT_OUT = STATE_KEYS + (CREATED_KEY, APPROVED_CONTRACT_KEY)


def story_digest(path: str) -> str:
    """The story as planned: SHA-256 over the file with LF line endings and the state lines (`STATE_KEYS`) and its
    `created:` line left out — the front matter read by lines (`split_front`), an indented line never a key."""
    return _digest_of_text(read_text(path))


#: An applied answer as the story keeps it — `- answered: …` under `## Assumptions`. A review's digest leaves these
#: lines out: an answer a person gave after the review settles a question, it does not make the review stale.
ANSWERED_LINE = re.compile(r"^\s*[-*]\s*answered:", re.IGNORECASE)


def review_digest(path: str) -> str:
    """The story as its review reads it: `story_digest` over the file with every applied answer line left out."""
    text = read_text(path)
    return _digest_of_text("".join(line for line in text.splitlines(keepends=True) if not ANSWERED_LINE.match(line)))


def _digest_of_text(text: str) -> str:
    """`story_digest` over <text>, the file's text with LF line endings."""
    split = split_front(text)
    if split is not None:
        front_lines, body = split
        kept = [line for line in front_lines
                if line.startswith((" ", "\t", "-")) or line.split(":", 1)[0].strip().lower() not in DIGEST_LEFT_OUT]
        text = "---\n" + "".join(line + "\n" for line in kept) + "---" + body
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def legacy_story_digest(path: str) -> str:
    """`story_digest` as contract 17 had it — split on the first `---` anywhere. Read by the migration alone, to
    take a planned story's mark anew with today's function."""
    text = read_text(path)
    parts = text.split("---", 2)
    if len(parts) >= 3:
        kept = [line for line in parts[1].splitlines()
                if line.split(":", 1)[0].strip().lower() not in ("status", "delivered") or line.startswith((" ", "\t", "-"))]
        text = "---" + "\n".join(kept) + "\n---" + parts[2]
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def story_kind(front: typing.Mapping[str, typing.Any]) -> str:
    """`story` (the default), `journey` — a guard over an epic's delivered stories, run as plan, test,
    judge and document, green at its test gate —, `task` — a change no actor sees, run as plan, build, tidy, judge
    and document on the existing suite — or `adopt`: a story with `status: adopted` describes behaviour the project
    already has; plan, test and judge map it to green tests, the adopt gate delivers it."""
    status = str(front.get("status", "")).strip().lower()
    known = next((s for s in StoryStatus if s.value == status), StoryStatus.OTHER)
    return named_kind(front).kind(known).value


def journeys_hold(front: typing.Mapping[str, typing.Any]) -> bool:
    """Whether the story's criteria hold among the project's journeys rather than in its context (`SpecHome`)."""
    return SpecHome.of(StoryKind(story_kind(front))) is SpecHome.JOURNEYS


def depends_on(front: typing.Mapping[str, typing.Any]) -> typing.List[str]:
    """`depends_on: []`, `depends_on: [A, B]` or a `- A` list, as a list of ids."""
    value = front.get("depends_on") or []
    if isinstance(value, str):
        value = [part for part in value.strip().strip("[]").split(",")]
    return [str(part).strip().strip("'\"") for part in value if str(part).strip().strip("'\"")]


def file_digest(path: str) -> str:
    return hashlib.sha256(read_raw(path)).hexdigest()


def story_ids(epics: str) -> typing.List[str]:
    """Every story id under the epics, in the order of the files — front matter first, else the file name."""
    return [story_id_of(path) for path in story_files(epics)]
