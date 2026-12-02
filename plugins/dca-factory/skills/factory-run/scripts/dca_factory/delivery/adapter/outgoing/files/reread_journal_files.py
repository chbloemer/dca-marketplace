"""The re-reads the runner asked, as lines of the story's journal: `reread plan digest=<d> request=<id>`."""

from __future__ import annotations

import typing

from ....application.shared.reread_journal import RereadJournal
from ....domain.model.story import StoryId
from ....domain.model.story_words import Detail
from .journal_files import journal_append, journal_events

#: The journal line's kind.
REREAD_KIND = "reread"


class RereadJournalFiles(RereadJournal):
    """The story journals under the run folder <runs>."""

    def __init__(self, runs: str) -> None:
        self._runs = runs

    def asked(self, story: StoryId) -> typing.Tuple[typing.Tuple[Detail, str], ...]:
        return tuple((Detail(e["fields"].get("digest", "")), e["fields"].get("request", ""))
                     for e in journal_events(self._runs, story.value) if e["kind"] == REREAD_KIND)

    def record(self, story: StoryId, digest: Detail, request: str) -> None:
        journal_append(self._runs, story.value, REREAD_KIND, "plan", f"digest={digest.value}", f"request={request}")
