"""The decision records as files: `<story>/decisions/<nn>.md` beside each story, `<product>/decisions/<name>.md` for
the project's own."""

from __future__ import annotations

import os
import re
import time
import typing

from .....sharedkernel.adapter.outgoing.platform.files import append_utf8, open_utf8
from .....sharedkernel.adapter.outgoing.platform.paths import posix_join
from .journal_files import mark_questioned
from .story_layout import DECISIONS_DIR, find_story, story_digest, story_files, story_folder, story_id_of, story_kind
from .....sharedkernel.adapter.outgoing.profile.profile_files import DEFAULTS, place, PLACES_REL, shown
from .....sharedkernel.adapter.outgoing.markdown.front_matter import Front, MarkdownError, read_front_matter, read_text
from .....sharedkernel.adapter.outgoing.markdown.sections import fields_of, section_of, sections_of
from ....application.shared.decision_record_repository import DecisionFile, RecordNotFound
from ....application.shared.front import is_acceptance
from ....application.shared.story_repository import StoryNotFound
from ....domain.model.decision_record import (
    ANSWER_FIELDS as DOMAIN_ANSWER_FIELDS, AnswerField, Asker, DecisionRecord, DecisionState, OptionKey,
    Given, OptionLine, RecordContent, RecordId, RecordKind, Section)
from ....domain.model.stage import StageName, StoryKind
from ....domain.model.story_words import Detail, Place
from ....domain.model.story_state import AcceptanceVerdict
from ....domain.model.story import StoryId
from ....domain.model.acceptance import AcceptanceMode, acceptance_verdict, changed_story_verdict
from ....application.shared.pipeline_workflow import workflow
from ....domain.model.workflow import NotInRoute
from ....application.shared.decision_inbox import DecisionInbox
from ....application.shared.decision_record_repository import DecisionRecordRepository
from ....application.shared.request_records import RequestRecords
from ....domain.model.decision_record import DecisionState

GateError = MarkdownError


#: Records as they are read: one `DecisionFile` each, read by name.
Records = typing.List[DecisionFile]

#: (path, id, state) of one record.
Located = typing.Tuple[str, str, str]


def request_records(cwd: str, request_id: str) -> typing.List[Located]:
    """Every decision record a request's skill wrote to ask a person — `request: <id>` in its front matter, beside a
    story or the project's own: [(path, id, state)]."""
    found = []
    for record in decision_files(cwd):
        if not record.error and record.field("request") == request_id:
            found.append((record.path, record.id, record.state))
    return found


def project_record_path(request_id: str, topic: str) -> str:
    """Where a request's question with no story is kept: `<product>/decisions/<stamp>-<topic>.md`."""
    word = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:40] or "question"
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    return os.path.join(project_decisions_dir(), f"{stamp}-{word}.md")


def answer_appended(given: str, by: str, at: str, why: str = "", applies: str = "", line: str = "answer") -> str:
    """The `## Answer` section: what, by whom, when — and why and the stage it applies at, where the person said."""
    extra = (f"rationale: {why}\n" if why else "") + (f"applies: {applies}\n" if applies else "")
    return f"\n## Answer\n{line}: {given}\nby: {by}\nat: {at}\n{extra}"


class DecisionRecordFiles(DecisionRecordRepository):
    """The decision record repository as files, under the project the process works in."""

    def __init__(self, cwd: str, epics: typing.Optional[str] = None) -> None:
        self._cwd = cwd
        self._epics = epics or os.path.join(cwd, place("epics"))

    def path_of(self, record_id: RecordId) -> str:
        """The record's file; RecordNotFound with the reason where none has the id, or it cannot be read."""
        for record in decision_files(self._cwd, self._epics):
            if record.id.lower() == record_id.value.lower():
                if record.error:
                    raise RecordNotFound(f"{shown(record.path)} cannot be read — {record.error}")
                return record.path
        raise RecordNotFound(f"no decision record {record_id.value} — `factory.sh decisions` lists them")

    def get(self, record_id: RecordId) -> DecisionRecord:
        path = self.path_of(record_id)
        for record in decision_files(self._cwd, self._epics):
            if record.path == path:
                return record_of(record)
        raise RecordNotFound(f"no decision record {record_id.value} — `factory.sh decisions` lists them")

    def find_by_id(self, aggregate_id: RecordId) -> typing.Optional[DecisionRecord]:
        try:
            return self.get(aggregate_id)
        except RecordNotFound:
            return None

    def save(self, aggregate: DecisionRecord) -> DecisionRecord:
        """What the record took, appended: the answer as its `## Answer`, the stage that applied it as its
        `## Applied`."""
        answer, applied = aggregate.answer_given, aggregate.applied
        path = self.path_of(aggregate.id)
        if answer is not None and decision_state(read_text(path))[1].get("answer") != answer.given.value:
            with open_utf8(path, "a") as handle:
                handle.write(answer_appended(answer.given.value, answer.by.value, answer.at.value,
                                             " ".join(answer.why.value.split()) if answer.why else "",
                                             answer.applies.value if answer.applies else "", answer.kind.value))
        if applied is not None and decision_state(read_text(path))[0] != DecisionState.APPLIED.value:
            stamp_applied(path, applied.stage.value, applied.at.value)
        return aggregate

    def delete_by_id(self, aggregate_id: RecordId) -> None:
        os.remove(self.path_of(aggregate_id))

    def open_acceptance_of(self, story: StoryId) -> typing.Optional[DecisionRecord]:
        try:
            path = find_story(self._epics, story.value)
        except GateError as error:
            raise StoryNotFound(f"no story {story.value} under {place('epics')}/ — {error}") from None
        found = [record.id for record in acceptance_records(self._cwd, story.value, path)
                 if DecisionState(record.state).waits]
        return self.get(RecordId(found[-1])) if found else None

    def open_records_of(self, story: StoryId) -> typing.Sequence[DecisionRecord]:
        return [record_of(record) for record in decision_files(self._cwd)
                if not record.error and record.field("story") == story.value and DecisionState(record.state).waits]

    def next_acceptance_id(self, story: StoryId) -> RecordId:
        try:
            path = find_story(self._epics, story.value)
            return RecordId(f"{story.value}-accept-{len(acceptance_records(self._cwd, story.value, path)) + 1}")
        except GateError as error:
            raise RecordNotFound(str(error)) from None


# --- the records as the gate, the runner and the views read them -------------------------------------------------


#: The project's own decision records — a question that belongs to no story yet: the description, a discovery, an
#: epic not written (WP-91) — beside the epics: `<product>/decisions/<name>.md`, the shape of a story's record with
#: `id: <name>` and no `story:`. A skill run for a request asks there when it may not decide alone.
PROJECT_DECISIONS = "decisions"


def project_decisions_dir() -> str:
    """The project's decision records beside the epics: `product/decisions` for `product/epics`."""
    epics = place("epics").rstrip("/")
    return os.path.join(os.path.dirname(epics) or ".", PROJECT_DECISIONS)


def project_decisions_rel() -> str:
    """The project's decision records relative to the project, as the profile places the epics."""
    epics = (PLACES_REL.get("epics") or DEFAULTS["epics"]).rstrip("/")
    return posix_join(os.path.dirname(epics) or ".", PROJECT_DECISIONS)


#: What a table row writes when there is nothing to list: a document stage that changed nothing says
#: so in one row and why, and that row names no file.
NOTHING = {"", "—", "–", "-", "none", "n/a", "nothing"}


# --- decisions: the question a stage may not answer, kept where the answer can land ------------
#
# A stage that cannot decide writes `## needs-human` and the run stops. The question itself lives
# in a record of its own in the story's folder, `<story>/decisions/<nn>.md` with `id: <story>-<nn>` —
# markdown with front matter, committed with the project, in the people's place because the answer
# is a person's — since the stage file has no place for an answer and no second session would find
# one there. State is read from the record, never stored in it: no `## Answer` is open; an
# `## Answer` with `answer:`, `by:` and `at:` is answered; a gate-written `## Applied` is applied.
# A draft that lacks the actor or the time is not an answer — an unconfirmed draft unblocks nothing.
def decisions_store(story_path: str) -> str:
    """The records in the story's folder: `<story>/decisions/` beside its `story.md`."""
    return os.path.join(story_folder(story_path), DECISIONS_DIR)


def records_of(story_id: str, story_path: typing.Optional[str] = None,
               cwd: typing.Optional[str] = None) -> Records:
    """This story's records, read from the folder beside it — the story found by its id where no path is given,
    under `cwd` where the project is not the working directory (a scratch copy)."""
    if not story_id:
        return []
    epics = os.path.join(cwd, place("epics")) if cwd else place("epics")
    return read_decisions(decisions_store(story_path or find_story(epics, story_id)), story_id)


def record_path(story_id: str, rid: str, story_path: typing.Optional[str] = None) -> str:
    """Where a record with this id lives (or would): `<story>/decisions/<nn>.md` for `id: <story>-<nn>`."""
    store = decisions_store(story_path or find_story(place("epics"), story_id))
    return os.path.join(store, rid[len(story_id) + 1:] + ".md") if rid.startswith(story_id + "-") else os.path.join(store, rid + ".md")


ANSWER_FIELDS = tuple(field.value for field in DOMAIN_ANSWER_FIELDS)


def decision_state(text: str) -> typing.Tuple[str, typing.Dict[str, str]]:
    """('open' | 'draft' | 'answered' | 'applied', answer fields) — the state as the domain reads it off the sections."""
    answer = fields_of(section_of(text, "answer"))
    if answer.get("option") and not answer.get("answer"):
        answer["answer"] = answer["option"]          # `option: a` is the chosen option; `answer:` alone, the words
    sections = {section for section in Section if section_of(text, section.value) is not None}
    return DecisionState.of(sections, {AnswerField(f) for f, value in answer.items() if value}).value, answer


#: One option of a record's `## Options`, in every form a stage writes it: an optional list marker, optional bold,
#: the label (`a`, `B`, `1`, `(a)`), then `.` `)` `:` or a dash (` — ` ` – ` ` - `) before the text — `- a: …`,
#: `- **a — …** …`, `- **b.** …`, `1) …`. The canonical form, the one the template and the stages write, is `- a: …`.
OPTION_LINE = re.compile(r"^(?:-\s*|[*+]\s+)?(?:\*\*)?\(?([A-Za-z0-9]{1,3})(?:\*\*)?(?:[.):]|\s+[\u2014\u2013-](?=\s|$))\s*(.*)$")


def plain(text: str) -> str:
    """Markdown bold taken out and runs of white space made one: how an option reads outside its record."""
    return " ".join(text.replace("**", "").split())


def decision_options(text: str) -> typing.List[typing.Dict[str, str]]:
    """[{key, line, text}] — the options of a record's `## Options`, the one reader every view and the gate use:
    `key` the label as written, `line` the option's first line, `text` with its continuation lines, both plain."""
    options = []
    for raw in section_of(text, "options") or []:
        match = OPTION_LINE.match(raw.strip())
        if match:
            options.append(dict(key=match.group(1), line=plain(match.group(2)), text=plain(match.group(2))))
        elif options and raw.strip():
            options[-1]["text"] = plain(options[-1]["text"] + " " + raw)
    return options


def recommended_option(text: str, options: typing.Optional[typing.List[typing.Dict[str, str]]] = None) -> typing.Optional[str]:
    """The key of the option the record's `## Recommendation` opens with (`a — …`, `**b.**`, `Option 1.`), when it
    names one of its options; else None."""
    options = decision_options(text) if options is None else options
    lines = [line.strip() for line in section_of(text, "recommendation") or [] if line.strip()]
    first = re.match(r"^[*`\s]*(?:option\s+)?\(?([A-Za-z0-9]{1,3})\b", lines[0], re.I) if lines else None
    if not first:
        return None
    return next((o["key"] for o in options if o["key"].lower() == first.group(1).lower()), None)


def read_decisions(store: str, story_id: str) -> Records:
    """Every record that names this story, in id order.

    A record the gate cannot read is a refusal, not a skip: a broken record hides a question."""
    if not os.path.isdir(store):
        return []
    records = []
    for name in sorted(os.listdir(store)):
        if not name.endswith(".md"):
            continue
        path = os.path.join(store, name)
        front, body = read_front_matter(path)
        if str(front.get("story", "")).strip() != story_id:
            raise GateError(
                f"{shown(path)}: names story {front.get('story')!r}, but it lies beside {story_id} — a record "
                f"lives in its own story's `{DECISIONS_DIR}/` folder")
        if str(front.get("id", "")).strip() != f"{story_id}-{name[:-3]}":
            raise GateError(
                f"{shown(path)}: `id:` is {front.get('id')!r}, the file is named {name[:-3]!r} — a "
                f"record is found by its file name: `<story>/{DECISIONS_DIR}/<nn>.md` carries `id: <story>-<nn>`")
        state, answer = decision_state(body)
        records.append(DecisionFile(f"{story_id}-{name[:-3]}", path, front, body, state, answer))
    return records


def kind_of_story(front: Front) -> StoryKind:
    """The kind of the story a record belongs to — a story where it names none or cannot be read."""
    story_id = str(front.get("story", "")).strip()
    if not story_id:
        return StoryKind.STORY
    try:
        return StoryKind(story_kind(read_front_matter(find_story(place("epics"), story_id))[0]))
    except (GateError, ValueError, OSError):
        return StoryKind.STORY


def applying_stage(front: Front, answer: typing.Mapping[str, str]) -> str:
    """The stage that applies an answer: the one the answer names (`applies: test` — an answer that changes a
    test goes back to the test stage, whoever asked), else the record's `stage:`, the stage that asked —
    `Workflow.applying`, NotInRoute where the story's kind does not run it."""
    return workflow().applying(StageName(str(front.get("stage", "")).strip()),
                               StageName(str((answer or {}).get("applies", "")).strip().lower()),
                               kind_of_story(front)).value


def resume_stage(front: Front, answer: typing.Mapping[str, str]) -> typing.Optional[str]:
    """Where the story resumes for an answer: the earlier of the stage that asked and the one the answer
    names. A plan's question answered `applies: test` still re-plans — the plan lists the tests that change —
    and the test stage after it takes the changed expectation. None where the record names a stage the story's
    kind does not run: it resumes nowhere, and the gate names the record (`GATE-DECISIONS`)."""
    try:
        return workflow().resumes_at(StageName(str(front.get("stage", "")).strip()),
                                     StageName(str((answer or {}).get("applies", "")).strip().lower()),
                                     kind_of_story(front)).value
    except NotInRoute:
        return None


def nothing_line(line: str) -> bool:
    """`(none)`, `- None.`, `_None._`, `—` and the like: a line that says there is nothing."""
    text = line.strip().lstrip("-*").strip().strip("_*()").strip().rstrip(".").strip()
    return text.lower() in NOTHING


def needs_human_ids(text: str) -> typing.Optional[typing.List[str]]:
    """The decision ids a `## needs-human` section names (`decision: <id>`), or [] without one;
    None when the file has no such section at all — or only the heading, left empty or filled with
    `(none)` from the file template: that asks nobody anything, and reading it as a stop halts a
    finished stage."""
    section = section_of(text, "needs-human")
    if section is None or all(nothing_line(line) for line in section):
        return None
    # the id alone: a stage may go on writing after it on the same line ("decision: s-01. The browser …")
    ids = []
    for key, value in fields_of(section).items():
        match = re.match(r"`?([A-Za-z0-9][\w-]*)", value) if key == "decision" and value else None
        if match:
            ids.append(match.group(1))
    return ids


def stamp_applied(path: str, stage: str, at: str) -> None:
    """The record's `## Applied`: by which stage, when — written by the repository only."""
    append_utf8(path, f"\n## Applied\nat: {at}\nstage: {stage}\n")


def decision_files(cwd: str, epics: typing.Optional[str] = None) -> typing.Iterator[DecisionFile]:
    """Every record of every story, story by story in the order of the files — under <epics> where given — then
    the project's own; one that cannot be read carries its `error`."""
    for story_path in story_files(epics or os.path.join(cwd, place("epics"))):
        store = decisions_store(story_path)
        if not os.path.isdir(store):
            continue
        story_id = story_id_of(story_path)
        for name in sorted(os.listdir(store)):
            if not name.endswith(".md"):
                continue
            path = os.path.join(store, name)
            rid = f"{story_id}-{name[:-3]}"
            try:
                front, body = read_front_matter(path)
            except GateError as error:
                yield DecisionFile(rid, path, {}, "", "unreadable", {}, error)
                continue
            state, answer = decision_state(body)
            yield DecisionFile(str(front.get("id", rid)).strip() or rid, path, front, body, state, answer)
    yield from project_decision_files(cwd)


def project_decision_files(cwd: str) -> typing.Iterator[DecisionFile]:
    """The same record for every record of the project's own (`<product>/decisions/<name>.md`): its id is its
    file's name, and a record that names a story belongs beside that story instead — read as unreadable here."""
    epics = place("epics")
    store = os.path.join(os.path.dirname(os.path.join(cwd, epics).rstrip("/")) or ".", PROJECT_DECISIONS)
    if not os.path.isdir(store):
        return
    for name in sorted(os.listdir(store)):
        if not name.endswith(".md"):
            continue
        path = os.path.join(store, name)
        try:
            front, body = read_front_matter(path)
            if str(front.get("story", "")).strip():
                raise GateError(f"{shown(path)}: names story {front.get('story')!r} — a story's record lives in its "
                                f"own `{DECISIONS_DIR}/` folder, a project record names no story")
            if str(front.get("id", "")).strip() != name[:-3]:
                raise GateError(f"{shown(path)}: `id:` is {front.get('id')!r}, the file is named {name[:-3]!r} — a "
                                f"project record is found by its file name")
        except GateError as error:
            yield DecisionFile(name[:-3], path, {}, "", "unreadable", {}, error)
            continue
        state, answer = decision_state(body)
        yield DecisionFile(name[:-3], path, front, body, state, answer)


def answer_section(text: str) -> typing.Optional[str]:
    """A record's `## Answer` section as written, up to the next `## ` heading — the person's part of it."""
    lines, inside = [], False
    for line in text.splitlines():
        if line.strip().lower() == "## answer":
            inside = True
        elif inside and line.startswith("## "):
            break
        if inside:
            lines.append(line)
    return "\n".join(lines).rstrip() if lines else None      # a section appended after it leaves it as it was


#: A story delivered only once a human looked at it: the record kind, the modes of `acceptance:`.
ACCEPTANCE_KIND = "acceptance"


ACCEPTANCE_MODES = tuple(mode.value for mode in AcceptanceMode)


def acceptance_mode(profile: typing.Mapping[str, typing.Any]) -> str:
    mode = str(profile.get("acceptance", "none")).strip().lower() or "none"
    if mode not in ACCEPTANCE_MODES:
        raise GateError(f"`acceptance: {mode}` is none of {', '.join(ACCEPTANCE_MODES)}")
    return mode


def acceptance_records(cwd: str, story_id: str, story_path: typing.Optional[str] = None) -> Records:
    """This story's acceptance records, oldest first."""
    def number(record: DecisionFile) -> int:
        trailing = re.search(r"(\d+)$", record.id)
        return int(trailing.group(1)) if trailing else 0
    return sorted((r for r in records_of(story_id, story_path) if is_acceptance(r.front)), key=number)



def acceptance_state(cwd: str, story_id: str,
                     story_path: typing.Optional[str]) -> typing.Tuple[str, typing.Optional[str]]:
    """('ask' | 'open' | 'accepted' | 'correction', id or None) for the story as it is now.

    An answer holds for the story it was given for: the record carries the story's digest, and a
    story changed since — a correction written in — is asked again once it has run."""
    records = acceptance_records(cwd, story_id, story_path)
    if not records:
        return acceptance_verdict(None).value, None
    latest = records[-1]
    record = record_of(latest)
    same = latest.field("digest") == story_digest(story_path or "")
    return (acceptance_verdict(record) if same else changed_story_verdict(record)).value, latest.id


def latest_verdict(records: Records) -> AcceptanceVerdict:
    """What the latest of a story's acceptance records says, the story's digest left aside."""
    return acceptance_verdict(record_of(records[-1]))


def record_sections(body: str) -> typing.List[typing.Dict[str, str]]:
    """What a record says beyond its title, as a view shows it beside the options: the question and its evidence,
    or what an acceptance asks to look at — never the options, the recommendation or the answer, which the view
    draws as the actions they are."""
    return [s for s in sections_of(body, "options")[0]
            if s["heading"].split("(")[0].strip().lower() not in ("recommendation", "answer")]


class DecisionInboxFiles(DecisionInbox):
    """The decision inbox as files, under the project the process works in."""

    def __init__(self, cwd: str) -> None:
        self._cwd = cwd

    def records(self) -> typing.List[typing.Dict[str, typing.Any]]:
        found: typing.List[typing.Dict[str, typing.Any]] = []
        for record in decision_files(self._cwd):
            name, front, body, state, path = record.id, record.front, record.body, record.state, record.path
            if record.error:
                found.append(dict(name=name, error=str(record.error), path=shown(path)))
                continue
            acceptance = is_acceptance(front)
            options = [] if acceptance else decision_options(body)
            found.append(dict(name=name, error=None, path=shown(path), id=str(front.get("id", name)).strip(),
                              state=state, kind="acceptance" if acceptance else "lesson" if is_lesson(front)
                              else "question",
                              story=str(front.get("story", "")).strip(), stage=str(front.get("stage", "?")).strip(),
                              asked=str(front.get("asked", "")), request=str(front.get("request", "")).strip(),
                              title=(body.strip().splitlines() or ["(no title)"])[0].lstrip("# ").strip(),
                              answer=dict(record.answer),
                              options=[dict(key=o["key"], text=o["text"]) for o in options],
                              recommended=recommended_option(body, options), sections=record_sections(body)))
        return found

    def project_name(self) -> str:
        return os.path.basename(os.path.abspath(self._cwd))

    def where(self) -> str:
        return f"{place('epics')}/<epic>/<story>/{DECISIONS_DIR}/"


class RequestRecordFiles(RequestRecords):
    """The records the requests of the project <cwd> wrote, beside the stories and the project's own."""

    def __init__(self, cwd: str) -> None:
        self._cwd = cwd

    def asked(self, request: str) -> typing.List[typing.Tuple[str, str, str]]:
        return [(str(shown(path)), rid, state) for path, rid, state in request_records(self._cwd, request)]

    def questioned(self, paths: typing.Sequence[str], request: str) -> None:
        mark_questioned(self._cwd, place("runs"), paths, request)


#: A lesson record names its kind in its front matter: `kind: lesson` (WP-185).
LESSON_KIND = "lesson"


def is_lesson(front: Front) -> bool:
    """A lesson record: `kind: lesson` — the project's own, beside the epics, holding no story back."""
    return str(front.get("kind", "")).strip().lower() == LESSON_KIND


def record_of(read: DecisionFile) -> DecisionRecord:
    """The record a file holds, read off its front matter, its body, its state and its `## Answer`."""
    front, body, state, answer = read.front, read.body, read.state, read.answer
    story = read.field("story")
    stage = str(front.get("stage", "")).strip() if DecisionState(state).waits else resume_stage(front, answer)
    return DecisionRecord.restore(
        RecordId(read.id),
        RecordKind.ACCEPTANCE if is_acceptance(front) else RecordKind.LESSON if is_lesson(front) else RecordKind.QUESTION,
        Asker.REQUEST if str(front.get("request", "")).strip() else Asker.STAGE,
        DecisionState(state),
        [OptionKey(option["key"]) for option in decision_options(body)],
        StoryId(story) if story else None,
        content=RecordContent(
            Detail((body.strip().splitlines() or ["(no title)"])[0].lstrip("# ").strip()),
            StageName(stage) if stage else None,
            Detail(str(answer.get("answer"))), Detail(str(answer.get("by"))),
            tuple(AnswerField(f) for f in ANSWER_FIELDS if not answer.get(f)),
            tuple(OptionLine(OptionKey(option["key"]), Detail(option["line"])) for option in decision_options(body)),
            Detail(str(front.get("tag", "") or "").strip()),
            asked_by=StageName(read.field("stage")) if read.field("stage") else None,
            applies_at=applies_at(read), text=Detail(body)))


def applies_at(read: DecisionFile) -> typing.Optional[StageName]:
    """The stage an answered record's answer reaches (`applying_stage`); None while it waits or names no stage."""
    if not DecisionState(read.state).answered or not (read.field("stage") or read.answer.get("applies")):
        return None
    try:
        return StageName(applying_stage(read.front, read.answer))
    except (ValueError, NotInRoute):
        return None


def story_records(story_id: str, story_path: typing.Optional[str] = None,
                  cwd: typing.Optional[str] = None) -> typing.List[DecisionRecord]:
    """The story's records as aggregates — none where they cannot be read (the decisions check says why)."""
    try:
        return [record_of(read) for read in records_of(story_id, story_path, cwd)]
    except (GateError, OSError):
        return []


def reaching(story_id: str, stage: str, place: typing.Optional[str] = None,
             cwd: typing.Optional[str] = None) -> typing.List[str]:
    """The ids of the story's records whose answer reaches this stage (and names this file, where one is given) —
    `DecisionRecord.reaches` decides."""
    at, where = StageName(stage), Place(place) if place else None
    return [r.id.value for r in story_records(story_id, cwd=cwd) if r.reaches(at, where)]
