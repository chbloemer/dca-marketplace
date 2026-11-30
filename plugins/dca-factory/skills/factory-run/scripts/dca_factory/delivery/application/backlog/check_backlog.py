"""Check the backlog: the plan gate's backlog checks over every story that is not done, writing nothing."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import UseCase
from ...domain.gateway.stage_evidence import StageEvidence
from ...domain.model.story import Story, StoryId
from ...domain.model.verdict import CheckName, Finding, Findings, FindingState, Said
from ...domain.service.backlog_checks import BacklogChecks
from ...domain.service.story_checks import StoryChecks
from ..shared.backlog_entries import BacklogEntries
from ..shared.story_spec import StorySpec

STORY = CheckName("story")
#: A criterion whose key already holds in the spec with another text, or under another feature: the plan gate's
#: `spec-delta` check, said when the story is written.
SPEC_KEY = CheckName("spec-delta")


@dataclasses.dataclass(frozen=True)
class CheckBacklogCommand:
    """Every story that is not done, or the one `only` names by its id or its folder."""

    only: typing.Optional[StoryId]


@dataclasses.dataclass(frozen=True)
class StoryVerdict:
    """What the checks found for one story, under its label."""

    label: StoryId
    findings: Findings

    @property
    def refused(self) -> bool:
        return any(f.state is FindingState.FAIL for f in self.findings)


@dataclasses.dataclass(frozen=True)
class BacklogChecked:
    """Each story checked, the ones refused for an id another story carries first."""

    verdicts: typing.Tuple[StoryVerdict, ...]
    checked: int

    @property
    def refused(self) -> typing.Tuple[StoryId, ...]:
        return tuple(v.label for v in self.verdicts if v.refused)


class CheckBacklogInputPort(UseCase[CheckBacklogCommand, BacklogChecked], typing.Protocol):
    """Check the backlog."""


class CheckBacklogUseCase(CheckBacklogInputPort):
    """The same checks the plan gate holds a story to on these points — front matter, the epic's completeness, the
    criteria, the status, the context on the map — so a story that passes here passes there. A draft is named, not
    refused. Nothing is written: the plan gate's marks belong to the run that plans the story."""

    def __init__(self, entries: BacklogEntries, evidence: StageEvidence, spec: StorySpec) -> None:
        self._entries = entries
        self._evidence = evidence
        self._spec = spec

    def execute(self, command: CheckBacklogCommand) -> BacklogChecked:
        twice = self._entries.twice()
        verdicts = [StoryVerdict(story_id, (STORY.fail(Said(
            f"id {story_id.value!r} is not unique: {' and '.join(p.value for p in places)}; an id names one story in "
            f"the whole project, give one of them another")),)) for story_id, places in sorted(
                twice.items(), key=lambda item: item[0].value)]
        checked = 0
        contract = self._evidence.gate().reads(self._evidence.declared_contract())
        graph = self._evidence.dependency_graph()
        for entry in self._entries.entries():
            if command.only is not None and command.only not in (entry.label, entry.folder):
                continue
            if StoryId(entry.label.value.lower()) in twice:
                continue                                # refused above, once for both
            if entry.status is not None and (entry.status.value == "superseded" or entry.delivered):
                continue
            found: typing.List[Finding] = list(entry.status.release_findings(entry.place)) \
                if entry.status is not None else []
            if entry.story is None:
                found.append(STORY.fail(Said(entry.unreadable.value if entry.unreadable else "")))
            else:
                story = entry.story
                found.extend(StoryChecks.context(story, self._evidence))
                if story.content.context.value:
                    found.extend(BacklogChecks.context_map(story, self._evidence))
                found.extend(BacklogChecks.epic(story, self._evidence))
                found.extend(BacklogChecks.cycle(story, graph))
                found.extend(BacklogChecks.outcome(story, contract, self._evidence))
                found.extend(StoryChecks.happy_path(story, contract, self._evidence))
                found.extend(self._held_keys(story))
                found.extend(BacklogChecks.words(story, self._evidence))
                found.extend(BacklogChecks.review(story, self._evidence))
                if entry.status is not None and entry.status.value == "draft":
                    found.extend(BacklogChecks.draft_review(story, self._evidence))
            checked += 1
            verdicts.append(StoryVerdict(entry.label, tuple(found)))
        return BacklogChecked(tuple(verdicts), checked)

    def _held_keys(self, story: Story) -> typing.List[Finding]:
        """A criterion key that already holds in the spec with another text, or under another feature, is a change of
        what holds: the plan would read it so and the story would replace what holds. Said when it is written, not when
        it is planned — unless the story's `## Changed expectations` or an answered decision backs the change."""
        keys = self._spec.changing(story.id).keys
        if not keys or self._evidence.spec_backing(story) is not None:
            return []
        return [SPEC_KEY.fail(Said(
            f"{', '.join(keys)} already {'holds' if len(keys) == 1 else 'hold'} in the spec with another text or under "
            "another feature; give the story's criterion a key of its own, or say under `## Changed expectations` what "
            "changes"))]

