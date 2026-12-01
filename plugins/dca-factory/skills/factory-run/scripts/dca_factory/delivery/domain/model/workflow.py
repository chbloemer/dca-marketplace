"""The workflow a story runs through: its stages in their order — what each one writes, which process may carry it,
which stories run it, what its gate holds it to — loaded from the workflow's repository, validated as a whole. Every
question about a stage is the workflow's; nothing else names a stage to decide on it."""

from __future__ import annotations

import re
import typing

from ....building_blocks import AggregateRoot, DomainException, Id, Value
from .journal_marks import GateVerdict, HandOverNow, JournalMarks, MarkKind, MarkName, Seq
from .jump import AGAIN, Jump, Next, RuleId, STOP, Target
from .reach import ShellHead
from .route import Around, Move, REVIEWED_KINDS, RouteStep, SKIP_REASONS
from .stage import (Elsewhere, HandOver, RefusalClass, Role, Stage, StageName, StageText, StoryKind, Trait,
                    Window)
from .story_state import Detail, HandOverText
from .workflow_rule import Written

WORKFLOW_NAME = re.compile(r"[a-z][a-z0-9-]*")


class WorkflowName(Id):
    """A workflow by its name — `delivery`, the one every story runs today."""

    value: str

    def __post_init__(self) -> None:
        if not WORKFLOW_NAME.fullmatch(self.value):
            raise ValueError(f"{self.value!r} is no workflow name")


#: The workflow every story runs.
DELIVERY = WorkflowName("delivery")


class InconsistentWorkflow(DomainException):
    """The stage files do not make one workflow: a stage named twice or after a target, a hand-over written twice or
    weighed but never written, a role given twice."""


class NotInRoute(DomainException):
    """A stage named for a story whose kind does not run it — an answer's `applies:`, a record's `stage:`, a `--from`,
    a rule's way: the kind's route in the stage table is the one answer to whether a stage exists for it, and nothing
    maps such a name onto another stage."""

    def __init__(self, kind: StoryKind, stage: StageName, route: typing.Sequence[StageName]) -> None:
        super().__init__(f"a {kind.value} runs no {stage.value or '(unnamed)'} stage — its stages: "
                         f"{' '.join(s.value for s in route)}")
        self.kind = kind
        self.stage = stage


class Routed(Value):
    """A refusal class sent to no stage: to a person, or once more to the stage that found it."""

    refusal: RefusalClass
    to: Elsewhere


class Meaning(Value):
    """What a refusal class means, in the words a stage reads in its brief."""

    refusal: RefusalClass
    words: StageText


class Routing(Value):
    """What the stage table says for every stage at once: the shell every stage has, the refusal classes it routes to
    no stage, and what each class means. Every class has its meaning and, for every kind a stage runs for, exactly one
    route — a stage that takes it, a person or a round."""

    shell: typing.Tuple[ShellHead, ...] = ()
    elsewhere: typing.Tuple[Routed, ...] = ()
    meanings: typing.Tuple[Meaning, ...] = ()


class MissingRole(DomainException):
    """The factory asked for a stage by its role, and no stage of the workflow plays it."""

    def __init__(self, name: WorkflowName, role: Role) -> None:
        super().__init__(f"workflow {name.value}: no stage is `role: {role.value}`")
        self.role = role


class Workflow(AggregateRoot[WorkflowName]):
    """The stages in their order: each name once, each hand-over written by one stage, each hand-over a gate weighs
    written by a stage of it, each role played by one stage. Where each stage is written, as a person finds it, where
    the repository says.

    An aggregate root without a transition and without events: the stage files are changed by a person, never by
    the factory, so nothing here changes state — but the invariants above hold across every stage at once, and a
    workflow is loaded and checked as one unit through its repository. That is the consistency boundary the root
    marks."""

    def __init__(self, name: WorkflowName, stages: typing.Sequence[Stage],
                 written: typing.Optional[typing.Mapping[StageName, Written]] = None,
                 every_stage: typing.Optional[StageText] = None, routing: typing.Optional[Routing] = None) -> None:
        super().__init__()
        names = [s.name.value for s in stages]
        if not names:
            raise InconsistentWorkflow(f"workflow {name.value}: has no stage")
        twice = sorted({n for n in names if names.count(n) > 1})
        if twice:
            raise InconsistentWorkflow(f"workflow {name.value}: names the stage {', '.join(twice)} twice")
        reserved = [n for n in names if n in (AGAIN, STOP)]
        if reserved:
            raise InconsistentWorkflow(f"workflow {name.value}: a stage named {', '.join(reserved)} — a target, "
                                       f"not a stage")
        files = [s.hand_over.value for s in stages if s.hand_over is not None]
        shared = sorted({f for f in files if files.count(f) > 1})
        if shared:
            raise InconsistentWorkflow(f"workflow {name.value}: several stages write {', '.join(shared)}")
        unwritten = sorted({h.value for s in stages for h in s.sizes} - set(files))
        if unwritten:
            raise InconsistentWorkflow(f"workflow {name.value}: a gate weighs {', '.join(unwritten)}, which no "
                                       f"stage writes")
        roles = [s.role.value for s in stages if s.role is not None]
        given_twice = sorted({r for r in roles if roles.count(r) > 1})
        if given_twice:
            raise InconsistentWorkflow(f"workflow {name.value}: several stages are `role: {', '.join(given_twice)}`")
        self._id = name
        self._stages = tuple(stages)
        self._written = dict(written or {})
        self._every_stage = every_stage
        self._routing = routing
        broken = self._weighed_before_written() + (self._unrouted(routing) if routing is not None else [])
        if broken:
            raise InconsistentWorkflow(f"workflow {name.value}: {'; '.join(b.value for b in broken)}")

    def _weighed_before_written(self) -> typing.List[Detail]:
        """A gate that weighs a hand-over no stage up to its own has written yet, for a kind that runs it: the gate
        would read an input written after it."""
        found = []
        for kind in StoryKind:
            route = [s for s in self._stages if kind in s.kinds]
            for at, stage in enumerate(route):
                written = {s.hand_over for s in route[:at + 1] if s.hand_over is not None}
                for weighed in stage.sizes:
                    if weighed not in written and any(weighed == s.hand_over for s in route):
                        found.append(Detail(f"the {stage.name.value} gate weighs {weighed.value} before the stage "
                                            f"writing it, for a {kind.value}"))
        return found

    def _unrouted(self, routing: Routing) -> typing.List[Detail]:
        """Every refusal class without its meaning, and every class and kind without exactly one route."""
        found = [Detail(f"the refusal class {r.value} says nothing of what it means")
                 for r in RefusalClass if not any(m.refusal is r for m in routing.meanings)]
        for stage in self._stages:
            for taken in stage.takes:
                stray = sorted(k.value for k in taken.kinds - stage.kinds)
                if stray:
                    found.append(Detail(f"the {stage.name.value} stage takes {taken.refusal.value} for a "
                                        f"{', '.join(stray)} it does not run for"))
        kinds = [k for k in StoryKind if any(k in s.kinds for s in self._stages)]
        for refusal in RefusalClass:
            for kind in kinds:
                ways = [s.name.value for s in self._stages if s.taking(refusal, kind)]
                ways += [r.to.value for r in routing.elsewhere if r.refusal is refusal]
                if len(ways) != 1:
                    found.append(Detail(f"the refusal class {refusal.value} has "
                                        + (f"{len(ways)} routes ({', '.join(ways)})" if ways else "no route")
                                        + f" for a {kind.value} — one: a stage that takes it, a person or a round"))
        return found

    @classmethod
    def restore(cls, name: WorkflowName, stages: typing.Sequence[Stage],
                written: typing.Optional[typing.Mapping[StageName, Written]] = None,
                every_stage: typing.Optional[StageText] = None, routing: typing.Optional[Routing] = None) -> Workflow:
        """The workflow as it was kept — the one way a repository builds it."""
        return cls(name, stages, written, every_stage, routing)

    @property
    def id(self) -> WorkflowName:
        return self._id

    def role(self, role: Role) -> StageName:
        """The stage that plays <role>; MissingRole where none does."""
        found = next((s.name for s in self._stages if s.role is role), None)
        if found is None:
            raise MissingRole(self._id, role)
        return found

    @property
    def stages(self) -> typing.Tuple[Stage, ...]:
        """Every stage, in the workflow's order — the run order's steps first, the steps after it last."""
        return self._stages

    def stage(self, name: StageName) -> typing.Optional[Stage]:
        """The stage by its name, None for a name the workflow has no stage of."""
        return next((s for s in self._stages if s.name == name), None)

    @property
    def every_stage(self) -> typing.Optional[StageText]:
        """What every stage is told before its own — a frame like a stage's, its rules by marker."""
        return self._every_stage

    @property
    def routing(self) -> typing.Optional[Routing]:
        """What the table says for every stage at once — None for a workflow that routes no refusal class."""
        return self._routing

    # --- the route per kind: the one answer to whether a stage exists for a story, and where a refusal sends it

    def route(self, kind: StoryKind) -> typing.Tuple[StageName, ...]:
        """Every stage a story of <kind> runs, in the workflow's order — its run order, then the steps after it."""
        return tuple(s.name for s in self._stages if kind in s.kinds)

    def runs(self, kind: StoryKind, stage: StageName) -> bool:
        return stage in self.route(kind)

    def target(self, kind: StoryKind, stage: StageName) -> StageName:
        """<stage> as a place a story of <kind> may be sent to or started at; NotInRoute where the kind does not run
        it."""
        if not self.runs(kind, stage):
            raise NotInRoute(kind, stage, self.route(kind))
        return stage

    def shell(self, stages: typing.Iterable[StageName] = ()) -> typing.Tuple[ShellHead, ...]:
        """The commands the shell of a process carrying <stages> has: what every stage's has, then each stage's own —
        what its prompt and its brief offer and its tool is allowed, nothing else."""
        heads = list(self._routing.shell) if self._routing is not None else []
        for name in stages:
            found = self.stage(name)
            heads += [h for h in (found.shell if found is not None else ()) if h not in heads]
        return tuple(heads)

    def meaning(self, refusal: RefusalClass) -> typing.Optional[StageText]:
        found = next((m for m in (self._routing.meanings if self._routing else ()) if m.refusal is refusal), None)
        return found.words if found is not None else None

    def taker(self, kind: StoryKind, refusal: RefusalClass) -> typing.Optional[StageName]:
        """The stage that takes <refusal> for a story of <kind> — None where the table routes it to no stage."""
        return next((s.name for s in self._stages if s.taking(refusal, kind)), None)

    def elsewhere(self, refusal: RefusalClass) -> typing.Optional[Elsewhere]:
        """Where the table routes <refusal> when no stage takes it: a person, or a round."""
        return next((r.to for r in (self._routing.elsewhere if self._routing else ()) if r.refusal is refusal), None)

    def refused_to(self, kind: StoryKind, here: StageName, refusal: RefusalClass, rule: RuleId) -> Next:
        """Where the stage table sends a story of <kind> whose stage at <here> named <refusal>: the stage that takes
        it, the stage once more for a round, nobody's — a person — for what only a person decides."""
        taker = self.taker(kind, refusal)
        if taker is not None:
            return Next(taker, rule)
        return Next(here if self.elsewhere(refusal) is Elsewhere.ROUND else None, rule)

    def refusal_named(self, writer: StageName, text: HandOverText) -> typing.Optional[RefusalClass]:
        """The refusal class <writer>'s hand-over names on its `back:` line — None where it names none. A hand-over
        written before the classes named the stage instead (`back: test`): read as the first class the writer may
        name that the table routes to that stage for a story."""
        named = ""
        for line in text.value.splitlines():
            if line.strip().lower().startswith("back:"):
                named = line.split(":", 1)[1].strip().strip("`\"' ").lower()
                break
        if not named:
            return None
        known = next((r for r in RefusalClass if r.value == named), None)
        if known is not None:
            return known
        found = self.stage(writer)
        return next((r for r in (found.raises if found is not None else ())
                     if self.taker(StoryKind.STORY, r) == StageName(named)), None)

    def written(self, name: StageName) -> typing.Optional[Written]:
        """Where the stage is written — `workflow/stages/plan.md` —, None where the repository says nothing."""
        return self._written.get(name)

    def having(self, trait: Trait) -> typing.Tuple[Stage, ...]:
        return tuple(s for s in self._stages if trait in s.traits)

    def without(self, trait: Trait) -> typing.Tuple[Stage, ...]:
        return tuple(s for s in self._stages if trait not in s.traits)

    def in_window(self, window: Window) -> typing.Tuple[Stage, ...]:
        """The stages the shared <window> may carry, in order."""
        return tuple(s for s in self._stages if s.window is window)

    def order(self, kind: StoryKind) -> typing.Tuple[StageName, ...]:
        """The run order of a story of <kind>."""
        return tuple(s.name for s in self._stages if Trait.IN_ORDER in s.traits and kind in s.kinds)

    def briefed_at(self, name: StageName, kind: StoryKind) -> typing.Tuple[Stage, ...]:
        """The stages whose hand-over the gate after <name> holds to its brief, for a story of <kind>: <name> and the
        stages before it in the run order no gate after them checks — back to the one before that a gate checks after
        it. None where no gate runs after <name>."""
        found = self.stage(name)
        if found is None or Trait.POST_GATED not in found.traits:
            return ()
        order = [s for s in self._stages if Trait.IN_ORDER in s.traits and kind in s.kinds]
        if found not in order:
            return (found,) if found.hand_over else ()
        held = [found]
        for earlier in reversed(order[:order.index(found)]):
            if Trait.POST_GATED in earlier.traits:
                break
            held.insert(0, earlier)
        return tuple(s for s in held if s.hand_over is not None)

    def hand_over(self, name: StageName) -> typing.Optional[HandOver]:
        """The file the stage writes, None for a stage that writes none."""
        found = self.stage(name)
        return found.hand_over if found is not None else None

    # --- the current pass: a stage holds while the hand-overs its passing gate read are unchanged (`holding_by_verdicts`);
    # `written_at` is a window's own account of which files it wrote again, read from the journal's order

    def written_at(self, marks: JournalMarks, stage: StageName) -> typing.Optional[Seq]:
        """When the stage's file last held for the pass: its last write, or for a stage gated after its file a later
        pass (or hold) of its own gate; None where the file was marked an earlier pass's since."""
        row = self.stage(stage)
        if row is None or row.hand_over is None:
            return None
        name = MarkName(row.hand_over.value)
        at = marks.at(MarkKind.WROTE, name).value
        if Trait.POST_GATED in row.traits:
            gate = MarkName(stage.value)
            at = max(at, marks.at(MarkKind.PASS, gate).value, marks.at(MarkKind.HELD, gate).value)
        outdated = marks.has(MarkKind.OUTDATED, name)
        return None if outdated is not None and outdated.value > at else Seq(at)

    def holding_by_verdicts(self, order: typing.Sequence[StageName], present: typing.Mapping[StageName, HandOverNow],
                            verdicts: typing.Sequence[GateVerdict],
                            judging: typing.Optional[StageName] = None) -> typing.Tuple[StageName, ...]:
        """The stages, in run order, whose hand-over holds for the current pass, from what the gates recorded they
        judged — never from which file was written after which. A stage holds while a gate that read its hand-over let
        the story on with every hand-over up to it as it stands now: a later change of an earlier stage's file undoes
        it, a change of a later one or of the plan's amendments does not; a gated stage whose gates read it otherwise
        does not hold. A stage without a gate of its own that no gate read as it stands — before the one running now
        (<judging>, which holds by its own verdict) — holds where its content was seen written after the content of the
        stage before it; the first stage's, where nothing came before it, as it is. A stage without a file is
        passed over; the list ends before the first stage that does not hold: a pass runs in order."""
        holding: typing.List[StageName] = []
        upto: typing.List[HandOverNow] = []
        anchor = 0
        for stage in order:
            now = present.get(stage)
            if now is None:
                continue
            upto.append(now)
            if stage == judging:
                holding.append(stage)
                continue
            readers = [v for v in verdicts if v.read(now.name) is not None]
            standing = [v.seq.value for v in readers if self._judged_as_now(v, upto)]
            found = self.stage(stage)
            if standing:
                anchor = max(anchor, now.seen.value or min(standing))
            elif readers and found is not None and Trait.GATED in found.traits:
                break
            elif anchor == 0 or now.seen.value > anchor:
                anchor = max(anchor, now.seen.value)
            else:
                break
            holding.append(stage)
        return tuple(holding)

    @staticmethod
    def _judged_as_now(verdict: GateVerdict, hand_overs: typing.Sequence[HandOverNow]) -> bool:
        """Whether <verdict> read every one of <hand_overs> as it stands now."""
        for hand_over in hand_overs:
            read = verdict.read(hand_over.name)
            if read is None or not read.names(hand_over.digest):
                return False
        return True

    # --- a story's route: which stage runs how from where it starts, and where it goes once a gate, a stage or the
    # judge sent it back — decided over the stages and what the run says, never over a file

    def steps(self, kind: StoryKind, start: StageName, shared: typing.FrozenSet[Window]) -> typing.Tuple[RouteStep, ...]:
        """The stages from <start> on in the run order, each with how it runs: skipped where the kind does not run it,
        the builder's stages in one process where it is shared, the verifier's likewise — the route ends with it."""
        steps: typing.List[RouteStep] = []
        started, built = False, False
        for stage in self.having(Trait.IN_ORDER):
            started = started or stage.name == start
            if not started:
                continue
            reviewed_here = stage.name == self.reviewed_before(kind)
            carried = Window.BUILDER in shared and stage.window is Window.BUILDER and not reviewed_here
            around = {Around.PAUSE} if stage.name == start or not carried else set()
            if kind not in stage.kinds:
                why = SKIP_REASONS.get(kind, f"a {kind.value} story does not run it")
                steps.append(RouteStep(stage.name, Move.SKIP, frozenset(around), Detail(why)))
                continue
            if Trait.GATED in stage.traits and Trait.POST_GATED not in stage.traits:
                around.add(Around.GATE_BEFORE)
            if carried:
                steps.append(RouteStep(stage.name, Move.CARRIED if built else Move.BUILDER, frozenset(around)))
                built = True
                continue
            if reviewed_here:
                around.add(Around.REVIEWS)
            if Window.VERIFIER in shared and stage.window is Window.VERIFIER:
                steps.append(RouteStep(stage.name, Move.VERIFIER, frozenset(around)))
                break
            if Trait.POST_GATED in stage.traits:
                around.add(Around.GATE_AFTER)
            if stage.role is Role.JUDGES:
                around.add(Around.VERDICT)
            steps.append(RouteStep(stage.name, Move.STAGE, frozenset(around)))
        return tuple(steps)

    def applying(self, asked: StageName, applies: StageName, kind: StoryKind = StoryKind.STORY) -> StageName:
        """The stage that applies an answer: the one the answer names (`applies: test` — an answer that changes a
        test goes back to the test stage, whoever asked), else the stage that asked. Either must be a stage the kind
        runs — NotInRoute otherwise: the answer verb refuses such an `applies:` and the gate such a `stage:`, so no
        name is mapped onto another stage."""
        return self.target(kind, applies if applies.value else asked)

    def resumes_at(self, asked: StageName, applies: StageName, kind: StoryKind = StoryKind.STORY) -> StageName:
        """Where the story resumes for an answer: the earlier of the stage that asked and the one the answer names.
        A plan's question answered `applies: test` still re-plans — the plan lists the tests that change — and the
        test stage after it takes the changed expectation."""
        route = self.route(kind)
        named = self.applying(asked, applies, kind)
        return min((self.target(kind, asked), named), key=route.index)

    def reviewed_before(self, kind: StoryKind) -> typing.Optional[StageName]:
        """The stage the review perspectives run before, in processes of their own: the tidy stage, which takes the
        minor findings of its own change, where the kind runs it; else the judge; None for a kind nobody reviews."""
        if kind not in REVIEWED_KINDS:
            return None
        for role in (Role.TIDIES, Role.JUDGES):
            found = next((stage for stage in self.having(Trait.IN_ORDER) if stage.role is role and kind in stage.kinds),
                         None)
            if found is not None:
                return found.name
        return None

    def window(self, kind: StoryKind, window: Window, start: typing.Optional[StageName] = None) -> typing.Tuple[StageName, ...]:
        """The stages a shared window carries for the kind — from <start> on where one is named. The builder's window
        ends before the stage the reviews run before: the reviewers read the built change first."""
        carried, on = [], start is None
        reviewed = self.reviewed_before(kind) if window is Window.BUILDER else None
        for stage in self.in_window(window):
            on = on or stage.name == start
            if on and kind in stage.kinds and stage.name != reviewed:
                carried.append(stage.name)
        return tuple(carried)

    def red_check(self, kind: StoryKind, start: StageName, jump: Jump) -> typing.Optional[Next]:
        """Where a story that starts at <start> goes when its red proof went stale — where <jump> sends it, the stage
        that records the proof again — or None where the start does not rest on it: a stage that lists no files, the
        red stage itself, a kind that runs no tests."""
        found = self.stage(start)
        if found is None or Trait.LISTS not in found.traits or Trait.RED in found.traits:
            return None
        named = self.stage(StageName(jump.targets[0].value)) if jump.targets else None
        if named is not None and kind not in named.kinds:
            return None
        return self.jump(kind, start, jump)

    def jump(self, kind: StoryKind, here: StageName, jump: Jump) -> Next:
        """Where a rule with one way sends the story from <here>: its first target — `again` where it names none."""
        return self._to(kind, here, jump.targets[0] if jump.targets else Target(AGAIN), jump.rule)

    def chosen(self, kind: StoryKind, here: StageName, jump: Jump, chosen: Target) -> Next:
        """A target the run's facts chose among the rule's ways (the judge's `back:`): taken where the rule names it;
        one it does not name stops the run — the rule, not the run, says where a story may go."""
        if chosen not in jump.targets:
            return Next(None, jump.rule)
        return self._to(kind, here, chosen, jump.rule)

    def after_refusal(self, kind: StoryKind, refused: StageName, resumes: typing.Optional[StageName],
                      jumps: typing.Sequence[Jump], fallback: RuleId) -> Next:
        """Where a refused gate sends the story — by the rules that failed: a rule whose one way is `stop`, or a
        refusal class the stage table routes to a person, ends the run; else the earliest stage any of them names or
        the table routes a class to, or the refused stage (or the earlier one the story's state resumes at, the
        <fallback> rule's way) — an earlier stage covers the later ones."""
        stopping = next((j for j in jumps if j.targets == (Target(STOP),)), None)
        if stopping is not None:
            return Next(None, stopping.rule)
        ways = [self._to(kind, refused, target, j.rule)
                for j in jumps for target in (j.targets or (Target(AGAIN),)) if target != Target(STOP)]
        nobody = next((way for way in ways if way.stage is None), None)
        if nobody is not None:
            return nobody                       # a class the table routes to a person: the person decides first
        ways.append(Next(self.again_from(refused, resumes), fallback))
        order = self.order(kind)
        return min(ways, key=lambda way: order.index(way.stage) if way.stage in order else len(order))

    def _to(self, kind: StoryKind, here: StageName, target: Target, rule: RuleId) -> Next:
        if target == Target(STOP):
            return Next(None, rule)
        if target == Target(AGAIN):
            return Next(here, rule)
        refusal = next((r for r in RefusalClass if r.value == target.value), None)
        if refusal is not None:
            return self.refused_to(kind, here, refusal, rule)
        return Next(self.target(kind, StageName(target.value)), rule)

    def unroutable(self, kind: StoryKind, targets: typing.Iterable[Target]) -> typing.Tuple[Target, ...]:
        """The stages among <targets> a story of <kind> does not run — a rule's refusal may send a kind only along
        its own route, or name a refusal class the table routes per kind."""
        classes = {r.value for r in RefusalClass}
        return tuple(t for t in targets if t.value not in (AGAIN, STOP) and t.value not in classes
                     and not self.runs(kind, StageName(t.value)))

    def again_from(self, refused: StageName, resumes: typing.Optional[StageName]) -> StageName:
        """The stage a refused gate's round starts at: the refused stage, or an earlier one the story's state resumes
        at — whose file it reads as an earlier pass's."""
        for stage in (s.name for s in self.having(Trait.IN_ORDER)):
            if stage == refused:
                break
            if stage == resumes:
                return stage
        return refused

    def judged_back(self, kind: StoryKind, judge: HandOverText) -> StageName:
        """Where the judge's `changes-requested` sends the story: where the table routes the refusal class its `back:`
        names (a code defect where it names none) — the judge never names a stage."""
        judges = self.role(Role.JUDGES)
        return self.taker(kind, self.refusal_named(judges, judge) or RefusalClass.CODE_DEFECT) or judges

    def targets(self) -> typing.FrozenSet[Target]:
        """Every target a rule's outcome may send a story to: a stage of the workflow, a refusal class the table
        routes, `again`, `stop`."""
        return frozenset(Target(name) for name in [s.name.value for s in self._stages] + [AGAIN, STOP]
                         + [r.value for r in RefusalClass])
