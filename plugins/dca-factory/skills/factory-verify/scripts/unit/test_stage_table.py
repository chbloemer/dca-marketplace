"""WP-243 #16, #27, #28, #36: the stage files are the one stage table — the route per kind, the artefacts, the gate,
where each refusal class goes, and the shell. Everything stage-facing is written from it or agrees with it: no artefact
name beside it, no refusal class without exactly one route, no command offered that the tool refuses and none allowed
that nothing offers, no stage named for a kind that does not run it."""

import glob
import json
import os
import re
import types
import unittest

from support import project
from dca_factory.delivery.adapter.outgoing.process import runner_process as runner
from dca_factory.delivery.adapter.outgoing.tools.agents import TOOL, permission_block, tool_command
from dca_factory.delivery.adapter.outgoing.tools.tool_choice import ToolChoice
from dca_factory.delivery.application.delivery.pipeline_rules import RULES, off_route
from dca_factory.delivery.application.shared.pipeline_workflow import workflow
from dca_factory.delivery.domain.model.jump import RuleId, Target
from dca_factory.delivery.domain.model.reach import Network, Reach, ShellHead
from dca_factory.delivery.domain.model.stage import (Elsewhere, HandOver, RefusalClass, Role, Stage, StageName,
                                                     StageText, StoryKind, Taken)
from dca_factory.delivery.domain.model.workflow import (DELIVERY, InconsistentWorkflow, Meaning, Routed, Routing,
                                                        Workflow)
from dca_factory.delivery.domain.model.workflow_rule import Outcome, OutcomeState, RulePart, RuleText, WorkflowRule
from dca_factory.delivery.domain.service.stage_brief import StageBrief, written
from dca_factory.infrastructure.runner import RunnerCases

SKILLS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
PLUGIN = os.path.dirname(SKILLS)

#: What a stage reads or the factory writes into what it reads: the pipeline's code and workflow, and every factory
#: skill a stage or a session works by — the verify suite, which names wrong forms on purpose, stays out.
STAGE_FACING = ([p for p in glob.glob(os.path.join(SKILLS, "factory-run", "**", "*"), recursive=True)
                 if p.endswith((".md", ".py", ".tmpl", ".sh")) and not p.endswith("fonts.py")]
                + [p for p in glob.glob(os.path.join(SKILLS, "factory-*", "**", "*.md"), recursive=True)
                   if os.sep + "factory-verify" + os.sep not in p and os.sep + "factory-run" + os.sep not in p]
                + glob.glob(os.path.join(PLUGIN, "docs", "**", "*.md"), recursive=True))
PROSE = [p for p in STAGE_FACING if p.endswith((".md", ".tmpl"))]

#: Programs a backticked span starts with when it is a command to run — what the shell checks.
PROGRAMS = {"git", "python3", "python", "bash", "sh", "mkdir", "rm", "cp", "mv", "sed", "find", "xargs", "cat", "ls",
            "grep", "cd", "head", "tail", "wc", "sort", "diff", "pwd", "echo", "printf", "touch", "chmod", "date"}
NEGATED = re.compile(r"\b(no|never|not|nor|refused|without|instead)\b", re.I)


def text_of(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def routing(**changes):
    """The real workflow's routing with <changes>."""
    found = workflow().routing
    return Routing(changes.get("shell", found.shell), changes.get("elsewhere", found.elsewhere),
                   changes.get("meanings", found.meanings))


def rebuilt(stages, routed):
    return Workflow(DELIVERY, stages, every_stage=workflow().every_stage, routing=routed)


class TheTableHoldsEveryStageFact(unittest.TestCase):

    def test_no_artefact_name_outside_the_table(self):
        hand_overs = {s.hand_over.value for s in workflow().stages if s.hand_over}
        stems = {name[:-3] for name in hand_overs}
        stages = {s.name.value for s in workflow().stages}
        roles = {r.value for r in Role}
        # a stage's own file (`stages/<name>.md`) and its brief (`brief/<stage>.md`) are named after the stage on purpose
        named = re.compile(r"(?<![\w/.-])([a-z][a-z-]*)\.md\b")
        found = []
        for path in STAGE_FACING:
            for number, line in enumerate(text_of(path).splitlines(), 1):
                for match in named.finditer(line):
                    stem = match.group(1)
                    if f"{stem}.md" in hand_overs:
                        continue
                    near = {stem, stem.rstrip("s"), stem + "s"} & (stages | stems | roles)
                    if near:
                        found.append(f"{os.path.relpath(path, PLUGIN)}:{number} {stem}.md")
        self.assertEqual([], found, "an artefact name the stage table does not hold — its hand-over is "
                                    + ", ".join(sorted(hand_overs)))

    def test_a_gate_weighs_no_hand_over_before_the_stage_that_writes_it(self):
        plan = Stage(StageName("plan"), HandOver("plan.md"), sizes=(HandOver("build.md"),))
        build = Stage(StageName("build"), HandOver("build.md"))
        with self.assertRaisesRegex(InconsistentWorkflow, "the plan gate weighs build.md before the stage writing it"):
            Workflow(DELIVERY, [plan, build])
        Workflow(DELIVERY, [build, Stage(StageName("plan"), HandOver("plan.md"), sizes=(HandOver("build.md"),))])
        for stage in workflow().stages:
            for kind in stage.kinds:
                route = workflow().route(kind)
                written_by = {workflow().stage(s).hand_over for s in route[:route.index(stage.name) + 1]}
                self.assertTrue(set(stage.sizes) <= written_by, (stage.name.value, kind.value))

    def test_every_refusal_class_has_exactly_one_route_and_only_a_decision_reaches_a_person(self):
        for kind in StoryKind:
            for refusal in RefusalClass:
                ways = [s.name for s in workflow().stages if s.taking(refusal, kind)]
                ways += [workflow().elsewhere(refusal)] if workflow().elsewhere(refusal) else []
                self.assertEqual(1, len(ways), (kind.value, refusal.value, ways))
                self.assertIsNotNone(workflow().meaning(refusal))
        self.assertEqual({RefusalClass.DECISION}, {r for r in RefusalClass if workflow().elsewhere(r) is Elsewhere.PERSON})
        stages = list(workflow().stages)
        # a class without a route, a class with two, a stage taking a class for a kind it does not run: refused
        unrouted = [s if s.name.value != "test" else Stage(**{**s.__dict__, "takes": ()}) for s in stages]
        with self.assertRaisesRegex(InconsistentWorkflow, "test-defect has no route for a story"):
            rebuilt(unrouted, routing())
        with self.assertRaisesRegex(InconsistentWorkflow, "decision has 2 routes"):
            rebuilt(stages, routing(elsewhere=(Routed(RefusalClass.DECISION, Elsewhere.PERSON),
                                               Routed(RefusalClass.DECISION, Elsewhere.ROUND))))
        stray = [s if s.name.value != "test" else Stage(**{**s.__dict__, "takes": s.takes + (
            Taken(RefusalClass.DECISION, frozenset((StoryKind.TASK,))),)}) for s in stages]
        with self.assertRaisesRegex(InconsistentWorkflow, "takes decision for a task it does not run for"):
            rebuilt(stray, routing())
        with self.assertRaisesRegex(InconsistentWorkflow, "weak-test says nothing of what it means"):
            rebuilt(stages, routing(meanings=tuple(m for m in workflow().routing.meanings
                                                   if m.refusal is not RefusalClass.WEAK_TEST)))

    def test_the_brief_says_where_each_class_goes_from_the_table_for_the_kind(self):
        def brief(stage, kind):
            found = StageBrief(workflow()).of(StageName(stage), kind, list(RULES.values()), [], [])
            return written(found, found.said).value
        story_build, task_build = brief("build", StoryKind.STORY), brief("build", StoryKind.TASK)
        self.assertIn("`test-defect` — ", story_build)
        self.assertIn("→ the test stage", story_build)
        self.assertIn("→ this stage: settle it here", task_build)
        self.assertIn("→ a person", story_build)
        test = brief("test", StoryKind.STORY)
        self.assertIn("## A round sent here", test)
        self.assertIn("`weak-test` — ", test.split("## A round sent here", 1)[1])
        self.assertNotIn("## A round sent here", brief("plan", StoryKind.STORY))

    def test_a_rule_never_sends_a_kind_to_a_stage_it_does_not_run(self):
        self.assertEqual({}, {rule_id: off_route(rule) for rule_id, rule in RULES.items() if off_route(rule)})
        astray = WorkflowRule(RuleId("RUN-ASTRAY-1"), RulePart.DECISION, RuleText("w"), RuleText("y"),
                              [Outcome(OutcomeState.FAIL, RuleText("f"), (Target("test"),))],
                              stages=(StageName("build"),))
        self.assertEqual(["a task to test"], off_route(astray))
        routed = WorkflowRule(RuleId("RUN-ASTRAY-2"), RulePart.DECISION, RuleText("w"), RuleText("y"),
                              [Outcome(OutcomeState.FAIL, RuleText("f"), (Target("test-defect"),))],
                              stages=(StageName("build"),))
        self.assertEqual([], off_route(routed))
        # the class is resolved per kind by the table, never by the run
        jump = RULES["RUN-BACK-1"].jump(OutcomeState.FAIL)
        self.assertEqual(StageName("test"), workflow().jump(StoryKind.STORY, StageName("build"), jump).stage)
        self.assertEqual(StageName("build"), workflow().jump(StoryKind.TASK, StageName("build"), jump).stage)


class TheShellIsOneList(unittest.TestCase):
    """The tool's allow-list, the prompt's offer and the brief's are written from the same rows."""

    def setUp(self):
        self.tools = ToolChoice(lambda: {"commands": {"test": "./gradlew test"}}, "python3",
                                ".agents/factory/story-gate.py")

    def units(self):
        return [s.name.value for s in workflow().stages] + ["builder", "verifier", "review:ddd", ""]

    def test_the_prompt_offers_exactly_what_the_allow_list_allows(self):
        for reach in (Reach.stage(), Reach.request(Network.NONE)):
            self.tools.reach = reach
            for unit in self.units():
                offered = re.findall(r"`([^`]+)`", self.tools.offered(unit).split(". One plain command")[0])
                allowed = [entry[len("Bash("):-len(":*)")] for entry in self.tools.allowed_commands(unit).split(",")]
                self.assertEqual(allowed, offered, unit)

    def test_a_command_the_brief_offers_is_allowed_to_its_stage(self):
        refused = []
        for stage in workflow().stages:
            heads = self.tools.heads(stage.name.value)
            for kind in stage.kinds:
                brief = StageBrief(workflow()).of(stage.name, kind, list(RULES.values()), [], [])
                for sentence in re.split(r"(?<=[.;:!?])\s+|\n", written(brief, brief.said).value):
                    for span in re.findall(r"`([^`]+)`", sentence):
                        words = span.split()
                        if not words or words[0] not in PROGRAMS or NEGATED.search(sentence):
                            continue
                        if not any(span == head or span.startswith(head + " ") for head in heads):
                            refused.append(f"{stage.name.value}/{kind.value}: `{span}`")
                for head in workflow().shell((stage.name,)):
                    self.assertIn(f"`{head.value}`", written(brief, brief.said).value)
        self.assertEqual([], refused)

    def test_a_command_nothing_offers_is_refused_before_the_stage_tries_it(self):
        allowed = self.tools.allowed_commands("build")
        _env, argv = tool_command(TOOL["claude"], allowed=allowed)
        given = argv[argv.index("--allowed-tools") + 1]
        block = json.loads(permission_block(allowed, (), ()))["permission"]["bash"]
        self.assertEqual("deny", block["*"])                    # what the list does not name, OpenCode refuses
        for unoffered in ("mkdir", "rm", "sed", "python3 -", "xargs", "git show", "git commit"):
            self.assertNotIn(f"Bash({unoffered}:*)", given.split(","))
            self.assertNotIn(unoffered + "*", block)
        self.assertIn("Bash(git mv:*)", given.split(","))
        # the integrate stage offers the main line's side of a test, so it alone is allowed `git show`
        self.assertIn("Bash(git show:*)", self.tools.allowed_commands("integrate").split(","))

    def test_the_integrate_prompt_offers_only_what_integrate_is_allowed(self):
        with project() as p:
            p.story("S-1")
            options = types.SimpleNamespace(max_stages=0, story_budget=0, builder="shared", verifier="shared",
                                            parallel=0)
            run = runner.Run(options, p.root, ".dca-factory/runs", worker="unit:host:1", cases=RunnerCases())
            heads = run.tools.heads("integrate")
            prompt = run.integrate_prompt("S-1", "a.txt")
            for span in re.findall(r"`([^`]+)`", prompt):
                words = span.split()
                if words and words[0] in PROGRAMS:
                    self.assertTrue(any(span == h or span.startswith(h + " ") for h in heads), span)
            for stage in ("plan", "test", "build"):
                prompt = run.prompt_for(stage, "S-1", dry=True)
                self.assertIn(run.tools.offered(stage), prompt)


class StageFacingProseAgreesWithTheTable(unittest.TestCase):

    def test_prose_names_only_classes_and_stages_the_table_holds(self):
        classes = {r.value for r in RefusalClass}
        stages = {s.name.value for s in workflow().stages}
        near = stages | {r.value for r in Role} | {s.hand_over.value[:-3] for s in workflow().stages if s.hand_over}
        found = []
        for path in PROSE:
            for number, line in enumerate(text_of(path).splitlines(), 1):
                where = f"{os.path.relpath(path, PLUGIN)}:{number}"
                # the hand-over's line, as a span or a line of its own: `back: <class>`
                for named in re.findall(r"`back:\s*([a-z][a-z-]*)`|^\s*back:\s*([a-z][a-z-]*)", line):
                    named = named[0] or named[1]
                    if named not in classes:
                        found.append(f"{where} back: {named} — a refusal class: {', '.join(sorted(classes))}")
                for named in re.findall(r"(?:applies:|--from)\s+`?([a-z][a-z-]*)\b", line):
                    if named not in stages:
                        found.append(f"{where} {named} — no stage of the table")
                for named in re.findall(r"\b[Tt]he `?([a-z][a-z-]*)`? stage\b", line):
                    if named not in stages and {named, named.rstrip("s"), named + "s"} & near:
                        found.append(f"{where} the {named} stage — no stage of the table")
        self.assertEqual([], found)


if __name__ == "__main__":
    unittest.main()
