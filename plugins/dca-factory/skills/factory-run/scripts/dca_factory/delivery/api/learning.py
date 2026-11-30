"""What learning may ask delivery, in delivery's published terms, as plain data: each story's findings with their class,
its answered assumptions, its gate refusals; the decision records — a stage's tag, an acceptance's correction code —;
the lesson records; and the one write: a lesson record filed in the decision inbox. Delivery knows no lesson's meaning:
it files the text learning hands it and keeps the answer."""

from __future__ import annotations

import os
import re
import typing

from ...contract import CONTRACT, VERSION
from ...sharedkernel.adapter.outgoing.markdown.front_matter import MarkdownError, read_front_matter
from ...sharedkernel.adapter.outgoing.markdown.sections import section_of
from ...sharedkernel.adapter.outgoing.profile.profile_files import place, shown
from ..adapter.outgoing.spec.story_spec_files import glossary_place
from ..adapter.outgoing.files.decision_record_files import (
    decision_files, decision_state, is_lesson, project_decision_files, project_decisions_dir, record_of)
from ..adapter.outgoing.files.findings_files import findings_path, findings_rows, row_class
from ..adapter.outgoing.files.journal_files import journal_events
from ..adapter.outgoing.files.status_facts import correction_code
from ..adapter.outgoing.files.stage_evidence_files import closes_of
from ..adapter.outgoing.files.story_layout import EPIC_FILE, STORY_FILE, story_files, story_id_of, story_kind
from ..adapter.outgoing.git.main_line import commit_on_main_line, take_back
from ..adapter.outgoing.git.repository import git
from ..application.shared.front import is_acceptance
from ..application.delivery.check_stage import ORDER
from ..domain.model.backlog_facts import OPEN_ROW
from ..domain.model.decision_record import DecisionState
from ..domain.model.question_tag import QuestionTag
from ..domain.model.story import Assumption
from ..domain.model.story_words import Detail

Published = typing.Dict[str, typing.Any]

#: A lesson record's kind in the decision inbox (`kind: lesson`).
LESSON_KIND = "lesson"


def stories(cwd: str, epics: typing.Optional[str] = None) -> typing.List[Published]:
    """Every story that reads: {id, context, glossary, answered, findings, refusals}. `glossary` the project path of
    its context's glossary, where the context's words are said once ("" for a story without a context). `answered` the text of each answered
    assumption after `answered:`, a wrapped line read whole, the factory's own process marks and the answers to a
    question about the pipeline (`tag: pipeline`, the record the line cites) left out; `findings` each row of its findings.md —
    {n, perspective, where, severity, defect, fix, status, plain, outcome, open, target, type, qualifier}, the class only
    where all three are of delivery's lists, `open` whether nobody closed the row yet (`status` open, `outcome` empty or
    `dropped`, as a task's `closes:` may name it);
    `refusals` each check a gate refused it on, from its journal — {stage, check}; a stop the journal kept as a
    person's question (`stop=question`, a check in `asked=`) is no refusal; a check whose refusal named its
    rules is one refusal per rule, `<check>/<rule id>`; `began` when its latest run began the plan stage (UTC ISO
    8601, from its journal; "" where the journal does not say)."""
    folder = epics or os.path.join(cwd, place("epics"))
    about_pipeline: typing.Dict[str, typing.Set[str]] = {}
    for record in records(cwd, epics):
        if record["tag"] == QuestionTag.PIPELINE.value:
            about_pipeline.setdefault(record["story"], set()).add(record["id"])
    runs = place("runs")
    runs = runs if os.path.isabs(runs) else os.path.join(cwd, runs)
    found = []
    for path in story_files(folder):
        try:
            front, body = read_front_matter(path)
        except MarkdownError:
            continue
        story = story_id_of(path, front)
        answered = []
        for item in assumption_items(section_of(body, "assumptions") or []):
            text = item.lstrip("-*").strip()
            if not text or Assumption(item).marks_process or not text.lower().startswith("answered:"):
                continue
            said = text[len("answered:"):].strip()
            if not cites(said, about_pipeline.get(story, set())):
                answered.append(said)
        rows = []
        for row in findings_rows(findings_path(path)):
            kind = row_class(row)
            rows.append(dict(n=row[0], perspective=row[1], where=row[2], severity=row[3], defect=row[4], fix=row[5],
                             status=row[6], plain=row[7], outcome=row[9],
                             open=row[6] == OPEN_ROW.value and row[9] in ("", "dropped"),
                             target=kind.target.value if kind else "", type=kind.type.value if kind else "",
                             qualifier=kind.qualifier.value if kind else ""))
        events = journal_events(runs, story)
        refusals = refusals_of(events)
        found.append(dict(id=story, epic=str(front.get("epic", "")).strip(), context=str(front.get("context", "")).strip() or "-", glossary=glossary_place(front),
                          answered=answered, findings=rows, refusals=refusals, began=began_plan(events),
                          cleans=str(front.get(CLEANS_KEY, "") or "").strip()))
    return found


def refusals_of(events: typing.Sequence[typing.Mapping[str, typing.Any]]) -> typing.List[Published]:
    """Each check a refused gate refused the work on, {stage, check} — by the stop's kind the gate journaled: a stop
    that is a person's question (`stop=question`) and a check that only waited for an answer (`asked=`) are none."""
    refusals: typing.List[Published] = []
    for event in events:
        fields = event.get("fields", {})
        if event.get("kind") != "gate" or fields.get("exit") != "1" or fields.get("stop") == "question":
            continue
        ruled = [r.strip() for r in str(fields.get("rules", "")).split(",") if "/" in r]
        asked = {c.strip() for c in str(fields.get("asked", "")).split(",") if c.strip()}
        for c in (c.strip() for c in str(fields.get("fail", "")).split(",") if c.strip() and c.strip() not in asked):
            by_rule = [r for r in ruled if r.split("/", 1)[0] == c]
            refusals += [dict(stage=event.get("name", ""), check=r) for r in by_rule] \
                or [dict(stage=event.get("name", ""), check=c)]
    return refusals


def began_plan(events: typing.Sequence[typing.Mapping[str, typing.Any]]) -> str:
    """When the latest run of a story began its plan stage: the last stage start that runs plan, alone or in a shared
    window; a journal without one, its first event; "" for none."""
    starts = [e["at"] for e in events if e.get("kind") == "stage-start"
              and (e.get("name") == "plan" or "plan" in str(e.get("fields", {}).get("stages", "")).split(","))]
    return starts[-1] if starts else (events[0]["at"] if events else "")


#: What a story changed that is not its code: the description and the spec, the factory's protocol and pipeline, and
#: prose, and lock files — a line there says nothing about how much code a finding was found in.
NOT_CODE = re.compile(r"^(product/|\.dca-factory/|\.agents/|docs/)|\.md$|\.lock$|(^|/)(package-lock\.json|go\.sum)$")
#: The trailer every commit of a story carries.
STORY_TRAILER = re.compile(r"^Story:\s*(\S+)\s*$", re.M)


def changed_lines(cwd: str) -> typing.Dict[str, int]:
    """{story: lines} — the lines each story's commits added and removed in code, read from the main line's history by
    the `Story:` trailer; the description, the spec, the factory's own files and prose are not counted."""
    code, out = git(cwd, "log", "--numstat", "--format=%x1e%B%x1f")
    found: typing.Dict[str, int] = {}
    if code != 0:
        return found
    for commit in out.split("\x1e")[1:]:
        body, _, stat = commit.partition("\x1f")
        named = STORY_TRAILER.search(body)
        if not named:
            continue
        for row in stat.strip().splitlines():
            parts = row.split("\t")
            if len(parts) != 3 or not parts[0].isdigit() or not parts[1].isdigit() or NOT_CODE.search(parts[2]):
                continue
            found[named.group(1)] = found.get(named.group(1), 0) + int(parts[0]) + int(parts[1])
    return found


def cites(said: str, records_: typing.Set[str]) -> bool:
    """Whether an answered line names one of <records_> in the parenthesis it ends with — the gate writes
    `(<record id>)`."""
    match = re.search(r"\(([^()]*)\)\s*\.?\s*$", said)
    return match is not None and any(re.search(rf"(?<![\w-]){re.escape(r)}(?![\w-])", match.group(1)) for r in records_)


def assumption_items(lines: typing.Sequence[str]) -> typing.List[str]:
    """The items of an `## Assumptions` section, each one line: an item opens with `-` or `*` and runs on through
    the indented lines below it."""
    items: typing.List[str] = []
    for line in lines:
        said = line.strip()
        if not said:
            continue
        if said[0] in "-*" or not items:
            items.append(said)
        else:
            items[-1] += " " + said
    return items


def records(cwd: str, epics: typing.Optional[str] = None) -> typing.List[Published]:
    """Every decision record of a story, a request's left out: {id, story, acceptance, tag, correction, seen} — `tag`
    the stage's question tag where it is one of delivery's list, `correction` an answered acceptance's reason code,
    `seen` whether the person, answering a run's question, said its story's sources showed it (`seen_at_writing:
    yes`, WP-230)."""
    found = []
    for name, front, body, state, error, _path in decision_files(cwd, epics):
        story = str(front.get("story", "")).strip() if not error else ""
        if not story or str(front.get("request", "")).strip():
            continue
        acceptance = is_acceptance(front)
        code = correction_code(decision_state(body)[1].get("answer")) \
            if acceptance and DecisionState(state).answered else None
        tag = QuestionTag.written(Detail(str(front.get("tag", "") or ""))) if not acceptance else None
        found.append(dict(id=str(front.get("id", name)).strip(), story=story, acceptance=acceptance,
                          tag=tag.value if tag else "", correction=code if code and code != "uncoded" else "",
                          seen=str(front.get("seen_at_writing", "")).strip().lower() == "yes"))
    return found


def lessons(cwd: str) -> typing.List[Published]:
    """Every lesson record of the project: {id, lesson, key, stories, answer, at} — `answer` the answer's first line
    where a person answered it, else None; `at` when they answered ("" while it waits); `lesson`, `key` and `stories`
    as its front matter says them."""
    found = []
    for name, front, body, state, error, _path in project_decision_files(cwd):
        if error or not is_lesson(front):
            continue
        said = record_of(name, front, body, state, decision_state(body)[1]).answer_sentence()
        found.append(dict(id=str(front.get("id", name)).strip(), lesson=str(front.get("lesson", "")).strip().lower(),
                          key=str(front.get("key", "")), stories=str(front.get("stories", "0")).strip(),
                          answer=said.value if said is not None else None,
                          at=answered_at(body) if said is not None else ""))
    return found


def answered_at(body: str) -> str:
    """The `at:` line of a record's `## Answer` section, "" where there is none."""
    match = re.search(r"^at:\s*(\S+)", "\n".join(section_of(body, "answer") or []), re.M)
    return match.group(1) if match else ""


def lesson_taken(cwd: str, record: str) -> bool:
    """Whether a decision record of the project's own by this id exists."""
    return os.path.exists(os.path.join(cwd, project_decisions_dir(), record + ".md"))


def withdraw_lesson(cwd: str, record: str) -> None:
    """Remove a lesson record of the project's own that nobody answered; an answered one stays, as history."""
    for name, front, body, state, error, path in project_decision_files(cwd):
        if error or not is_lesson(front) or str(front.get("id", name)).strip() != record:
            continue
        if record_of(name, front, body, state, decision_state(body)[1]).answer_sentence() is None:
            os.remove(path)


def ask_lesson(cwd: str, record: str, text: str) -> str:
    """File a lesson record in the decision inbox, as the project's own record `<id>.md`, never over one; where, as a
    person reads it."""
    path = os.path.join(cwd, project_decisions_dir(), record + ".md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x", encoding="utf-8") as handle:
        handle.write(text)
    return shown(path)


def keep_lessons(cwd: str, records: typing.Sequence[str]) -> str:
    """The lesson records written or withdrawn now, committed on their own: a lesson is the project's record, never a
    file left for a person's next commit to meet."""
    paths = [os.path.join(cwd, project_decisions_dir(), record + ".md") for record in records]
    return kept_or_taken_back(cwd, paths, "chore(lessons): ask " + ", ".join(records) + "\n")


def gate_checks() -> typing.Tuple[str, ...]:
    """The names the gate's own checks report under — the pipeline's words, never a project's."""
    return ORDER


def pipeline() -> str:
    """The pipeline that saw it: `dca-factory <version>, contract <n>`."""
    return f"dca-factory {VERSION}, contract {CONTRACT}"


#: A backlog item's front-matter key that names the finding class a cleanup task was written for (WP-232): the
#: factory's own mark, read back so one class in one context has one open cleanup task.
CLEANS_KEY = "cleans"


def backlog_items(cwd: str, epics: typing.Optional[str] = None) -> typing.List[Published]:
    """Every item of the backlog: {id, epic, kind, status, context, closes, cleans} — `kind` story, task, journey or
    adopt; `status` as written, `delivered` where the story says so; `closes` the finding rows a task names; `cleans`
    the class a cleanup task was written for ("" for any other item)."""
    folder = epics or os.path.join(cwd, place("epics"))
    found = []
    for path in story_files(folder):
        try:
            front, _body = read_front_matter(path)
        except MarkdownError:
            continue
        status = "delivered" if str(front.get("delivered", "")).strip() else str(front.get("status", "")).strip().lower()
        found.append(dict(id=story_id_of(path, front), epic=str(front.get("epic", "")).strip(), kind=story_kind(front),
                          status=status, context=str(front.get("context", "")).strip(), closes=closes_of(front),
                          cleans=str(front.get(CLEANS_KEY, "") or "").strip()))
    return found


def epic_named(cwd: str, epic: str, epics: typing.Optional[str] = None) -> bool:
    """Whether the backlog holds an epic of this name (`<epics>/<epic>/epic.md`)."""
    return os.path.isfile(os.path.join(epics or os.path.join(cwd, place("epics")), epic, EPIC_FILE))


def file_epic(cwd: str, epic: str, text: str, epics: typing.Optional[str] = None) -> str:
    """File an epic the backlog lacks, `<epics>/<epic>/epic.md`, never over one; its path."""
    path = os.path.join(epics or os.path.join(cwd, place("epics")), epic, EPIC_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x", encoding="utf-8") as handle:
        handle.write(text)
    return path


def file_item(cwd: str, epic: str, item: str, text: str, epics: typing.Optional[str] = None) -> str:
    """File a backlog item as `<epics>/<epic>/<id>/story.md`, never over one; its path."""
    path = os.path.join(epics or os.path.join(cwd, place("epics")), epic, item, STORY_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x", encoding="utf-8") as handle:
        handle.write(text)
    return path


def keep_items(cwd: str, paths: typing.Sequence[str], items: typing.Sequence[str]) -> str:
    """The backlog files written now, committed on their own — a draft never waits uncommitted in a person's checkout."""
    return kept_or_taken_back(cwd, paths, "chore(cleanup): draft " + ", ".join(items) + "\n")


def kept_or_taken_back(cwd: str, paths: typing.Sequence[str], message: str) -> str:
    """<paths> committed on the main line: "" when they are, else why not — and what was written taken back."""
    kept = commit_on_main_line(cwd, paths, message)
    if kept.refusal:
        take_back(paths)
    return kept.refusal
