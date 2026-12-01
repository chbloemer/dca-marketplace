"""The rulebook: every rule, the stage table they are placed in, and the flow of a story of each kind — per stage the
gate before it, what it is told, the gate after it, what a passing gate does and what the runner decides there."""

from __future__ import annotations

import collections
import enum
import re
import typing

from ....building_blocks import Value
from .track import TileTurn, Track, TrackTile, TrackWay, WayCost, reason_of, restarting
from .rule import (
    AGAIN, Citation, Count, Enforcement, Fired, Judged, KindName, OutcomeState, Part, Refused, Rule, RuleId, RuleState, Source,
    StageName,
    STOP, Words)


class GateTime(enum.Enum):
    """When a stage's gate runs: before the stage (the plan's), after its file is written, or not at all (the judge's
    verdict is read at the next gate)."""

    BEFORE = "before"
    AFTER = "after"
    NONE = "none"


class OrderPlace(enum.Enum):
    """A step of a kind's run order, or a step after it (adopt, integrate)."""

    IN_ORDER = "in-order"
    AFTER_ORDER = "after-order"


class StageRow(Value):
    name: StageName
    kinds: typing.Tuple[KindName, ...]
    gate: GateTime
    place: OrderPlace
    window: Words
    #: what the stage is for, and the file it is written in
    about: Words = Words("")
    source: Source = Source("")


class KindOrder(Value):
    kind: KindName
    stages: typing.Tuple[StageName, ...]


class FlowStep(Value):
    """One stage of a kind's flow, the rules in the order they come: the gate before it, what the stage is told, the
    gate after it, what a passing gate does, what the runner decides there."""

    stage: StageName
    gate: GateTime
    window: Words
    gate_before: typing.Tuple[Rule, ...]
    told: typing.Tuple[Rule, ...]
    gate_after: typing.Tuple[Rule, ...]
    passed: typing.Tuple[Rule, ...]
    decided: typing.Tuple[Rule, ...]


class Edge(Value):
    """Where an outcome of a rule at one stage sends the story: another stage (back, or on), the same one again, or
    `stop`."""

    source: StageName
    target: StageName
    rule: RuleId
    state: OutcomeState


class Way(enum.Enum):
    """How an edge of the drawn flow moves a story: on to a later step, once more into the same stage, back to an
    earlier one, to a stop (exit 1), or to a person who answers (exit 3)."""

    ON = "on"
    AGAIN = "again"
    BACK = "back"
    STOP = "stop"
    WAITS = "waits"


#: Where an edge may end beside a step — a person answers, the story is delivered — and where one may start beside a
#: step: at every gate of the flow, anywhere in the run.
WAITS, DELIVERED, EVERY_GATE, ANYWHERE = "waits", "delivered", "every-gate", "anywhere"

#: The outcomes after which a person answers rather than the run ending.
WAITING = (OutcomeState.WAIT, OutcomeState.ASK)


class Ruled(Value):
    """A rule and the outcome of it an edge stands for."""

    rule: RuleId
    state: OutcomeState


class FlowEdge(Value):
    """An edge of the drawn flow: from a step (or every gate, or anywhere) to a step, `stop`, `waits` or `delivered`,
    the way it moves the story, and the rules whose outcomes take it — none for the plain way on."""

    source: StageName
    target: StageName
    way: Way
    rules: typing.Tuple[Ruled, ...]


class FlowGraph(Value):
    """A kind's flow as a graph: its steps in order, the edges between them, and the edges every gate and the whole
    run share — said once, not at each step."""

    kind: KindName
    steps: typing.Tuple[FlowStep, ...]
    edges: typing.Tuple[FlowEdge, ...]
    every_gate: typing.Tuple[FlowEdge, ...]
    anywhere: typing.Tuple[FlowEdge, ...]


class RuleFired(Value):
    """A rule at a stage of one story, as the gate's last run there came out."""

    rule: RuleId
    stage: StageName
    state: OutcomeState


class RuleRefused(Value):
    rule: RuleId
    times: Count


class Problem(Value):
    """What does not hold in the rulebook itself, in a sentence."""

    said: Words


class RefusalRoute(Value):
    """Where the stage table sends a refusal class a rule names, for one kind: a stage, `again` (a round), `stop` (a
    person)."""

    kind: KindName
    refusal: Words
    to: StageName


class Rulebook(Value):
    """All rules, the table they are placed in, and where the table routes each refusal class per kind."""

    rules: typing.Tuple[Rule, ...]
    rows: typing.Tuple[StageRow, ...]
    orders: typing.Tuple[KindOrder, ...]
    routes: typing.Tuple[RefusalRoute, ...] = ()

    def resolved(self, kind: KindName, target: StageName, here: StageName) -> StageName:
        """<target> as a place of the kind's flow: a refusal class where the table routes it for <kind>, anything
        else as it is."""
        route = next((r for r in self.routes if r.kind == kind and r.refusal.value == target.value), None)
        if route is None:
            return target
        return here if route.to.value == AGAIN else route.to

    def active(self) -> typing.Tuple[Rule, ...]:
        return tuple(r for r in self.rules if r.state is RuleState.ACTIVE)

    def chosen(self, stage: typing.Optional[StageName], kind: typing.Optional[KindName]) -> typing.Tuple[Rule, ...]:
        """The active rules at a stage and for a kind — either left out, all of them."""
        return tuple(r for r in self.active() if (stage is None or r.holds_at(stage))
                     and (kind is None or r.holds_for(kind)))

    def kinds(self) -> typing.Tuple[KindName, ...]:
        return tuple(order.kind for order in self.orders)

    def steps(self, kind: KindName) -> typing.Tuple[StageName, ...]:
        """The kind's stages in its run order, then the steps after it that the kind takes."""
        order = next((o.stages for o in self.orders if o.kind == kind), ())
        return order + tuple(row.name for row in self.rows if row.place is OrderPlace.AFTER_ORDER and kind in row.kinds)

    def at_every_gate(self, kind: KindName) -> typing.Tuple[Rule, ...]:
        """The checks every gate of the kind's flow holds — said once, not at each stage."""
        gated = [name for name in self.steps(kind) if self.row(name).gate is not GateTime.NONE]
        return tuple(r for r in self.chosen(None, kind)
                     if r.part is Part.CHECK and gated and all(r.holds_at(name) for name in gated))

    def row(self, name: StageName) -> StageRow:
        return next(row for row in self.rows if row.name == name)

    def flow(self, kind: KindName) -> typing.Tuple[FlowStep, ...]:
        """Each step of the kind with its rules — the checks every gate holds left to `at_every_gate`."""
        everywhere = set(self.at_every_gate(kind))
        steps = []
        for name in self.steps(kind):
            row = self.row(name)
            here = [r for r in self.chosen(name, kind)]
            checks = tuple(r for r in here if r.part is Part.CHECK and r not in everywhere)
            steps.append(FlowStep(
                name, row.gate, row.window,
                checks if row.gate is GateTime.BEFORE else (),
                tuple(r for r in here if r.part is Part.INSTRUCTION),
                checks if row.gate is GateTime.AFTER else (),
                tuple(r for r in here if r.part is Part.PASS_ACTION),
                tuple(r for r in here if r.part is Part.DECISION)))
        return tuple(steps)

    def edges(self, kind: KindName) -> typing.Tuple[Edge, ...]:
        """Every place an outcome sends the story to, from the stage its rule sits at: `again` back to that stage."""
        steps = self.steps(kind)
        found = []
        for stage in steps:
            for rule in self.chosen(stage, kind):
                for outcome in rule.outcomes:
                    for target in outcome.goes:
                        to = stage if target.value == AGAIN else self.resolved(kind, target, stage)
                        if to in steps or to.value == STOP:
                            found.append(Edge(stage, to, rule.id, outcome.state))
        return tuple(found)

    def graph(self, kind: KindName) -> FlowGraph:
        """The kind's flow as a graph, from the rules alone: each outcome's place becomes an edge — on, again, back,
        stop or waits — the plain way on between the steps is added, and what every gate or the whole run holds is
        kept apart from the steps."""
        steps = self.flow(kind)
        names = [step.stage for step in steps]
        everywhere = {r.id for r in self.at_every_gate(kind)}

        def way(source: StageName, target: StageName, state: OutcomeState) -> Way:
            if target.value == STOP:
                return Way.WAITS if state in WAITING else Way.STOP
            if target == source or source.value in (EVERY_GATE, ANYWHERE):
                return Way.AGAIN
            return Way.BACK if names.index(target) < names.index(source) else Way.ON

        def ending(target: StageName, state: OutcomeState) -> StageName:
            return StageName(WAITS) if target.value == STOP and state in WAITING else target

        found: typing.Dict[typing.Tuple[str, str, Way], typing.List[Ruled]] = {}
        shared: typing.Dict[typing.Tuple[str, str, Way], typing.List[Ruled]] = {}
        for edge in self.edges(kind):
            source = StageName(EVERY_GATE) if edge.rule in everywhere else edge.source
            target = ending(edge.target, edge.state)
            if edge.rule in everywhere and target.value not in (STOP, WAITS):
                target = source
            bucket = shared if edge.rule in everywhere else found
            ruled = bucket.setdefault((source.value, target.value, way(source, edge.target, edge.state)), [])
            if Ruled(edge.rule, edge.state) not in ruled:
                ruled.append(Ruled(edge.rule, edge.state))
        for here, there in zip(names, names[1:] + [StageName(DELIVERED)]):
            found.setdefault((here.value, there.value, Way.ON), [])
        anywhere: typing.Dict[typing.Tuple[str, str, Way], typing.List[Ruled]] = {}
        for rule in self.outside():
            if not rule.holds_for(kind) or rule.stages:
                continue
            for outcome in rule.outcomes:
                for target in outcome.goes:
                    to = StageName(ANYWHERE) if target.value == AGAIN else ending(target, outcome.state)
                    anywhere.setdefault((ANYWHERE, to.value, way(StageName(ANYWHERE), target, outcome.state)),
                                        []).append(Ruled(rule.id, outcome.state))

        def built(edges: typing.Dict[typing.Tuple[str, str, Way], typing.List[Ruled]]) -> typing.Tuple[FlowEdge, ...]:
            return tuple(FlowEdge(StageName(s), StageName(t), w, tuple(r)) for (s, t, w), r in edges.items())

        return FlowGraph(kind, steps, built(found), built(shared), built(anywhere))

    def track(self, kind: KindName, limit: Count) -> Track:
        """The kind's track (`track.py`): its stages, and one way back per pair of stages its rules send a story along —
        the rules that only restart the run there left to the tile; a pass action's way starts at the delivered end."""
        graph = self.graph(kind)
        known = {r.id: r for r in self.active()}
        names = [step.stage for step in graph.steps]
        found: typing.Dict[typing.Tuple[str, str], typing.List[typing.Tuple[Rule, OutcomeState]]] = {}
        for edge in graph.edges:
            if edge.way is not Way.BACK:
                continue
            for ruled in edge.rules:
                rule = known.get(ruled.rule)
                if rule is None or restarting(rule, edge.target):
                    continue
                start = StageName(DELIVERED) if rule.part is Part.PASS_ACTION else edge.source
                found.setdefault((start.value, edge.target.value), []).append((rule, ruled.state))
        ways = []
        for (source, target), found_by in found.items():
            # the runner's own decision first: its reason labels the line, a check's refusal joins it in the tooltip
            ruled_by = sorted(found_by, key=lambda ruled: ruled[0].part is not Part.DECISION)
            reasons: typing.List[str] = []
            for rule, state in ruled_by:
                for outcome in rule.outcomes:
                    said = reason_of(outcome.said).value
                    if outcome.state is state and said not in reasons:
                        reasons.append(said)
            ways.append(TrackWay(StageName(source), StageName(target),
                                 WayCost.FREE if source == DELIVERED else WayCost.ROUND,
                                 tuple(dict.fromkeys(rule.id for rule, _state in ruled_by)), Words(" · ".join(reasons))))
        tiles = []
        for step in graph.steps:
            rounds = step.gate is GateTime.AFTER and any(
                e.source == step.stage and e.way is Way.AGAIN and any(r.state is OutcomeState.FAIL for r in e.rules)
                for e in graph.edges)
            restarts = [r for r in self.chosen(None, kind) if restarting(r, step.stage)
                        and (not r.stages or any(stage in names for stage in r.stages))]
            whens = tuple(dict.fromkeys(r.restart.when for r in restarts if r.restart is not None))
            turn = (TileTurn.DECIDES if step.gate is GateTime.NONE else TileTurn.ROUNDS if rounds else TileTurn.ONCE)
            tiles.append(TrackTile(step.stage, turn, tuple(r.id for r in restarts), whens))
        return Track(kind, tuple(tiles), tuple(ways), limit)

    def unrounded(self) -> typing.Iterator[Problem]:
        """A stage whose gate runs after it, at which no rule sends a refusal back into it: the drawn flow would have
        no round there, and a refused gate no way on."""
        for row in self.rows:
            if row.gate is not GateTime.AFTER:
                continue
            rounds = any(o.state is OutcomeState.FAIL and any(t.value in (AGAIN, row.name.value) for t in o.goes)
                         for r in self.active() if r.holds_at(row.name) for o in r.outcomes)
            if not rounds:
                yield Problem(Words(f"{row.name.value} has a gate after it, but no rule sends a refusal there "
                                    f"`again` — name it in a round rule's `stages:`"))

    def fired(self, found: typing.Tuple[Fired, ...]) -> typing.Tuple[RuleFired, ...]:
        """Each rule a finding was reported under, at the stage it was reported — a name several rules report under
        counts for each of them; a name no rule has is left out (`problems` names a rule's absence, not a story)."""
        by_name: typing.Dict[Words, typing.List[Rule]] = {}
        for rule in self.active():
            for name in rule.reports:
                by_name.setdefault(name, []).append(rule)
        return tuple(RuleFired(rule.id, item.stage, item.state)
                     for item in found for rule in by_name.get(item.check, ())
                     if not rule.stages or rule.holds_at(item.stage))

    def refused_at(self, found: typing.Tuple[Refused, ...]) -> typing.Tuple[RuleFired, ...]:
        """Each rule a stage's refusal was reported under, at that stage, once per refusal — a rule that does not
        hold at the stage is left out (a name several gates share counts where it was refused)."""
        out = []
        for item in found:
            for rule in self.active():
                if item.check in rule.reports and (not rule.stages or rule.holds_at(item.stage)):
                    out += [RuleFired(rule.id, item.stage, OutcomeState.FAIL)] * item.times.value
        return tuple(out)

    def refused(self, found: typing.Tuple[Refused, ...]) -> typing.Tuple[RuleRefused, ...]:
        """How often the gate refused for each rule's names, summed over them."""
        times: typing.Dict[RuleId, int] = {}
        for item in found:
            for rule in self.active():
                if item.check in rule.reports:
                    times[rule.id] = times.get(rule.id, 0) + item.times.value
        return tuple(RuleRefused(rule_id, Count(n)) for rule_id, n in times.items())

    def outside(self) -> typing.Tuple[Rule, ...]:
        """The active rules no stage of any flow holds: the runner's whole run, the commit hook, every stage alike."""
        staged = {row.name for row in self.rows}
        return tuple(r for r in self.active() if not any(stage in staged for stage in r.stages))

    def problems(self, citations: typing.Tuple[Citation, ...],
                 marked: typing.Tuple[Rule, ...] = ()) -> typing.Tuple[Problem, ...]:
        """An id used twice, a stage no row has, a cited id no rule has, a retired rule still written somewhere — and a
        skill that still marks a paragraph as a told rule (<marked>)."""
        found = list(self.drifted(marked)) + list(self.unrounded())
        counted = collections.Counter(r.id for r in self.rules)
        for rule_id, count in counted.items():
            if count > 1:
                written = ", ".join(r.source.value for r in self.rules if r.id == rule_id)
                found.append(Problem(Words(f"{rule_id.value} is used {count} times — {written}")))
        places = {row.name for row in self.rows}
        for rule in self.active():
            if rule.part is Part.INSTRUCTION and rule.enforcement is not Enforcement.INSTRUCTED:
                found.append(Problem(Words(f"{rule.id.value} in a skill's text — {rule.source.value}: a skill "
                                           f"carries STAGE- ids, the gate and the runner register theirs")))
            unknown = [s.value for s in rule.stages if s not in places and s.value not in OUTSIDE_PLACES]
            if unknown:
                found.append(Problem(Words(f"{rule.id.value} names no stage {', '.join(unknown)} — "
                                           f"{rule.source.value}")))
            if rule.part is Part.INSTRUCTION and rule.enforcement is Enforcement.INSTRUCTED and not rule.reason.value:
                found.append(Problem(Words(f"{rule.id.value} says no `why:` — the failure it answers, in general "
                                           f"words, or `why: unknown` — {rule.source.value}")))
            if rule.part is Part.INSTRUCTION and rule.enforcement is Enforcement.INSTRUCTED:
                found += self.unsourced(rule)
            if rule.part is not Part.INSTRUCTION and not rule.title.value:
                found.append(Problem(Words(f"{rule.id.value} has no `title:` — a person reads a rule by its name, "
                                           f"a short statement of what holds — {rule.source.value}")))
            if rule.part is not Part.INSTRUCTION and not rule.bound.value:
                found.append(Problem(Words(f"{rule.id.value} is written but no code binds it — it decides nothing; "
                                           f"bind it or retire it — {rule.source.value}")))
            classes = {r.refusal.value for r in self.routes}
            nowhere = [t.value for o in rule.outcomes for t in o.goes
                       if t not in places and t.value not in (AGAIN, STOP) and t.value not in classes]
            if rule.restart is not None and rule.restart.stage not in places:
                nowhere.append(rule.restart.stage.value)
            if nowhere:
                found.append(Problem(Words(f"{rule.id.value} goes to no stage {', '.join(nowhere)} — "
                                           f"{rule.source.value}")))
        for rule in self.rules:
            if rule.state is RuleState.DISABLED and rule.enforcement is Enforcement.RUNNER:
                found.append(Problem(Words(f"{rule.id.value} is disabled — a runner's decision cannot be switched off; "
                                           f"retire it or turn it on — {rule.source.value}")))
        known = {r.id.value: r for r in self.rules}
        for citation in citations:
            cited = known.get(citation.id.value)
            if cited is None:
                found.append(Problem(Words(f"{citation.source.value} cites {citation.id.value}, which no rule has")))
            elif cited.state is RuleState.RETIRED:
                found.append(Problem(Words(f"{citation.source.value} cites {citation.id.value}, which is retired")))
        return tuple(found)


    def unsourced(self, rule: Rule) -> typing.List[Problem]:
        """A told rule that names no origin a clean-up could classify it by, none that says what holds it beside the
        sentence, and one written against a judge's finding class that names nothing but the sentence to hold it."""
        found = []
        origin = rule.origin.value.strip()
        if not origin:
            found.append(Problem(Words(f"{rule.id.value} names no `origin:` — the commit or work package that wrote "
                                       f"it, or `origin: unknown` — {rule.source.value}")))
        elif not ORIGIN.match(origin):
            found.append(Problem(Words(f"{rule.id.value} names `origin: {origin}` — a commit id, a work package "
                                       f"(WP-<n>) or `unknown` — {rule.source.value}")))
        found += self.unheld(rule)
        if not (rule.finding.value or rule.since.value):
            return found
        held = rule.held_by.value.strip()
        gates = {r.id.value for r in self.active() if r.part is Part.CHECK}
        if not FINDING.match(rule.finding.value.strip()):
            found.append(Problem(Words(f"{rule.id.value} names `finding: {rule.finding.value}` — the judge's finding "
                                       f"class it answers, `<target>/<type>` — {rule.source.value}")))
        if held != LESSON and not (rule.holders and all(h.value in gates for h in rule.holders)):
            found.append(Problem(Words(
                f"{rule.id.value} answers the judge's finding class {rule.finding.value} and names no gate check or "
                f"lesson that holds it (`held_by: GATE-…` in force, or `held_by: {LESSON}`) — a finding that repeats "
                f"becomes a check or a lesson, never one more told sentence — {rule.source.value}")))
        if not SINCE.match(rule.since.value.strip()):
            found.append(Problem(Words(f"{rule.id.value} answers a finding class and names no `since: YYYY-MM-DD` — "
                                       f"the day the stages are first told it — {rule.source.value}")))
        return found

    def unheld(self, rule: Rule) -> typing.List[Problem]:
        """A told rule that says nothing of what holds it beside the sentence — the gate checks or runner rules that
        refuse a breach of it, `lesson`, or `none: <why only the stage can do it>` —, and one that names a holder no
        rule in force has: without it, whether a sentence repeats a check is judged by eye."""
        held = rule.held_by.value.strip()
        if not held:
            return [Problem(Words(
                f"{rule.id.value} names no `held_by:` — the gate checks or runner rules that refuse a breach of it "
                f"(`held_by: GATE-…, RUN-…`), `held_by: {LESSON}` for a finding class the lessons count, or "
                f"`held_by: {NONE} <why only the stage can do it>` — {rule.source.value}"))]
        if held.startswith(NONE):
            return [] if held[len(NONE):].strip() else [Problem(Words(
                f"{rule.id.value} says `held_by: {NONE}` and not why only the stage can do it — {rule.source.value}"))]
        if held == LESSON:
            return [] if rule.finding.value.strip() else [Problem(Words(
                f"{rule.id.value} says `held_by: {LESSON}` and names no `finding:` — the lessons count a finding "
                f"class, and only by it — {rule.source.value}"))]
        enforcing = {r.id.value for r in self.active() if r.part is not Part.INSTRUCTION}
        unknown = [h.value for h in rule.holders if h.value not in enforcing]
        if unknown or not rule.holders:
            return [Problem(Words(
                f"{rule.id.value} says `held_by: {held}` — {', '.join(unknown) or 'no rule id'} is no gate check or "
                f"runner rule in force; name what refuses a breach, `{LESSON}`, or `{NONE} <why>` — "
                f"{rule.source.value}"))]
        return []

    def unoriginated(self) -> typing.Tuple[Rule, ...]:
        """The active told rules whose `origin:` is `unknown` — nobody found what wrote them; information for the
        clean-up, never a problem."""
        return tuple(r for r in self.active() if r.part is Part.INSTRUCTION and r.origin.value.strip().lower() == UNKNOWN)

    def recurred(self, judged: typing.Tuple[Judged, ...]) -> typing.Tuple[Problem, ...]:
        """A finding class the judge confirmed again in a story begun on or after the day a told rule against it was
        first told: the sentence did not hold it — it becomes the gate check, or the check named is too weak."""
        found = []
        for rule in self.active():
            since = rule.since.value.strip()
            if rule.part is not Part.INSTRUCTION or not rule.finding.value or not SINCE.match(since):
                continue
            again = sorted({j.story.value for j in judged
                            if j.finding.value == rule.finding.value.strip() and j.began.value[:10] >= since})
            if again:
                held = rule.held_by.value or "nothing"
                found.append(Problem(Words(
                    f"{rule.id.value} is told against the finding class {rule.finding.value} since {since}, and the "
                    f"judge confirmed it again in {', '.join(again)} — the sentence did not hold it; held by {held}: "
                    f"make it a gate check that refuses the class — {rule.source.value}")))
        return tuple(found)

    def unexplained(self) -> typing.Tuple[Rule, ...]:
        """The active told rules whose `why:` is `unknown` — a bet nobody can name the failure of; information, never a
        problem."""
        return tuple(r for r in self.active() if r.part is Part.INSTRUCTION and r.reason.value.strip().lower() == UNKNOWN)

    def drifted(self, marked: typing.Tuple[Rule, ...]) -> typing.Iterator[Problem]:
        """A skill that still carries a told rule's marker: the words stand in the rule's file, placed by its stage's
        frame — a copy in a skill drifts from them."""
        for mark in marked:
            yield Problem(Words(f"{mark.id.value} is marked in {mark.source.value} — a told rule's words stand in "
                                f"its file and its stage's frame, never in a skill"))


#: The `why:` of a told rule nobody can name the failure of, the `origin:` of one nobody found the source of.
UNKNOWN = "unknown"
#: A told rule's `origin:`: a commit id, a work package, or `unknown`.
ORIGIN = re.compile(r"^(?:[0-9a-f]{7,40}|WP-\d+|unknown)$")
#: A judge's finding class as a told rule names it: `<target>/<type>`.
FINDING = re.compile(r"^[a-z][a-z-]*/[a-z][a-z-]*$")
#: The day a told rule against a finding class is first told.
SINCE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
#: `held_by:` for a class the lessons count: the learning loop proposes where its correction goes.
LESSON = "lesson"
#: `held_by:` of a told rule only a stage can keep — nothing refuses a breach of it: `none: <why>`.
NONE = "none:"


#: The places a rule may name beside the stage table: the commit hook and CI, a discovery's report.
OUTSIDE_PLACES = ("commit", "discover")
