"""The evidence a stage's gate reads for its checks, as files: the profile, the run folder, the backlog around the
story."""

from __future__ import annotations

from ....domain.model.stage import Role
from ..pipeline.stage_rows import stage_of

import contextlib
import os
import re
import tarfile
import tempfile
import typing

from .....contract import CONTRACT, VERSION
from .....sharedkernel.adapter.outgoing.markdown.front_matter import GateError
from .hand_over_patterns import HAPPY_MARK, SELECTOR
from ..pipeline.stage_rows import order_for, stage_windows, stage_files, all_stages
from .....sharedkernel.adapter.outgoing.markdown.sections import section_of
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_front_matter, read_text
from .....sharedkernel.adapter.outgoing.profile.profile_files import (
    evidence_dir, factory_home, HOME_VARIABLE, in_worktree, places_in, location, METHOD_PROFILE, place, read_flat, shown, unknown_profile_keys)
from ....application.profile.profile_rules import perspectives_of
from ....domain.model.decision_record import (
    RecordId)
from ....domain.model.epic import EpicId
from ....domain.model.schedule import ContextName
from ....domain.model.stage import StageName, StoryKind
from ....domain.model.strange_word import StrangeWord
from ..spec.story_words_files import strange_words
from ....domain.model.story_review import ReviewFacts
from .review_files import review_facts
from ....domain.model.story import Story
from ....domain.model.backlog_facts import (
    DecidedRecord, DecisionsFacts, EpicFacts, EpicField, HandOverAsk, Metric, OutcomeEventPlaces, OutcomeFacts,
    ProposalFacts, RowState)
from ....domain.model.brief_facts import BriefFacts, OwnedFacts, OwnedPart, RoundsRecord
from ....domain.model.delivery_facts import (
    ClassedFinding, DocumentFacts, Integration, MainTestLines, MainTests, PassGap, PerspectiveReports, PipelineFacts,
    StageChanges, StoryCommit, StoryPass, Unobserved)
from ....domain.model.design_facts import (
    ChangedDomainType, ContextMapFacts, ElementName, ElementRules, InvariantFacts, InvariantRow, PortName, Rule)
from ....domain.model.plan_facts import (
    AdoptRow, FileChange, HandOverName, HandOverSize, PlanAdoption, PlanLevels, PlannedDigest, PlannedFile,
    PlannedTest, PlanOrigin, TestRename)
from ....domain.model.profile_facts import (
    ByteSize, ContractNumber, GateRelease, InstructionFile, ModelKey, ProfileKey, ProfileText, UnknownKey)
from ....domain.model.story_words import (
    Clause, Count, EventName, Place, RowId, ScenarioClauses, ScenarioKey, Selector)
from ....domain.model.suite_run import CommandKey
from ....domain.model.test_facts import (
    AssertionAt, AssertionFact, ChangedTest, ClauseRow, DeduplicatedTest, KeptTests, MappedTest, MovedTest, PlannedTestChange, RedProof,
    Rename,
    RenamedTest, SpecDelta, SpecShape, SpecTests, SymbolName, TestChange, TestDiff, TestEdit, TestSource)
from ....domain.gateway.stage_evidence import StageEvidence
from ....domain.model.story import StoryContent, StoryId, StorySource
from ....domain.model.story_state import Detail, HandOverText, Rounds, StatusWord
from ....domain.service.backlog_checks import EPIC_FIELDS, normal_name
from .brief_files import given_digest, named_digest
from ....domain.model.decision_record import DecisionRecord, JudgedDefect, RoundQuestion
from .decision_record_files import (
    record_of,
    decisions_store, needs_human_ids, read_decisions, record_path)
from .epic_files import epic_dependency_problem
from .findings_files import confirmed_classes, confirmed_defects, findings_path, findings_rows, project_findings_path
from .owned_files import owned_changes, regard_gate_line
import glob
from .delivery_files import (
    glossary_files, IMPORT_LINE, PATHLIKE, PIPELINE_DIR, plan_proposals, production_files,
    proposal_words, REVIEW_RANKS)
from .decision_record_files import NOTHING
from .kept_files import bare_path, row_cells
from .plan_stamp import plan_origin
from .judge_rows_files import judge_rows
from .round_questions import cited_places, judge_sent_back, judged_defects
from .domain_types import changed_domain_types
from .run_marks import current_stage_files, STORY_DIGEST, judged_of, verdict_in
from .snapshots import NOT_OBSERVED
from .story_layout import depends_on, journeys_hold, story_digest
from ..claims.remote_claims import claim_config_here
from ..git.integration import (
    CONFLICT_MARKER, integration_target, lost_text, MAIN_TESTS, main_tests_adapted, main_tests_lost, main_tests_waiver,
    merge_target)
from .test_files import locate_tests, plan_levels, stage_bytes, unfinished_levels
from .....spec.api import (
    delta_problems, derived, placement_problems, read_delta, rule_problems, story_entries, task_delta_lines,
    task_delta_problems, touches, context_files, cross_move_problems, cross_moves, lint_context, read_context)
from ..spec.story_spec_files import adopt_rows, moved_tests, spec_backing, story_spec
from ....domain.model.verdict import FindingState
from ..git.repository import git, git_blob, head_blobs
from .decision_record_files import answered_decisions, records_of
from .kept_files import (
    assertions_kept, marker_form, glossary_names, moved_to, renames_in, story_test_files, changed_tests_in_plan, committed_by_a_stage, human_line, meaningful_lines, read_red_digests,
    red_tree, still_made, switched_off, TESTS_BASELINE, tidy_moves, tree_test_files, unproven_tests)
from .run_marks import last_ended, stage_open, window_open
from .snapshots import git_tree, listed_files, snapshot_reason, tree_changes
from ..git.checkout import Checkouts
from .story_layout import file_digest
from .guarded_files import announced_changes, guarded_set, story_changed
from ....domain.model.guarded import GuardedFacts
from .design_files import (
    adapter_shapes, adapter_tests, asserts_at, test_renames, locate_selector, MOCK_MARKERS, mocked_ports, PLAN_CHANGE_LINE, PLAN_FILE_LINE, plan_domain_elements,
    plan_invariants, read_clause_rows, read_invariant_rows, scenario_actions, scenario_clauses)
from .run_marks import OWNED_CHANGED
from .story_layout import EPIC_FILE, epic_folder, find_story
from ....application.shared.decision_stamps import DecisionStamps
from ....domain.model.decision_record import DecisionState

Front = typing.Mapping[str, typing.Any]

#: Where a project keeps its context map when the profile names none.
CONTEXT_MAP_CANDIDATES = (
    "product/domain.md",
    "docs/context-map.md",
    "docs/architecture/context-map.md",
    "context-map.md",
)

#: The instruction files a tool loads first, in the order they are looked for.
INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md")


def happy_paths(body: str) -> typing.List[str]:
    """The keys marked `(happy path)` under the acceptance criteria."""
    section = body.split("## Acceptance criteria", 1)[-1].split("\n## ", 1)[0] if "## Acceptance criteria" in body else ""
    return [m.group(1) for m in (HAPPY_MARK.match(line.strip()) for line in section.splitlines()) if m]


#: A finding row a task closes: `<story>#<n>`, the row's number in that story's findings.md.
CLOSES_ROW = re.compile(r"^([A-Za-z0-9][\w.-]*)#(\d+)$")


def closes_of(front: Front) -> typing.List[str]:
    """The finding rows a task names under `closes:` — a list, or one line of comma-separated rows."""
    value = front.get("closes") or []
    items = value if isinstance(value, list) else str(value).strip("[] ").split(",")
    return [str(item).strip() for item in items if str(item).strip()]


def closed_rows(row_id: str) -> typing.Tuple[typing.Optional[str], typing.Optional[typing.Sequence[str]]]:
    """(findings file, row) for `<story>#<n>`, or `<name>#<n>` of a project finding file (`<product>/findings/<name>.md`,
    where no story has that id) — the file None where neither or the row is not there."""
    match = CLOSES_ROW.match(row_id)
    if not match:
        return None, None
    try:
        path = findings_path(find_story(place("epics"), match.group(1)))
    except GateError:
        path = project_findings_path(match.group(1))
    row = next((r for r in findings_rows(path) if r[0] == match.group(2)), None)
    return (path if row else None), row


def epic_of(story_path: str, front: Front, epics: str) -> typing.Tuple[str, str]:
    named = front.get("epic")
    if isinstance(named, list) or not named:
        raise GateError(f"{story_path}: front matter has no `epic:`")
    for candidate in (
        os.path.join(epic_folder(story_path), EPIC_FILE),
        os.path.join(epics, str(named), EPIC_FILE),
    ):
        if os.path.isfile(candidate):
            return candidate, str(named)
    raise GateError(
        f"{story_path}: epic {named!r} has no epic.md — create "
        f"{os.path.join(epics, str(named), 'epic.md')}"
    )


def find_first(cwd: str, candidates: typing.Sequence[str]) -> typing.Optional[str]:
    for candidate in candidates:
        if os.path.isfile(os.path.join(cwd, candidate)):
            return candidate
    return None


def map_names(text: str) -> typing.Set[str]:
    """The names a context map gives: whole table cells, headings, bold names, list items and the nodes of a
    Mermaid diagram. A context is on the map when it is one of them — not when its name is part of another's
    (`order` inside `order-fulfilment`) or of a sentence."""
    def normal(name: str) -> str:
        return normal_name(ContextName(name)).value

    names: typing.Set[str] = set()
    in_diagram = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_diagram = stripped.lower().startswith("```mermaid") and not in_diagram
            continue
        if in_diagram:
            names |= {normal(t) for t in re.findall(r"[\w-]+", stripped)}
            names |= {normal(t) for t in re.findall(r"[\[(\"]([^\])\"]+)[\])\"]", stripped)}
            continue
        if stripped.startswith("|"):
            names |= {normal(cell) for cell in stripped.strip("|").split("|")}
        elif stripped.startswith("#"):
            names.add(normal(stripped.lstrip("#")))
        elif re.match(r"[-*+]\s", stripped):
            names.add(normal(re.split(r"\s[—–:-]\s|:", stripped[2:], maxsplit=1)[0]))
        names |= {normal(m) for m in re.findall(r"\*\*([^*]+)\*\*", stripped)}
    return names - {""}


def split_list(value: typing.Any) -> typing.List[str]:
    return [part for part in re.split(r"[\s,]+", str(value or "").strip()) if part]


def publishes_of(front: Front) -> typing.List[str]:
    """The outcome events a story's `publishes:` names — one, or a list."""
    value = front.get("publishes")
    items = value if isinstance(value, list) else split_list(value)
    return [str(item).strip().strip("`") for item in items if str(item).strip().strip("`")]


def contract_of(profile: typing.Mapping[str, typing.Any]) -> int:
    """The contract the profile declares, else the gate's own."""
    declared = str(profile.get("contract", "")).strip()
    return int(declared) if declared.isdigit() else CONTRACT


def story_content(front: Front, body: str, criteria: typing.Sequence[typing.Tuple[str, str]]) -> StoryContent:
    """What a story says, read off its front matter, its body and its criteria."""
    return StoryContent(
        ContextName(str(front.get("context", "")).strip()), StatusWord(str(front.get("status", "")).strip().lower()),
        tuple(ScenarioKey(key) for key, _text in criteria), tuple(ScenarioKey(k) for k in happy_paths(body)),
        tuple(StoryId(s) for s in depends_on(front)), tuple(RowId(r) for r in closes_of(front)),
        tuple(EventName(e) for e in publishes_of(front)),
        tuple(ScenarioClauses(ScenarioKey(key), tuple(Clause(Count(n), Detail(text)) for n, text in clauses),
                              tuple(Detail(a) for a in scenario_actions(body).get(key, [])))
              for key, clauses in scenario_clauses(body).items()),
        Count(sum(1 for line in section_of(body, "changed expectations") or []
                  if line.strip().startswith(("-", "*")) and human_line(line.strip()[1:].strip()))),
        Detail(str(front.get("feature") or "").strip()), source_of(front),
        Detail(str(front.get("cleans") or "").strip().lower()))


def source_of(front: Front) -> typing.Optional[StorySource]:
    """Where the story's text came from — a person's where it names none; None for a word nobody knows."""
    word = str(front.get("source") or "").strip().lower() or StorySource.PERSON.value
    return next((s for s in StorySource if s.value == word), None)


def spec_front(story: Story) -> typing.Dict[str, typing.Any]:
    """The fields of the story's front matter that place it in the spec."""
    content = story.content
    return {"context": content.context.value, "feature": content.feature.value or None,
            "status": content.written_status.value,
            "kind": story.kind.value if story.kind in (StoryKind.JOURNEY, StoryKind.TASK) else ""}



#: A line that names a fix's cause: `cause: …`, bulleted or not, any case.
CAUSE_LINE = re.compile(r"^\s*(?:[-*]\s+)?cause:\s*\S", re.IGNORECASE)

class StageEvidenceFiles(StageEvidence):
    """The evidence of the project <cwd> with its run folder <runs>, its epics under <epics> and its profile, read
    once."""

    def __init__(self, cwd: str, runs: str, epics: str, profile: Front,
                 checkouts: typing.Optional[Checkouts] = None) -> None:
        self._cwd = cwd
        self._runs = runs
        self._epics = epics
        self._profile = profile
        #: the gate call's checkouts — the run's where the runner calls the gate in its process (WP-202)
        self._checkouts = checkouts if checkouts is not None else Checkouts()

    def gate(self) -> GateRelease:
        return GateRelease(ContractNumber(CONTRACT), Detail(VERSION))

    def place_of(self, story: StoryId) -> Place:
        return Place(str(find_story(self._epics, story.value)))

    def declared_contract(self) -> ProfileText:
        return ProfileText(str(self._profile.get("contract", "")))

    def unknown_keys(self) -> typing.Tuple[UnknownKey, ...]:
        return tuple(UnknownKey(ProfileKey(key), ProfileKey(near) if near else None)
                     for key, near in unknown_profile_keys(self._profile))

    def model_keys(self) -> typing.Tuple[ModelKey, ...]:
        return tuple(ModelKey(ProfileKey(key), ProfileText(str(self._profile[key])))
                     for key in self._profile if key == "model" or key.startswith("model."))

    def rounds(self, story: StoryId) -> typing.Optional[RoundsRecord]:
        path = os.path.join(evidence_dir(self._runs, story.value), ".rounds")
        if not os.path.isfile(path):
            return None
        try:
            return RoundsRecord(Place(path), Rounds(int(read_text(path).strip() or "0")))
        except (ValueError, GateError):
            return RoundsRecord(Place(path), None)

    def owned(self, story: Story) -> OwnedFacts:
        marked = os.path.join(evidence_dir(self._runs, story.id.value), OWNED_CHANGED)
        if os.path.isfile(marked):
            parts = [line.split(":", 1)[1].strip() for line in read_text(marked).splitlines()
                     if line.startswith("changed:")]
            return OwnedFacts(tuple(OwnedPart(p) for p in parts), None)
        changed = owned_changes(self._runs, story.id.value, self.place_of(story.id).value)
        return OwnedFacts((), tuple(OwnedPart(p) for p in changed) if changed is not None else None)

    def brief(self, story: StoryId, stage: StageName, hand_over: HandOverName) -> BriefFacts:
        place = os.path.join(self._runs, story.value, hand_over.value)
        given, named = given_digest(self._runs, story.value, stage.value), named_digest(place)
        return BriefFacts(Place(place), Detail(given) if given else None, Detail(named) if named else None)

    def context_map(self) -> ContextMapFacts:
        """The designed map (`domain:`) is read first, so a story for a context that is designed but not built yet
        passes; then the one generated from the code (`contextMap:`), then the conventional places."""
        named_domain = str(self._profile.get("domain", "")).strip()
        if named_domain and not os.path.isfile(os.path.join(self._cwd, named_domain)):
            return ContextMapFacts(Place(named_domain), None, frozenset())
        candidates = [location(self._profile, "domain")]
        named = self._profile.get("contextMap")
        if named and os.path.isfile(os.path.join(self._cwd, named)):
            candidates.append(named)
        path = find_first(self._cwd, candidates + list(CONTEXT_MAP_CANDIDATES))
        if not path:
            return ContextMapFacts(None, None, frozenset())
        return ContextMapFacts(None, Place(path), frozenset(
            ContextName(n) for n in map_names(read_text(os.path.join(self._cwd, path)))))

    def instruction_file(self) -> typing.Optional[InstructionFile]:
        for name in INSTRUCTION_FILES:
            path = os.path.join(self._cwd, name)
            if os.path.isfile(path):
                return InstructionFile(Place(name), ByteSize(os.path.getsize(path)))
        return None

    def epic(self, story: Story) -> EpicFacts:
        try:
            epic_path, epic_name = epic_of(self.place_of(story.id).value, read_front_matter(self.place_of(story.id).value)[0], self._epics)
        except GateError as error:
            return EpicFacts(self.place_of(story.id), EpicId(""), (), None, None, Metric(""), Detail(str(error)))
        front = read_front_matter(epic_path)[0]
        # A key with no value parses as an empty list, and `str([])` is "[]" — non-empty, so the field would count as
        # filled. A mandatory field is a sentence, so only a non-empty string counts.
        filled = {f for f in EPIC_FIELDS for value in (front.get(f),) if isinstance(value, str) and value.strip()}
        missing = [f for f in EPIC_FIELDS if f not in filled]
        discovery = str(front.get("discovery") or "").strip()
        problem = epic_dependency_problem(self._epics, epic_name)
        return EpicFacts(
            Place(epic_path), EpicId(epic_name), tuple(EpicField(f) for f in missing),
            ProfileText(discovery) if discovery and not os.path.isfile(discovery.strip("`")) else None,
            Detail(problem) if problem else None, Metric(str(front.get("metric", ""))))

    def finding_row(self, row: RowId) -> typing.Optional[RowState]:
        path, found = closed_rows(row.value)
        return RowState(found[6]) if path and found else None

    def decisions(self, story: Story) -> DecisionsFacts:
        story_id = story.id.value
        try:
            place_of = self.place_of(story.id).value or find_story(place("epics"), story_id)
            store = decisions_store(place_of)
            read_decisions(store, story_id)
        except GateError as error:
            return DecisionsFacts(Place(""), (), Detail(str(error)))
        hand_overs = []
        for stage_name, name in stage_files().items():
            path = os.path.join(self._runs, story_id, name)
            if os.path.isfile(path):
                text = read_text(path)
                ids = needs_human_ids(text)
                hand_overs.append(HandOverAsk(StageName(stage_name), Place(path), HandOverText(text),
                                              tuple(RecordId(i) for i in ids) if ids is not None else None))
        return DecisionsFacts(Place(shown(store)), tuple(hand_overs))

    def round_questions(self, story: Story) -> typing.Tuple[RoundQuestion, ...]:
        if not judge_sent_back(self._runs, story.id.value):
            return ()
        try:
            store = decisions_store(self.place_of(story.id).value or find_story(place("epics"), story.id.value))
            read = read_decisions(store, story.id.value)
        except GateError:
            return ()
        return tuple(RoundQuestion(RecordId(os.path.basename(path)[:-3]), tuple(Detail(c) for c in cited_places(body)))
                     for path, front, body, state, _answer in read
                     if state == "open" and str(front.get("stage", "")).strip())

    def judged_defects(self, story: Story) -> typing.Tuple[JudgedDefect, ...]:
        return tuple(JudgedDefect(Detail(where), Detail(severity))
                     for where, severity in judged_defects(self._runs, story.id.value))

    def named_causes(self, story: StoryId, stage: StageName) -> typing.Optional[Count]:
        text = self._run_file(story, stage_files()[stage.value])
        if text is None:
            return None
        return Count(sum(1 for line in text.splitlines() if CAUSE_LINE.match(line)))

    def judge_sent_back(self, story: Story) -> bool:
        return judge_sent_back(self._runs, story.id.value)

    def decision_records(self, story: Story) -> typing.Sequence[DecisionRecord]:
        try:
            store = decisions_store(self.place_of(story.id).value or find_story(place("epics"), story.id.value))
            read = read_decisions(store, story.id.value)
        except GateError:
            return ()
        return [record_of(os.path.basename(path)[:-3], front, body, state, answer)
                for path, front, body, state, answer in read]

    def record_place(self, story: Story, record: RecordId) -> Place:
        return Place(shown(record_path(story.id.value, record.value, self.place_of(story.id).value)))


    def command(self, key: CommandKey) -> typing.Optional[ProfileText]:
        command = self._profile.get(key.value)
        return ProfileText(str(command)) if command else None

    def plan_levels(self, story: StoryId) -> typing.Optional[PlanLevels]:
        if not os.path.isfile(os.path.join(self._runs, story.value, "plan.md")):
            return None
        alone, both = adapter_shapes(self._runs, story.value)
        return PlanLevels(tuple(ScenarioKey(k) for k in unfinished_levels(self._runs, story.value)),
                          frozenset(ScenarioKey(k) for k in plan_levels(self._runs, story.value)),
                          frozenset(ScenarioKey(k) for k in alone),
                          frozenset(ScenarioKey(k) for k in both),
                          tuple(PlannedTest(ScenarioKey(k), Selector(t) if t else None)
                                for k, t in adapter_tests(self._runs, story.value)),
                          tuple(TestRename(Selector(old), tuple(Selector(n) for n in new), Detail(why))
                                for old, new, why in test_renames(self._runs, story.value)))

    def plan_origin(self, story: StoryId) -> PlanOrigin:
        return plan_origin(self._runs, story.value)

    def hand_over_sizes(self, story: StoryId,
                        names: typing.Tuple[HandOverName, ...]) -> typing.Tuple[HandOverSize, ...]:
        found = []
        for name in names:
            path = os.path.join(self._runs, story.value, name.value)
            if os.path.isfile(path):
                found.append(HandOverSize(name, ByteSize(stage_bytes(path, name.value))))
        return tuple(found)

    def _run_file(self, story: StoryId, name: str) -> typing.Optional[str]:
        path = os.path.join(self._runs, story.value, name)
        return read_text(path) if os.path.isfile(path) else None

    def build_invariants(self, story: Story) -> typing.Tuple[ElementRules, ...]:
        build = self._run_file(story.id, "build.md")
        named = plan_invariants(build) if build is not None else None
        return tuple(ElementRules(ElementName(e), tuple(Rule(r) for r in rules)) for e, rules in (named or {}).items())

    def changed_domain_types(self, story: Story) -> typing.Optional[typing.Tuple[ChangedDomainType, ...]]:
        changed = story_changed(self._cwd, self._runs, story.id.value, self._checkouts)
        if changed is None:
            return None
        return tuple(ChangedDomainType(ElementName(name), Place(path))
                     for name, path in changed_domain_types(self._cwd, changed, self._profile))

    def invariants(self, story: Story) -> typing.Optional[InvariantFacts]:
        plan = self._run_file(story.id, "plan.md")
        if plan is None:
            return None
        tests = self._run_file(story.id, "tests.md")
        named = plan_invariants(plan) or {}
        listed = sum(1 for line in section_of(plan, "invariants") or [] if line.strip().startswith("-"))
        rows = read_invariant_rows(tests) if tests is not None else None
        return InvariantFacts(
            Count(listed), tuple(ElementName(e) for e in plan_domain_elements(plan)),
            tuple(ElementRules(ElementName(e), tuple(Rule(r) for r in rules)) for e, rules in named.items()),
            tuple(InvariantRow(ElementName(element), tuple(Count(n) for n in numbers),
                               Selector(selector) if selector and SELECTOR.match(selector) else None,
                               Detail(selector) if selector and not SELECTOR.match(selector) else None)
                  for element, numbers, selector in rows) if rows is not None else None)

    def test_place(self, selector: Selector) -> typing.Optional[Place]:
        found = locate_selector(self._cwd, selector.value)
        return Place(found) if found else None

    def clause_rows(self, story: StoryId) -> typing.Optional[typing.Tuple[ClauseRow, ...]]:
        tests = self._run_file(story, "tests.md")
        rows = read_clause_rows(tests) if tests is not None else None
        return tuple(ClauseRow(ScenarioKey(key), Count(n), Detail(location), Detail(level))
                     for key, n, location, level in rows) if rows is not None else None

    def assertion_at(self, file: Place, line: Count, among: typing.Tuple[Place, ...]) -> AssertionFact:
        path = os.path.join(self._cwd, file.value)
        own = {os.path.normpath(place.value) for place in among}
        given = os.path.normpath(path) in own
        if not os.path.isfile(path):
            return AssertionFact(AssertionAt.NO_FILE, given)
        return AssertionFact(AssertionAt.ASSERTS if asserts_at(path, line.value) else AssertionAt.NOTHING, given)

    def doubles(self, test: Place) -> typing.Tuple[PortName, ...]:
        named = str(self._profile.get("mockMarkers", "")).strip()
        markers = [m.strip() for m in named.split(",") if m.strip()] if named else list(MOCK_MARKERS)
        method = read_flat(os.path.join(factory_home() or self._cwd, METHOD_PROFILE))
        suffixes = {str(method.get("input_port_suffix", "")).strip() or "InputPort", "UseCase"}
        try:
            with open(os.path.join(self._cwd, test.value), encoding="utf-8") as handle:
                return tuple(PortName(name) for name in mocked_ports(handle.read(), markers, suffixes))
        except (OSError, UnicodeDecodeError):
            return ()

    def test_source(self, test: Place) -> typing.Optional[TestSource]:
        try:
            with open(os.path.join(self._cwd, test.value), encoding="utf-8") as handle:
                return TestSource(handle.read())
        except (OSError, UnicodeDecodeError):
            return None

    def plan_files(self, story: StoryId) -> typing.Optional[typing.Tuple[PlannedFile, ...]]:
        plan = self._run_file(story, "plan.md")
        lines = section_of(plan, "files") if plan is not None else None
        if lines is None:
            return None
        build = self._run_file(story, "build.md")
        withdrawn = {m.group(1).strip(): m.group(2).strip() for m in
                     (PLAN_CHANGE_LINE.match(l) for l in (section_of(build, "plan changes") or [] if build else []))
                     if m}
        planned = []
        for line in lines:
            match = PLAN_FILE_LINE.match(line)
            if not match or any(c in match.group(1) for c in "*<>{}"):
                continue
            rel = match.group(1).strip()
            planned.append(PlannedFile(
                Place(rel), FileChange(match.group(2).lower()),
                os.path.lexists(os.path.join(self._cwd, rel)),
                Detail(withdrawn[rel]) if rel in withdrawn else None))
        return tuple(planned)

    def stage_changes(self, story: StoryId, stage: StageName,
                      tests: typing.Tuple[MappedTest, ...]) -> StageChanges:
        runs, story_id, name = self._runs, story.value, stage.value
        record: typing.Optional[str] = os.path.join(evidence_dir(runs, story_id), f"changed-{name}.txt")
        handovers = [stage_files()[name]]
        listing = [s.file for s in all_stages() if s.lists if os.path.isfile(os.path.join(runs, story_id, s.file))]
        if last_ended(runs, story_id, (name, "builder")) == "builder":
            # A shared builder ran plan to tidy in one window: its record is the one that holds, and a file it
            # changed is listed by whichever of its hand-overs belongs to the stage that changed it.
            record, handovers = os.path.join(evidence_dir(runs, story_id), "changed-builder.txt"), listing
        changed_now: typing.List[str] = []
        base_file = os.path.join(evidence_dir(runs, story_id), "base-tree")
        if window_open(runs, story_id, "builder") and name in stage_windows()["builder"] and os.path.isfile(base_file):
            # A shared builder runs its own gates inside its window, before any changed-files record exists. What the
            # story changed so far is the tree against its base: checked now, the builder can still list a file it
            # forgot — found only by the runner afterwards, it costs a round.
            base = read_text(base_file).strip()
            now = git_tree(self._cwd, self._checkouts) if base and base != "none" else None
            rows = tree_changes(self._cwd, base, now, runs) if now else None
            if rows is not None:
                record, handovers, changed_now = None, listing, [path for _kind, path in rows]

        def unobserved(why: Unobserved, reason: str = "") -> StageChanges:
            return StageChanges(why, Detail(reason), (), (), None, frozenset())

        if record is not None and (not os.path.isfile(record) or stage_open(runs, story_id, name)):
            # A stage that runs its own gate does so inside its window: its record is written at the stage's end,
            # and the gate after `--stage-end` checks it.
            return unobserved(Unobserved.STAGE_OPEN if stage_open(runs, story_id, name) else Unobserved.NO_RECORD)
        if record is None:
            changed = changed_now
        else:
            reason = snapshot_reason(record)
            if reason:
                return unobserved(Unobserved.NOT_OBSERVED, reason)
            changed = [line.split("\t", 1)[1] for line in read_text(record).splitlines() if "\t" in line]
        found = [listed_files(os.path.join(runs, story_id, h)) for h in handovers]
        listed = set().union(*[names for names in found if names is not None]) if any(n is not None for n in found) \
            else None
        # A test file restored to the version the test stage saw red: the red ledger holds that version's digest.
        digests = read_red_digests(runs, story_id)
        by_file = {t.place.value: digests.get(t.selector.value) for t in tests if t.place is not None}
        restored = frozenset(Place(path) for path in changed if by_file.get(path)
                             and os.path.isfile(os.path.join(self._cwd, path))
                             and file_digest(os.path.join(self._cwd, path)) == by_file[path])
        return StageChanges(None, Detail(""), tuple(Place(p) for p in changed), tuple(HandOverName(h) for h in handovers),
                            frozenset(Place(n) for n in listed) if listed is not None else None, restored)

    def plan_adoption(self, story: StoryId) -> typing.Optional[PlanAdoption]:
        rows = adopt_rows(self._runs, story.value)
        if rows is None:
            return None
        found = locate_tests(self._cwd, {key: [selector] for key, selector in rows})[0] if rows else {}
        return PlanAdoption(tuple(AdoptRow(ScenarioKey(key), Selector(selector),
                                           selector in found)
                                  for key, selector in rows))

    def kept_tests(self, story: StoryId) -> typing.Optional[KeptTests]:
        cwd, runs, story_id = self._cwd, self._runs, story.value
        path = os.path.join(evidence_dir(runs, story_id), TESTS_BASELINE)
        if not os.path.isfile(path):
            return None
        changed: typing.List[ChangedTest] = []
        lost: typing.List[Place] = []
        arranged: typing.List[Place] = []
        renamed: typing.List[RenamedTest] = []
        relocated: typing.List[Place] = []
        base_file = os.path.join(evidence_dir(runs, story_id), "base-tree")
        recorded = read_text(base_file).strip() if os.path.isfile(base_file) else ""
        base = recorded if recorded and recorded != "none" else None
        moved: typing.List[MovedTest] = []
        listed = [line.split("  ", 1) for line in read_text(path).splitlines() if "  " in line]
        at_head = head_blobs(cwd, [rel for _blob, rel in listed])
        destinations: typing.Optional[typing.Dict[str, str]] = None

        def went(rel: str, was: typing.List[str], now: typing.Optional[typing.List[str]],
                 renames: typing.Mapping[str, str]) -> typing.Optional[typing.List[str]]:
            # Read once, and only where a test lost an assertion: the test files the story changed or added.
            nonlocal destinations
            if destinations is None:
                destinations = story_test_files(cwd, base)
            return moved_to(rel, "\n".join(was), "\n".join(now) if now is not None else None, destinations, renames)

        deduplicated: typing.List[DeduplicatedTest] = []
        tree: typing.Optional[typing.Dict[str, str]] = None

        def duplicate(rel: str, how: TestChange, was: typing.List[str], now: typing.Optional[typing.List[str]],
                      renames: typing.Mapping[str, str]) -> None:
            # Read once, and only where a test is changed otherwise: every test file of the tree.
            nonlocal tree
            if tree is None:
                tree = tree_test_files(cwd)
            still = still_made(rel, "\n".join(was), "\n".join(now) if now is not None else None, tree, renames)
            if still:
                deduplicated.append(DeduplicatedTest(Place(rel), how, tuple(Place(p) for p in still)))

        for blob, rel in listed:
            full = os.path.join(cwd, rel)
            if not os.path.isfile(full):
                code, before = git_blob(cwd, blob)
                gone_to = None if code else went(rel, meaningful_lines(before, rel), None, {})
                if gone_to and TestDiff(False, False, False, True).edit() is TestEdit.MOVED:
                    moved.append(MovedTest(Place(rel), tuple(Place(d) for d in gone_to), True))
                else:
                    changed.append(ChangedTest(Place(rel), TestChange.REMOVED))
                    if not code:
                        duplicate(rel, TestChange.REMOVED, meaningful_lines(before, rel), None, {})
                continue
            # A run commits nothing while a story is open: a test committed since the baseline changed outside this
            # story. The story is held to its own changes — against what is committed now. Not in a story's
            # worktree: every commit on its branch is the runner's, holding the story's own change, and what the
            # main line brought in is in the baseline already (`rebase_tests_baseline`).
            head_blob = at_head.get(rel, "")
            if head_blob and not in_worktree(cwd) and head_blob != blob \
                    and not git(cwd, "cat-file", "-e", blob)[0] and not committed_by_a_stage(cwd, runs, story_id, rel):
                blob = head_blob
            code, before = git_blob(cwd, blob)
            if code:
                lost.append(Place(rel))
                continue
            with open(full, encoding="utf-8", errors="replace") as handle:
                now = meaningful_lines(handle.read(), rel)
            was = meaningful_lines(before, rel)
            # Additions only: every line the test had is still there, in the same order, outside a comment — and no
            # added line switches it off.
            remaining = iter(now)
            off = switched_off(was, now)
            kept = not off and all(any(old == new for new in remaining) for old in was)
            held = not off and not kept and assertions_kept("\n".join(was), "\n".join(now))
            renames: typing.Dict[str, str] = {}
            markers = False
            if not off and not kept and not held:
                # A locator that finds the same stable markers on another path: every assertion, expected value and
                # matcher as before (the person's decision B, WP-218).
                markers = assertions_kept(marker_form("\n".join(was)), marker_form("\n".join(now)))
                held = markers
            if not off and not kept and not held:
                # A name the story renamed, read from the tree: the test holds its assertions under the new name.
                renames = renames_in(cwd, base, "\n".join(was), "\n".join(now), os.path.splitext(rel)[1])
                held = bool(renames) and assertions_kept("\n".join(was), "\n".join(now), renames)
            went_to = went(rel, was, now, renames) if not off and not kept and not held else None
            edit = TestDiff(off, kept, held, bool(went_to)).edit()
            if edit is TestEdit.SWITCHED_OFF:
                changed.append(ChangedTest(Place(rel), TestChange.SWITCHED_OFF))
            elif edit is TestEdit.ARRANGED and renames:
                renamed.append(RenamedTest(Place(rel), tuple(
                    Rename(SymbolName(old), SymbolName(new),
                           glossary_names(cwd, new))
                    for old, new in sorted(renames.items()))))
            elif edit is TestEdit.ARRANGED and markers:
                relocated.append(Place(rel))
            elif edit is TestEdit.ARRANGED:
                arranged.append(Place(rel))
            elif edit is TestEdit.MOVED and went_to:
                moved.append(MovedTest(Place(rel), tuple(Place(d) for d in went_to)))
            elif edit is TestEdit.CHANGED:
                changed.append(ChangedTest(Place(rel), TestChange.CHANGED))
                duplicate(rel, TestChange.CHANGED, was, now, renames)
        return KeptTests(tuple(changed), tuple(lost), tuple(arranged), tuple(renamed), tuple(relocated),
                         tuple(moved), tuple(deduplicated))

    def decided_tests(self, story: StoryId) -> typing.Tuple[DecidedRecord, ...]:
        ids = answered_decisions(self._cwd, story.value, "test")
        try:
            records = {str(front["id"]).strip(): (front, body) for _p, front, body, _s, _a
                       in records_of(story.value, cwd=self._cwd)}
        except GateError:
            records = {}
        found = []
        for rid in ids:
            front, body = records.get(rid, ({}, ""))
            stage = str(front.get("stage", "")).strip()
            found.append(DecidedRecord(RecordId(rid), StageName(stage) if stage else None, Detail(body)))
        return tuple(found)

    def planned_test_changes(self, story: StoryId) -> typing.Tuple[PlannedTestChange, ...]:
        return tuple(PlannedTestChange(Place(rel), Detail(str(cites)))
                     for rel, cites in changed_tests_in_plan(self._runs, story.value).items())

    def answered_records(self, story: StoryId) -> typing.FrozenSet[RecordId]:
        try:
            return frozenset(RecordId(str(front["id"]).strip()) for _p, front, _b, state, _a in records_of(story.value)
                             if DecisionState(state).answered)
        except GateError:
            return frozenset()

    def red_proof(self, story: StoryId, stage: StageName,
                  tests: typing.Tuple[MappedTest, ...]) -> typing.Optional[RedProof]:
        ledger = os.path.join(evidence_dir(self._runs, story.value), ".tests-red")
        if not os.path.isfile(ledger):
            return None
        located = {t.selector.value: t.place.value for t in tests if t.place is not None}
        if stage.value == stage_of(Role.TIDIES) and red_tree(self._runs, story.value) \
                and tidy_moves(self._cwd, self._runs, story.value, located):
            return RedProof(Count(0), Count(0), (), True)
        digests = read_red_digests(self._runs, story.value)
        return RedProof(Count(len(digests)), Count(sum(1 for d in digests.values() if d is None)),
                        tuple(Detail(m) for m in unproven_tests(self._cwd, located, digests)), False)

    def _absent(self, cwd: str, wanted: typing.Mapping[str, typing.Sequence[str]]) -> typing.List[str]:
        """`<selector>: …` for each wanted test that is not there."""
        looked = locate_tests(cwd, wanted)[1]
        return [f.said.value.split(" — ")[0] for f in (t.finding() for t in looked) if f.state is FindingState.FAIL]

    def spec_delta(self, story: Story) -> typing.Optional[SpecDelta]:
        plan_path = os.path.join(self._runs, story.id.value, "plan.md")
        if not os.path.isfile(plan_path):
            return None
        front, body = spec_front(story), read_front_matter(self.place_of(story.id).value)[1]
        target, spec, features, feature = story_spec(front)
        if story.kind is StoryKind.TASK:
            return self._task_delta(plan_path, target, spec, features)
        if not target:
            return None
        entries = story_entries(body)
        delta = read_delta(read_text(plan_path))
        problems = delta_problems(entries, spec, delta) \
            + rule_problems(section_of(body, "changed expectations") or [], entries, spec, delta)
        if not journeys_hold(front):
            problems += placement_problems(entries, spec, delta, feature, features)
        found = derived(entries, spec)
        return SpecDelta(Place(shown(plan_path)), Place(shown(target)), tuple(Detail(p) for p in problems),
                         tuple(ScenarioKey(k) for k in (touches(entries, spec, delta) if not problems else [])),
                         Count(sum(v == "adds" for v in found.values())), Count(sum(v == "holds" for v in found.values())))

    @staticmethod
    def _task_delta(plan_path: str, target: typing.Optional[str], spec: typing.List[typing.Dict[str, typing.Any]],
                    features: typing.Set[str]) -> typing.Optional[SpecDelta]:
        """A task's delta: only criteria moved between its context's features — None where it moves nothing."""
        text = read_text(plan_path)
        if not task_delta_lines(text):
            return None
        if not target:
            return SpecDelta(Place(shown(plan_path)), Place(shown(plan_path)),
                             (Detail("a task that moves criteria names its `context:`"),), (), Count(0), Count(0))
        problems = task_delta_problems(text, spec, features) + cross_move_problems(
            text, lambda context: (read_context(context), {name for name, _p in context_files(context) if name}))
        return SpecDelta(Place(shown(plan_path)), Place(shown(target)), tuple(Detail(p) for p in problems), (),
                         Count(0), Count(0), Count(len(read_delta(text)["moves"]) + len(cross_moves(text))))

    def spec_shape(self, story: Story) -> typing.Optional[SpecShape]:
        base = self._shape_base(story)
        if not base:
            return None
        with places_in(self._cwd):
            spec = place("spec")
            brought = spec_shapes()
        prefix = git(self._cwd, "rev-parse", "--show-prefix")[1].strip()
        rel = os.path.relpath(spec, self._cwd)
        with tempfile.TemporaryDirectory() as folder:
            archive = os.path.join(folder, "spec.tar")
            code, _out = git(self._cwd, "archive", "--format=tar", "-o", archive, base, "--", prefix + rel)
            if code != 0:
                return None
            with tarfile.open(archive) as tar:
                tar.extractall(folder, filter="data")
            with places_in(os.path.join(folder, prefix)):
                before = spec_shapes()
        # A main line broken in a context the story does not touch is no concern of this story's.
        code, names = git(self._cwd, "diff", "--name-only", base, "--", rel)
        touched = {os.path.relpath(os.path.join(self._cwd, name[len(prefix):]), spec).split(os.sep)[0]
                   for name in names.splitlines() if name.strip()} if code == 0 else set()
        return SpecShape(tuple(Detail(p) for p in before if p.split("/", 1)[0] in touched),
                         tuple(Detail(p) for p in brought if p not in set(before)))

    def _shape_base(self, story: Story) -> str:
        """What the story's spec is held against: the tree the story started from."""
        path = os.path.join(evidence_dir(self._runs, story.id.value), "base-tree")
        base = read_text(path).strip() if os.path.isfile(path) else ""
        return "" if base == "none" else base

    def strange_words(self, story: Story) -> typing.Tuple[StrangeWord, ...]:
        place = self.place_of(story.id).value
        return strange_words(self._cwd, place) if place else ()

    def review_facts(self, story: Story) -> ReviewFacts:
        place = self.place_of(story.id).value
        return review_facts(self._cwd, place, self._profile) if place else ReviewFacts(None, None, Detail(""))

    def spec_backing(self, story: Story) -> typing.Optional[Detail]:
        body = read_front_matter(self.place_of(story.id).value)[1]
        backing = spec_backing(self._cwd, story.id.value, body, self.place_of(story.id).value or None)
        return Detail(backing) if backing else None

    def spec_tests(self, story: Story, tests: typing.Tuple[MappedTest, ...]) -> typing.Optional[SpecTests]:
        target, spec, _features, _feature = story_spec(spec_front(story))
        if not target:
            return None
        plan = os.path.join(self._runs, story.id.value, "plan.md")
        # a criterion the story takes away takes its test with it (WP-106 B): the delta's removals are not asked for
        removed = set(read_delta(read_text(plan))["removes"]) if os.path.isfile(plan) else set()
        moved = moved_tests(self._runs, story.id.value)
        # a row names the test as it is now: the old one is gone, and the delivery writes the row into the spec
        absent = self._absent(self._cwd, moved) if moved else []
        if absent:
            return SpecTests(Place(shown(target)), tuple(Detail(a) for a in absent), Count(0), ())
        own = {t.key.value for t in tests} | set(moved) | removed
        wanted = {item["key"]: item["tests"] for item in spec if item["tests"] and item["key"] not in own}
        missing = self._absent(self._cwd, wanted) if wanted else []
        if missing and in_worktree(self._cwd):
            # The spec is the main checkout's; a story delivered there meanwhile names tests this worktree, branched
            # before it, does not have yet. They are not gone: the integrate gate checks again on the main line.
            gone_there = {m.split(":")[0] for m in self._absent(factory_home() or self._cwd, wanted)}
            missing = [m for m in missing if m.split(":")[0] in gone_there]
        return SpecTests(Place(shown(target)), (), Count(len(wanted)), tuple(Detail(m) for m in missing))

    def story_commit(self, story: Story, tests: typing.Tuple[MappedTest, ...]) -> typing.Optional[StoryCommit]:
        cwd = self._cwd
        target, spec, _features, _feature = story_spec(spec_front(story))
        wanted: typing.Dict[str, typing.List[str]] = {}
        for test in tests:
            wanted.setdefault(test.key.value, []).append(test.selector.value)
        for item in spec if target else []:
            if item["tests"]:
                wanted.setdefault(item["key"], [])
                wanted[item["key"]] += [t for t in item["tests"] if t not in wanted[item["key"]]]
        if not wanted:
            return None
        located = locate_tests(cwd, wanted)[0]
        files = sorted(set(located.values()))
        if not files:
            return None
        held = set(git(cwd, "ls-tree", "-r", "--name-only", "HEAD", "--", *files)[1].split("\n"))
        checkout = self._checkouts.at(cwd)
        prefix = checkout.prefix if checkout is not None else ""
        # `git` strips its answer, so the first line's leading status column may be gone: the path is what follows the
        # code
        dirty = {line.split(None, 1)[1].split(" -> ")[-1] for line in
                 git(cwd, "status", "--porcelain", "--ignored", "--", *files)[1].split("\n")
                 if len(line.split(None, 1)) == 2}
        head = git(cwd, "rev-parse", "--short", "HEAD")[1].strip()
        missing = []
        for rel in files:
            if rel not in held:
                selectors = sorted(sel for sel, path in located.items() if path == rel)
                missing.append(f"{rel} ({', '.join(selectors)}) is not in it")
            elif prefix + rel in dirty or rel in dirty:
                missing.append(f"{rel} differs from it")
        return StoryCommit(Detail(head), Count(len(files)), tuple(Detail(m) for m in missing))

    def story_pass(self, story: Story) -> StoryPass:
        runs, story_id = self._runs, story.id.value
        order = order_for(story.kind.value)
        folder = os.path.join(runs, story_id)
        texts = current_stage_files(runs, story_id, order)
        gaps = tuple(PassGap(HandOverName(stage_files()[s]),
                             os.path.isfile(os.path.join(folder, stage_files()[s])))
                     for s in order if s not in texts)
        planned = os.path.join(evidence_dir(runs, story_id), STORY_DIGEST)
        digest = PlannedDigest.MISSING if not os.path.isfile(planned) else \
            PlannedDigest.SAME if read_text(planned).strip() == story_digest(self.place_of(story.id).value) else PlannedDigest.CHANGED
        return StoryPass(gaps, judged_of(verdict_in(texts[stage_of(Role.JUDGES)]) if stage_of(Role.JUDGES) in texts else ""), digest,
                         judge_rows(runs, story_id))

    def outcome(self, story: Story) -> OutcomeFacts:
        cwd = self._cwd
        texts = {rel: read_text(os.path.join(cwd, rel)) for rel in production_files(cwd)}
        record = os.path.join(evidence_dir(self._runs, story.id.value), "changed.txt")
        changed: typing.Optional[typing.FrozenSet[Place]] = None
        if os.path.isfile(record) and not read_text(record).startswith(NOT_OBSERVED):
            changed = frozenset(Place(parts[1]) for parts in (line.split("\t", 1) for line in read_text(record).splitlines())
                                if len(parts) == 2 and parts[0] in ("added", "modified"))
        events = []
        for name in story.content.publishes:
            event = name.value
            declares = re.compile(rf"\b(?:class|record|interface|struct|enum|object|type)\s+{re.escape(event)}\b")
            declared = [rel for rel, text in texts.items() if declares.search(text)]
            mention = re.compile(rf"(?<!\w){re.escape(event)}(?!\w)")
            # `new X(…)`, `X.of(…)`, and - where a language constructs without `new` - a call `X(…)` (Python,
            # Kotlin) or a struct literal `X { … }` (Rust); the declaration itself is taken out first.
            constructs = re.compile(rf"\bnew\s+{re.escape(event)}\b|(?<!\w){re.escape(event)}\s*\.\s*\w+\s*\("
                                    rf"|(?<![\w.]){re.escape(event)}\s*[({{]")

            def raises(rel: str, text: str) -> bool:
                # The event's own file (`TaskCompleted.java`) never raises it: its factory names it, nothing else does.
                # An import, using or package line names it without raising it. A declaring file raises it where the
                # event is nested in it (the aggregate) and constructed there — `new TaskCompleted(…)`,
                # `TaskCompleted.of(…)`.
                if os.path.splitext(os.path.basename(rel))[0] == event.rsplit(".", 1)[-1]:
                    return False
                body = IMPORT_LINE.sub("", text)
                return bool(constructs.search(declares.sub("", body))) if rel in declared else bool(mention.search(body))
            raising = [rel for rel, text in texts.items() if raises(rel, text)] if declared else []
            events.append(OutcomeEventPlaces(name, tuple(Place(d) for d in declared), tuple(Place(r) for r in raising)))
        return OutcomeFacts(tuple(events), changed)

    def document(self, story: StoryId) -> DocumentFacts:
        path = os.path.join(self._runs, story.value, "document.md")
        try:
            text = read_text(path)
        except GateError as error:
            return DocumentFacts(Place(path), Detail(str(error)), False, Count(0), (), ())
        if needs_human_ids(text) is not None:
            return DocumentFacts(Place(path), None, True, Count(0), (), ())
        section: typing.Optional[str] = None
        missing: typing.List[str] = []
        unsourced: typing.List[str] = []
        files = 0
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("## "):
                section = stripped[3:].strip().lower()
                continue
            cells = row_cells(stripped)
            if len(cells) < 3 or cells[0].lower() in ("term", "file") or set(cells[0]) <= {"-", " "}:
                continue
            name, source = cells[0].strip("`"), cells[-1]
            if section == "documents updated" and name.strip().lower() in NOTHING:
                if not source:
                    unsourced.append("the row saying nothing was updated (no `Verified by`)")
                continue
            if section == "documents updated":
                files += 1
                target = bare_path(name)
                if target and not os.path.exists(os.path.join(self._cwd, target)):
                    missing.append(name)
                if not source:
                    unsourced.append(f"{name} (no `Verified by`)")
            elif section == "glossary" and not source:
                unsourced.append(f"glossary term {name!r}")
        for name in PATHLIKE.findall(text):
            target = bare_path(name)
            # A path, or a bare file name with a line (`BookId.java:8`) — that is a citation, and a citation resolves
            # from the project root or sends the reader nowhere.
            if ("/" in target or target != name) and not os.path.exists(os.path.join(self._cwd, target)):
                missing.append(name)
        return DocumentFacts(Place(path), None, False, Count(files), tuple(Detail(m) for m in missing),
                             tuple(Detail(u) for u in unsourced))

    def proposals(self, story: StoryId) -> typing.Optional[ProposalFacts]:
        plan = self._run_file(story, "plan.md")
        proposals = plan_proposals(plan) if plan is not None else []
        if not proposals:
            return None
        files = glossary_files(self._cwd, self._profile)
        if not files:
            return ProposalFacts(Count(len(proposals)), False, ())
        corpus = "\n".join(read_text(f).lower() for f in files)
        # a term is named open only under `## Not documented` of document.md — a row the pipeline pre-filled under
        # `## Glossary` names it, it does not account for it
        open_section = ""
        document = self._run_file(story, "document.md")
        collecting = False
        for line in (document or "").splitlines():
            if line.startswith("## "):
                collecting = line[3:].strip().lower() == "not documented"
                continue
            if collecting:
                open_section += line.lower() + "\n"
        missing = [term for term in proposals
                   if not any(word in corpus for word in proposal_words(term))
                   and not any(word in open_section for word in proposal_words(term))]
        return ProposalFacts(Count(len(proposals)), True, tuple(Detail(m) for m in missing))

    def reviews(self, story: StoryId) -> PerspectiveReports:
        folder = os.path.join(self._runs, story.value, "reviews")
        read: typing.List[str] = []
        missing: typing.List[str] = []
        malformed: typing.List[str] = []
        for name, _carrier in perspectives_of(self._profile):
            path = os.path.join(folder, f"{name}.md")
            if not os.path.isfile(path):
                missing.append(name)
                continue
            text = read_text(path).lower()
            if not any(rank in text for rank in REVIEW_RANKS) and "nothing found" not in text \
                    and "no finding" not in text:
                malformed.append(name)
                continue
            read.append(name)
        known = {name for name, _carrier in perspectives_of(self._profile)}
        judge = os.path.join(self._runs, story.value, "judge.md")
        named = [row[0].strip().lower() for row in confirmed_defects(read_text(judge))] if os.path.isfile(judge) else []
        unknown = sorted({n or "—" for n in named if n not in known})
        return PerspectiveReports(tuple(Detail(r) for r in read), tuple(Detail(m) for m in missing),
                           tuple(Detail(m) for m in malformed), tuple(Detail(u) for u in unknown))

    def finding_classes(self, story: StoryId) -> typing.Tuple[ClassedFinding, ...]:
        judge = os.path.join(self._runs, story.value, "judge.md")
        if not os.path.isfile(judge):
            return ()
        text = read_text(judge)
        return tuple(ClassedFinding(Detail(row[1]), Detail(target), Detail(kind), Detail(qualifier))
                     for row, (target, kind, qualifier) in zip(confirmed_defects(text), confirmed_classes(text)))

    def pipeline(self, story: StoryId) -> PipelineFacts:
        records = sorted(glob.glob(os.path.join(evidence_dir(self._runs, story.value), "changed-*.txt")))
        if not records:
            return PipelineFacts(Place(PIPELINE_DIR), None)
        touched = sorted({line.split("\t", 1)[1] for record in records for line in read_text(record).splitlines()
                          if "\t" in line and line.split("\t", 1)[1].startswith(PIPELINE_DIR)})
        return PipelineFacts(Place(PIPELINE_DIR), tuple(Place(t) for t in touched))

    def guarded(self, story: StoryId) -> GuardedFacts:
        changed = story_changed(self._cwd, self._runs, story.value, self._checkouts)
        return GuardedFacts(guarded_set(self._profile), announced_changes(self._runs, story.value),
                            tuple(Place(p) for p in changed) if changed is not None else None)

    def integration(self, story: StoryId) -> Integration:
        cwd, runs, story_id = self._cwd, self._runs, story.value
        home = Detail(HOME_VARIABLE)
        if not in_worktree(cwd):
            return Integration(False, home, False, Detail(""), (), (), False)
        if not integration_target(runs, story_id):
            return Integration(True, home, False, Detail(""), (), (), False)
        target = merge_target(runs, story_id, cwd)
        _code, unmerged = git(cwd, "diff", "--name-only", "--diff-filter=U")
        if unmerged.strip():
            return Integration(True, home, True, Detail(target),
                               tuple(Place(p) for p in unmerged.split()), (), False)
        code, changed = git(cwd, "diff", "--name-only", f"{target}...HEAD")
        marked = []
        for rel in changed.split("\n") if code == 0 else []:
            full = os.path.join(cwd, rel.strip())
            if rel.strip() and os.path.isfile(full):
                with contextlib.suppress(OSError, UnicodeDecodeError):
                    with open(full, encoding="utf-8") as handle:
                        if CONFLICT_MARKER.search(handle.read()):
                            marked.append(Place(rel.strip()))
        tip = git(cwd, "rev-parse", target)[1].strip()
        parent = git(cwd, "rev-parse", "HEAD~1")[1].strip() if git(cwd, "rev-parse", "HEAD")[1].strip() != tip else tip
        moved = bool(tip and parent and tip != parent)
        return Integration(True, home, True, Detail(target), (), tuple(marked), moved)

    def main_tests(self, story: StoryId) -> typing.Optional[MainTests]:
        cwd, runs, story_id = self._cwd, self._runs, story.value
        if not os.path.isfile(os.path.join(evidence_dir(runs, story_id), MAIN_TESTS)):
            return None
        lost = main_tests_lost(cwd, runs, story_id)
        adapted = tuple(MainTestLines(Place(rel), tuple(Detail(line) for line in lines))
                        for rel, lines in main_tests_adapted(cwd, runs, story_id))
        waived = []
        for rel, _lines in main_tests_lost(cwd, runs, story_id, waive=False):
            ids = main_tests_waiver(cwd, story_id, rel)
            if ids:
                waived.append((Place(rel), tuple(RecordId(i) for i in ids)))
        return MainTests(adapted, tuple(waived), Detail(lost_text(lost) if lost else ""),
                         Detail(integration_target(runs, story_id) or "the main line"))

class DecisionStampFiles(DecisionStamps):
    """The decision records beside the story and its `## Assumptions`, the journal under the run folder <runs>."""

    def __init__(self, runs: str, epics: str) -> None:
        self._runs = runs
        self._epics = epics

    def regard(self, story: StoryId) -> Place:
        where = find_story(self._epics, story.value)
        regard_gate_line(where, self._runs)
        return Place(shown(where))


class MainLineEvidence(StageEvidenceFiles):
    """The evidence at the integrate gate: the spec as the main line holds it now. With claims on a remote the main
    line is the remote's, merged into this worktree — its epics and spec read from the worktree (WP-93 D)."""

    def _main_line(self) -> typing.ContextManager[None]:
        return places_in(self._cwd) if claim_config_here(factory_home() or self._cwd) else contextlib.nullcontext()

    def spec_delta(self, story: Story) -> typing.Optional[SpecDelta]:
        with self._main_line():
            return super().spec_delta(story)

    def _shape_base(self, story: Story) -> str:
        """At the integrate gate the story is held against the main line as it is now, not as it started."""
        return merge_target(self._runs, story.id.value, self._cwd)

    def spec_backing(self, story: Story) -> typing.Optional[Detail]:
        with self._main_line():
            return super().spec_backing(story)



def spec_shapes() -> typing.List[str]:
    """Every context's spec problems under the spec folder as it is placed now, each naming its context's file."""
    spec = place("spec")
    return [problem for name in (sorted(os.listdir(spec)) if os.path.isdir(spec) else [])
            if os.path.isdir(os.path.join(spec, name)) for problem in lint_context(name)]
