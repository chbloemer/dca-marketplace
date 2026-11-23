"""A story's review by fresh readers, as the gate reads `<story>/review.md`: the digest it was made on, whether the
readers ran, and the rows still open."""

from __future__ import annotations

import enum
import typing

from ....building_blocks import Value
from .profile_facts import ContractNumber
from .story_words import Detail

#: The contract from which a released story needs its review: a story released under an older one, or without the
#: stamp, is held to the contract it was released under and passes as it is.
REVIEW_CONTRACT = ContractNumber(40)


class ReviewStanding(enum.Enum):
    """How a review stands against the story now: made on its digest by readers that ran, made on it with a reader
    that could not run (failed twice, or no fresh context to start), or made on an earlier text."""

    READ = "read"
    NOT_RUN = "not run"
    STALE = "stale"


class StoryRisk(enum.Enum):
    """Where the critic placed the story: one right solution with its context in the sources, several by taste or
    knowledge the sources lack — or not placed (no review, or none that says)."""

    SWEET_SPOT = "sweet-spot"
    DANGER_ZONE = "danger-zone"
    UNPLACED = ""


class StoryReview(Value):
    """What the review record says about the story as it stands now."""

    standing: ReviewStanding
    #: each row neither corrected nor answered — an `open` row, or a `source-decides` row whose cited source does not
    #: hold — as `<n>: <why>`
    open_rows: typing.Tuple[Detail, ...]


class ReviewFacts(Value):
    """The release a story was given and its review record — `review` None where the story has no `review.md`."""

    approved_under: typing.Optional[ContractNumber]
    review: typing.Optional[StoryReview]
    #: the story's digest now — what a review made on it names
    digest: Detail

    def needs_review(self) -> bool:
        """A story released under the contract that brings the review is held to it; one released before, or without
        the stamp, is not."""
        return self.approved_under is not None and self.approved_under.value >= REVIEW_CONTRACT.value
