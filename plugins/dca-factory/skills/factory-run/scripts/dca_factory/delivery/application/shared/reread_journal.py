"""A released story's re-read by the fresh readers: where it stands, and where the story's journal keeps the re-reads
the runner asked — the review's digest each was asked on, and its request."""

from __future__ import annotations

import dataclasses
import enum
import typing

from ....building_blocks import OutputPort
from ...domain.model.story import StoryId
from ...domain.model.story_words import Detail


class Reread(enum.Enum):
    """Where the story's re-read stands on its text."""

    #: a request written now — the factory works it before the story runs again
    ASKED = "asked"
    #: one asked on this text waits to be worked
    QUEUED = "queued"
    #: the readers were asked on this text already and their request ended — the review is still stale: a person looks
    READ = "read"


@dataclasses.dataclass(frozen=True)
class RereadAsked:
    state: Reread
    request: str


class RereadJournal(OutputPort, typing.Protocol):
    """The re-reads asked for a story, in the story's journal."""

    def asked(self, story: StoryId) -> typing.Tuple[typing.Tuple[Detail, str], ...]:
        """Each re-read asked, oldest first: the digest the story's review must name, and the request's id."""
        ...

    def record(self, story: StoryId, digest: Detail, request: str) -> None:
        """A re-read asked on <digest> through the request <request>, journaled."""
        ...
