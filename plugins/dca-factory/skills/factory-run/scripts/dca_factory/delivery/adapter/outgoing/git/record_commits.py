"""The records beside a story committed on the main line in the step that wrote them (`RecordCommits`)."""

from __future__ import annotations

import os

from ....application.shared.backlog_changes import Committed
from ....application.shared.record_commits import RecordCommits
from ....domain.model.decision_record import RecordId
from ....domain.model.story import StoryId
from ..files.decision_record_files import decisions_store
from ..files.story_layout import find_story
from .main_line import commit_on_main_line, take_back


class MainLineRecordCommits(RecordCommits):
    """The stories under <epics>; a record `<story>-<n>` is `<n>.md` in the story's decision folder."""

    def __init__(self, epics: str) -> None:
        self._epics = epics

    def keep(self, story: StoryId, record: RecordId) -> Committed:
        where = find_story(self._epics, story.value)
        store = decisions_store(where)
        name = record.value[len(story.value) + 1:] if record.value.startswith(story.value + "-") else record.value
        path = os.path.join(store, name + ".md")
        kept = commit_on_main_line(os.path.dirname(where), [where, store],
                                   f"chore({story.value}): record {record.value}\n\nStory: {story.value}\n")
        if kept.refusal:
            take_back([path])
        return kept
