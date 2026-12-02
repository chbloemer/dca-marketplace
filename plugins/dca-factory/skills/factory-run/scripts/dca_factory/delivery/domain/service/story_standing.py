"""Where a story stands — decided over the facts its story file and its run left, never over a clock."""

from __future__ import annotations

import typing

from ....building_blocks import DomainService
from ..model.decision_record import DecisionRecord, ANSWERED_STATES, DecisionState, RecordId, RecordKind
from ..model.stage import HandOver, Role, StageName, StoryKind
from ..model.story import ReleaseState, Story, StoryStatus
from ..model.workflow import Workflow
from ..model.story_state import (
    AcceptanceVerdict, Detail, Judged, Mark, Refusal, RunFacts, StateName, Standing, StoryMarks)
from ..model.verdict import CheckName



#: The document gate's check that the code raises the outcome event — the build adds it, not the document stage.
OUTCOME = CheckName("outcome")


class StoryStanding(DomainService):
    """A story's state and the stage it runs from: first from what the story says about itself, then — for a
    released story — from its run, over the stages of <workflow>."""

    def __init__(self, workflow: Workflow) -> None:
        self._workflow = workflow

    @staticmethod
    def before_run(story: Story, marks: StoryMarks) -> typing.Optional[Standing]:
        """Where a story stands that does not run — None for one released to run."""
        name = story.id.value
        # Before anything the story says about itself: a stage may have written it (WP-94).
        if Mark.OWNED_CHANGED in marks.marks:
            return Standing(StateName.STOPPED, None, Detail(
                f"the story or an answer changed under a stage — a person looks at "
                f"it, then `factory-cli.py --owned-confirm {name}`"))
        if story.status is StoryStatus.SUPERSEDED:
            return Standing(StateName.SUPERSEDED, None, Detail("replaced by another story"))
        # Delivered is delivered: the gate wrote it into the story, and nothing under the run folder — a refusal
        # left from an earlier round, a deleted folder — changes that.
        if story.status is StoryStatus.DELIVERED:
            by = story.delivery.by.line().value if story.delivery else ""
            return Standing(StateName.DELIVERED, None, Detail(f"claimed by {by}" if by.startswith("hand") else ""))
        # Several factories (WP-93): a story this factory published waits for its merge; one another factory
        # claimed is theirs — read off the last fetch, written only where the profile opts in.
        if Mark.PUBLISHED in marks.marks:
            return Standing(StateName.PUBLISHED, None, Detail(
                "published as its branch — waits for its merge on the remote main "
                "line; `factory.sh integrate " + name + "` publishes it again "
                "after another landed"))
        if marks.claimant:
            return Standing(StateName.CLAIMED, None, Detail(f"claimed by {marks.claimant.value}"))
        if story.release_state() is ReleaseState.UNRELEASED:
            return Standing(StateName.UNRELEASED, None, Detail(
                f"status {story.content.written_status.value} — a human releases it first"))
        return None

    def in_run(self, story: Story, run: RunFacts, records: typing.Sequence[DecisionRecord]) -> Standing:
        """Where a released story stands in its run, with its decision records."""
        texts = run.hand_overs
        order = self._workflow.order(StoryKind.STORY)
        if run.unreadable:
            return Standing(StateName.STOPPED, None, run.unreadable)
        waiting = [r.id.value for r in records if r.waits()]
        if waiting:
            return Standing(StateName.WAITING, None, Detail("decision " + ", ".join(waiting)))
        answered: typing.Dict[typing.Optional[StageName], RecordId] = {}
        resolved: typing.Dict[RecordId, typing.Optional[StageName]] = {}
        for record in records:
            if record.kind == RecordKind.ACCEPTANCE:
                resolved[record.id] = record.content.stage
                continue                             # answered through the document gate, not a stage
            facts = texts.get(record.content.stage) if record.content.stage else None
            if record.state in ANSWERED_STATES:
                resolved[record.id] = record.content.stage
            # The record's `stage:` applies the answer — usually the stage that asked, for a judge's
            # story conflict the stage the answer lands in. Until that stage's file cites the id, it is next.
            if record.state == DecisionState.ANSWERED and (
                    facts is None or facts.block.still_asks(record.id) or not facts.block.cites(record.id)):
                answered.setdefault(record.content.stage, record.id)
        # A story changed since its plan runs from plan, before any answer's stage: that stage would build on a plan
        # of the story as it was (#158). The gate's own `answered:` line takes the planned digest anew, so it does not.
        if texts and Mark.CHANGED_SINCE_PLAN in run.marks:
            return Standing(StateName.IN_PROGRESS, self._workflow.role(Role.PLANS), Detail(
                "the story changed after it was planned — every stage runs again"))
        if answered:
            stage = min(answered, key=lambda s: order.index(s) if s in order else 0)
            return Standing(StateName.RESUMABLE, stage, Detail(
                f"decision {answered[stage].value} answered — its stage applies it"))
        stuck = run.rounds.converged()
        if stuck is not None:
            return Standing(StateName.STOPPED, None, stuck)
        if Mark.PLAN_REFUSED in run.marks:
            # Repaired since: the story or its epic is not what the plan gate refused, so the plan gate asks again.
            if Mark.REPAIRED not in run.marks:
                return Standing(StateName.STOPPED, None, Detail(
                    "the plan gate refused the story's review as stale — the fresh readers read it again (a `reread` "
                    "request the factory works), then it is planned" if Mark.REREAD_ASKED in run.marks
                    else "the plan gate refused the story — the backlog needs a fix"))
            return Standing(StateName.IN_PROGRESS, self._workflow.role(Role.PLANS), Detail(
                "the story changed after the plan gate refused it — planned again"))
        judge = texts.get(self._workflow.role(Role.JUDGES))
        verdict = judge.verdict if judge else Judged.MISSING
        conflict = (judge.asks if judge else None) or ()
        if verdict is Judged.CONFLICT and conflict and all(i in resolved for i in conflict):
            applied_at = max((resolved[i] for i in conflict), key=lambda s: order.index(s) if s in order else 0)
            after = order[min(order.index(applied_at) + 1, len(order) - 1)] if applied_at in order else self._workflow.role(Role.BUILDS)
            return Standing(StateName.IN_PROGRESS, after, Detail(f"the story conflict was answered and applied at "
                                                       f"{applied_at.value if applied_at else None} — the stages "
                                                       f"after it run again"))
        for stage, facts in texts.items():
            if facts.asks and all(i in resolved for i in facts.asks):
                continue
            if facts.asks is not None:
                return Standing(StateName.STOPPED, None, Detail(
                    f"{self._file_of(stage).value} asks a person (`needs_human:`) without an open "
                    f"record"))
        if verdict is Judged.CONFLICT:
            return Standing(StateName.STOPPED, None, Detail("the judge found a story conflict"))
        if Mark.INTEGRATE_REFUSED in run.marks:
            refused = run.integrate_report.integration() if run.integrate_report else frozenset()
            if Refusal.CHECKOUT in refused and Mark.CHECKOUT_CHANGED in run.marks:
                return Standing(StateName.IN_PROGRESS, self._workflow.role(Role.INTEGRATES), Detail(
                    "the story or the main checkout changed since it could not take the story's commit — "
                    "integrated again"))
            if Refusal.CHECKOUT in refused:
                return Standing(StateName.STOPPED, None, Detail(
                    "the main checkout could not take the story's commit — see "
                    ".gate-integrate.txt; then `factory.sh run --story "
                    + story.id.value + " --from integrate`"))
            if Refusal.MOVED in refused:
                return Standing(StateName.IN_PROGRESS, self._workflow.role(Role.INTEGRATES), Detail(
                    "the main line moved on — the story is merged with "
                    "it again"))
            return Standing(StateName.IN_PROGRESS, self._workflow.role(Role.BUILDS), Detail(
                "the integrate gate refused the story on the main line — the "
                "build stage runs again"))
        if run.refused:
            first = run.refused[0]
            # A refusal over an earlier pass's file — the document gate's `story-pass` — runs on from that stage:
            # running the refused stage again changes nothing it could fix.
            before = order[:order.index(first)] if first in order else ()
            stale = [stage for stage in before if stage not in texts and stage in run.on_disk]
            if stale:
                return Standing(StateName.IN_PROGRESS, stale[0], Detail(
                    f"the {first.value} gate refused over an earlier "
                    f"pass's {self._file_of(stale[0]).value} — the story runs on from "
                    f"{stale[0].value}"))
            # The outcome event is code: the document stage cannot write it, the build can.
            if first == self._workflow.role(Role.DELIVERS) and run.document_report and OUTCOME in run.document_report.refused_checks():
                return Standing(StateName.IN_PROGRESS, self._workflow.role(Role.BUILDS), Detail(
                    "the document gate found no outcome event in the code — "
                    "the build adds it"))
            return Standing(StateName.IN_PROGRESS, first, Detail(
                f"the {first.value} gate refused — the stage runs again"))
        adopt, integrating = story.kind == StoryKind.ADOPT, Mark.WORKTREE in run.marks
        if adopt and verdict is Judged.PASS:
            if integrating and Mark.ADOPT_PASSED in run.marks:
                return Standing(StateName.IN_PROGRESS, self._workflow.role(Role.INTEGRATES), Detail(
                    "the adopt gate passed — its worktree is integrated "
                    "next"))
            return Standing(StateName.IN_PROGRESS, self._workflow.role(Role.ADOPTS), Detail(
                "the judge confirmed the tests — the adopt gate delivers it"))
        if self._workflow.role(Role.DELIVERS) in texts:
            if integrating and Mark.DOCUMENT_PASSED in run.marks:
                return Standing(StateName.IN_PROGRESS, self._workflow.role(Role.INTEGRATES), Detail(
                    "every gate passed — its worktree is integrated next"))
            if run.acceptance and run.acceptance.verdict == AcceptanceVerdict.ACCEPTED:
                accepted = run.acceptance.record.value if run.acceptance.record else None
                return Standing(StateName.RESUMABLE, self._workflow.role(Role.DELIVERS), Detail(
                    f"{accepted} accepted — the document gate delivers it"))
            return Standing(StateName.IN_PROGRESS, self._workflow.role(Role.DELIVERS), Detail(
                "document.md is written, its gate has not passed yet"))
        if not texts:
            return Standing(StateName.READY, self._workflow.role(Role.PLANS), Detail(""))
        if verdict is Judged.AGAIN:
            return Standing(StateName.IN_PROGRESS, self._workflow.judged_back(story.kind, texts[self._workflow.role(Role.JUDGES)].block),
                            Detail("the judge requested changes"))
        missing = next(stage for stage in self._workflow.order(story.kind) if stage not in texts)
        return Standing(StateName.IN_PROGRESS, missing, Detail(f"{self._file_of(missing).value} not written yet"))

    def _file_of(self, stage: StageName) -> HandOver:
        return self._workflow.hand_over(stage) or HandOver("")
