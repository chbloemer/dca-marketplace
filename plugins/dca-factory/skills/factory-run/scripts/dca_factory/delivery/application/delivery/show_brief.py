"""What a stage is told for one story — its brief, from the workflow, the rules and the stack profile."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import UseCase
from ...domain.model.jump import RuleId
from ...domain.model.stack_profile import SkillName
from ...domain.model.stage import StageName, StageText, StoryKind, Trait
from ...domain.model.workflow_rule import ProcessName, RuleGroup, RuleText
from ...domain.model.story import StoryId
from ...domain.service.stage_brief import Brief, Carrier, CarrierRole, StageBrief
from ....sharedkernel.application.profile_source import ProfileSource
from ..shared.story_repository import StoryRepository
from .check_stage import judging
from .pipeline_rules import RULES
from ..shared.pipeline_workflow import workflow
from ..profile.profile_rules import stack_profile


@dataclasses.dataclass(frozen=True)
class ShowBriefQuery:
    story: StoryId
    stage: StageName


class ShowBriefInputPort(UseCase[ShowBriefQuery, Brief], typing.Protocol):
    """The stage's brief for the story; StoryNotFound where no single story has the id, ValueError where the workflow
    has no such stage or the story's kind does not run it."""


class ShowBriefUseCase(ShowBriefInputPort):
    def __init__(self, stories: StoryRepository, profile: ProfileSource) -> None:
        self._stories = stories
        self._profile = profile

    def execute(self, query: ShowBriefQuery) -> Brief:
        kind = self._stories.get(query.story).kind
        groups = self._ablated()
        rules = [rule for rule in RULES.values() if not any(group.covers(rule) for group in groups)]
        return StageBrief(workflow()).of(query.stage, kind, rules,
                                          [RuleId(r) for r in judging(query.stage.value, kind)],
                                          self._carriers(query.stage), self._everywhere(kind))

    @staticmethod
    def _everywhere(kind: StoryKind) -> typing.FrozenSet[RuleId]:
        """The gate rules every gated stage of <kind> holds a story to — named in a brief by their ids alone."""
        held = [set(judging(stage.name.value, kind)) for stage in workflow().stages
                if kind in stage.kinds and Trait.GATED in stage.traits and Trait.IN_ORDER in stage.traits]
        return frozenset(RuleId(r) for r in set.intersection(*held)) if held else frozenset()

    def _ablated(self) -> typing.List[RuleGroup]:
        """The told-rule groups the profile's `ablate:` leaves out of every brief — `<stage>:<section>`, `every:<section>`
        for what every stage is told, separated by commas: a bench's switch, to see whether a model still needs them."""
        found = []
        for entry in str(self._profile.profile().get("ablate") or "").split(","):
            stage, _, section = entry.strip().partition(":")
            if stage and section:
                found.append(RuleGroup(None if stage.strip() == "every" else StageName(stage.strip()),
                                       RuleText(section.strip())))
        return found

    def _carriers(self, stage: StageName) -> typing.List[Carrier]:
        """The skills the profile names for the stage: its craft, the guard and the frontend craft where it writes
        production code, every rule set of the project where it decides or writes the change — the ones the review
        checks it against —, the method's knowledge. Each skill once, under the first role that names it."""
        profile = self._profile.profile()
        row = workflow().stage(stage)
        wanted = [(CarrierRole.CRAFT, f"carrier.{stage.value}")]
        if row is not None and Trait.GUARDED in row.traits:
            wanted.append((CarrierRole.GUARD, "carrier.guard"))
            wanted.append((CarrierRole.FRONTEND, "carrier.frontend"))
        found: typing.List[Carrier] = []
        for role, key in wanted:
            words = (profile.get(key) or "").split()
            if words:
                found.append(Carrier(role, SkillName(words[0])))
        if row is not None and Trait.RULED in row.traits:
            found += [Carrier(CarrierRole.RULES, SkillName(word.value))
                      for word in stack_profile(profile).rule_set_words()]
        words = (profile.get("knowledge") or "").split()
        if words:
            found.append(Carrier(CarrierRole.KNOWLEDGE, SkillName(words[0])))
        return [carrier for i, carrier in enumerate(found)
                if bare(carrier) not in [bare(earlier) for earlier in found[:i]]]


class ShowEveryStageInputPort(UseCase[None, StageText], typing.Protocol):
    """What every stage is told, for a session that works no stage."""


class ShowEveryStageUseCase(ShowEveryStageInputPort):
    def execute(self, query: None = None) -> StageText:
        return StageBrief(workflow()).every_stage(list(RULES.values()))


class ShowProcessBriefInputPort(UseCase[ProcessName, StageText], typing.Protocol):
    """What a process beside the stages is told — the reviewers."""


class ShowProcessBriefUseCase(ShowProcessBriefInputPort):
    def execute(self, query: ProcessName) -> StageText:
        return StageBrief(workflow()).told_to(query, list(RULES.values()))


def bare(carrier: Carrier) -> str:
    """The skill a carrier names, without a `plugin:` prefix — one skill named twice is loaded once."""
    return carrier.skill.value.rsplit(":", 1)[-1]

