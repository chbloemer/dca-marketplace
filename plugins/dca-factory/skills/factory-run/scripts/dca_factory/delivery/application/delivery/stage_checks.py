"""The checks a stage's gate runs over the story and its evidence alone — registered against the workflow's stages, each
a domain service's findings taken into the run's verdict."""

from __future__ import annotations

import typing

from ....building_blocks import DomainException, UseCaseException
from ...domain.model.stage import Role, Stage, StageName, StoryKind, TESTED_KINDS, Trait
from ...domain.model.hand_over import HAND_OVER_BLOCK_CONTRACT
from ...domain.model.plan_facts import Amendments, HandOverName
from ...domain.model.profile_facts import ContractNumber
from ...domain.model.story_words import Count, Place, ScenarioKey, Selector
from ...domain.model.test_facts import MappedTest, TestTable
from ...domain.model.story import StoryId
from ...domain.model.verdict import CheckName, Said
from ...domain.service.double_checks import DoubleChecks
from ...domain.service.adopt_checks import AdoptChecks
from ...domain.service.guard_checks import GuardChecks
from ...domain.service.kept_checks import KeptChecks
from ...domain.service.decision_checks import Applying, DecisionChecks
from ...domain.service.integration_checks import IntegrationChecks
from ..description.check_description import CheckDescriptionCommand
from ...domain.service.backlog_checks import BacklogChecks
from ...domain.service.delivery_checks import DeliveryChecks
from ...domain.service.design_checks import DesignChecks
from ...domain.service.profile_checks import ProfileChecks
from ...domain.service.spec_checks import SpecChecks
from ...domain.service.story_checks import StoryChecks
from ...domain.service.test_checks import TestChecks
from ...domain.service.then_checks import ThenChecks
from ...domain.service.plan_fact_checks import PlanFactChecks
from .apply_answer import ApplyAnswerCommand
from .check_stage import check, Run
from ..shared.pipeline_workflow import workflow

#: The contract that holds a build to the plan's files, and the one that holds a criterion's test to the real use case.
PLAN_FILES_CONTRACT = ContractNumber(22)
#: From this contract a judge round's build hand-over names the cause of each fix (`fix-cause`).
CAUSE_CONTRACT = ContractNumber(42)
TESTS_REAL_CONTRACT = ContractNumber(21)
#: The contract that holds a criterion's adapter test to the name the plan gave it.
TESTS_PLANNED_CONTRACT = ContractNumber(34)
#: The contract that gives a criterion the adapter shape only where its `Then` names what the adapter produces.
ADAPTER_SHAPE_CONTRACT = ContractNumber(35)
#: The contract that holds every domain type a story changes to a line under the plan's `## Invariants`.
INVARIANTS_COVER_CONTRACT = ContractNumber(36)
#: The contract that refuses a round's question about a minor alone.
MINOR_QUESTION_CONTRACT = ContractNumber(36)
#: The contract that holds the plan to what its gate passed, once a later stage ran.
PLAN_KEPT_CONTRACT = ContractNumber(38)
#: The plan holds the facts its skeleton rendered from the project's files (WP-243 #39).
PLAN_FACTS_CONTRACT = ContractNumber(47)
TESTS_MAPPED = CheckName("tests-mapped")


def table_tests(mapping: typing.Mapping[str, typing.Sequence[str]]) -> typing.Tuple[MappedTest, ...]:
    """The tests table's rows, unlocated."""
    return tuple(MappedTest(ScenarioKey(key), Selector(selector), None, None, None)
                 for key, selectors in (mapping or {}).items() for selector in selectors)


def after_plan(stage: Stage) -> bool:
    return stage.name.value != "plan"


def weighed(stage: Stage) -> bool:
    return bool(stage.sizes)


def tested(stage: Stage) -> bool:
    return Trait.TESTED in stage.traits


def listing(stage: Stage) -> bool:
    return Trait.LISTS in stage.traits


def red(stage: Stage) -> bool:
    return Trait.RED in stage.traits


def mapped(run: Run) -> typing.Tuple[MappedTest, ...]:
    """The run's tests table, read once with each test's file, command and the title an end-user test is reported
    under."""
    cached = getattr(run, "mapped_tests", None)
    if cached is None or cached[0] is not run.mapping or cached[1] is not run.located:
        cached = (run.mapping, run.located, run.tests.mapped(run.body, run.mapping or {}, run.located or {}))
        run.mapped_tests = cached
    return typing.cast(typing.Tuple[MappedTest, ...], cached[2])


@check("story", rule="GATE-STORY")
def _story(run: Run) -> None:
    run.result.take(StoryChecks.context(run.story, run.evidence))


@check("contract", rule=(
    "GATE-CONTRACT",
    "GATE-PROFILE",
))
def _contract(run: Run) -> None:
    run.result.take(run.evidence.gate().profile_findings(run.evidence.declared_contract(),
                                                         run.evidence.unknown_keys()))


@check("status", rule="GATE-APPROVED")
def _status(run: Run) -> None:
    run.result.take(StoryChecks.status(run.story, run.evidence))


@check("epic", rule="GATE-EPIC")
def _epic(run: Run) -> None:
    run.result.take(BacklogChecks.epic(run.story, run.evidence))


@check("outcome", stages=("plan",), kinds=TESTED_KINDS, rule="GATE-OUTCOME")
def _outcome_named(run: Run) -> None:
    run.result.take(BacklogChecks.outcome(run.story, run.contract, run.evidence))


@check("story-words", stages=("plan",), kinds=TESTED_KINDS, rule="GATE-STORY-WORDS")
def _story_words(run: Run) -> None:
    run.result.take(BacklogChecks.words(run.story, run.evidence))


@check("depends-on", stages=("plan",), rule="GATE-DEPENDS-ON")
def _depends_on(run: Run) -> None:
    run.result.take(BacklogChecks.cycle(run.story, run.evidence.dependency_graph()))


@check("story-review", stages=("plan",), kinds=TESTED_KINDS, rule="GATE-STORY-REVIEW")
def _story_review(run: Run) -> None:
    run.result.take(BacklogChecks.review(run.story, run.evidence))


@check("rounds", rule="GATE-ROUNDS")
def _rounds(run: Run) -> None:
    run.result.take(StoryChecks.rounds(run.story, run.evidence))


@check("pipeline", stages=after_plan, rule="GATE-PIPELINE")
def _pipeline(run: Run) -> None:
    run.result.take(DeliveryChecks.pipeline_untouched(run.story, run.evidence))
    run.result.take(GuardChecks.untouched(run.story, run.evidence))


@check("guarded", stages=("plan",), rule="GATE-GUARDED", judges_output=True)
def _guarded(run: Run) -> None:
    run.result.take(GuardChecks.announced(run.story, run.evidence))


@check("owned", rule="GATE-OWNED")
def _owned(run: Run) -> None:
    run.result.take(StoryChecks.owned(run.story, run.evidence))


@check("brief", stages=lambda stage: Trait.POST_GATED in stage.traits, rule="GATE-BRIEF")
def _brief(run: Run) -> None:
    for stage in workflow().briefed_at(StageName(run.stage.name), StoryKind(run.kind)):
        if stage.hand_over is not None:
            run.result.take(run.evidence.brief(StoryId(run.story_id), stage.name,
                                               HandOverName(stage.hand_over.value)).findings())


@check("hand-over", stages=lambda stage: Trait.POST_GATED in stage.traits, rule="GATE-HAND-OVER")
def _hand_over(run: Run) -> None:
    """The hand-overs this gate holds to their brief hold their block to the stage table: what the factory reads of a
    hand-over is its block, so a field it cannot take is refused here, not guessed at by a later reader."""
    if run.contract.value < HAND_OVER_BLOCK_CONTRACT.value:
        return
    for stage in workflow().briefed_at(StageName(run.stage.name), StoryKind(run.kind)):
        if stage.hand_over is None:
            continue
        block = run.evidence.hand_over(StoryId(run.story_id), stage.name, HandOverName(stage.hand_over.value))
        if block is not None:
            run.result.take(block.form_findings())


@check("spec-delta", stages=("test",), rule="GATE-SPEC-DELTA")
def _spec_delta(run: Run) -> None:
    run.result.take(SpecChecks.delta(run.story, run.evidence))


@check("spec-tests", stages=("document", "adopt", "integrate"), kinds=TESTED_KINDS, rule="GATE-SPEC-TESTS")
def _spec_tests(run: Run) -> None:
    run.result.take(SpecChecks.tests(run.story, table_tests(run.mapping), run.evidence))


@check("spec-shape", stages=after_plan, rule="GATE-SPEC-SHAPE")
def _spec_shape(run: Run) -> None:
    run.result.take(SpecChecks.shape(run.story, run.main_line if run.stage.name == "integrate" else run.evidence))


@check("tests-committed", stages=("integrate",), kinds=TESTED_KINDS, rule="GATE-TESTS-COMMITTED")
def _tests_committed(run: Run) -> None:
    run.result.take(SpecChecks.committed(run.story, table_tests(run.mapping), run.evidence))


@check("plan-files", stages=("build",), rule="GATE-PLAN-FILES")
def _plan_files(run: Run) -> None:
    if run.contract.value >= PLAN_FILES_CONTRACT.value:
        run.result.take(DesignChecks.plan_files(run.story, run.evidence, amendments(run)))


@check("round-scope", stages=("build",), rule="GATE-ROUND-SCOPE")
def _round_scope(run: Run) -> None:
    run.result.take(KeptChecks.round_scope(run.story, StageName(run.stage.name), mapped(run), run.evidence))


@check("fix-cause", stages=("build",), rule="GATE-FIX-CAUSE")
def _fix_cause(run: Run) -> None:
    if run.contract.value >= CAUSE_CONTRACT.value:
        run.result.take(KeptChecks.fix_cause(run.story, StageName(run.stage.name), run.evidence))


@check("size", stages=weighed, rule="GATE-SIZE")
def _size(run: Run) -> None:
    run.result.take(TestChecks.size(run.story, tuple(HandOverName(name) for name in run.stage.sizes), run.evidence))


def read_table(run: Run) -> typing.Tuple[typing.Dict[str, typing.List[str]], typing.Dict[str, str]]:
    """The run's tests table and its tests located, the findings said: a row for every criterion and no other
    (`tests-mapped`), each test there (`tests-exist`)."""
    path, mapping, unreadable = run.tests.table(run.story_id)
    if unreadable is not None:
        run.result.take((TESTS_MAPPED.fail(Said(unreadable)),))
        return {}, {}
    table = TestTable(Place(path), tuple(ScenarioKey(key) for key in mapping),
                      Count(sum(len(selectors) for selectors in mapping.values())))
    run.result.take(TestChecks.mapped(run.story, table))
    if not mapping:
        return mapping, {}
    located, looked = run.tests.locate(mapping)
    run.result.take(tuple(t.finding() for t in looked))
    return mapping, located


@check("tests-mapped", stages=tested, kinds=TESTED_KINDS, rule=(
    "GATE-TESTS-MAPPED",
    "GATE-TESTS-EXIST",
))
def _mapping(run: Run) -> None:
    mapping, located = read_table(run)
    run.mapping, run.located = mapping, (located if mapping else None)


# Integrated, the story's diff carries the main line's changes beside its own: the file list, the tests that existed
# before and the red proof were the stages' to hold, and they held.
@check("files-listed", stages=listing, rule=(
    "GATE-FILES-LISTED",
    "GATE-TESTS-KEPT",
))
def _files_listed(run: Run) -> None:
    run.result.take(KeptChecks(workflow()).files_listed(run.story, StageName(run.stage.name), mapped(run), run.evidence))
    run.result.take(KeptChecks(workflow()).tests_kept(run.story, run.evidence))


@check("invariants", stages=lambda stage: red(stage) or stage.role is Role.PLANS, rule="GATE-INVARIANTS",
       judges_output=True)
def _invariants(run: Run) -> None:
    """At the plan gate the line each changed domain type has under `## Invariants` — the plan is where it is missing;
    at a red gate the whole check: the line, the table and each rule's own test."""
    if run.stage.name == workflow().role(Role.PLANS).value:
        run.result.take(DesignChecks.invariants_named(run.story, plan_held_to(run), run.evidence))
    else:
        run.result.take(DesignChecks.invariants(run.story, run.contract, mapped(run), run.evidence))


@check("test-design", stages=red, rule=(
    "GATE-PLAN-LEVELS",
    "GATE-LEVELS",
    "GATE-CLAUSES",
))
def _test_design(run: Run) -> None:
    run.result.take(TestChecks.plan_levels(run.story, run.evidence))
    tests = mapped(run)
    run.result.take(TestChecks.levels(run.story, run.contract, tests, run.evidence))
    run.result.take(DesignChecks.clauses(run.story, run.contract, tests, run.evidence))


@check("tests-real", stages=("test", "adopt"), rule="GATE-TESTS-REAL")
def _tests_real(run: Run) -> None:
    if run.contract.value >= TESTS_REAL_CONTRACT.value:
        run.result.take(DesignChecks.tests_real(run.story, mapped(run), run.evidence))


def plan_held_to(run: Run) -> ContractNumber:
    """The contract a check of the plan's form holds this story's plan to: the profile's, never a later one than the
    plan came about under (`PlanOrigin`) — a check introduced after a plan was written does not reach back to it."""
    profile: ContractNumber = run.contract
    return typing.cast(ContractNumber, run.evidence.plan_origin(run.story.id).held_to(profile))


def amendments(run: Run) -> Amendments:
    """What the stages after the plan amended of it, read once per gate run — the one reader `plan-files`,
    `invariants-cover` and `tests-planned` take it from, the homes the plan's contract had (`plan_held_to`)."""
    cached = getattr(run, "plan_amendments", None)
    if cached is None:
        cached = run.evidence.amendments(run.story.id, plan_held_to(run))
        run.plan_amendments = cached
    return typing.cast(Amendments, cached)


@check("tests-planned", stages=("test",), kinds=frozenset((StoryKind.STORY,)), rule="GATE-TESTS-PLANNED")
def _tests_planned(run: Run) -> None:
    if plan_held_to(run).value >= TESTS_PLANNED_CONTRACT.value:
        run.result.take(DesignChecks.tests_planned(run.story, mapped(run), run.evidence, amendments(run)))


@check("adapter-shape", stages=("plan",), kinds=frozenset((StoryKind.STORY,)), rule="GATE-ADAPTER-SHAPE",
       judges_output=True)
def _adapter_shape(run: Run) -> None:
    if plan_held_to(run).value >= ADAPTER_SHAPE_CONTRACT.value:
        run.result.take(ThenChecks.adapter_shape(run.story, run.evidence))


@check("plan-facts", stages=("plan",), rule="GATE-PLAN-FACTS", judges_output=True)
def _plan_facts(run: Run) -> None:
    if plan_held_to(run).value >= PLAN_FACTS_CONTRACT.value:
        run.result.take(PlanFactChecks.held(run.story, run.evidence))


@check("invariants-cover", stages=("build", "tidy"), kinds=frozenset((StoryKind.STORY,)), rule="GATE-INVARIANTS-COVER")
def _invariants_cover(run: Run) -> None:
    if plan_held_to(run).value >= INVARIANTS_COVER_CONTRACT.value:
        run.result.take(DesignChecks.invariants_cover(run.story, run.evidence, amendments(run)))


@check("minor-question", stages=("test", "build", "tidy"), rule="GATE-MINOR-QUESTION")
def _minor_question(run: Run) -> None:
    if run.contract.value >= MINOR_QUESTION_CONTRACT.value:
        run.result.take(DecisionChecks.minor_questions(run.story, run.evidence))


@check("plan-kept", stages=("test", "build", "tidy"), rule="GATE-PLAN-KEPT")
def _plan_kept(run: Run) -> None:
    if run.contract.value >= PLAN_KEPT_CONTRACT.value:
        run.result.take(DesignChecks.plan_kept(run.story, run.evidence))


@check("tests-assert-then", stages=("test",), kinds=frozenset((StoryKind.STORY,)), rule="GATE-TESTS-ASSERT-THEN")
def _tests_assert_then(run: Run) -> None:
    run.result.take(ThenChecks.asserted(run.story, mapped(run), run.evidence))


@check("stub-read-back", stages=("test",), kinds=frozenset((StoryKind.STORY,)), rule="GATE-STUB-READ-BACK")
def _stub_read_back(run: Run) -> None:
    run.result.take(DoubleChecks.read_back(run.story, mapped(run), run.evidence))


@check("red-proof", stages=listing, kinds=TESTED_KINDS, rule="GATE-RED-PROOF")
def _red_proof(run: Run) -> None:
    # the red proof compares digests, so it belongs here, before any process
    if run.expected == "green":
        run.result.take(KeptChecks(workflow()).red_proof(run.story, StageName(run.stage.name), mapped(run), run.evidence))


@check("suites", rule="GATE-SUITES")
def _suites(run: Run) -> None:
    if run.args.record_suites and not run.marks.record_suites(run.story_id):
        run.result.note("suites", "--record-suites without FACTORY_SUITES_KEY in the environment — nothing is "
                                  "recorded or reused")


@check("decisions", rule="GATE-DECISIONS")
def _decisions(run: Run) -> None:
    """An answer applied is stamped in its record and becomes an `answered:` line of the story before it is said."""
    checked = DecisionChecks.check(run.story, StageName(run.stage.name), run.evidence, workflow())
    for item in checked.items:
        if isinstance(item, Applying):
            try:
                applied = run.answers.execute(ApplyAnswerCommand(run.story.id, item.record, item.stage, run.now()))
            except (DomainException, UseCaseException) as refused:
                run.result.fail("decisions", str(refused))
                continue
            run.result.take((item.finding(applied.written),))
        else:
            run.result.take((item,))


@check("plan-adopts", stages=("plan",), rule="GATE-PLAN-ADOPTS", judges_output=True)
def _plan_adopts(run: Run) -> None:
    run.result.take(AdoptChecks.found(run.story, run.evidence))


@check("plan", stages=("plan",), rule=(
    "GATE-HAPPY-PATH",
    "GATE-JOURNEY",
    "GATE-TASK",
    "GATE-CONTEXT-MAP",
    "GATE-INSTRUCTION-SIZE",
    "GATE-DESCRIPTION",
    "GATE-MODELS",
))
def _plan(run: Run) -> None:
    run.result.take(StoryChecks.happy_path(run.story, run.contract, run.evidence))
    run.result.take(BacklogChecks.context_map(run.story, run.evidence))
    found = run.evidence.instruction_file()
    run.result.take(found.size_findings() if found is not None else ())
    # the two mandatory parts of the project description — the description feature's check, said as the gate says
    # its checks
    for verdict in run.describe.execute(CheckDescriptionCommand()).verdicts:
        getattr(run.result, verdict.state)(verdict.part, verdict.said)
    run.result.take(ProfileChecks.models(run.evidence, workflow()))


@check("document", stages=("document",), rule=(
    "GATE-STORY-PASS",
    "GATE-OUTCOME-RAISED",
    "GATE-DOCUMENTED",
    "GATE-GLOSSARY",
    "GATE-REVIEWS",
    "GATE-JUDGE-PERSPECTIVE",
    "GATE-JUDGE-CLASS",
))
def _document(run: Run) -> None:
    passed = DeliveryChecks.story_pass(run.story, run.evidence, workflow().hand_over(workflow().role(Role.JUDGES)))
    run.result.take(passed.findings)
    if passed.judge_passed:
        run.marks.judge_passed(run.story_id)
    run.result.take(DeliveryChecks.outcome_raised(run.story, run.contract, run.evidence))
    run.result.take(DeliveryChecks.documented(run.story, run.evidence))
    run.result.take(DeliveryChecks.proposals_landed(run.story, run.evidence))
    run.result.take(DeliveryChecks.reviews(run.story, run.evidence))
    run.result.take(DeliveryChecks.finding_classes(run.story, run.contract, run.evidence))


@check("integrate", stages=("integrate",), rule=(
    "GATE-INTEGRATE",
    "GATE-CONFLICTS",
    "GATE-MOVED",
    "GATE-MAIN-TESTS",
))
def _integrated(run: Run) -> None:
    run.result.take(IntegrationChecks.integrated(run.story, run.evidence))
    run.result.take(IntegrationChecks.main_tests(run.story, run.evidence))
    # The spec as the main line holds it now: a key another story added meanwhile, or a criterion it changed, is a
    # question to a person — never a silent last-writer-wins (WP-98 R3).
    run.result.take(SpecChecks.delta(run.story, run.main_line))
