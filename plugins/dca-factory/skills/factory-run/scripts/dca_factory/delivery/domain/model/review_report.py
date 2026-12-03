"""The review's report as the factory reads it, and what the gate keeps of it (WP-235): one block per finding — its
place on the story's change, the anchor it breaks, its severity and the defect in one sentence — or `none`. One review
process writes it, against the project's rule sets — the skills with rule ids the stages that write the change carry; a
finding's rule set is read off its anchor. A finding without an anchor that resolves, citing a rule of a skill no such
stage carries, or on a line the story did not write, is taste, a rule this project does not write by or someone else's:
it is dropped, with the reason, before tidy and the judge read the findings. So is one citing a rule a check this
project runs holds (`held-by-check`): the check is that rule's judge, the review checks only what no machine checks."""

from __future__ import annotations

import enum
import typing

from ....building_blocks import Value
from .story_words import Detail
from .verdict import CheckName, Findings, Said

#: The check the sift reports under.
REVIEW_ANCHORS = CheckName("review-anchors")
#: The severities a finding may carry; anything else — a nit — is no finding.
SEVERITIES = ("must-fix", "should-fix")
#: The report the one review process writes, under the story's `reviews/` folder.
REVIEW_REPORT = "review"
#: What a finding anchored in the project itself — a document's line, a rule of its checks, a glossary term — is filed
#: under, beside the rule sets.
PROJECT_RULES = "project"


class ReportForm(enum.Enum):
    """What the report is: findings in the review skill's format, `none`, not in the form, or no file at all."""

    FINDINGS = "findings"
    NONE = "none"
    MALFORMED = "malformed"
    MISSING = "missing"


class PlaceStanding(enum.Enum):
    """Where a finding's place stands against the story's change."""

    ON_CHANGE = "on-change"        # a line the story's diff adds or changes
    OFF_CHANGE = "off-change"      # a file or a line the diff does not add or change
    UNREADABLE = "no-place"        # no `<path>:<line>`
    UNRECORDED = "no-change"       # the story's change is not recorded, so no line can be told to be its own


class AnchorStanding(enum.Enum):
    """Whether a finding's anchor names something the project holds."""

    RESOLVES = "resolves"
    UNRESOLVED = "unresolved"
    NOT_CARRIED = "not-carried"    # a rule an installed skill names, but no stage that writes the change carries it
    HELD = "held"                  # a rule a check this project runs holds — the check judges it, not a review
    ABSENT = "absent"


class Dropped(enum.Enum):
    """Why the gate keeps a finding from tidy and the judge."""

    SEVERITY = "severity"              # neither must-fix nor should-fix — a nit is no finding
    NO_DEFECT = "no-defect"
    NO_ANCHOR = "no-anchor"
    UNRESOLVED = "unresolved-anchor"
    NOT_A_STAGE_CARRIER = "not-a-stage-carrier"
    HELD_BY_CHECK = "held-by-check"
    NO_PLACE = "no-place"
    NO_CHANGE = "no-change"
    OFF_CHANGE = "off-change"


#: What a person reads for each reason.
DROPPED_SAID = {
    Dropped.SEVERITY: "its severity is neither must-fix nor should-fix",
    Dropped.NO_DEFECT: "it names no defect",
    Dropped.NO_ANCHOR: "it cites no anchor",
    Dropped.UNRESOLVED: "its anchor does not resolve",
    Dropped.NOT_A_STAGE_CARRIER: "it cites a rule of a skill no stage that writes the change carries",
    Dropped.HELD_BY_CHECK: "it cites a rule a check this project runs holds — the check is its judge",
    Dropped.NO_PLACE: "its place is no `<path>:<line>`",
    Dropped.NO_CHANGE: "the story's change is not recorded",
    Dropped.OFF_CHANGE: "its line is not one the story's diff adds or changes",
}


class ReviewFinding(Value):
    """One finding as the reviewer wrote it."""

    place: Detail
    anchor: Detail
    severity: Detail
    defect: Detail

    def rule_set(self) -> Detail:
        """The rule set the finding was found under: the skill a `rule:<skill>/<slug>` anchor names, else the project's
        own rules (`project`)."""
        kind, _, named = self.anchor.value.replace("`", "").strip().partition(":")
        skill, slash, slug = named.strip().partition("/")
        return Detail(skill if kind.strip().lower() == "rule" and slash and skill and slug else PROJECT_RULES)


class WeighedFinding(Value):
    """A finding with what the project says of its place and its anchor — `said` why the anchor does not resolve."""

    finding: ReviewFinding
    place: PlaceStanding
    anchor: AnchorStanding
    said: Detail = Detail("")

    def dropped(self) -> typing.Optional[Dropped]:
        """Why the finding is kept from tidy and the judge; None where it holds."""
        if self.finding.severity.value.strip().lower() not in SEVERITIES:
            return Dropped.SEVERITY
        if not self.finding.defect.value.strip():
            return Dropped.NO_DEFECT
        if self.anchor is AnchorStanding.ABSENT:
            return Dropped.NO_ANCHOR
        if self.anchor is AnchorStanding.UNRESOLVED:
            return Dropped.UNRESOLVED
        if self.anchor is AnchorStanding.NOT_CARRIED:
            return Dropped.NOT_A_STAGE_CARRIER
        if self.anchor is AnchorStanding.HELD:
            return Dropped.HELD_BY_CHECK
        return {PlaceStanding.UNREADABLE: Dropped.NO_PLACE, PlaceStanding.UNRECORDED: Dropped.NO_CHANGE,
                PlaceStanding.OFF_CHANGE: Dropped.OFF_CHANGE}.get(self.place)

    def why_dropped(self) -> Detail:
        """The reason in words, with what the anchor's check said; "" where it holds."""
        reason = self.dropped()
        if reason is None:
            return Detail("")
        extra = f" ({self.said.value})" if reason in (Dropped.UNRESOLVED, Dropped.NOT_A_STAGE_CARRIER,
                                                       Dropped.HELD_BY_CHECK) \
            and self.said.value else ""
        return Detail(DROPPED_SAID[reason] + extra)


class ReviewReport(Value):
    """The review's report: its form, its findings weighed — `said` why it is not in the form."""

    name: Detail
    form: ReportForm
    findings: typing.Tuple[WeighedFinding, ...] = ()
    said: Detail = Detail("")

    def kept(self) -> typing.Tuple[WeighedFinding, ...]:
        """The findings tidy and the judge read."""
        return tuple(f for f in self.findings if f.dropped() is None)

    def dropped(self) -> typing.Tuple[WeighedFinding, ...]:
        """The findings the gate keeps from them."""
        return tuple(f for f in self.findings if f.dropped() is not None)

    def refused(self) -> bool:
        """Whether the report is not in the review skill's format — it goes back to its reviewer."""
        return self.form is ReportForm.MALFORMED


class ReviewSift(Value):
    """The review's report of one story, sifted — a tuple, so a story without a report reads as one without findings."""

    reports: typing.Tuple[ReviewReport, ...]

    def refused(self) -> typing.Tuple[Detail, ...]:
        """The reports not in the form."""
        return tuple(r.name for r in self.reports if r.refused())

    def findings(self) -> Findings:
        """The gate's report: a refusal for a report not in the form, a note per finding dropped and for a missing
        report, and what was kept."""
        found = []
        for report in self.reports:
            name = report.name.value
            if report.form is ReportForm.MISSING:
                found.append(REVIEW_ANCHORS.note(Said(
                    f"no report (reviews/{name}.md) — the judge runs its passes itself")))
                continue
            if report.refused():
                found.append(REVIEW_ANCHORS.fail(Said(
                    f"reviews/{name}.md is not in the review skill's format ({report.said.value}) — `## Findings`, then "
                    f"one block per finding (`- place:`, `anchor:`, `severity:`, `defect:`) or `none`; "
                    f"`factory-cli.py --contract review` prints it")))
                continue
            for weighed in report.dropped():
                found.append(REVIEW_ANCHORS.note(Said(
                    f"dropped {weighed.finding.place.value or '(no place)'} ({weighed.finding.rule_set().value}) — "
                    f"{weighed.why_dropped().value}")))
            found.append(REVIEW_ANCHORS.ok(Said(
                f"{len(report.kept())} finding(s) kept, {len(report.dropped())} dropped"
                if report.form is ReportForm.FINDINGS else "none")))
        return tuple(found)
