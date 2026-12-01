"""The review's report of a story, read and weighed against the project, and the findings kept of it."""

from __future__ import annotations

import typing

from ....building_blocks import OutputPort
from ...domain.model.review_report import ReviewSift
from ...domain.model.story import StoryId


class ReviewReports(OutputPort, typing.Protocol):
    """The report under the story's run folder, written by the one review process."""

    def read(self, story: StoryId) -> ReviewSift:
        """The review's report: its form, and each finding with where its place stands against the story's
        change and whether its anchor resolves in the project."""
        ...

    def keep(self, story: StoryId, sift: ReviewSift) -> None:
        """The kept findings written where tidy and the judge read them, and every finding — kept or dropped, with its
        reason — journaled for the figures."""
        ...
