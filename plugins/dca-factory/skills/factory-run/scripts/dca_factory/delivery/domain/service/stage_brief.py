"""What a stage is told for one story — its brief: the stage as the workflow has it, the told rules that hold for it and
the story's kind in the order the stage reads them, the gate rules it is measured by, the skills that carry its craft.
Decided over the workflow and the rules, never over a skill's text: the same story and stage give the same brief."""

from __future__ import annotations

import enum
import re
import typing

from ....building_blocks import DomainService, Value
from ..model.jump import RuleId
from ..model.stack_profile import SkillName
from ..model.reach import ShellHead
from ..model.stage import (Elsewhere, HandOver, HandOverField, RefusalClass, Stage, StageName, StageText, StoryKind,
                           Window)
from ..model.story_words import Place
from ..model.workflow import Workflow
from ..model.workflow_rule import OutcomeState, ProcessName, RulePart, RuleText, WorkflowRule


class CarrierRole(enum.Enum):
    """What a skill the profile names does for a stage."""

    CRAFT = "craft"          # the stage's craft (`carrier.<stage>`)
    GUARD = "guard"          # the guard over production code (`carrier.guard`)
    FRONTEND = "frontend"    # the frontend craft over pages, templates, stylesheets and client scripts (`carrier.frontend`)
    RULES = "rules"          # a rule set the project writes and is checked by — the review's (`rule_sets:`)
    KNOWLEDGE = "knowledge"  # the method's knowledge, asked where in doubt (`knowledge`)


class Carrier(Value):
    role: CarrierRole
    skill: SkillName


class Told(Value):
    """One told rule as the stage reads it: its words under the section they stand in."""

    rule: RuleId
    section: typing.Optional[RuleText]
    words: RuleText


class Measure(Value):
    """A gate rule the stage's work is measured by: when it applies, and what a refusal by it says."""

    rule: RuleId
    when: RuleText
    refused: typing.Optional[RuleText]


#: How a tool holds a command to the shell a run has — said wherever the shell is offered, the prompt and the brief.
SHELL_CHECKED = ("One plain command per call, from where you work, with paths inside the project: the tool checks every "
                 "part of a command — a pipe into another command, `&&`, a loop, a variable or `$(…)`, a redirect, a "
                 "script on stdin, an absolute path — and refuses what is not listed before it runs, a turn spent. "
                 "Change files with the editor tools; read with Read, list with Glob, search with Grep.")


class Way(Value):
    """Where the stage table sends a refusal class for the brief's story: a stage, or nobody's — a person (`to` None)."""

    refusal: RefusalClass
    meaning: StageText
    to: typing.Optional[StageName]


class Brief(Value):
    stage: StageName
    kind: StoryKind
    about: typing.Optional[StageText]
    writes: typing.Optional[HandOver]
    window: typing.Optional[Window]
    #: what every stage is told, as it reads it: every stage's frame, each rule's words where its marker stands — a rule
    #: that does not hold for the kind left out, a section left without any rule left out whole —, then the told rules
    #: of every stage no frame places
    common: StageText
    #: what this stage is told beyond it, read the same way: its own frame, then its own told rules no frame places
    own: StageText
    told: typing.Tuple[Told, ...]
    measured: typing.Tuple[Measure, ...]
    carriers: typing.Tuple[Carrier, ...]
    #: the gate rules every gate of the story's kind holds it to — preconditions the stage's own work rarely decides,
    #: named by their ids alone and left out of <measured>
    held_everywhere: typing.Tuple[RuleId, ...] = ()
    #: the stage table's shell for the stage, beside the gate, the cli and the profile's commands
    shell: typing.Tuple[ShellHead, ...] = ()
    #: the refusal classes the stage may name, and where the table sends each for the story's kind
    ways: typing.Tuple[Way, ...] = ()
    #: the refusal classes the table sends to this stage for the story's kind
    taken: typing.Tuple[Way, ...] = ()
    #: the fields of its hand-over's block, as the stage table declares them
    carries: typing.Tuple[HandOverField, ...] = ()

    @property
    def said(self) -> StageText:
        """All the stage is told: what every stage is, then its own."""
        return StageText("\n\n".join(p.value for p in (self.common, self.own) if p.value.strip()))


class StageBrief(DomainService):
    """The brief of a stage, over the stages of <workflow>."""

    def __init__(self, workflow: Workflow) -> None:
        self._workflow = workflow

    def of(self, stage: StageName, kind: StoryKind, rules: typing.Sequence[WorkflowRule],
           measured_by: typing.Sequence[RuleId], carriers: typing.Sequence[Carrier],
           everywhere: typing.AbstractSet[RuleId] = frozenset()) -> Brief:
        """The brief of <stage> for a story of <kind>: the frames with the told rules of <rules> that hold there, a
        told rule no frame places after them, the gate rules <measured_by> in their order — those of <everywhere>,
        which every gate of the kind holds, marked as such."""
        found = self._workflow.stage(stage)
        if found is None:
            raise ValueError(f"the workflow has no stage {stage.value}")
        if kind not in found.kinds:
            raise ValueError(f"a {kind.value} story does not run the {stage.value} stage")
        held = {r.id: r for r in rules if r.part is RulePart.TOLD and r.in_force and r.told is not None
                and holds(r, stage, kind)}
        placed = {r.id for r in rules if r.part is RulePart.TOLD}
        framed = [expanded(frame, held, placed) if frame is not None else None
                  for frame in (self._workflow.every_stage, found.frame)]
        in_frames = {rule_id for done in framed if done is not None for rule_id in done[1]}
        rest = sorted((r for r in held.values() if r.id not in in_frames and not placed_in(r, self._workflow, found)),
                      key=lambda r: (r.see.value if r.see else "", r.order.value if r.order else 0, r.id.value))
        common: typing.List[str] = []
        own: typing.List[str] = []
        order: typing.List[RuleId] = []
        for done, parts, rules_of in ((framed[0], common, [r for r in rest if not r.stages]),
                                      (framed[1], own, [r for r in rest if r.stages])):
            if done is not None:
                parts.append(done[0].value)
                order += done[1]
            if rules_of:
                parts.append("\n\n".join(rest_text(r).value for r in rules_of))
                order += [r.id for r in rules_of]
        by_id = {r.id: r for r in rules}
        measured = [by_id[rule_id] for rule_id in measured_by if rule_id in by_id
                    and by_id[rule_id].in_force and holds(by_id[rule_id], stage, kind)]
        return Brief(stage, kind, found.about, found.hand_over, found.window,
                     StageText("\n\n".join(p for p in common if p.strip())),
                     StageText("\n\n".join(p for p in own if p.strip())),
                     tuple(Told(held[i].id, held[i].section, held[i].told or RuleText("")) for i in order
                           if i in held),
                     tuple(Measure(r.id, r.when, refused_by(r)) for r in measured if r.id not in everywhere),
                     tuple(carriers),
                     tuple(r.id for r in measured if r.id in everywhere),
                     self._workflow.shell((stage,)), self._ways(found, kind), self._taken(found, kind),
                     found.carries if found.hand_over is not None else ())

    def _ways(self, stage: Stage, kind: StoryKind) -> typing.Tuple[Way, ...]:
        """The classes <stage> may name — its own, and every class the table routes to no stage, which any stage may
        name — each with where the table sends it for <kind>; none for a workflow that routes no class."""
        if self._workflow.routing is None:
            return ()
        named = list(stage.raises) + [r for r in RefusalClass if self._workflow.elsewhere(r) is not None
                                      and r not in stage.raises]
        return tuple(Way(r, self._workflow.meaning(r) or StageText(""),
                         self._workflow.taker(kind, r)
                         or (stage.name if self._workflow.elsewhere(r) is Elsewhere.ROUND else None)) for r in named)

    def _taken(self, stage: Stage, kind: StoryKind) -> typing.Tuple[Way, ...]:
        """The classes the table sends to <stage> for <kind> — what a round sent here names."""
        return tuple(Way(t.refusal, self._workflow.meaning(t.refusal) or StageText(""), stage.name)
                     for t in stage.takes if kind in t.kinds)

    def told_to(self, process: ProcessName, rules: typing.Sequence[WorkflowRule]) -> StageText:
        """What a process beside the stages is told — the reviewers: the told rules that name it, and nothing else of
        what every stage is told; the rest is the stages' and never reaches it."""
        held = sorted((r for r in rules if r.part is RulePart.TOLD and r.in_force and r.told is not None
                       and process in r.processes),
                      key=lambda r: (r.order.value if r.order else 0, r.id.value))
        return StageText("\n\n".join(rest_text(r).value for r in held))

    def every_stage(self, rules: typing.Sequence[WorkflowRule]) -> StageText:
        """What every stage is told, for a session that works no stage — a request: every stage's frame with the told
        rules of <rules> that name no stage and no kind, then those no frame places."""
        held = {r.id: r for r in rules if r.part is RulePart.TOLD and r.in_force and r.told is not None
                and not r.stages and not r.kinds and not r.processes}
        placed = {r.id for r in rules if r.part is RulePart.TOLD}
        frame = self._workflow.every_stage
        parts: typing.List[str] = []
        used: typing.Tuple[RuleId, ...] = ()
        if frame is not None:
            text, used = expanded(frame, held, placed)
            parts.append(text.value)
        rest = sorted((r for r in held.values() if r.id not in used),
                      key=lambda r: (r.see.value if r.see else "", r.order.value if r.order else 0, r.id.value))
        if rest:
            parts.append("\n\n".join(rest_text(r).value for r in rest))
        return StageText("\n\n".join(p for p in parts if p.strip()))


MARKER = re.compile(r"^\s*<!--\s*rule:\s*(\S+)\s*-->\s*$")
HEADING = re.compile(r"^(#{1,6})\s")


def expanded(frame: StageText, held: typing.Mapping[RuleId, WorkflowRule],
             placed: typing.AbstractSet[RuleId]) -> typing.Tuple[StageText, typing.Tuple[RuleId, ...]]:
    """<frame> with each marker's rule words in place where the rule holds (<held>), left out where it does not, and
    every section whose rules all were left out left out whole — a section with no rule stays as it is."""
    blocks: typing.List[typing.Tuple[int, typing.List[str]]] = [(0, [])]
    fenced = False
    for line in frame.value.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        heading = HEADING.match(line) if not fenced else None
        if heading:
            blocks.append((len(heading.group(1)), [line]))
        else:
            blocks[-1][1].append(line)
    out: typing.List[str] = []
    used: typing.List[RuleId] = []
    dropping: typing.Optional[int] = None
    for level, lines in blocks:
        if dropping is not None and level and level <= dropping:
            dropping = None
        if dropping is not None:
            continue
        marked = [RuleId(m.group(1)) for m in (MARKER.match(line) for line in lines) if m]
        kept = [rule_id for rule_id in marked if rule_id in held]
        if marked and not kept and level:
            dropping = level
            continue
        for line in lines:
            mark = MARKER.match(line)
            if mark is None:
                out.append(line)
                continue
            rule_id = RuleId(mark.group(1))
            if rule_id in held:
                told = held[rule_id].told
                out += [line, told.value if told is not None else ""]
                used.append(rule_id)
            elif rule_id not in placed:
                out.append(line)
    return StageText("\n".join(out).strip("\n")), tuple(used)


def placed_in(rule: WorkflowRule, workflow: Workflow, stage: Stage) -> bool:
    """Whether a frame of <workflow> places <rule> — at <stage> or everywhere."""
    marker = f"<!-- rule: {rule.id.value} -->"
    frames = [workflow.every_stage, stage.frame]
    return any(f is not None and marker in f.value for f in frames)


def rest_text(rule: WorkflowRule) -> StageText:
    """A told rule no frame places: its words under its section, and where the rest of it stands."""
    where = rule.see.value if rule.see else ""
    head = f"### {rule.section.value}\n\n" if rule.section else ""
    more = f"\n\n(The rest of it: `{where}`.)" if where else ""
    return StageText(f"{head}<!-- rule: {rule.id.value} -->\n{rule.told.value if rule.told else ''}{more}")


def holds(rule: WorkflowRule, stage: StageName, kind: StoryKind) -> bool:
    """A rule holds at <stage> for <kind> unless it names other stages or other kinds — or names only processes beside
    the stages (the reviewers), which are told it on their own (`told_to`)."""
    return (stage in rule.stages if rule.stages else not rule.processes) and (not rule.kinds or kind in rule.kinds)


def written(brief: Brief, told: StageText, every_stage: typing.Optional[Place] = None) -> StageText:
    """<brief> in the order a stage works it: what the stage is, the skills it loads, what it is told (<told> — all of
    it, or its own part after a pointer to <every_stage>, what every stage is told) and what its gate holds it to."""
    lines = [f"# The {brief.stage.value} stage — a {brief.kind.value}", ""]
    if brief.about:
        lines += [brief.about.value, ""]
    if brief.writes:
        lines += [f"It writes `{brief.writes.value}`" + (f", carried by the shared {brief.window.value}"
                                                         if brief.window else "") + ".", ""]
    if every_stage:
        lines += [f"What every stage is told stands in `{every_stage.value}`: read it before this brief.", ""]
    if brief.carriers:
        lines += ["## The skills you load", ""]
        lines += [f"- {c.role.value}: the `{c.skill.value}` skill" for c in brief.carriers]
        lines.append("")
    lines += ["## What you do", "", told.value, ""]
    lines += [part.value for part in (block_said(brief), shell_said(brief), ways_said(brief)) if part.value]
    if brief.measured or brief.held_everywhere:
        lines += ["## What the gate holds you to", ""]
        lines += [f"- `{m.rule.value}` — when: {m.when.value}" + (f"; refused: {m.refused.value}" if m.refused else "")
                  for m in brief.measured]
        if brief.held_everywhere:
            lines += ["- and what every gate holds a story to: "
                      + ", ".join(f"`{rule.value}`" for rule in brief.held_everywhere)
                      + f" (`--contract {brief.stage.value}` says what each refuses)"]
        lines.append("")
    return StageText("\n".join(lines).rstrip("\n") + "\n")


def refused_by(rule: WorkflowRule) -> typing.Optional[RuleText]:
    return next((o.said for o in rule.outcomes if o.state is OutcomeState.FAIL), None)


#: What each field of a hand-over's block holds, in the words a stage reads.
FIELD_SAID = {
    HandOverField.BRIEF: "`brief: <digest>` — the digest the brief you were given ends with; the runner writes it, keep it",
    HandOverField.NEEDS_HUMAN: "`needs_human:` — a `- <story>-<nn>` line per decision record you wrote and stop for; "
                               "empty while you ask nobody",
    HandOverField.CONTRADICTION: "`contradiction: <what cannot all hold>` — only where the specification contradicting "
                                 "itself is why you ask",
    HandOverField.APPLIED: "`applied:` — a `- <story>-<nn>` line per answered record you applied, beside where your "
                           "file says how",
    HandOverField.BACK: "`back: <class>` — the refusal class of a finding the stage table sends elsewhere (below); "
                        "empty otherwise",
    HandOverField.VERDICT: "`verdict: pass | changes-requested | story-conflict` — exactly one",
    HandOverField.CAUSES: "`causes:` — a `- <why the failure could happen, and where it is fixed>` line per fix of a round",
    HandOverField.DOCUMENTS: "`documents:` — an indented `<path from the project root>: <the file read or the command "
                             "run to verify it>` line per document updated; `none: <what you read>` where nothing needed "
                             "updating",
    HandOverField.UNDOCUMENTED: "`undocumented:` — an indented `<term>: <what it waits for>` line per proposed term left "
                                "out of a glossary, the term as the plan wrote it",
}


def block_said(brief: Brief) -> StageText:
    """The fields the stage's hand-over carries in its block — from the stage table, the one place that says them."""
    if not brief.carries:
        return StageText("")
    return StageText("\n".join(["## Your hand-over's block", "",
                                 "Your hand-over begins with its block — front matter between two `---` lines, which the "
                                 "skeleton writes with every field empty. The factory reads these fields and nothing "
                                 "else of your file: a fact said only in prose is a fact nobody reads. An absent "
                                 "field is empty; write no field that is not listed.", ""]
                                + [f"- {FIELD_SAID[field]}" for field in brief.carries] + [""]))


def shell_said(brief: Brief) -> StageText:
    """The shell the stage has, as the stage table gives it — the same rows its tool's allow-list is written from."""
    if not brief.shell:
        return StageText("")
    return StageText("\n".join(["## The shell you have", "",
                                 "Beside the gate, the cli and the profile's commands as the prompt names them: "
                                 + ", ".join(f"`{head.value}`" for head in brief.shell)
                                 + " — each with any arguments after it. " + SHELL_CHECKED, ""]))


def ways_said(brief: Brief) -> StageText:
    """Where a finding the stage cannot settle goes, and what a round sent here asks — each class where the stage
    table routes it for the story's kind, never a stage the stage chooses."""
    lines: typing.List[str] = []
    if brief.ways:
        lines += ["## Where a finding goes", "",
                  "A finding whose class goes to another stage is never settled here: write it in your hand-over — "
                  "what, where, why, how you showed it — with `back: <class>` in its block, and stop that work; the run "
                  "counts a round and sends the story where the stage table routes the class for this story's kind." + (
                      " In a session carrying the stage it goes to, take that stage again in this session, its gate "
                      "included, then go on — the run checks it." if brief.window is not None else ""), ""]
        for way in brief.ways:
            if way.to is None:
                where = "a person: a decision record, named in the block's `needs_human:` — only a decision goes to a person"
            elif way.to == brief.stage:
                where = "this stage: settle it here, no `back:`"
            else:
                where = f"the {way.to.value} stage"
            lines.append(f"- `{way.refusal.value}` — {way.meaning.value} → {where}")
        lines.append("")
    if brief.taken:
        lines += ["## A round sent here", "",
                  "A hand-over the prompt names says `back: <class>` in its block for a class the stage table sends here: fix "
                  "exactly the findings of that class it names, nothing else.", ""]
        lines += [f"- `{way.refusal.value}` — {way.meaning.value}" for way in brief.taken]
        lines.append("")
    return StageText("\n".join(lines))
