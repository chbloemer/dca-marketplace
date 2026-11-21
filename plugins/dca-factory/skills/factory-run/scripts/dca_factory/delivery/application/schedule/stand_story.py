"""Where one story stands: its facts read through the port, decided by the domain."""

from __future__ import annotations

from ...domain.model.story_state import Standing
from ...domain.service.story_standing import StoryStanding
from ..shared.story_facts import StoryFacts
from ..delivery.pipeline_rules import decides
from ..shared.pipeline_workflow import workflow


@decides(
    "RUN-STANDING-1",
    "RUN-STANDING-2",
)
def stand_story(facts: StoryFacts) -> Standing:
    """The story's standing: from the story and its marks where it does not run, else from its run as well."""
    story = facts.story()
    return StoryStanding.before_run(story, facts.story_marks()) or StoryStanding(workflow()).in_run(
        story, facts.run(story), facts.records(story))
