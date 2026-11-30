"""The decision records, beside their stories and the project's own."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import Repository, UseCaseException
from ...domain.model.decision_record import DecisionRecord, RecordId
from ...domain.model.story import StoryId


@dataclasses.dataclass(frozen=True)
class DecisionFile:
    """One decision record file as it is read, by name — the one shape every reader of the records takes
    (`records_of`, `decision_files`, `acceptance_records`). It is no tuple: a record is read by its fields' names,
    never by where they stand (WP-243 #34). `id` is the record's id (the file name's for one that cannot be read),
    `error` the reason it cannot be read, None otherwise; `front`, `body` and `answer` are empty then."""
    id: str
    path: str
    front: typing.Dict[str, typing.Any]
    body: str
    state: str
    answer: typing.Mapping[str, str]
    error: typing.Optional[Exception] = None

    def field(self, key: str) -> str:
        """One front-matter field, stripped — empty where the record has none."""
        return str(self.front.get(key, "") or "").strip()


class RecordNotFound(UseCaseException):
    """No decision record by this id, or one that cannot be read — the message says which."""


class DecisionRecordRepository(Repository[DecisionRecord, RecordId], typing.Protocol):
    """The decision records: beside each story, and the project's own without a story."""

    def get(self, record_id: RecordId) -> DecisionRecord:
        """The record with this id; RecordNotFound otherwise."""
        ...

    def open_acceptance_of(self, story: StoryId) -> typing.Optional[DecisionRecord]:
        """The story's newest acceptance that is open or a draft, or None."""
        ...

    def open_records_of(self, story: StoryId) -> typing.Sequence[DecisionRecord]:
        """Every record of the story that is open or a draft."""
        ...

    def next_acceptance_id(self, story: StoryId) -> RecordId:
        """The id the story's next acceptance takes; RecordNotFound where its records cannot be read."""
        ...
