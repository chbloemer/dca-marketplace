"""A rule of the workflow: what a gate check, a pass action or a runner's decision holds a story to, how it can come
out, and where each outcome sends the story — loaded from the rules' repository, bound by its id to the code that
checks or decides it.

    GATE-<CHECK>        what a gate check holds — one rule per name it reports under (`GATE-HAPPY-PATH` under `plan`)
    RUN-<AREA>-<n>      what the runner decides — the route, the rounds, the schedule, the requests, the tools
    STAGE-<STAGE>-<n>   what a stage is told — its words, the section they stand under, the stages and kinds it holds for

An id is stable: a rule that goes stays, retired, with the reason, as the rule libraries keep theirs.
"""

from __future__ import annotations

import enum
import re
import typing

from ....building_blocks import AggregateRoot, Value
from .jump import Jump, RuleId, Target
from .stage import StageName, StoryKind
from .verdict import CheckName

#: `disabled:` begins with the day the rule was switched off.
DISABLED_SINCE = re.compile(r"^\d{4}-\d{2}-\d{2}\b")


class RulePart(enum.Enum):
    """What binds the rule: a gate check, what a passing gate does, a decision — or what a stage is told, which no code
    binds: the stage reads it."""

    CHECK = "check"
    PASS = "pass"
    DECISION = "decision"
    TOLD = "told"


class OutcomeState(enum.Enum):
    """How a rule can come out, in the order a reader takes them: `ask` writes a decision record and stops."""

    PASS = "pass"
    FAIL = "fail"
    SKIP = "skip"
    NOTE = "note"
    WAIT = "wait"
    ASK = "ask"


class RuleText(Value):
    """A rule's words for a person: when it applies, why it exists, what an outcome means, why it was retired."""

    value: str


class Written(Value):
    """Where the rule is written, as a person finds it — `workflow/rules/gate/GATE-RED-PROOF.md`."""

    value: str


class RuleOrder(Value):
    """Where a told rule stands among the others its skill carries — the order a stage reads them in."""

    value: int

    def __post_init__(self) -> None:
        if self.value < 1:
            raise ValueError(f"order {self.value}: a told rule's place counts from 1")


class Outcome(Value):
    """One way the rule comes out: what it means, and where it sends the story — none: where it was. Whether a target
    is a stage is the workflow's question (`WorkflowRule.unknown_targets`)."""

    state: OutcomeState
    said: RuleText
    goes: typing.Tuple[Target, ...] = ()


class Restart(Value):
    """Where a rule starts a story's run again — a re-entry, not a jump back: no round is spent and no stage sends it
    there; the run begins anew at <stage>, `when` says on what."""

    stage: StageName
    when: RuleText


class RuleGroup(Value):
    """A group of told rules: one section of one stage's brief — of what every stage is told where no stage is named.
    A bench removes one group at a time to see whether the model still needs it."""

    stage: typing.Optional[StageName]
    section: RuleText

    def covers(self, rule: WorkflowRule) -> bool:
        """Whether <rule> is a told rule of this group."""
        if rule.part is not RulePart.TOLD or rule.section is None \
                or rule.section.value.strip().lower() != self.section.value.strip().lower():
            return False
        return self.stage in rule.stages if self.stage is not None else not rule.stages


class RuleAnswers(Value):
    """What holds a told rule beside its sentence (`held_by:` — the gate checks and runner rules that refuse a breach,
    `lesson`, or `none: <why only the stage can do it>`), and for one written against a judge's finding class
    (`finding: <target>/<type>`) since when the stages are told it (`since: YYYY-MM-DD`) — a class the judge confirms
    again after that day was not held by the sentence."""

    finding: RuleText
    held_by: RuleText
    since: RuleText


class ProcessName(Value):
    """A process the runner starts beside the stages, which a told rule reaches by name — `review`, the reviewers."""

    value: str


class WorkflowRule(AggregateRoot[RuleId]):
    # A root without a transition, like the workflow: a rule file is changed by a person, the factory reads it whole
    # and holds its outcomes to the workflow's targets — one rule, one unit, through its repository.
    """One rule: its id, the code that binds it, when it applies, why, its outcomes — and the stages, kinds and
    report names that narrow it where it is narrower than the code that binds it. A retired rule keeps its id and
    says why, with no outcome. A disabled rule (`state: disabled`) is in force nowhere — no brief tells it, no gate
    runs its check — and says since when and why; turning it on again is one line."""

    def __init__(self, rule_id: RuleId, part: RulePart, when: RuleText, why: RuleText,
                 outcomes: typing.Sequence[Outcome] = (), reports: typing.Sequence[CheckName] = (),
                 stages: typing.Sequence[StageName] = (), kinds: typing.Sequence[StoryKind] = (),
                 retired: typing.Optional[RuleText] = None, written: typing.Optional[Written] = None,
                 told: typing.Optional[RuleText] = None, section: typing.Optional[RuleText] = None,
                 see: typing.Optional[Written] = None, order: typing.Optional[RuleOrder] = None,
                 title: typing.Optional[RuleText] = None, restart: typing.Optional[Restart] = None,
                 processes: typing.Sequence[ProcessName] = (),
                 disabled: typing.Optional[RuleText] = None, origin: typing.Optional[RuleText] = None,
                 answers: typing.Optional[RuleAnswers] = None) -> None:
        super().__init__()
        if disabled is not None and not DISABLED_SINCE.match(disabled.value):
            raise ValueError(f"rule {rule_id.value}: `disabled:` begins with the date it was disabled (YYYY-MM-DD)")
        states = [o.state for o in outcomes]
        if part is RulePart.TOLD:
            if outcomes:
                raise ValueError(f"rule {rule_id.value}: what a stage is told has no outcome")
            if retired is None and (told is None or not told.value.strip()):
                raise ValueError(f"rule {rule_id.value}: tells a stage nothing")
        elif retired is None and not outcomes:
            raise ValueError(f"rule {rule_id.value}: says no outcome")
        if len(states) != len(set(states)):
            raise ValueError(f"rule {rule_id.value}: says an outcome twice")
        self._id = rule_id
        self._part = part
        self._when = when
        self._why = why
        self._outcomes = tuple(sorted(outcomes, key=lambda o: list(OutcomeState).index(o.state)))
        self._reports = tuple(reports)
        self._stages = tuple(stages)
        self._kinds = tuple(kinds)
        self._retired = retired
        self._written = written
        self._told = told
        self._section = section
        self._see = see
        self._order = order
        self._title = title
        self._restart = restart
        self._processes = tuple(processes)
        self._disabled = disabled
        self._origin = origin
        self._answers = answers

    @classmethod
    def restore(cls, rule_id: RuleId, part: RulePart, when: RuleText, why: RuleText,
                outcomes: typing.Sequence[Outcome] = (), reports: typing.Sequence[CheckName] = (),
                stages: typing.Sequence[StageName] = (), kinds: typing.Sequence[StoryKind] = (),
                retired: typing.Optional[RuleText] = None, written: typing.Optional[Written] = None,
                told: typing.Optional[RuleText] = None, section: typing.Optional[RuleText] = None,
                see: typing.Optional[Written] = None, order: typing.Optional[RuleOrder] = None,
                title: typing.Optional[RuleText] = None, restart: typing.Optional[Restart] = None,
                processes: typing.Sequence[ProcessName] = (),
                disabled: typing.Optional[RuleText] = None, origin: typing.Optional[RuleText] = None,
                answers: typing.Optional[RuleAnswers] = None) -> WorkflowRule:
        """The workflow rule as it was kept — the one way a repository builds it."""
        return cls(rule_id, part, when, why, outcomes, reports, stages, kinds, retired, written, told, section, see, order, title,
                   restart, processes, disabled, origin, answers)

    @property
    def origin(self) -> typing.Optional[RuleText]:
        """Where a told rule came from: the commit or the work package that wrote it, `unknown` where nobody could
        find it — none where the file names none."""
        return self._origin

    @property
    def answers(self) -> typing.Optional[RuleAnswers]:
        """The judge's finding class a told rule answers, and what holds it beside the sentence — none for a rule
        that answers no finding class."""
        return self._answers

    @property
    def disabled(self) -> typing.Optional[RuleText]:
        """Since when and why the rule is switched off — none for a rule in force or retired."""
        return self._disabled

    @property
    def in_force(self) -> bool:
        """Neither retired nor disabled: a brief tells it, a gate runs its check."""
        return self._retired is None and self._disabled is None

    @property
    def processes(self) -> typing.Tuple[ProcessName, ...]:
        """The processes beside the stages a told rule reaches — told to them, and to them alone of what every stage
        is told."""
        return self._processes

    @property
    def id(self) -> RuleId:
        return self._id

    @property
    def part(self) -> RulePart:
        return self._part

    @property
    def when(self) -> RuleText:
        return self._when

    @property
    def why(self) -> RuleText:
        return self._why

    @property
    def title(self) -> typing.Optional[RuleText]:
        """The rule's name for a person, a short statement of what holds — none where the file names none."""
        return self._title

    @property
    def restart(self) -> typing.Optional[Restart]:
        """Where the rule starts the run again, and on what — none for a rule that starts nothing anew."""
        return self._restart

    @property
    def outcomes(self) -> typing.Tuple[Outcome, ...]:
        return self._outcomes

    @property
    def reports(self) -> typing.Tuple[CheckName, ...]:
        """The names a gate reports the rule under — none for a runner's decision."""
        return self._reports

    @property
    def stages(self) -> typing.Tuple[StageName, ...]:
        """Where it holds, narrower than the code that binds it; empty: wherever that code holds."""
        return self._stages

    @property
    def kinds(self) -> typing.Tuple[StoryKind, ...]:
        """The kinds it holds for, narrower than the code that binds it; empty: every kind that code holds."""
        return self._kinds

    @property
    def retired(self) -> typing.Optional[RuleText]:
        return self._retired

    @property
    def written(self) -> typing.Optional[Written]:
        return self._written

    @property
    def told(self) -> typing.Optional[RuleText]:
        """What a stage is told, word for word as it reads it — a told rule's alone."""
        return self._told

    @property
    def section(self) -> typing.Optional[RuleText]:
        """The heading a told rule stands under."""
        return self._section

    @property
    def see(self) -> typing.Optional[Written]:
        """Where the rest of a told rule stands that no frame places — a reference every reader reads."""
        return self._see

    @property
    def order(self) -> typing.Optional[RuleOrder]:
        """A told rule's place among the told rules no frame places — None where it has none."""
        return self._order

    def unknown_targets(self, targets: typing.FrozenSet[Target]) -> typing.Tuple[Target, ...]:
        """The targets its outcomes send a story to that are none of <targets> — a workflow's stages, again, stop."""
        named = {t for o in self._outcomes for t in o.goes} | ({Target(self._restart.stage.value)} if self._restart else set())
        return tuple(sorted(named - targets, key=lambda t: t.value))

    def jump(self, state: OutcomeState) -> Jump:
        """Where the rule sends the story on <state>: its targets — none where it says nothing about where."""
        found = next((o for o in self._outcomes if o.state is state), None)
        return Jump(self._id, found.goes if found is not None else ())
