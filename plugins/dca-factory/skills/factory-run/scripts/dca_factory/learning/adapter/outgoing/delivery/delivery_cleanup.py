"""The cleanup tasks, filed in delivery's backlog through its api: the open findings with their class, the cleanup
tasks already there, the project's agent instructions that say a thing lives once, and a draft task under the
`cleanup` epic. Learning writes the text; delivery files it and runs it once a person released it."""

from __future__ import annotations

import os
import re
import typing

from .....delivery.api import learning as delivery
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.platform.paths import relative
from .....sharedkernel.adapter.outgoing.profile.profile_files import read_profile, resolve_profile
from ....application.shared.cleanup_backlog import CleanupBacklog
from ....domain.model.cleanup import (CLEANUP_AFTER, CLEANUP_OPEN, DUPLICATION, CleanupState, CleanupTask,
                                      ContextName, FindingRow, OpenFinding, Standing)
from ....domain.model.lesson import SignalKey
from ....domain.model.words import Count, Detail, Moment, StoryId

#: The epic every cleanup task is filed under: one place a person finds them, apart from the epics of what actors see.
EPIC = "cleanup"
#: The project's agent instructions, at its root.
INSTRUCTIONS = "AGENTS.md"
#: A line of the instructions that says a thing lives in one place: `lives once`, `defined once`, `in one place`, a
#: `single source of truth` — the general words, never one project's.
ONCE = re.compile(r"\b(?:lives?|kept|defined|said|stated|written)\s+once\b|\bin one place\b|\bsingle source of truth\b",
                  re.I)
#: The lines that fit each finding type a cleanup task names lines for, by the type's general words — never one
#: project's: what a name says; what a port, an interface or a signature carries; where a domain decision is made and
#: what one concept is.
FITTING: typing.Mapping[Detail, typing.Pattern[str]] = {
    DUPLICATION: ONCE,
    Detail("naming"): re.compile(r"\bnames?\s+(?:says?|tells?|means?|names?|reads?)\b|\bnaming\b", re.I),
    Detail("interface"): re.compile(r"\b(?:ports?|interfaces?|signatures?|parameters?)\b|\bown types?\b", re.I),
    Detail("domain-concept"): re.compile(r"\bdomain\s+(?:objects?|decisions?|logic|rules?|concepts?)\b"
                                         r"|\bone concept\b", re.I),
}

EPIC_TEXT = """---
id: {epic}
title: Cleanup
created: {at}
intent: Findings left open do not pile up into a pattern the next change copies
goal: The open findings of one class in one context are closed together, by one task a person releases
metric: FindingsClosed
domain_contact: {contact}
depends_on: []
---

# Cleanup

## Intent

A finding the judge confirmed but that blocked nothing stays open beside its story. Left lying, it is a pattern in the
code, and the next change copies what it finds. Where one class of open findings in one context reaches the profile's
`cleanup.after`, the factory drafts one task here that closes them; a person releases it like any task.

## Outcome

The open findings per class and context fall below the bound; `factory.sh lessons --cleanup` counts them.
"""

TASK_TEXT = """---
id: {item}
epic: {epic}
kind: task
status: draft
context: {context}
title: {title}
created: {at}
cleans: {key}
closes: [{closes}]
depends_on: [{after}]
---

# {title}

The judge left {count} findings of the class `{key}` open in {context}, across {stories} stories. Left lying, they are
a pattern the next change copies; this task corrects each of them where it stands, the same way everywhere, and
nothing an actor sees changes.

## What the code follows

{follows}

## Rows

Each row names where the judge saw the finding when it was confirmed — `seen at`, not where it is now: lines and files
have moved since, and a later change may have fixed a row that is still open in its findings.md.

{rows}

## How the rows are taken

- The plan finds each row in today's code and names where it sits now.
- A row no longer there is fixed already: it stays under `closes:`, nothing is changed for it, and the plan names it
  under `## Rows already fixed` with what it found instead. The delivery sets it `done` with the rows this task
  corrects.
- A row whose fix would change a word an actor sees — a command's output, a journal word, a gate's text — is left as
  it is: the plan names it under `## Rows left open` with that word. The delivery leaves its row open, and it becomes a
  story with a red test. A task changes nothing an actor sees.

A change no actor sees: no acceptance criterion, no test stage. It runs plan, build, tidy, judge and document, and
the existing suite, run whole, is its evidence; {tests} Behaviour that changes is a story with a red test, not a task.
"""

#: What a task says of the tests that existed before it — for a class that lies in the tests, what it may do to them.
TESTS_STAY = "a test that existed before it stays as it is."
TESTS_CLEANED = ("the class lies in the tests, so moving a helper or a sample into the test support module (the "
                 "crate's, the package's) and deleting a duplicate test function are allowed — as long as every "
                 "assertion is kept: each one a test made is still made, unweakened, where it calls the helper or by "
                 "the test it duplicated. Any other change to an earlier test is refused.")


def instruction_items(text: str) -> typing.List[str]:
    """The list items of an instructions file, each one line: an item opens with `-` or `*` and runs on through the
    indented lines below it."""
    items: typing.List[str] = []
    inside = False
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^[-*]\s+", stripped) and not line.startswith((" ", "\t")):
            items.append(re.sub(r"^[-*]\s+", "", stripped))
            inside = True
        elif inside and stripped and line.startswith((" ", "\t")):
            items[-1] += " " + stripped
        else:
            inside = False
    return items


class DeliveryCleanup(CleanupBacklog):
    """The backlog of the project <cwd>, its stories under <epics>, through delivery's api."""

    def __init__(self, cwd: str, epics: typing.Optional[str] = None) -> None:
        self._cwd = cwd
        self._epics = epics
        self._written: typing.List[str] = []

    def open_findings(self) -> typing.Sequence[OpenFinding]:
        found = []
        for story in delivery.stories(self._cwd, self._epics):
            if story["context"] in ("", "-"):
                continue
            for row in story["findings"]:
                if not row["open"] or not (row["target"] and row["type"] and row["qualifier"]):
                    continue
                key = SignalKey(f"{row['perspective']}/{row['target']}/{row['type']}/{row['qualifier']}")
                found.append(OpenFinding(FindingRow(f"{story['id']}#{row['n']}"), StoryId(story["id"]), key,
                                         ContextName(story["context"]), Detail(row["where"]),
                                         Detail(row["plain"] or row["defect"])))
        return found

    def tasks(self) -> typing.Sequence[CleanupState]:
        return [CleanupState(StoryId(item["id"]), SignalKey(item["cleans"]), ContextName(item["context"]),
                             Standing.of(Detail(item["status"])), tuple(FindingRow(row) for row in item["closes"]))
                for item in delivery.backlog_items(self._cwd, self._epics) if item["cleans"]]

    def claimed(self) -> typing.FrozenSet[FindingRow]:
        return frozenset(FindingRow(row) for item in delivery.backlog_items(self._cwd, self._epics)
                         if Standing.of(Detail(item["status"])) is not Standing.DONE for row in item["closes"])

    def after(self) -> Count:
        return self._count("cleanup.after", CLEANUP_AFTER)

    def at_once(self) -> Count:
        return self._count("cleanup.open", CLEANUP_OPEN)

    def _count(self, key: str, default: Count) -> Count:
        said = str(read_profile(resolve_profile(None, self._cwd)).get(key) or "").strip()
        return Count(int(said)) if said.isdigit() else default

    def fitting_lines(self, kind: Detail) -> typing.Sequence[Detail]:
        pattern = FITTING.get(kind)
        path = os.path.join(self._cwd, INSTRUCTIONS)
        if pattern is None or not os.path.isfile(path):
            return []
        return [Detail(item) for item in instruction_items(read_text(path)) if pattern.search(item)]

    def taken(self, item: StoryId) -> bool:
        return any(i["id"].lower() == item.value.lower() for i in delivery.backlog_items(self._cwd, self._epics))

    def write(self, task: CleanupTask, at: Moment) -> str:
        if not delivery.epic_named(self._cwd, EPIC, self._epics):
            contact = str(read_profile(resolve_profile(None, self._cwd)).get("lessons") or "").strip()
            self._written.append(delivery.file_epic(self._cwd, EPIC, EPIC_TEXT.format(
                epic=EPIC, at=at.value, contact=contact or "whoever answers the decisions"), self._epics))
        candidate = task.candidate
        path = delivery.file_item(self._cwd, EPIC, task.item.value, TASK_TEXT.format(
            item=task.item.value, epic=EPIC, context=candidate.context.value,
            title=f"Clean up {candidate.key.value} in {candidate.context.value}", at=at.value, key=candidate.key.value,
            closes=", ".join(r.row.value for r in candidate.rows), after=task.after.value if task.after else "",
            count=candidate.findings.value,
            stories=candidate.stories.value, follows=self._follows(task),
            rows="\n".join(f"- `{r.row.value}` seen at {r.where.value} — {r.words.value}" for r in candidate.rows),
            tests=TESTS_CLEANED if task.cleans_tests else TESTS_STAY),
            self._epics)
        self._written.append(path)
        return relative(path, self._cwd)

    @staticmethod
    def _follows(task: CleanupTask) -> str:
        """What the code follows, as the task says it: the lesson that placed a rule for the class in the project (one
        placed with the maintainers, `not now` or `never` gives the code nothing to follow), the instruction lines."""
        said = []
        lesson = task.lesson
        if lesson is not None and lesson.place is not None:
            said.append(f"- The lesson `{lesson.record.value if lesson.record else lesson.key.value}` placed a rule "
                        f"for this class: {lesson.place.value} — {lesson.place.says.value}. The code follows it.")
        said += [f"- From the project's {INSTRUCTIONS}: {line.value}" for line in task.lines]
        if task.names_lines and not task.lines and said:
            said.append(f"- No line of the project's {INSTRUCTIONS} says this yet: the lesson's correction is what the "
                        "code follows, the same in every place.")
        return "\n".join(said) or ("- No lesson placed a rule for this class in the project yet: each finding's own "
                                   "fix is what the code follows, the same correction in every place.")

    def keep(self, items: typing.Sequence[StoryId]) -> typing.Optional[Detail]:
        refusal = delivery.keep_items(self._cwd, self._written, [i.value for i in items])
        self._written = []
        return Detail(refusal) if refusal else None
