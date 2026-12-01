"""A stage's brief: what it is told for one story, decided over the workflow and the rules."""

import types
import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.delivery.application.delivery import pass_actions, process_checks, stage_checks  # noqa: F401
from dca_factory.delivery.application.delivery.check_stage import judging
from dca_factory.delivery.application.delivery.pipeline_rules import RULES
from dca_factory.delivery.application.shared.pipeline_workflow import workflow
from dca_factory.delivery.adapter.incoming.cli.brief_view import brief_model, markdown
from dca_factory.delivery.domain.model.jump import RuleId
from dca_factory.delivery.domain.model.stack_profile import SkillName
from dca_factory.delivery.application.delivery.show_brief import ShowBriefQuery, ShowBriefUseCase
from dca_factory.delivery.application.profile.profile_rules import stack_profile
from dca_factory.delivery.domain.model.stage import StageName, StoryKind, Trait
from dca_factory.delivery.domain.model.story import StoryId
from dca_factory.delivery.domain.model.workflow_rule import RulePart, RuleText, WorkflowRule, Written
from dca_factory.delivery.domain.model.brief_facts import BriefFacts
from dca_factory.delivery.domain.model.story_words import Place
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.delivery.domain.service.stage_brief import Carrier, CarrierRole, MARKER, StageBrief, written



#: A told rule of every stage that no frame places, the rest of it written elsewhere.
UNPLACED = WorkflowRule.restore(RuleId("STAGE-FILES-99"), RulePart.TOLD, RuleText(""), RuleText("a reason"),
                                told=RuleText("A rule no frame places."), section=RuleText("Somewhere"),
                                see=Written("factory-run/reference/file-contracts.md"))


def brief(stage, kind=StoryKind.STORY, carriers=(), more=()):
    return StageBrief(workflow()).of(StageName(stage), kind, list(RULES.values()) + list(more),
                                     [RuleId(r) for r in judging(stage, kind)], carriers)


class StageBriefTest(unittest.TestCase):

    def test_a_stage_is_told_what_every_stage_is_told_first_then_its_own(self):
        told = [t.rule.value for t in brief("build").told]
        own = [r for r in told if r.startswith("STAGE-BUILD-")]
        self.assertTrue(told[0].startswith("STAGE-COMMON-"), told[:3])
        self.assertLess(told.index("STAGE-COMMON-1"), told.index(own[0]))
        # a told rule of every stage no frame places closes what every stage is told
        placed = [t.rule.value for t in brief("build", more=(UNPLACED,)).told]
        self.assertLess(placed.index("STAGE-FILES-99"), placed.index(own[0]))
        self.assertGreater(placed.index("STAGE-FILES-99"), max(placed.index(r) for r in placed
                                                              if r.startswith("STAGE-COMMON-")))
        self.assertEqual(own[:3], ["STAGE-BUILD-1", "STAGE-BUILD-1A", "STAGE-BUILD-2"])
        self.assertFalse([r for r in told if r.startswith(("STAGE-PLAN-", "STAGE-TEST-"))])

    def test_a_kind_hears_its_own_mode_and_no_other(self):
        story = {t.rule.value for t in brief("plan").told}
        task = {t.rule.value for t in brief("plan", StoryKind.TASK).told}
        moded = {r.id.value for r in RULES.values() if r.kinds and StageName("plan") in r.stages}
        self.assertTrue(moded)
        self.assertFalse(story & {r for r in moded if StoryKind.TASK in RULES[r].kinds})
        self.assertTrue(task & {r for r in moded if StoryKind.TASK in RULES[r].kinds})

    def test_the_gate_rules_it_is_measured_by_are_its_stages_checks_for_its_kind(self):
        build = [m.rule.value for m in brief("build").measured]
        self.assertIn("GATE-RED-PROOF", build)
        self.assertNotIn("GATE-HAPPY-PATH", build)
        self.assertIn("GATE-HAPPY-PATH", [m.rule.value for m in brief("plan").measured])
        self.assertEqual((), brief("judge").measured)       # the judge has no gate of its own

    def test_what_every_gate_holds_is_named_by_its_id_and_not_described_per_stage(self):
        everywhere = frozenset({RuleId("GATE-STORY"), RuleId("GATE-CONTRACT")})
        plan = StageBrief(workflow()).of(StageName("plan"), StoryKind.STORY, list(RULES.values()),
                                         [RuleId(r) for r in judging("plan", StoryKind.STORY)], (), everywhere)
        self.assertNotIn("GATE-STORY", [m.rule.value for m in plan.measured])
        self.assertEqual(("GATE-STORY", "GATE-CONTRACT"), tuple(r.value for r in plan.held_everywhere))
        text = written(plan, plan.said).value
        self.assertIn("what every gate holds a story to: `GATE-STORY`, `GATE-CONTRACT` (`--contract plan`", text)
        self.assertIn("`GATE-HAPPY-PATH` — when:", text)

    def test_a_rule_told_to_a_process_beside_the_stages_reaches_no_stage(self):
        told_to_reviewers = [r.id for r in RULES.values() if r.part is RulePart.TOLD and r.processes and not r.stages]
        self.assertTrue(told_to_reviewers)
        for stage in ("plan", "test", "build", "tidy", "judge", "document", "integrate"):
            told = [t.rule for t in brief(stage).told]
            self.assertFalse(set(told_to_reviewers) & set(told), stage)

    def test_a_stage_the_kind_does_not_run_or_the_workflow_lacks_has_no_brief(self):
        with self.assertRaises(ValueError):
            brief("build", StoryKind.JOURNEY)
        with self.assertRaises(ValueError):
            brief("nowhere")

    def test_the_same_story_and_stage_give_the_same_brief_and_its_words_as_written(self):
        carriers = (Carrier(CarrierRole.CRAFT, SkillName("dca-modelling")),)
        first, second = brief("test", carriers=carriers), brief("test", carriers=carriers)
        self.assertEqual(first, second)
        text = markdown(first)
        self.assertEqual(text, markdown(second))
        self.assertIn("- craft: the `dca-modelling` skill", text)
        self.assertIn(RULES["STAGE-COMMON-1"].told.value, text)
        self.assertIn("## The build file", markdown(brief("build")))      # the frame around the rules
        self.assertNotIn("## Task mode", markdown(brief("plan")))         # a section whose rules all hold for another kind
        self.assertIn("## Task mode", markdown(brief("plan", StoryKind.TASK)))
        self.assertEqual(brief_model(first)["told"][0]["rule"], first.told[0].rule.value)

    def test_what_every_stage_is_told_is_the_same_for_each_stage_and_apart_from_its_own(self):
        plan, build = brief("plan", more=(UNPLACED,)), brief("build", more=(UNPLACED,))
        self.assertEqual(plan.common, build.common)
        self.assertIn(RULES["STAGE-COMMON-1"].told.value, plan.common.value)
        self.assertIn(UNPLACED.told.value, plan.common.value)
        self.assertIn("(The rest of it: `factory-run/reference/file-contracts.md`.)", plan.common.value)
        self.assertNotIn(RULES["STAGE-COMMON-1"].told.value, build.own.value)
        self.assertIn("## The build file", build.own.value)
        self.assertEqual(f"{build.common.value}\n\n{build.own.value}", build.said.value)
        # the text a stage reads without what every stage is told points to where that stands
        alone = written(build, build.own, Place("brief/every-stage.md")).value
        self.assertIn("`brief/every-stage.md`", alone)
        self.assertNotIn(RULES["STAGE-COMMON-1"].told.value, alone)



class Stories:
    def get(self, _story):
        return types.SimpleNamespace(kind=StoryKind.STORY)


class Profile:
    def __init__(self, pairs):
        self.pairs = pairs

    def profile(self):
        return self.pairs


class RuleSetCarrierTest(unittest.TestCase):
    """The rule sets of a story's review are the carriers the stages that write the change load (`writes` — plan, test,
    build, tidy) that declare rule ids: one source, so what is checked is by construction what was loaded. Each stage
    loads only its own carriers — no list adds every rule set to every stage —, and a skill of a stage that writes no
    code (product discovery) is no rule set."""

    PAIRS = {"carrier.plan": "dca-modelling", "carrier.test": "testing, e2e-testing",
             "carrier.build": "dca-core:dca-modelling, review-ddd, dca-craft:clean-code, team-conventions",
             "carrier.tidy": "clean-code", "carrier.discover": "product-discovery",
             "carrier.glossary": "ubiquitous-language", "knowledge": "dca-knowledge"}
    #: The skills installed in the project that declare rule ids.
    DECLARING = {SkillName(n) for n in ("testing", "e2e-testing", "review-ddd", "clean-code", "team-conventions",
                                         "product-discovery", "ubiquitous-language", "adr")}

    def carriers(self, stage, pairs=None):
        said = ShowBriefUseCase(Stories(), Profile(self.PAIRS if pairs is None else pairs)).execute(
            ShowBriefQuery(StoryId("S-1"), StageName(stage)))
        return [(c.role, c.skill.value) for c in said.carriers]

    def test_the_stages_that_write_the_change_are_plan_test_build_and_tidy(self):
        self.assertEqual(["plan", "test", "build", "tidy"],
                         [s.name.value for s in workflow().stages if Trait.WRITES in s.traits])

    def test_each_writing_stage_loads_only_its_own_carriers(self):
        self.assertEqual([(CarrierRole.CRAFT, "dca-modelling"), (CarrierRole.KNOWLEDGE, "dca-knowledge")],
                         self.carriers("plan"))
        self.assertEqual([(CarrierRole.CRAFT, "testing"), (CarrierRole.CRAFT, "e2e-testing"),
                          (CarrierRole.KNOWLEDGE, "dca-knowledge")], self.carriers("test"))
        self.assertEqual([(CarrierRole.CRAFT, "dca-core:dca-modelling"), (CarrierRole.CRAFT, "review-ddd"),
                          (CarrierRole.CRAFT, "dca-craft:clean-code"), (CarrierRole.CRAFT, "team-conventions"),
                          (CarrierRole.KNOWLEDGE, "dca-knowledge")], self.carriers("build"))
        self.assertEqual([(CarrierRole.CRAFT, "clean-code"), (CarrierRole.KNOWLEDGE, "dca-knowledge")],
                         self.carriers("tidy"))

    def test_the_review_checks_against_the_union_of_the_writing_carriers_that_declare_rule_ids(self):
        sets = [s.value for s in stack_profile(self.PAIRS).rule_sets(workflow().stages, self.DECLARING)]
        self.assertEqual(["testing", "e2e-testing", "review-ddd", "clean-code", "team-conventions"], sets)
        loaded = {skill.rsplit(":", 1)[-1] for stage in ("plan", "test", "build", "tidy")
                  for _role, skill in self.carriers(stage)}
        self.assertEqual(set(sets), {s.value for s in self.DECLARING} & loaded)
        # product discovery and the glossary carry rule ids, but their stages write no code; adr is carried by none
        for skill in ("product-discovery", "ubiquitous-language", "adr", "dca-modelling", "dca-knowledge"):
            self.assertNotIn(skill, sets)

    def test_the_guard_and_the_frontend_craft_of_a_production_stage_are_written_carriers(self):
        pairs = {"carrier.guard": "house-invariants", "carrier.frontend": "frontend"}
        self.assertEqual(["house-invariants", "frontend"],
                         [s.value for s in stack_profile(pairs).rule_sets(
                             workflow().stages, {SkillName("house-invariants"), SkillName("frontend")})])
        self.assertEqual([(CarrierRole.GUARD, "house-invariants"), (CarrierRole.FRONTEND, "frontend")],
                         self.carriers("build", pairs))
        self.assertEqual([], self.carriers("test", pairs))

    def test_a_skill_named_twice_is_loaded_once(self):
        pairs = {"carrier.build": "clean-code, dca-craft:clean-code", "carrier.frontend": "clean-code"}
        self.assertEqual([(CarrierRole.CRAFT, "clean-code")], self.carriers("build", pairs))


class BriefedTest(unittest.TestCase):
    """GATE-BRIEF: which hand-overs the gate after a stage holds to their brief, and what it says of one."""

    def test_a_gate_after_its_stage_holds_its_hand_over_and_those_no_gate_after_them_checks(self):
        def at(stage, kind=StoryKind.STORY):
            return [s.name.value for s in workflow().briefed_at(StageName(stage), kind)]
        self.assertEqual(["plan", "test"], at("test"))
        self.assertEqual(["build"], at("build"))
        self.assertEqual(["judge", "document"], at("document"))
        self.assertEqual(["plan", "build"], at("build", StoryKind.TASK))     # a task has no test stage
        self.assertEqual([], at("plan"))                                     # its gate runs before it
        self.assertEqual([], at("judge"))

    def test_a_hand_over_that_names_another_brief_or_none_is_refused(self):
        def said(given, named):
            facts = BriefFacts(Place("runs/S/build.md"), Detail(given) if given else None,
                               Detail(named) if named else None)
            return [(f.state.value, f.said.value) for f in facts.findings()]
        self.assertEqual([], said(None, None))                      # a stage run by hand was given none
        self.assertEqual("fail", said("abc", None)[0][0])
        self.assertIn("`brief: abc`", said("abc", None)[0][1])
        self.assertEqual("fail", said("abc", "def")[0][0])
        self.assertEqual("pass", said("abc", "abc")[0][0])


class FrameTest(unittest.TestCase):
    """The frames place the told rules: every marker names a rule file, and every told rule stands where a frame places
    it — or, placed by none, says where the rest of it stands."""

    def test_every_marker_names_a_told_rule_and_every_told_rule_is_placed(self):
        told = {r.id: r for r in RULES.values() if r.part is RulePart.TOLD and r.retired is None}
        frames = [s.frame for s in workflow().stages if s.frame is not None] + [workflow().every_stage]
        marked = [RuleId(m.group(1)) for frame in frames for line in frame.value.splitlines()
                  for m in [MARKER.match(line)] if m]
        self.assertEqual([], [r.value for r in marked if r not in told])
        self.assertEqual(len(marked), len(set(marked)))                     # each placed once
        self.assertEqual([], sorted(r.value for r in told if r not in marked and told[r].see is None))


if __name__ == "__main__":
    unittest.main()