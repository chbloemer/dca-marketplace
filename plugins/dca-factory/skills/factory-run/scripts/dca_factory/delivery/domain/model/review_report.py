"""A review perspective's report as the factory reads it, and what the gate keeps of it (WP-235): one block per
finding — its place on the story's change, the anchor it breaks, its severity and the defect in one sentence — or
`none`. A finding without an anchor that resolves, or on a line the story did not write, is taste or someone else's:
it is dropped, with the reason, before tidy and the judge read the findings."""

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


class ReportForm(enum.Enum):
    """What a perspective's report is: findings in the review skills' format, `none`, not in the form, or no file at all."""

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
    ABSENT = "absent"


class Dropped(enum.Enum):
    """Why the gate keeps a finding from tidy and the judge."""

    SEVERITY = "severity"              # neither must-fix nor should-fix — a nit is no finding
    NO_DEFECT = "no-defect"
    NO_ANCHOR = "no-anchor"
    UNRESOLVED = "unresolved-anchor"
    NO_PLACE = "no-place"
    NO_CHANGE = "no-change"
    OFF_CHANGE = "off-change"


#: What a person reads for each reason.
DROPPED_SAID = {
    Dropped.SEVERITY: "its severity is neither must-fix nor should-fix",
    Dropped.NO_DEFECT: "it names no defect",
    Dropped.NO_ANCHOR: "it cites no anchor",
    Dropped.UNRESOLVED: "its anchor does not resolve",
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
        return {PlaceStanding.UNREADABLE: Dropped.NO_PLACE, PlaceStanding.UNRECORDED: Dropped.NO_CHANGE,
                PlaceStanding.OFF_CHANGE: Dropped.OFF_CHANGE}.get(self.place)

    def why_dropped(self) -> Detail:
        """The reason in words, with what the anchor's check said; "" where it holds."""
        reason = self.dropped()
        if reason is None:
            return Detail("")
        extra = f" ({self.said.value})" if reason is Dropped.UNRESOLVED and self.said.value else ""
        return Detail(DROPPED_SAID[reason] + extra)


class ReviewReport(Value):
    """One perspective's report: its form, its findings weighed — `said` why it is not in the form."""

    perspective: Detail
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
        """Whether the report is not in the review skills' format — it goes back to its reviewer."""
        return self.form is ReportForm.MALFORMED


class ReviewSift(Value):
    """Every perspective's report of one story, sifted."""

    reports: typing.Tuple[ReviewReport, ...]

    def refused(self) -> typing.Tuple[Detail, ...]:
        """The perspectives whose report is not in the form."""
        return tuple(r.perspective for r in self.reports if r.refused())

    def findings(self) -> Findings:
        """The gate's report: a refusal per report not in the form, a note per finding dropped and per perspective
        without a report, and what was kept."""
        found = []
        for report in self.reports:
            name = report.perspective.value
            if report.form is ReportForm.MISSING:
                found.append(REVIEW_ANCHORS.note(Said(
                    f"no report for {name} (reviews/{name}.md) — the judge runs that pass itself")))
                continue
            if report.refused():
                found.append(REVIEW_ANCHORS.fail(Said(
                    f"reviews/{name}.md is not in the review skills' format ({report.said.value}) — `## Findings`, then "
                    f"one block per finding (`- place:`, `anchor:`, `severity:`, `defect:`) or `none`; "
                    f"`factory-cli.py --contract review` prints it")))
                continue
            for weighed in report.dropped():
                found.append(REVIEW_ANCHORS.note(Said(
                    f"{name}: dropped {weighed.finding.place.value or '(no place)'} — {weighed.why_dropped().value}")))
            found.append(REVIEW_ANCHORS.ok(Said(
                f"{name}: {len(report.kept())} finding(s) kept, {len(report.dropped())} dropped"
                if report.form is ReportForm.FINDINGS else f"{name}: none")))
        return tuple(found)
