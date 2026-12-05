"""The review's report in the review skill's format, read and weighed against the project, and the findings kept of it
(WP-235).

The review skill defines the format, for use by hand and here alike; `read_report` is the gate's one parser of it and
`review_form` what `--contract review` prints. A report names its findings under `## Findings`, one block each:

    - place: <path from the project root>:<line>
      anchor: <file>:<line> | rule:<id> | term:<word>
      severity: must-fix | should-fix
      defect: <one sentence>

or says `none` there. Nothing else of the file is read — no other section, no sub-heading under `## Findings` (a
`### nits` ends the section), no praise. An anchor is where the project writes the rule down, and it resolves where
the project holds it: a non-blank line of a project document (the agent instructions, a conventions document, a
decision record, a glossary, a node of the project's knowledge catalog — never a line of a tool's skill folder beside
it), the id of a rule the project's rule suites name (the catalog's rule nodes, a `rules.json` in the project) or one
a rule set of the project names beside its rule (`{#<skill>/<slug>}`, the skill installed in any tool's skill folder of
the project — a published rule set or the project's own, read alike), a term a glossary of the project heads. The rule
sets are the skills the stages that write the change carry (their `carrier.<stage>:`, the guard, the frontend craft,
the knowledge) that declare rule ids — what is checked is what was loaded. A rule of an installed skill no such stage
carries is a rule this project does not write by: the finding goes with `not-a-stage-carrier`. A rule a check this
project runs holds (`holder_tables`) is judged by that check, not by a review: the finding goes with `held-by-check`. A
skill's rule is cited by its id, never by its line: any line of a skill would anchor
anything, a named rule only what breaks it. No branch per language, per tool or per project: every source is found the
same way in every project."""

from __future__ import annotations

import json
import os
import re
import typing

from .rule_run_files import rule_states
from .....sharedkernel.adapter.outgoing.markdown.front_matter import MarkdownError, parse_front, read_text
from .....sharedkernel.adapter.outgoing.platform.files import write_utf8
from .....sharedkernel.adapter.outgoing.platform.paths import below, posix
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir
from ....application.profile.profile_rules import written_carriers_of
from ....application.shared.review_reports import ReviewReports
from ....domain.model.held_rule import Holding
from ....domain.model.review_report import (
    REVIEW_REPORT, AnchorStanding, PlaceStanding, ReportForm, ReviewFinding, ReviewReport, ReviewSift, WeighedFinding)
from ....domain.model.story import StoryId
from ....domain.model.story_words import Detail
from .delivery_files import glossary_files
from .diff_lines import added_lines
from .holder_tables import project_holding
from .journal_files import journal_events
from .signals import journal_signal, latest_signal
from ..git.change import pipeline_owned
from .skill_rules import SKILL_FOLDERS, SKILL_RULE_ID, folder_rules, skill_rules  # noqa: F401 — read here and beside

#: The findings tidy and the judge read, beside the story's other hand-overs; written by the sift alone.
KEPT_FILE = "reviews.md"
#: The files that hold a project's agent instructions, in whatever folder.
INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md")
#: The documents a rule is written down in — a `<file>:<line>` anchor names one of these, never code.
DOCUMENTS = (".md", ".markdown", ".txt", ".adoc", ".rst")
#: Folders a rule list is never looked for in: build output, dependencies, the repository's own.
SKIPPED = ("build", "out", "bin", "obj", "target", "node_modules", ".git", ".dca-factory")

#: The form a report is written in — the block per finding, and the rules each field is held to.
REVIEW_TEMPLATE = """\
## Findings

- place: <path from the project root>:<line>
  anchor: <file>:<line> | rule:<id> | term:<word>
  severity: must-fix | should-fix
  defect: <the defect, one sentence>
"""
REVIEW_RULES = """\
- One block per finding under `## Findings`, nothing else there; no finding: the one line `none` under the heading —
  none is a good result, and no number of findings is asked for.
- place: a line the story's diff adds or changes (`story.diff`); a line the story did not write is no finding of it.
- anchor, where the project writes the rule down — it must resolve, or the finding is dropped:
  - `<file>:<line>` — a non-blank line of a project document from the project root: the agent instructions, a
    conventions document, a decision record, a glossary, a node of the knowledge catalog; never a skill's own file;
  - `rule:<id>` — a rule the project's rule suites name: the knowledge catalog's rule nodes, a `rules.json`; or a rule
    of one of the rule sets you check against, by the id its index lists (`rule:clean-code/decision-once`) — a skill's
    rule is cited by its id, never by a line of the skill or of its index, and a skill outside those rule sets anchors
    nothing; a rule the index leaves out is held by a check this project runs, which judges it — no anchor;
  - `term:<word>` — a term a glossary of the project heads (`term:<glossary file>#<word>` names the glossary).
- severity: must-fix or should-fix. A nit is no finding: style no anchor names is left out.
- No other section is read — no strengths, no summary, no follow-ups. A report not in this form goes back to the
  reviewer."""


def review_form() -> str:
    """The form as a reviewer's brief and `--contract review` give it."""
    return f"```markdown\n{REVIEW_TEMPLATE}```\n\n{REVIEW_RULES}"


FINDINGS_HEADING = re.compile(r"^##\s+findings\b.*$", re.I)
HEADING = re.compile(r"^#{1,6}\s")
ITEM = re.compile(r"^\s*[-*]\s+place:\s*(.*)$", re.I)
FIELD = re.compile(r"^\s*(anchor|severity|defect):\s*(.*)$", re.I)
NONE_LINE = re.compile(r"^`?none`?\.?$", re.I)
#: `<path>:<line>`, a range `<path>:<line>-<line>` read as its lines.
PLACE = re.compile(r"^([^\s:`]+):(\d+)(?:-(\d+))?$")
TABLE_CELL = re.compile(r"^\s*\|([^|]*)\|")
BRACKETS = re.compile(r"^(.*?)\s*\(([^)]*)\)\s*$")


def bare(value: str) -> str:
    """A cell's or a field's text without backticks, emphasis and surrounding space."""
    return value.replace("`", "").replace("**", "").strip()


def read_report(text: str) -> typing.Tuple[ReportForm, typing.List[ReviewFinding], str]:
    """(form, findings, why it is not in the form) of one report — the form's one parser."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if FINDINGS_HEADING.match(line.strip())), None)
    if start is None:
        return ReportForm.MALFORMED, [], "no `## Findings` section"
    blocks: typing.List[typing.Dict[str, str]] = []
    said_none = False
    for line in lines[start + 1:]:
        if HEADING.match(line):
            break
        item = ITEM.match(line)
        if item:
            blocks.append({"place": bare(item.group(1))})
            continue
        field = FIELD.match(line)
        if field and blocks:
            blocks[-1][field.group(1).lower()] = bare(field.group(2))
            continue
        if not blocks and NONE_LINE.match(line.strip()):
            said_none = True
    if blocks:
        return ReportForm.FINDINGS, [ReviewFinding(Detail(b.get("place", "")), Detail(b.get("anchor", "")),
                                                   Detail(b.get("severity", "")), Detail(b.get("defect", "")))
                                     for b in blocks], ""
    if said_none:
        return ReportForm.NONE, [], ""
    return ReportForm.MALFORMED, [], "`## Findings` holds no `- place:` block and does not say `none`"


def place_standing(place: str, added: typing.Optional[typing.Mapping[str, typing.Set[int]]]) -> PlaceStanding:
    """Where <place> stands against the lines the story's diff adds or changes — None: no diff recorded."""
    found = PLACE.match(bare(place))
    if not found:
        return PlaceStanding.UNREADABLE
    if added is None:
        return PlaceStanding.UNRECORDED
    path = posix(found.group(1))
    path = path[2:] if path.startswith("./") else path
    first = int(found.group(2))
    last = int(found.group(3)) if found.group(3) else first
    lines = added.get(path, set())
    return PlaceStanding.ON_CHANGE if any(n in lines for n in range(first, last + 1)) else PlaceStanding.OFF_CHANGE


def term_forms(text: str) -> typing.Set[str]:
    """The ways a heading or a first cell names its term: whole, the word before a parenthesis, the word inside it —
    `Term (CodeWord)` is named by `term (codeword)`, `term` and `codeword`. Case does not count."""
    text = bare(text).strip("#").strip().lower()
    forms = {text}
    split = BRACKETS.match(text)
    if split:
        forms |= {split.group(1).strip(), split.group(2).strip()}
    return {f for f in forms if f}


class ProjectAnchors:
    """What an anchor may name in the project at <cwd>, read once per sift and only where an anchor asks for it: the
    project's own rules, and the rules of its rule sets — the skills with rule ids the stages that write the change
    carry —, no other skill's."""

    def __init__(self, cwd: str, profile: typing.Mapping[str, typing.Any]) -> None:
        self._cwd = cwd
        self._profile = profile
        self._carried = written_carriers_of(profile)
        self._rule_ids: typing.Optional[typing.Set[str]] = None
        self._skill_rules: typing.Optional[typing.Dict[str, typing.Set[str]]] = None
        self._terms: typing.Dict[str, typing.Set[str]] = {}
        self._holding: typing.Optional[Holding] = None

    def holding(self) -> Holding:
        """What the checks the project runs hold of its rule sets' rules (`project_holding`), read once."""
        if self._holding is None:
            self._holding = project_holding(self._cwd, self._profile)
        return self._holding

    def catalog(self) -> typing.Optional[str]:
        """The knowledge skill's catalog folder (the profile's `knowledge:`), where a tool's skill folder holds it."""
        knowledge = str(self._profile.get("knowledge", "") or "").split()
        if not knowledge:
            return None
        return next((path for folder in SKILL_FOLDERS
                     for path in [os.path.join(self._cwd, folder, knowledge[0], "catalog")] if os.path.isdir(path)),
                    None)

    def skill_rules(self) -> typing.Dict[str, typing.Set[str]]:
        """The rules each installed skill names (`skill_rules`), read once."""
        if self._skill_rules is None:
            self._skill_rules = skill_rules(self._cwd)
        return self._skill_rules

    def rule_sets(self) -> typing.List[str]:
        """The project's rule sets: the skills the stages that write the change carry that declare rule ids where the
        project installs them, in the stages' order — what the one review loads beside the review skill."""
        return [skill for skill in self._carried if self.skill_rules().get(skill)]

    def rule_ids(self) -> typing.Set[str]:
        """Every rule id the project names itself: a catalog node of `type: Rule` with its `id:`, an entry of a
        `rules.json`'s `rules` list with its `id`, a rule the suites' last run lists in its SARIF (`ruleRuns:`)."""
        if self._rule_ids is None:
            self._rule_ids = set()
            for root, dirs, files in os.walk(self._cwd):
                dirs[:] = [d for d in dirs if d not in SKIPPED]
                if "rules.json" in files:
                    try:
                        listed = json.loads(read_text(os.path.join(root, "rules.json"))).get("rules", [])
                    except (ValueError, AttributeError, UnicodeDecodeError):
                        continue
                    self._rule_ids |= {str(r["id"]).strip() for r in listed if isinstance(r, dict) and r.get("id")}
            self._rule_ids |= set(rule_states(self._cwd, self._profile) or {})
            catalog = self.catalog()
            for root, _dirs, files in os.walk(catalog) if catalog else ():
                for name in files:
                    if not name.endswith(".md"):
                        continue
                    try:
                        front = parse_front(read_text(os.path.join(root, name)), name)[0]
                    except (MarkdownError, UnicodeDecodeError):
                        continue
                    if str(front.get("type", "")).strip().lower() == "rule" and front.get("id"):
                        self._rule_ids.add(str(front["id"]).strip())
        return self._rule_ids

    def terms(self, path: str) -> typing.Set[str]:
        """The terms a glossary file heads: each heading's and each table row's first cell's forms."""
        if path not in self._terms:
            found: typing.Set[str] = set()
            for line in read_text(path).splitlines():
                if HEADING.match(line):
                    found |= term_forms(line.lstrip("#"))
                    continue
                cell = TABLE_CELL.match(line)
                if cell and not set(cell.group(1).strip()) <= set("-: "):
                    found |= term_forms(cell.group(1))
            self._terms[path] = found
        return self._terms[path]

    def resolve(self, anchor: str) -> typing.Tuple[AnchorStanding, str]:
        """Whether <anchor> names something the project holds — and, where not, why."""
        text = bare(anchor)
        if not text or text.lower() in ("none", "-", "—", "n/a"):
            return AnchorStanding.ABSENT, ""
        kind, _, named = text.partition(":")
        if kind.strip().lower() == "rule":
            return self.rule(named.strip())
        if kind.strip().lower() == "term":
            return self.term(named.strip())
        line = PLACE.match(text)
        if line:
            return self.line(posix(line.group(1)), int(line.group(2)))
        return AnchorStanding.UNRESOLVED, "an anchor is `<file>:<line>`, `rule:<id>` or `term:<word>`"

    def rule(self, rule: str) -> typing.Tuple[AnchorStanding, str]:
        """A rule the project's rule suites name, or one a rule set names — a skill a stage that writes the change carries;
        a rule of an installed skill no such stage carries is no rule this project writes by."""
        if rule in self.rule_ids():
            return AnchorStanding.RESOLVES, ""
        skill = rule.partition("/")[0]
        if rule in self.skill_rules().get(skill, set()):
            if skill in self._carried:
                holders = self.holding().holders_of(Detail(rule))
                if holders:
                    return AnchorStanding.HELD, f"held by {', '.join(h.value for h in holders)}"
                return AnchorStanding.RESOLVES, ""
            return AnchorStanding.NOT_CARRIED, (f"{skill} is installed but no stage that writes the change carries it — "
                                                f"name it in a `carrier.<stage>:`")
        if skill in self._carried:
            return AnchorStanding.UNRESOLVED, f"the rule set {skill} names no rule {rule} where the project installs it"
        return AnchorStanding.UNRESOLVED, f"no rule suite and no rule set of the project names {rule}"

    def line(self, rel: str, number: int) -> typing.Tuple[AnchorStanding, str]:
        """A line of a project document: inside the project, no tool's skill folder unless it is the catalog, a
        document and not code, and text on that line."""
        rel = rel[2:] if rel.startswith("./") else rel
        path = os.path.normpath(os.path.join(self._cwd, rel))
        catalog = self.catalog()
        if rel.startswith("/") or ".." in rel.split("/"):
            return AnchorStanding.UNRESOLVED, f"{rel} is outside the project"
        if pipeline_owned()(rel):
            return AnchorStanding.UNRESOLVED, (f"{rel} is the factory's own file — a run's protocol, a brief or a rule "
                                               f"set's index —, not where the project writes a rule down; a rule set's "
                                               f"rule is cited by its id, `rule:<skill>/<slug>`")
        if any(rel.startswith(folder + "/") for folder in SKILL_FOLDERS) \
                and not (catalog and below(path, catalog)):
            return AnchorStanding.UNRESOLVED, (f"{rel} is a skill's own file — a skill's rule is cited by its id, "
                                               f"`rule:<skill>/<slug>`, never by its line")
        if not rel.lower().endswith(DOCUMENTS):
            return AnchorStanding.UNRESOLVED, f"{rel} is no document ({', '.join(DOCUMENTS)}) — code is no anchor"
        if not os.path.isfile(path):
            return AnchorStanding.UNRESOLVED, f"{rel} does not exist"
        lines = read_text(path).splitlines()
        if not 1 <= number <= len(lines) or not lines[number - 1].strip():
            return AnchorStanding.UNRESOLVED, f"{rel} has no text on line {number}"
        return AnchorStanding.RESOLVES, ""

    def term(self, text: str) -> typing.Tuple[AnchorStanding, str]:
        """A term a glossary of the project heads — of the one `<glossary file>#` names, where it names one."""
        files = glossary_files(self._cwd, self._profile)
        term = text
        if "#" in text:
            named, term = text.split("#", 1)
            files = [f for f in files if posix(os.path.relpath(f, self._cwd)) == posix(named).lstrip("./")]
            if not files:
                return AnchorStanding.UNRESOLVED, f"{named} is no glossary of the project"
        if term and any(term_forms(term) & self.terms(path) for path in files):
            return AnchorStanding.RESOLVES, ""
        return AnchorStanding.UNRESOLVED, f"no glossary of the project heads `{term}`"

    def sources(self) -> str:
        """Where this project writes its rules down beside its documents, for a reviewer's prompt — "" where it
        names nothing more."""
        catalog = self.catalog()
        if not catalog:
            return ""
        return (f" The project's knowledge catalog is {posix(os.path.relpath(catalog, self._cwd))}/: a node of it is "
                f"an anchor as `<its path>:<line>`, a rule its rule nodes name as `rule:<id>`.")


class ReviewReportFiles(ReviewReports):
    """The report `<runs>/<story>/reviews/review.md`, the story's diff in its evidence folder, the kept findings in
    `<runs>/<story>/reviews.md` and the journal's `signal reviews` group."""

    def __init__(self, cwd: str, runs: str, profile: typing.Mapping[str, typing.Any]) -> None:
        self._cwd = cwd
        self._runs = runs
        self._profile = profile

    def read(self, story: StoryId) -> ReviewSift:
        anchors = ProjectAnchors(self._cwd, self._profile)
        diff_path = os.path.join(evidence_dir(self._runs, story.value), "story.diff")
        diff = read_text(diff_path) if os.path.isfile(diff_path) else None
        added = added_lines(diff) if diff is not None and not diff.startswith("# no diff") else None
        path = review_path(self._runs, story.value)
        if not os.path.isfile(path):
            return ReviewSift((ReviewReport(Detail(REVIEW_REPORT), ReportForm.MISSING),))
        form, findings, said = read_report(read_text(path))
        weighed = []
        for finding in findings:
            standing, why = anchors.resolve(finding.anchor.value)
            weighed.append(WeighedFinding(finding, place_standing(finding.place.value, added), standing, Detail(why)))
        return ReviewSift((ReviewReport(Detail(REVIEW_REPORT), form, tuple(weighed), Detail(said)),))

    def keep(self, story: StoryId, sift: ReviewSift) -> None:
        write_utf8(os.path.join(self._runs, story.value, KEPT_FILE), kept_text(story, sift))
        items = []
        for report in sift.reports:
            for weighed in report.findings:
                reason = weighed.dropped()
                finding = weighed.finding
                items.append(("review", finding.rule_set().value, dict(
                    place=finding.place.value or "-", anchor=finding.anchor.value or "-",
                    severity=finding.severity.value or "-",
                    **({"dropped": reason.value} if reason is not None else {"kept": "1"}))))
        journal_signal(self._runs, story.value, "reviews", items,
                       kept=sum(len(r.kept()) for r in sift.reports),
                       dropped=sum(len(r.dropped()) for r in sift.reports),
                       refused=",".join(p.value for p in sift.refused()) or "-",
                       missing=",".join(r.name.value for r in sift.reports
                                        if r.form is ReportForm.MISSING) or "-")


def review_path(runs: str, story_id: str) -> str:
    """The one review report of a story."""
    return os.path.join(runs, story_id, "reviews", f"{REVIEW_REPORT}.md")


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def kept_text(story: StoryId, sift: ReviewSift) -> str:
    """The kept findings as tidy and the judge read them: one row each with the rule set its anchor names, and what came
    of the report."""
    rows = [f"| {w.finding.rule_set().value} | {cell(w.finding.place.value)} | {w.finding.severity.value.lower()} | "
            f"{cell(w.finding.anchor.value)} | {cell(w.finding.defect.value)} |"
            for r in sift.reports for w in r.kept()]
    said = []
    for report in sift.reports:
        if report.form is ReportForm.MISSING:
            said.append("- no report — the judge runs its passes itself")
        elif report.refused():
            said.append(f"- no report in the review skill's format ({report.said.value}) — none of it is kept; the "
                        f"judge runs its passes itself")
        else:
            said.append(f"- {len(report.kept())} kept, {len(report.dropped())} dropped")
    table = ("| Rule set | File:line | Severity | Anchor | Defect |\n|---|---|---|---|---|\n" + "\n".join(rows)
             if rows else "none")
    return (f"# Review findings — {story.value}\n\n"
            "The review's findings that hold: each on a line the story's diff adds or changes, each citing an anchor "
            "the project holds — `Rule set` the skill a `rule:<skill>/<slug>` anchor names, `project` for the "
            f"project's own rules. The gate wrote this file from `reviews/{REVIEW_REPORT}.md`; what it dropped, with "
            "the reason, is in the journal (`signal reviews`). Read this file, never the report.\n\n"
            f"## Kept\n\n{table}\n\n## Report\n\n" + "\n".join(said) + "\n")


def refused_reviews(runs: str, story_id: str) -> typing.List[str]:
    """The reports the last sift refused as not in the form — the review's, or none."""
    last = latest_signal(journal_events(runs, story_id), "reviews")
    named = str(last[0].get("refused", "")) if last is not None else ""
    return [name for name in named.split(",") if name and name != "-"]
