"""The findings as files: the judge's confirmed defects that did not block, kept beside the story
(`<story>/findings.md`), and the project's own (`<product>/findings/<name>.md`) — a table a person sets to `done` or
`wont-fix` and a task closes by its row."""

from __future__ import annotations

import dataclasses
import os
import typing

from .....sharedkernel.adapter.outgoing.platform.files import write_utf8
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir, findings_dir, PROJECT_FINDINGS
from .story_layout import story_files, story_folder, story_id_of
from .diff_lines import added_lines, origin_of
from ....domain.model.backlog_facts import FindingKey, OPEN_ROW
from ....domain.model.story_words import Place
from ....domain.model.finding_class import FindingClass
from ....domain.model.story_state import Detail


FINDINGS_FILE = "findings.md"


#: The finding as a person reads it first: one short sentence anyone understands at once ("the checkout controller
#: checks the step twice"), beside the reviewer's `Defect` and the `Fix` (contract 23). A judge.md or a findings.md
#: from before it carries no such column and reads with the sentence empty.
PLAIN_COLUMN = "In plain words"
#: Where the defect lies — on a line the story added or changed, or on code it did not write — and what became of it,
#: both the pipeline's (contract 37); `Status` stays the person's.
ORIGIN_COLUMN = "Origin"
OUTCOME_COLUMN = "Outcome"
#: A finding's class, ODC's closer in short (contract 39): what had to change, the kind of correction, and whether
#: something was missing, wrong or too much — the judge's, read by the lessons (`finding_class.py`).
CLASS_COLUMNS = ("Target", "Type", "Qualifier")
FINDINGS_HEADER = (f"| # | Perspective | File:line | Severity | {ORIGIN_COLUMN} | {OUTCOME_COLUMN} | {PLAIN_COLUMN} | Defect "
                   f"| Fix | Status | Target | Type | Qualifier |")
FINDINGS_RULE = "|---|---|---|---|---|---|---|---|---|---|---|---|---|"
CLASSLESS_FINDINGS_HEADER = (f"| # | Perspective | File:line | Severity | {ORIGIN_COLUMN} | {OUTCOME_COLUMN} | "
                             f"{PLAIN_COLUMN} | Defect | Fix | Status |")
PLAIN_FINDINGS_HEADER = f"| # | Perspective | File:line | Severity | {PLAIN_COLUMN} | Defect | Fix | Status |"
OLD_FINDINGS_HEADER = "| # | Perspective | File:line | Severity | Defect | Fix | Status |"
#: The origin an old row reads with: before contract 37 every confirmed blocking defect sent the story back.
OLD_ORIGIN = "introduced"
#: judge.md's `## Confirmed defects` columns as the judge writes them; an older table lacks `In plain words` and,
#: before contract 39, the class.
JUDGE_COLUMNS = ("Perspective", "File:line", "Severity", *CLASS_COLUMNS, PLAIN_COLUMN, "Defect", "Fix")
JUDGE_HEADER = "| " + " | ".join(JUDGE_COLUMNS) + " |"


def findings_path(story_path: str) -> str:
    """The judge's confirmed findings, kept in the story's folder like its decisions: `<story>/findings.md`."""
    return os.path.join(story_folder(story_path), FINDINGS_FILE)


@dataclasses.dataclass(frozen=True)
class ConfirmedDefect:
    """One row of judge.md's `## Confirmed defects`, its cells read by the header's names — `plain` empty in a table
    from before contract 23, the class empty before 39; a table without a header is read in the old order."""
    perspective: str
    where: str
    severity: str
    defect: str
    fix: str
    plain: str = ""
    target: str = ""
    kind: str = ""
    qualifier: str = ""

    def as_row(self, origin: str = "", outcome: str = "", status: str = "") -> "FindingsRow":
        """The defect as a findings row to append, numbered when it is written."""
        return FindingsRow("", self.perspective, self.where, self.severity, self.defect, self.fix, status, self.plain,
                           origin, outcome, self.target, self.kind, self.qualifier)


def confirmed_defects(judge_text: str) -> typing.List[ConfirmedDefect]:
    """The rows of judge.md's `## Confirmed defects` table — the one reader of it."""
    rows: typing.List[ConfirmedDefect] = []
    inside = False
    names = [c.lower() for c in JUDGE_COLUMNS if c != PLAIN_COLUMN and c not in CLASS_COLUMNS]
    for line in judge_text.splitlines():
        if line.startswith("## "):
            inside = line[3:].strip().lower() == "confirmed defects"
            continue
        if not inside or not line.lstrip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0].lower() == "perspective":
            names = [c.lower() for c in cells]
            continue
        if len(cells) < 5 or set(cells[0]) <= set("-: "):
            continue
        cell = dict(zip(names, cells))
        rows.append(ConfirmedDefect(cell.get("perspective", ""), cell.get("file:line", ""), cell.get("severity", ""),
                                    cell.get("defect", ""), cell.get("fix", ""), cell.get(PLAIN_COLUMN.lower(), ""),
                                    cell.get("target", ""), cell.get("type", ""), cell.get("qualifier", "")))
    return rows


def findings_cells(line: str) -> typing.Optional[typing.List[str]]:
    """A findings row's cells as written, or None for a line that is no row: seven cells before contract 23, eight
    with `In plain words` after `Severity`, ten with `Origin` and `Outcome` before it (contract 37), thirteen with the
    class at the end (contract 39)."""
    if not line.startswith("|"):
        return None
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    return cells if len(cells) in (7, 8, 10, 13) and cells[0].isdigit() else None


@dataclasses.dataclass(frozen=True)
class FindingsRow:
    """One row of a findings file, by name — the one type every reader of a findings file takes (`findings_rows`).
    `plain` empty in a file from before contract 23, `origin` `introduced` and `outcome` empty before 37, the class
    empty before 39. `n` is empty for a row not yet written."""
    n: str
    perspective: str
    where: str
    severity: str
    defect: str
    fix: str
    status: str
    plain: str = ""
    origin: str = OLD_ORIGIN
    outcome: str = ""
    target: str = ""
    kind: str = ""
    qualifier: str = ""

    @staticmethod
    def of_line(line: str) -> typing.Optional["FindingsRow"]:
        """The row a line holds in any of the shapes a contract wrote, or None for a line that is no row."""
        cells = findings_cells(line)
        if cells is None:
            return None
        if len(cells) == 7:
            n, perspective, where, severity, defect, fix, status = cells
            return FindingsRow(n, perspective, where, severity, defect, fix, status)
        if len(cells) == 8:
            n, perspective, where, severity, plain, defect, fix, status = cells
            return FindingsRow(n, perspective, where, severity, defect, fix, status, plain)
        n, perspective, where, severity, origin, outcome, plain, defect, fix, status = cells[:10]
        target, kind, qualifier = cells[10:13] if len(cells) == 13 else ("", "", "")
        return FindingsRow(n, perspective, where, severity, defect, fix, status, plain, origin, outcome, target, kind,
                           qualifier)

    def line(self) -> str:
        """The row in today's shape (`FINDINGS_HEADER`)."""
        return (f"| {self.n} | {self.perspective} | {self.where} | {self.severity} | {self.origin} | {self.outcome} "
                f"| {self.plain} | {self.defect} | {self.fix} | {self.status} | {self.target} | {self.kind} "
                f"| {self.qualifier} |")

    def finding_class(self) -> typing.Optional[FindingClass]:
        """The row's class — the one way every reader takes it (the status, learning, the classify request): each
        of its list; None for a row without one, or `—` where no value fitted."""
        return FindingClass.written(Detail(self.target), Detail(self.kind), Detail(self.qualifier))

    def is_open(self) -> bool:
        """Open for a person or a task: `open`, and not resolved by a later round."""
        return self.status == OPEN_ROW.value and self.outcome in ("", "dropped")


def classed_rows(path: str) -> typing.List[typing.Tuple[FindingsRow, FindingClass]]:
    """The rows of a findings file that carry a class, with it."""
    found = []
    for row in findings_rows(path):
        kind = row.finding_class()
        if kind is not None:
            found.append((row, kind))
    return found


def findings_rows(path: str) -> typing.List[FindingsRow]:
    """The rows of a findings file — the one parser of it."""
    if not os.path.isfile(path):
        return []
    return [row for row in (FindingsRow.of_line(line) for line in read_text(path).splitlines()) if row is not None]


def widen_findings(text: str) -> str:
    """A findings file from before contract 39 in today's shape: the header, its rule and every row gain `Origin` —
    `introduced`, as every blocking defect was read then — and an empty `Outcome` after `Severity`, a file from
    before contract 23 the empty `In plain words` cell, and every row the three empty class cells at its end, so the
    rows appended after them stand in one table."""
    lines = text.split("\n")
    for index, line in enumerate(lines):
        if line.strip() in (OLD_FINDINGS_HEADER, PLAIN_FINDINGS_HEADER, CLASSLESS_FINDINGS_HEADER):
            lines[index] = FINDINGS_HEADER
            if index + 1 < len(lines) and set(lines[index + 1].strip()) <= set("|-: ") and lines[index + 1].strip():
                lines[index + 1] = FINDINGS_RULE
            continue
        row = FindingsRow.of_line(line)
        if row is not None:
            lines[index] = row.line()
    return "\n".join(lines)


def record_findings(story_path: str, story_id: str, front: typing.Mapping[str, typing.Any], runs: str) -> typing.Tuple[int, int]:
    """Keep the judge's confirmed defects in the story's folder, as `<story>/findings.md`, when the story is delivered:
    a finding that did not block (a minor) would otherwise live in the run folder alone, which is protocol and
    disposable. One row per finding, `open` until a person or a later story closes it; a row already there
    (same file:line and defect) is not written twice. A file from before contract 23 is widened by the plain-words
    column when a row is added to it. Returns (added, open)."""
    judge = os.path.join(runs, story_id, "judge.md")
    if not os.path.isfile(judge):
        return 0, 0
    diff_path = os.path.join(evidence_dir(runs, story_id), "story.diff")
    diff = read_text(diff_path) if os.path.isfile(diff_path) else None
    added_by = added_lines(diff) if diff is not None and not diff.startswith("# no diff") else None
    text = read_text(judge)
    new = [defect.as_row(origin_of(defect.where, added_by).value if added_by is not None else "")
           for defect in confirmed_defects(text)]
    path = findings_path(story_path)
    have = findings_rows(path)
    key = lambda row: FindingKey(Place(row.where), Detail(row.defect))
    known = {key(r) for r in have}
    added = [r for r in new if key(r) not in known]
    taken = {key(r) for r in added} | known
    added += [r for r in tidied_rows(os.path.join(runs, story_id, "tidy.md"), added_by) if key(r) not in taken]
    if not have and not added:
        return 0, 0
    append_findings(story_path, story_id, front, added)
    return len(added), sum(1 for r in findings_rows(path) if r.status == OPEN_ROW.value)


#: A review finding tidy fixed in its own change: counted for the lessons — the agent made the mistake —, never open.
FIXED_BY_TIDY = "fixed-by-tidy"
REVIEW_FINDINGS = "review findings"


def tidied_rows(tidy_path: str, added_by: typing.Any) -> typing.List[FindingsRow]:
    """The rows of `tidy.md` `## Review findings` tidy marked `fixed-by-tidy`, as findings rows with that status —
    `| Perspective | File:line | Severity | Defect | Status | Reason |`. The open ones reach the file through the
    judge's confirmed defects."""
    if not os.path.isfile(tidy_path):
        return []
    rows: typing.List[FindingsRow] = []
    inside, names = False, typing.cast(typing.List[str], [])
    for line in read_text(tidy_path).splitlines():
        if line.startswith("## "):
            inside, names = line[3:].strip().lower() == REVIEW_FINDINGS, []
            continue
        if not inside or not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not names:
            names = [c.lower() for c in cells]
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        row = dict(zip(names, cells))
        if row.get("status", "").strip("`").lower() != FIXED_BY_TIDY:
            continue
        where = row.get("file:line", "")
        origin = origin_of(where, added_by).value if added_by is not None else ""
        rows.append(FindingsRow("", row.get("perspective", ""), where, row.get("severity", "") or "minor",
                                row.get("defect", ""), row.get("reason", ""), FIXED_BY_TIDY, "", origin, "",
                                row.get("target", ""), row.get("type", ""), row.get("qualifier", "")))
    return rows


def append_findings(story_path: str, story_id: str, front: typing.Mapping[str, typing.Any],
                    added: typing.Sequence[FindingsRow]) -> None:
    """Append rows to the story's findings.md, `open` where they name no status,
    numbered after the rows there; the file is made with its header when it is not there yet."""
    head = (f"---\nstory: {story_id}\nepic: {front.get('epic', '')}\n---\n\n# Findings — {story_id}\n\n"
            "The judge's confirmed defects that did not block the story, kept for a later story or a person's look. "
            "The pipeline appends; a person sets `Status` to `done` or `wont-fix`.\n\n")
    append_finding_rows(findings_path(story_path), head, added)


def append_finding_rows(path: str, head: str, added: typing.Sequence[FindingsRow]) -> None:
    """Append rows to a findings file, `open` where they name no status, numbered after the rows there; the file is
    made with `head` (its front matter, title and sentence) and the table's header when it is not there yet."""
    if not added:
        return
    have = findings_rows(path)
    if not os.path.isfile(path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        text = head + f"{FINDINGS_HEADER}\n{FINDINGS_RULE}\n"
    else:
        text = widen_findings(read_text(path).rstrip("\n")) + "\n"
    for n, row in enumerate(added, start=len(have) + 1):
        text += dataclasses.replace(row, n=str(n), status=row.status or OPEN_ROW.value).line() + "\n"
    write_utf8(path, text)


def project_findings_path(name: str) -> str:
    """`<product>/findings/<name>.md` — a project finding file by its name."""
    return os.path.join(findings_dir(), f"{name}.md")


def project_findings_head(name: str) -> str:
    """The front matter, title and sentence a project finding file is made with."""
    return (f"---\nfindings: {name}\n---\n\n# Findings — {name}\n\n"
            "Findings that belong to no one story, kept for a task or a person's look. The pipeline appends; a person "
            f"sets `Status` to `done` or `wont-fix`, a task closes a row with `closes: {name}#<n>`.\n\n")


def finding_records(epics: str) -> typing.List[typing.Dict[str, typing.Any]]:
    """Every open finding: a dict with `owner` (the story's id, or a project finding file's name), `row` (`<owner>#<n>`,
    what a task's `closes:` names), `path` (its file), `project` (a project finding, under `<product>/findings/`),
    `where`, `severity`, `defect`, `perspective`, `fix`, `plain` — the stories' first, then the project's."""
    found: typing.List[typing.Dict[str, typing.Any]] = []

    def add(owner: str, path: str, project: bool) -> None:
        for row in findings_rows(path):
            if row.is_open():
                found.append(dict(owner=owner, row=f"{owner}#{row.n}", path=path, project=project, where=row.where,
                                  severity=row.severity, defect=row.defect, perspective=row.perspective, fix=row.fix,
                                  plain=row.plain, origin=row.origin, outcome=row.outcome))
    for story_path in story_files(epics):
        add(story_id_of(story_path), findings_path(story_path), False)
    folder = os.path.join(os.path.dirname(epics.rstrip("/")) or ".", PROJECT_FINDINGS)
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if name.endswith(".md"):
                add(name[:-3], os.path.join(folder, name), True)
    return found
