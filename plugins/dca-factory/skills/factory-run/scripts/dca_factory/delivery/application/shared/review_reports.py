"""The review perspectives' reports of a story, read and weighed against the project, and the findings kept of them."""

from __future__ import annotations

import typing

from ....building_blocks import OutputPort
from ...domain.model.review_report import ReviewSift
from ...domain.model.story import StoryId


class ReviewReports(OutputPort, typing.Protocol):
    """The reports under the story's run folder, one per perspective of the profile."""

    def read(self, story: StoryId) -> ReviewSift:
        """Every perspective's report: its form, and each finding with where its place stands against the story's
        change and whether its anchor resolves in the project."""
        ...

    def keep(self, story: StoryId, sift: ReviewSift) -> None:
        """The kept findings written where tidy and the judge read them, and every finding — kept or dropped, with its
        reason — journaled for the figures."""
        ...
