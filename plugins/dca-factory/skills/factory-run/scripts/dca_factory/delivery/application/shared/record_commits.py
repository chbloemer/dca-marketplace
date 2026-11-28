"""A decision record the factory writes is committed in the same step, under the main line's lock."""

from __future__ import annotations

import typing

from ....building_blocks import OutputPort, UseCaseException
from ...domain.model.decision_record import RecordId
from ...domain.model.story import StoryId
from .backlog_changes import Committed


class RecordCommits(OutputPort, typing.Protocol):
    """The commits of the records beside a story."""

    def keep(self, story: StoryId, record: RecordId) -> Committed:
        """The record and the story it belongs to, committed on the main line under its lock — never left for a
        person's commit to meet. A refused commit takes a record that was new back out of the working tree, so
        nothing is left that reads as a person's change; its refusal says why."""
        ...


class RecordNotKept(UseCaseException):
    """A record was written but its commit was refused; the message says why."""
