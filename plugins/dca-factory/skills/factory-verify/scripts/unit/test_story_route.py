"""A story's route and its run over stand-ins for the runner: which stage runs how, where a round goes back to, and
that a round is one more pass, never a run inside a run."""

import unittest

import support  # noqa: F401 — puts the package on the path
# the rules a refused gate routes by, registered as the runner's composition root registers them
from dca_factory.delivery.application.delivery import pass_actions, process_checks, stage_checks  # noqa: F401
from dca_factory.delivery.application.delivery.pipeline_rules import jump, load as load_rules, RULES
from dca_factory.delivery.application.delivery.run_story import RunStoryCommand, RunStoryUseCase
from dca_factory.delivery.domain.model.jump import Jump, Next, RuleId, Target
from dca_factory.delivery.domain.model.workflow_rule import Outcome, OutcomeState, RulePart, RuleText, WorkflowRule
from dca_factory.delivery.domain.model.stage import RefusalClass, StageName, StoryKind, Window
from dca_factory.delivery.domain.model.workflow import NotInRoute
from dca_factory.delivery.domain.model.story_state import GateReport, Rounds
from dca_factory.delivery.adapter.outgoing.files.hand_over_files import read_hand_over
from dca_factory.delivery.domain.model.profile_facts import ContractNumber
from dca_factory.delivery.domain.model.story_words import Place
from dca_factory.delivery.adapter.outgoing.files.run_marks import judged_of
from dca_factory.delivery.application.shared.run_outcome import GateOutcome, MergeOutcome, RunOutcome
from dca_factory.delivery.adapter.outgoing.process.outcomes import (
    exit_of, gate_outcome_of, maybe_exit_of, maybe_outcome_of, merge_outcome_of, outcome_of)
from dca_factory.delivery.application.delivery.integrate_story import IntegrateStoryCommand, IntegrateStoryUseCase
from dca_factory.delivery.domain.model.route import Around, Move
from dca_factory.delivery.domain.model.story_state import Judged, Refusal
from dca_factory.delivery.domain.model.refusal_history import FreshRestart, GateRefusal, RefusalHistory
from dca_factory.delivery.domain.model.story_words import Selector
from dca_factory.delivery.application.shared.pipeline_workflow import workflow
from dca_factory.delivery.application.shared.reread_journal import Reread, RereadAsked


def names(*words):
    return tuple(StageName(word) for word in words)



class Translated:
    """A fake that answers in exit codes, read through the runner's own translation (`outcomes.py`) — as the runner's
    adapters read the processes they start."""

    GATES = ("gate", "gate_before", "quiet_gate")
    RUNS = ("stopped_for_human", "stage", "builder", "reviews", "verifier")

    def __init__(self, fake):
        self._fake = fake

    def __getattr__(self, name):
        found = getattr(self._fake, name)
        if name in self.GATES:
            return lambda *a: gate_outcome_of(found(*a))
        if name in self.RUNS:
            return lambda *a: outcome_of(found(*a))
        if name in ("integrate", "session"):
            return lambda *a: maybe_outcome_of(found(*a))
        if name == "prepare":
            def prepared(*a):
                code, said = found(*a)
                return merge_outcome_of(code), said
            return prepared
        return found


class Integrated:
    """The integration use case as the composition root builds it, its outcome given back as the runner's exit."""

    def __init__(self, integration, lines):
        self._case = IntegrateStoryUseCase(Translated(integration), lines)

    def execute(self, command):
        return maybe_exit_of(self._case.execute(command))


def integrated(integration, lines):
    return Integrated(integration, lines)

class Held:
    """A rules' repository that holds what it is given."""

    def __init__(self, rules):
        self._rules = rules

    def all(self):
        return self._rules


class Route(unittest.TestCase):

    def test_a_story_runs_every_stage_in_its_own_process_with_the_gates_around_them(self):
        steps = workflow().steps(StoryKind.STORY, StageName("plan"), frozenset())
        self.assertEqual([(s.stage.value, s.move) for s in steps],
                         [(n, Move.STAGE) for n in ("plan", "test", "build", "tidy", "judge", "document")])
        self.assertIn(Around.GATE_BEFORE, steps[0].around)
        self.assertIn(Around.GATE_AFTER, steps[1].around)
        self.assertEqual({Around.PAUSE, Around.REVIEWS, Around.GATE_AFTER}, set(steps[3].around))
        self.assertEqual({Around.PAUSE, Around.VERDICT}, set(steps[4].around))

    def test_a_shared_builder_carries_its_window_and_requests_wait_until_it_is_done(self):
        steps = workflow().steps(StoryKind.STORY, StageName("test"), frozenset((Window.BUILDER, Window.VERIFIER)))
        self.assertEqual([(s.stage.value, s.move) for s in steps],
                         [("test", Move.BUILDER), ("build", Move.CARRIED), ("tidy", Move.STAGE),
                          ("judge", Move.VERIFIER)])
        self.assertEqual([Around.PAUSE in s.around for s in steps], [True, False, True, True])
        self.assertIn(Around.REVIEWS, steps[2].around)      # the reviewers read the built change before tidy

    def test_an_answer_applies_where_it_names_and_resumes_at_the_earlier_stage(self):
        plan, test, build = names("plan", "test", "build")
        self.assertEqual(workflow().applying(build, test), test)
        self.assertEqual(workflow().applying(build, StageName("")), build)
        with self.assertRaises(NotInRoute):
            workflow().applying(build, StageName("nowhere"))
        self.assertEqual(workflow().resumes_at(plan, test), plan)
        self.assertEqual(workflow().resumes_at(build, test), test)
        self.assertEqual(workflow().resumes_at(StageName("integrate"), test), test)

    def test_a_stage_the_kind_does_not_run_cannot_be_targeted_by_an_answer(self):
        # the route per kind is the one answer: no `applies:`, `stage:` or `--from` is mapped onto another stage
        plan, test, build = StageName("plan"), StageName("test"), StageName("build")
        for kind in StoryKind:
            for stage in workflow().stages:
                runs = kind in stage.kinds
                self.assertEqual(runs, workflow().runs(kind, stage.name))
                if runs:
                    self.assertEqual(workflow().applying(plan, stage.name, kind), stage.name)
                    continue
                with self.assertRaises(NotInRoute):
                    workflow().applying(plan, stage.name, kind)
                with self.assertRaises(NotInRoute):
                    workflow().applying(stage.name, StageName(""), kind)
                with self.assertRaises(NotInRoute):
                    workflow().target(kind, stage.name)
        self.assertEqual(workflow().applying(build, test, StoryKind.STORY), test)
        self.assertEqual(workflow().resumes_at(plan, StageName(""), StoryKind.TASK), plan)

    def test_an_adoption_changes_nothing_so_its_judge_gets_no_reviews(self):
        for shared in (frozenset(), frozenset((Window.VERIFIER,))):
            judge = [s for s in workflow().steps(StoryKind.ADOPT, StageName("plan"), shared) if s.stage.value == "judge"]
            self.assertEqual(len(judge), 1)
            self.assertNotIn(Around.REVIEWS, judge[0].around)
        # the reviews run before tidy where the kind runs it, else before the judge (WP-235)
        for kind, before in ((StoryKind.STORY, "tidy"), (StoryKind.JOURNEY, "judge"), (StoryKind.TASK, "tidy")):
            reviewed = [s.stage.value for s in workflow().steps(kind, StageName("plan"), frozenset())
                        if Around.REVIEWS in s.around]
            self.assertEqual([before], reviewed)

    def test_a_kind_skips_what_it_does_not_run_and_says_why(self):
        steps = workflow().steps(StoryKind.TASK, StageName("plan"), frozenset())
        skipped = [s for s in steps if s.move is Move.SKIP]
        self.assertEqual([s.stage.value for s in skipped], ["test"])
        self.assertIn("a task has no criterion to test", skipped[0].skipped.value)

    def test_the_windows_carry_what_the_kind_runs_from_where_it_starts(self):
        # the builder's window ends before tidy: the reviewers read the built change between them
        self.assertEqual(workflow().window(StoryKind.TASK, Window.BUILDER), names("plan", "build"))
        self.assertEqual(workflow().window(StoryKind.STORY, Window.BUILDER, StageName("build")), names("build",))
        self.assertEqual(workflow().window(StoryKind.ADOPT, Window.VERIFIER), names("judge"))

    def test_the_judges_back_test_sends_the_story_to_the_test_stage_anything_else_to_the_build(self):
        def back(kind, text, contract=49):
            block = read_hand_over(text, StageName("judge"), Place("judge.md"), "S-1", ContractNumber(contract))
            return workflow().judged_back(kind, block).value
        self.assertEqual("test", back(StoryKind.STORY, "---\nverdict: changes-requested\nback: weak-test\n---\n"))
        self.assertEqual("build", back(StoryKind.STORY, "---\nverdict: changes-requested\n---\n"))
        self.assertEqual("build", back(StoryKind.STORY, "---\nverdict: changes-requested\nback: build\n---\n"),
                         "a stage name is no refusal class in a block")
        self.assertEqual("test", back(StoryKind.JOURNEY, "---\nverdict: changes-requested\n---\n"))
        self.assertEqual("test", back(StoryKind.ADOPT, "---\nverdict: changes-requested\n---\n"))
        # a judge's hand-over of an older contract named the stage on a line of its own
        self.assertEqual("test", back(StoryKind.STORY, "verdict: changes-requested\nback: `test`\n", 48))
        self.assertEqual("build", back(StoryKind.STORY, "verdict: changes-requested\nBack: build\n", 48))

    def test_every_refusal_class_has_exactly_one_route_per_kind_in_the_stage_table(self):
        for kind in StoryKind:
            for refusal in RefusalClass:
                takers = [s.name for s in workflow().stages if s.taking(refusal, kind)]
                elsewhere = workflow().elsewhere(refusal)
                self.assertEqual(1, len(takers) + (elsewhere is not None), (kind, refusal))
                went = workflow().refused_to(kind, StageName("judge"), refusal, RuleId("RUN-VERDICT-1"))
                self.assertEqual(takers[0] if takers else None, went.stage)
                if takers:
                    self.assertTrue(workflow().runs(kind, takers[0]))
        # needs-human only for a decision
        self.assertEqual([RefusalClass.DECISION],
                         [r for r in RefusalClass if workflow().taker(StoryKind.STORY, r) is None])
        self.assertEqual(workflow().again_from(StageName("tidy"), StageName("build")), StageName("build"))
        self.assertEqual(workflow().again_from(StageName("tidy"), StageName("judge")), StageName("tidy"))

    def test_the_verdict_the_rounds_and_the_environment(self):
        self.assertIs(judged_of("changes-requested"), Judged.AGAIN)
        self.assertIs(judged_of(""), Judged.MISSING)
        self.assertIs(judged_of("maybe"), Judged.UNKNOWN)
        self.assertIsNone(Rounds(2).converged())
        self.assertIsNotNone(Rounds(3).converged())
        report = GateReport("gate:fail environment — no java on the PATH\ngate:fail story S stage build")
        self.assertEqual(report.environment().value, "no java on the PATH")
        self.assertIsNone(GateReport("gate:fail tests-red").environment())

    def test_a_stale_red_proof_sends_a_story_where_its_rule_says_from_a_listing_stage_only(self):
        stale = jump("RUN-ROUTE-5")
        self.assertEqual(workflow().red_check(StoryKind.STORY, StageName("build"), stale),
                         Next(StageName("test"), RuleId("RUN-ROUTE-5")))
        self.assertIsNone(workflow().red_check(StoryKind.STORY, StageName("test"), stale))
        self.assertIsNone(workflow().red_check(StoryKind.STORY, StageName("judge"), stale))
        self.assertIsNone(workflow().red_check(StoryKind.TASK, StageName("build"), stale))


def way(rule_id, *targets):
    return Jump(RuleId(rule_id), tuple(Target(t) for t in targets))


class Jumps(unittest.TestCase):
    """Where the elements of the workflow send a story: the rules decide, the run follows."""

    ROUNDS = RuleId("RUN-ROUNDS-1")

    def refused(self, *jumps, stage="build", resumes=None, kind=StoryKind.STORY):
        return workflow().after_refusal(kind, StageName(stage), resumes and StageName(resumes), jumps, self.ROUNDS)

    def test_a_refusal_whose_rules_name_no_way_runs_the_refused_stage_again(self):
        self.assertEqual(self.refused(way("GATE-TESTS-GREEN")), Next(StageName("build"), RuleId("GATE-TESTS-GREEN")))
        self.assertEqual(self.refused(), Next(StageName("build"), self.ROUNDS))

    def test_a_rule_that_names_a_stage_sends_the_story_there(self):
        self.assertEqual(self.refused(way("GATE-TESTS-GREEN"), way("GATE-RED-PROOF", "test")),
                         Next(StageName("test"), RuleId("GATE-RED-PROOF")))

    def test_the_earliest_way_wins_and_the_story_state_counts_as_one(self):
        self.assertEqual(self.refused(way("GATE-RED-PROOF", "test"), stage="document", resumes="plan"),
                         Next(StageName("plan"), self.ROUNDS))
        self.assertEqual(self.refused(way("GATE-ACCEPTANCE", "plan"), way("GATE-RED-PROOF", "test"), stage="document"),
                         Next(StageName("plan"), RuleId("GATE-ACCEPTANCE")))

    def test_a_rule_that_stops_beats_every_way(self):
        self.assertEqual(self.refused(way("GATE-ACCEPTANCE", "plan"), way("GATE-OWNED", "stop"), stage="document"),
                         Next(None, RuleId("GATE-OWNED")))

    def test_a_way_the_kind_does_not_run_is_refused_and_a_class_goes_where_the_table_routes_it(self):
        with self.assertRaises(NotInRoute):
            self.refused(way("GATE-X", "test"), stage="tidy", kind=StoryKind.TASK)
        self.assertEqual(self.refused(way("GATE-X", "test-defect"), stage="tidy", kind=StoryKind.TASK),
                         Next(StageName("build"), RuleId("GATE-X")))
        self.assertEqual(self.refused(way("GATE-X", "test-defect"), stage="tidy", kind=StoryKind.STORY),
                         Next(StageName("test"), RuleId("GATE-X")))

    def test_a_choice_outside_the_rule_stops_the_run(self):
        verdict = jump("RUN-VERDICT-1")
        self.assertEqual(workflow().chosen(StoryKind.STORY, StageName("judge"), verdict, Target("weak-test")),
                         Next(StageName("test"), RuleId("RUN-VERDICT-1")))
        self.assertEqual(workflow().chosen(StoryKind.STORY, StageName("judge"), verdict, Target("test")),
                         Next(None, RuleId("RUN-VERDICT-1")))
        self.assertEqual(workflow().chosen(StoryKind.STORY, StageName("judge"), verdict, Target("plan")),
                         Next(None, RuleId("RUN-VERDICT-1")))

    def test_the_checks_a_report_failed_once_each_without_its_closing_line(self):
        report = GateReport("gate:pass story — ok\ngate:fail red-proof — x\ngate:fail red-proof — y\n"
                            "gate:fail tests-green — z\ngate:fail story S-1 stage build")
        self.assertEqual([n.value for n in report.refused_checks()], ["red-proof", "tests-green"])

    def test_a_rule_goes_nowhere_but_a_stage_again_or_stop(self):
        lost = WorkflowRule(RuleId("RUN-LOST-1"), RulePart.DECISION, RuleText("w"), RuleText("y"),
                            [Outcome(OutcomeState.FAIL, RuleText("f"), (Target("nowhere"), Target("stop")))])
        self.assertEqual(lost.unknown_targets(workflow().targets()), (Target("nowhere"),))
        held = dict(RULES)
        try:
            with self.assertRaisesRegex(ValueError, "RUN-LOST-1 \\(nowhere\\)"):
                load_rules(Held(list(held.values()) + [lost]))
        finally:
            RULES.clear()
            RULES.update(held)

    def test_a_runner_rule_nobody_registered_is_an_error(self):
        with self.assertRaises(KeyError):
            jump("RUN-NOBODY-1")


class IntegrationRefusals(unittest.TestCase):

    def test_what_the_failed_checks_on_the_main_line_say(self):
        close = "gate:fail story S-1 stage integrate"
        self.assertEqual(GateReport(f"gate:fail moved — main moved\n{close}").integration(),
                         frozenset((Refusal.MOVED,)))
        self.assertEqual(GateReport(f"gate:fail moved\ngate:fail main-tests — x\n{close}").integration(),
                         frozenset((Refusal.MAIN_TESTS,)))
        self.assertEqual(GateReport(f"gate:fail checkout — dirty\n{close}").integration(),
                         frozenset((Refusal.CHECKOUT,)))
        self.assertEqual(GateReport(f"gate:fail tests-green\n{close}").integration(), frozenset())


class Lines:
    def __init__(self):
        self.said = []

    def out(self, line):
        self.said.append(line)

    def err(self, line):
        self.said.append(line)


class Stages:
    """A story whose stages all write their files; the gates refuse as told, the judge says what it is told."""

    def __init__(self, refusals=(), verdicts=("pass",), kind=StoryKind.STORY, reports=None, changing=False):
        self.refusals = list(refusals)          # the stages whose gate refuses, once each, in order
        self.reports = reports or {}            # what a refusal's report says, per stage
        self.changing = changing                # every refusal names another failing test
        self.history = []                       # the refusals and fresh restarts, as the journal keeps them
        self.recorded = []                      # the rounds written into the round record
        self.measured = []                      # the stories measured by their mutants after the judge
        self.verdicts = list(verdicts)
        self._kind = kind
        self.ran, self.rounds = [], 0
        self.lines = []                         # the jumps and restarts the run kept in the journal

    def jumped(self, story, jump):
        self.lines.append(f"jump {jump.source.value}>{jump.target.value} {jump.rule.value}")

    def restarted(self, story, restart):
        self.lines.append(f"restart {restart.stage.value} {restart.rule.value} {restart.reason.value}")

    def open_decisions(self, story):
        return []

    def kind(self, story):
        return self._kind

    def red_stale(self, story, start):
        return False

    def pause(self, story):
        pass

    def gate(self, stage, story):
        self.ran.append(f"gate {stage}")
        if self.refusals and self.refusals[0] == stage:
            self.refusals.pop(0)
            checks = self.report(story, stage).refused_checks()
            tests = frozenset((Selector(f"T#t{len(self.history)}"),)) if self.changing else frozenset()
            self.history.append(GateRefusal(StageName(stage), frozenset(checks), tests))
            return 1
        return 0

    def refusal_history(self, story):
        return RefusalHistory(tuple(self.history))

    def record_round(self, story, stage):
        self.recorded.append(stage.value)

    def measure_mutation(self, story):
        self.measured.append(story)

    def stopped_by_repetition(self, story, stage):
        self.lines.append(f"stop {stage.value}")

    def restart_fresh(self, story, stage):
        self.history.append(FreshRestart(stage))
        self.lines.append(f"fresh {stage.value}")

    quiet_gate = gate
    gate_before = gate

    def report(self, story, stage):
        return GateReport(self.reports.get(stage, "gate:fail tests-red"))

    def artefact(self, story, stage):
        return f"runs/{story}/{stage}.md"

    def holds(self, story, stage):
        return False

    def refused_before(self, story, stage):
        return False

    def delivered(self, story):
        return False

    def asks_human(self, story, stage):
        return False

    def stopped_for_human(self, story, stage):
        return 3

    def stage(self, story, stage):
        self.ran.append(stage)
        return 0

    def continued(self, story, stage):
        self.ran.append(f"continued {stage}")
        return 0

    def dry(self, story, stage):
        self.ran.append(f"dry {stage}")

    def reviews(self, story, dry):
        self.ran.append("reviews")
        return 0

    def refusal(self, story, stage):
        return None

    def repaired(self, story, sender, receiver):
        return False

    def bump(self, story):
        self.rounds += 1
        return Rounds(self.rounds)

    def resumes(self, story):
        return None

    def verdict(self, story):
        return judged_of(self.verdicts.pop(0) if len(self.verdicts) > 1 else self.verdicts[0])

    def judge_rows(self, story):
        return ()

    def keep_judged(self, story):
        pass

    def record_verdict(self, story):
        pass

    def record_judge_round(self, story):
        pass

    def judge_progress(self, story):
        return None

    def ask_how_on(self, story, stage, why):
        return ""

    def in_worktree(self):
        return False

    stale = None                                # the digest a stale review must name; None: the review is not stale
    reread_as = Reread.ASKED                    # how the re-read the run asks stands

    def stale_review(self, story):
        return self.stale

    def reread(self, story, digest):
        self.ran.append(f"reread {digest}")
        return RereadAsked(self.reread_as, "20261202T010000000Z-reread")


def run(stages, start=None):
    lines = Lines()
    translated = Translated(stages)
    code = exit_of(RunStoryUseCase(translated, translated, lines).execute(RunStoryCommand("S-1", start)))
    return code, lines.said


class AdoptedAtPlan(Stages):
    """The plan gate turned the story into an adoption while the plan stage ran (WP-165)."""

    def stage(self, story, stage):
        if stage == "plan" and self._kind is StoryKind.STORY:
            self._kind = StoryKind.ADOPT
        return super().stage(story, stage)


class Run(unittest.TestCase):

    def test_a_story_the_plan_adopted_goes_on_as_an_adoption_from_its_plan(self):
        stages = AdoptedAtPlan()
        code, said = run(stages)
        self.assertEqual(code, 0)
        self.assertEqual(stages.ran[:3], ["gate plan", "plan", "gate plan"])
        self.assertNotIn("build", stages.ran)
        self.assertTrue(any("goes on as an adoption" in line for line in said))
        self.assertEqual(["restart plan RUN-ROUTE-7 adopted"], stages.lines)

    def test_a_story_runs_through_with_a_gate_after_each_gated_stage(self):
        stages = Stages()
        code, said = run(stages)
        self.assertEqual(code, 0)
        self.assertEqual(stages.ran, ["gate plan", "plan", "test", "gate test", "build", "gate build", "reviews",
                                      "tidy", "gate tidy", "judge", "document", "gate document"])
        self.assertIn("factory: story S-1 ran through plan,test,build,tidy,judge,document.", said)
        self.assertEqual(stages.measured, ["S-1"])              # after the judge's pass, never a gate

    def test_a_refused_gate_runs_its_stage_again_as_one_more_pass(self):
        stages = Stages(refusals=("build",))
        code, said = run(stages, "build")
        self.assertEqual(code, 0)
        self.assertEqual(stages.ran[:4], ["build", "gate build", "build", "gate build"])
        self.assertIn("factory: gate 'build' refused (GATE-TESTS-RED) — round 1 runs stage 'build' again with the "
                      "gate's report.", said)

    def test_a_refused_gate_goes_where_its_failed_rule_says(self):
        stages = Stages(refusals=("build",), reports={"build": "gate:fail red-proof — a test changed"})
        code, said = run(stages, "build")
        self.assertEqual(code, 0)
        self.assertEqual(stages.ran[:4], ["build", "gate build", "test", "gate test"])
        self.assertIn("factory: gate 'build' refused (GATE-RED-PROOF) — round 1 runs stage 'test' again with the "
                      "gate's report.", said)

    def test_an_acceptance_that_asks_for_a_correction_plans_the_story_again(self):
        stages = Stages(refusals=("document",), reports={"document": "gate:fail acceptance — a correction"})
        code, _said = run(stages, "document")
        self.assertEqual(code, 0)
        self.assertEqual(stages.ran[:4], ["document", "gate document", "gate plan", "plan"])

    def test_a_rule_that_stops_ends_the_run_without_a_round(self):
        stages = Stages(refusals=("build",), reports={"build": "gate:fail owned — the story changed under a stage"})
        code, said = run(stages, "build")
        self.assertEqual((code, stages.rounds), (1, 0))
        self.assertIn("factory: gate 'build' refused (GATE-OWNED) — the rule stops the run. needs-human.", said)

    def test_a_released_story_refused_for_its_stale_review_alone_is_read_again_not_stopped(self):
        # WP-243 #50: a review made on an earlier text — of the story, or of a source whose cited line moved — is the
        # readers' to read again; the run waits for their request, the story stays released
        stale = "gate:fail story-review — `review.md` was made on an earlier text of the story — the readers read it again"
        stages = Stages(refusals=("plan",), reports={"plan": f"gate:pass story — S-1\n{stale}\ngate:fail story S-1 stage plan"})
        stages.stale = "d1"
        code, said = run(stages)
        self.assertEqual(code, 8)
        self.assertEqual(stages.ran, ["gate plan", "reread d1"])
        self.assertTrue(any("the fresh readers read it again: request 20261202T010000000Z-reread (`reread S-1`), "
                            "queued now" in line for line in said), said)
        self.assertIn(f"factory:   {stale}", said)
        self.assertFalse([line for line in said if "Fix it before the stage runs" in line])
        stages = Stages(refusals=("plan",), reports={"plan": stale})
        stages.stale, stages.reread_as = "d1", Reread.QUEUED
        code, said = run(stages)
        self.assertEqual(code, 8)
        self.assertTrue(any("queued already" in line for line in said), said)

    def test_a_stale_review_the_readers_read_on_this_text_already_stops_for_a_person(self):
        stages = Stages(refusals=("plan",), reports={"plan": "gate:fail story-review — was made on an earlier text"})
        stages.stale, stages.reread_as = "d1", Reread.READ
        code, said = run(stages)
        self.assertEqual(code, 1)
        self.assertTrue(any("the readers read this text already (request 20261202T010000000Z-reread)" in line
                            and "needs-human" in line for line in said), said)

    def test_any_other_refusal_before_the_plan_is_not_read_again(self):
        # open rows on the story as it stands, a review missing, or a second failing check: the backlog's to fix
        for report, stale in (("gate:fail story-review — `review.md` leaves rows open — 1: asked", None),
                              ("gate:fail story-review — was made on an earlier text\ngate:fail epic — no metric", "d1"),
                              ("gate:fail epic — no metric", "d1")):
            stages = Stages(refusals=("plan",), reports={"plan": report})
            stages.stale = stale
            code, said = run(stages)
            self.assertEqual(code, 1, report)
            self.assertEqual(stages.ran, ["gate plan"], report)
            self.assertIn("factory: gate 'plan' refused the story. Fix it before the stage runs.", said)

    def test_a_stop_on_a_refused_gate_names_the_lines_that_refused(self):
        # what stops a story is said where it stops, not only in the gate's whole report above it
        refused = "gate:fail story-review — `review.md` leaves rows open — 1: cites `Queued` on g.md:9"
        report = f"gate:pass story — S-1\n{refused}\ngate:pass epic — complete\ngate:fail story S-1 stage plan"
        code, said = run(Stages(refusals=("plan",), reports={"plan": report}))
        self.assertEqual(code, 1)
        self.assertIn("factory: gate 'plan' refused the story. Fix it before the stage runs.", said)
        self.assertIn(f"factory:   {refused}", said)
        self.assertFalse([line for line in said if "gate:pass" in line or "gate:fail story S-1" in line])
        stages = Stages(refusals=("build",), reports={"build": "gate:fail owned — the story changed under a stage\n"
                                                                "gate:fail story S-1 stage build"})
        code, said = run(stages, "build")
        self.assertEqual(code, 1)
        self.assertEqual(said[-2:], ["factory: gate 'build' refused (GATE-OWNED) — the rule stops the run. needs-human.",
                                     "factory:   gate:fail owned — the story changed under a stage"])

    def test_three_refusals_do_not_converge(self):
        stages = Stages(refusals=("tidy", "tidy", "tidy"), changing=True)
        code, said = run(stages, "tidy")
        self.assertEqual((code, stages.rounds), (1, 3))
        self.assertIn("factory: gate 'tidy' refused in round 3 — 3 rounds did not converge. needs-human.", said)
        self.assertEqual(stages.recorded, ["tidy", "tidy", "tidy"])
        self.assertNotIn("fresh tidy", stages.lines)

    def test_a_refusal_that_repeats_the_one_before_restarts_fresh(self):
        stages = Stages(refusals=("tidy", "tidy"))
        code, said = run(stages, "tidy")
        self.assertEqual((code, stages.rounds), (0, 2))
        self.assertEqual(stages.lines, ["jump tidy>tidy GATE-TESTS-RED", "fresh tidy", "jump tidy>tidy GATE-TESTS-RED"])
        self.assertTrue(any("as the round before (RUN-ROUNDS-3)" in line and "afresh" in line for line in said))

    def test_a_fresh_restart_refused_as_before_stops_for_a_person(self):
        stages = Stages(refusals=("tidy", "tidy", "tidy"))
        code, said = run(stages, "tidy")
        self.assertEqual((code, stages.rounds), (1, 2))
        self.assertTrue(any("RUN-ROUNDS-4" in line and "needs-human" in line for line in said))
        self.assertEqual(stages.recorded, ["tidy", "tidy", "tidy"])
        self.assertEqual(stages.lines[-1], "stop tidy")

    def test_an_unequal_second_refusal_runs_an_ordinary_round(self):
        stages = Stages(refusals=("tidy", "tidy"), changing=True)
        code, _said = run(stages, "tidy")
        self.assertEqual((code, stages.rounds), (0, 2))
        self.assertNotIn("fresh tidy", stages.lines)

    def test_changes_requested_go_back_to_the_build_stage(self):
        stages = Stages(verdicts=("changes-requested", "pass"))
        code, said = run(stages, "judge")
        self.assertEqual(code, 0)
        self.assertEqual(stages.ran[:3], ["judge", "build", "gate build"])
        self.assertIn("factory: judge verdict 'changes-requested' (RUN-VERDICT-1) — round 1 goes back to the build "
                      "stage.", said)
        # the way back is kept in the journal as the runner took it — a reader never guesses it (WP-194)
        self.assertEqual(["jump judge>build RUN-VERDICT-1"], stages.lines)
        self.assertEqual(stages.measured, ["S-1"])              # once, after the pass — not after changes-requested

    def test_a_story_conflict_stops_for_a_person(self):
        code, said = run(Stages(verdicts=("story-conflict",)), "judge")
        self.assertEqual(code, 1)
        self.assertTrue(any("story-conflict" in line and "needs-human" in line for line in said))

    def test_an_adopted_story_ends_with_its_gate_after_the_judge(self):
        stages = Stages(kind=StoryKind.ADOPT)
        code, said = run(stages)
        self.assertEqual(code, 0)
        self.assertEqual(stages.ran[-2:], ["judge", "gate adopt"])
        self.assertIn("factory: story S-1 is delivered (adopted: checked, nothing built).", said)


class Integration:
    """A main line that moves on <moves> times, then a gate that says what it is told."""

    def __init__(self, moves=0, refusal="", lost=()):
        self.moves, self.refusal, self._lost = moves, refusal, list(lost)
        self.did, self.rounds, self.held = [], 0, 0

    def lock(self):
        self.held += 1

    def unlock(self):
        self.held -= 1

    def step(self, story, work):
        return work()

    def prepare(self, story):
        self.did.append("prepare")
        return 0, ""

    def session(self, story, conflicts, lost):
        self.did.append("session")
        return None

    def lost(self, story):
        return [self._lost.pop(0)] if self._lost else []

    def lost_text(self, lost):
        return "lost"

    def gate(self, story):
        self.did.append("gate")
        if self.moves:
            self.moves -= 1
            self.last = "gate:fail moved"
            return 1
        self.last = self.refusal
        return 1 if self.refusal else 0

    def report(self, story):
        return GateReport(self.last)

    def report_place(self, story):
        return "runs/S-1/.gate-integrate.txt"

    def published(self):
        return False

    def worktree(self):
        return "wt"

    def relink(self, story):
        self.did.append("relink")

    def bump(self, story):
        self.rounds += 1
        return Rounds(self.rounds)


class Outcomes(unittest.TestCase):

    def test_every_outcome_has_its_exit_and_reads_back_as_itself_and_an_exit_the_table_does_not_name_fails(self):
        for outcome in RunOutcome:
            self.assertIs(outcome_of(exit_of(outcome)), outcome)
        self.assertEqual(sorted(exit_of(o) for o in RunOutcome), [0, 1, 2, 3, 4, 5, 7, 8])
        self.assertIs(outcome_of(124), RunOutcome.FAILED)

    def test_a_gate_passes_waits_or_refuses_and_a_merge_merges_stops_or_fails(self):
        self.assertEqual([gate_outcome_of(c) for c in (0, 3, 1, 2)],
                         [GateOutcome.PASSED, GateOutcome.WAITS_FOR_PERSON, GateOutcome.REFUSED, GateOutcome.REFUSED])
        self.assertEqual([merge_outcome_of(c) for c in (0, 3, 1)],
                         [MergeOutcome.MERGED, MergeOutcome.CONFLICTS, MergeOutcome.FAILED])


class Integrate(unittest.TestCase):

    def test_a_main_line_that_moved_on_is_merged_again(self):
        integration = Integration(moves=1)
        code = integrated(integration, Lines()).execute(IntegrateStoryCommand("S-1"))
        self.assertEqual(code, 0)
        self.assertEqual(integration.did, ["prepare", "gate", "prepare", "gate"])
        self.assertEqual(integration.held, 0)

    def test_a_refusal_of_the_story_is_a_round_from_the_build_stage(self):
        integration = Integration(refusal="gate:fail tests-green")
        lines = Lines()
        self.assertIsNone(integrated(integration, lines).execute(IntegrateStoryCommand("S-1")))
        self.assertEqual((integration.rounds, integration.did[-1]), (1, "relink"))

    def test_a_lost_test_goes_back_to_the_integrate_stage_and_is_no_round(self):
        integration = Integration(refusal="gate:fail main-tests — a test lost its case", lost=[("T.java", ["x"])])
        integrated(integration, Lines()).execute(IntegrateStoryCommand("S-1"))
        self.assertEqual(integration.did[:4], ["prepare", "gate", "session", "prepare"])

    def test_a_checkout_that_cannot_take_the_story_stops_for_a_person(self):
        integration = Integration(refusal="gate:fail checkout — dirty")
        self.assertEqual(integrated(integration, Lines()).execute(IntegrateStoryCommand("S-1")), 1)
        self.assertEqual(integration.rounds, 0)


if __name__ == "__main__":
    unittest.main()
