"""The stack profile as delivery reads it (`StackProfile`) and the questions it answers (`AskProfileUseCase`)."""

import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.application.profile.ask_profile import AskProfileQuery, AskProfileUseCase, Question
from dca_factory.delivery.application.profile.profile_rules import stack_profile
from dca_factory.delivery.application.shared.pipeline_workflow import workflow
from dca_factory.delivery.domain.model.stack_profile import Perspective, ProfileValue, SkillName, ToolName, Unit
from dca_factory.delivery.domain.model.stage import StageName

PROFILE = {
    "compile": "./gradlew testClasses", "test": "./gradlew test --rerun", "test.integration": "./gradlew it",
    "format": "{{format}}", "architecture": "make arch",
    "model.claude": "claude-opus-5-5", "model.claude.tidy": "haiku extra words",
    "carrier.build": "dca-core:dca-modelling, dca-craft:review-ddd, clean-code, team-conventions",
    "knowledge": "dca-knowledge", "carrier.discover": "product-discovery",
}
#: The skills installed in the project that declare rule ids.
DECLARING = frozenset(("review-ddd", "clean-code", "team-conventions", "product-discovery", "adr"))


class Profiles:
    def profile(self):
        return PROFILE


class RuleSkills:
    def declaring(self):
        return DECLARING


class StackProfileTest(unittest.TestCase):

    def setUp(self):
        self.profile = stack_profile(PROFILE)

    def test_a_unit_takes_its_own_tool_and_effort_then_its_heads_then_the_profiles(self):
        profile = stack_profile({"tool": "claude", "tool.review": "codex x", "tool.request.wish": "opencode",
                                 "effort.codex": "low", "effort.codex.review": "high"})
        self.assertEqual(profile.tool_for(Unit("request:wish")), ToolName("opencode"))
        self.assertEqual(profile.tool_for(Unit("review")), ToolName("codex"))
        self.assertEqual(profile.tool_for(Unit("build")), ToolName("claude"))
        self.assertEqual(stack_profile({}).tool_for(Unit("build")), ToolName(""))
        self.assertEqual(profile.effort_for(ToolName("codex"), Unit("review")), ProfileValue("high"))
        self.assertEqual(profile.effort_for(ToolName("codex"), Unit("build")), ProfileValue("low"))
        self.assertEqual(profile.effort_for(ToolName("claude"), Unit("build")), ProfileValue(""))

    def test_a_tool_takes_its_stage_model_else_its_own_and_never_another_tools(self):
        self.assertEqual("haiku", self.profile.model_for(ToolName("claude"), StageName("tidy")).value)
        self.assertEqual("claude-opus-5-5", self.profile.model_for(ToolName("claude"), StageName("build")).value)
        self.assertEqual("", self.profile.model_for(ToolName("codex"), StageName("build")).value)

    def test_the_command_heads_are_the_declared_programs_once_each_without_a_placeholder(self):
        self.assertEqual(["./gradlew", "make"], [h.value for h in self.profile.command_heads()])

    def test_the_rule_sets_are_the_writing_stages_carriers_with_rule_ids_without_their_plugin(self):
        declaring = {SkillName(n) for n in DECLARING}
        self.assertEqual(("review-ddd", "clean-code", "team-conventions"),
                         tuple(s.value for s in self.profile.rule_sets(workflow().stages, declaring)))
        self.assertEqual((), stack_profile({}).rule_sets(workflow().stages, declaring))

    def test_the_perspectives_are_the_built_ins_with_their_rule_sets_then_every_other_rule_set(self):
        sets = self.profile.rule_sets(workflow().stages, {SkillName(n) for n in DECLARING})
        self.assertEqual((Perspective(SkillName("ddd"), SkillName("review-ddd")),
                          Perspective(SkillName("hexagonal"), SkillName("")),
                          Perspective(SkillName("clean-code"), SkillName("clean-code")),
                          Perspective(SkillName("team-conventions"), SkillName("team-conventions"))),
                         self.profile.perspectives(sets))

    def test_the_carriers_are_the_named_skills_without_their_plugin_and_the_review_beside_a_writing_stages(self):
        self.assertEqual(["clean-code", "dca-knowledge", "dca-modelling", "product-discovery", "review", "review-ddd",
                          "team-conventions"], [s.value for s in self.profile.carriers(workflow().stages)])
        self.assertEqual([], [s.value for s in stack_profile({"knowledge": ""}).carriers(workflow().stages)])
        self.assertEqual(["product-discovery"], [s.value for s in stack_profile(
            {"carrier.discover": "product-discovery"}).carriers(workflow().stages)])


class AskProfileTest(unittest.TestCase):

    def ask(self, question, **fields):
        return AskProfileUseCase(Profiles(), RuleSkills()).execute(AskProfileQuery(question, **fields))

    def test_each_question_is_answered_a_line_per_item(self):
        self.assertEqual(("make arch",), self.ask(Question.VALUE, key="architecture"))
        self.assertEqual(("",), self.ask(Question.VALUE, key="nothing"))
        self.assertEqual(("haiku",), self.ask(Question.MODEL, tool="claude", stage="tidy"))
        self.assertEqual(("./gradlew", "make"), self.ask(Question.COMMAND_HEADS))
        self.assertIn("carrier.build dca-core:dca-modelling", self.ask(Question.CARRIER_LINES))
        self.assertIn("carrier.build team-conventions", self.ask(Question.CARRIER_LINES))
        self.assertEqual("team-conventions\tteam-conventions", self.ask(Question.PERSPECTIVES)[-1])


if __name__ == "__main__":
    unittest.main()
