"""Sift the reviews: after the review perspectives and before tidy and the judge, keep the findings that cite an
anchor the project holds on a line the story wrote, and refuse a report not in the review skills' format (WP-235)."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import UseCase
from ...domain.model.story import StoryId
from ...domain.model.verdict import Findings
from ..shared.review_reports import ReviewReports
from .pipeline_rules import decides


@dataclasses.dataclass(frozen=True)
class SiftReviewsCommand:
    """The story whose reports are sifted."""

    story: str


class SiftReviewsInputPort(UseCase[SiftReviewsCommand, Findings], typing.Protocol):
    """Sift the reviews of a story."""


class SiftReviewsUseCase(SiftReviewsInputPort):
    """Each report read in the review skills' format and every finding weighed (`ReviewSift`); what holds is kept for tidy and
    the judge, the rest recorded with its reason. A report not in the form is refused: the runner sends it back to its
    reviewer."""

    def __init__(self, reports: ReviewReports) -> None:
        self._reports = reports

    @decides("GATE-REVIEW-ANCHORS")
    def execute(self, command: SiftReviewsCommand) -> Findings:
        story = StoryId(command.story)
        sift = self._reports.read(story)
        self._reports.keep(story, sift)
        return sift.findings()
