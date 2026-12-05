"""The tracker of a story's process: what its journal and its files say about where the story stands — read, never
decided here; the rounds counted."""

from __future__ import annotations

import typing

from ....building_blocks import Store
from ...domain.model.jump import Jumped, Restarted
from ...domain.model.refusal_history import RefusalHistory
from ...domain.model.stage import RefusalClass, StageName, StoryKind
from ...domain.model.judge_rows import JudgeRow
from ...domain.model.story_state import GateReport, Judged, JudgeProgress, Rounds


class StoryRunJournal(Store, typing.Protocol):
    """One story's run as its journal and its files keep it, in the checkout or the worktree the story runs in. The
    executive (`RunStoryUseCase`) reads where the story stands here and decides with the workflow."""

    def open_decisions(self, story: str) -> typing.List[str]:
        """The records of the story nobody answered yet, as a person reads their places."""
        ...

    def kind(self, story: str) -> StoryKind:
        ...

    def red_stale(self, story: str, start: StageName) -> bool:
        """The story's tests changed after the test stage saw them fail: said and journaled — the red proof is about
        an earlier version."""
        ...

    def stale_review(self, story: str) -> typing.Optional[str]:
        """The digest the story's review must name where the story was released under the review's contract and its
        `review.md` was made on an earlier text — of the story, or of a source it cites by a line its word has moved
        from; None otherwise."""
        ...

    def report(self, story: str, stage: str) -> GateReport:
        """The gate's last refusal of the stage."""
        ...

    def artefact(self, story: str, stage: str) -> str:
        """The stage's hand-over, as a person reads its place."""
        ...

    def holds(self, story: str, stage: str) -> bool:
        """The stage's hand-over exists."""
        ...

    def refused_before(self, story: str, stage: str) -> bool:
        """The stage's gate refused the story before."""
        ...

    def delivered(self, story: str) -> bool:
        ...

    def asks_human(self, story: str, stage: str) -> bool:
        """The stage's hand-over asks a person: its block names a record under `needs_human:`."""
        ...

    def refusal(self, story: str, stage: StageName) -> typing.Optional[RefusalClass]:
        """The refusal class <stage>'s hand-over names (`back: <class>`); None where it names none."""
        ...

    def repaired(self, story: str, sender: StageName, receiver: StageName) -> bool:
        """The round <sender>'s refusal asks for already ran in a shared window: <receiver>'s gate passed after
        <sender>'s hand-over was written."""
        ...

    def red_proof(self, story: str) -> bool:
        """The story's tests were seen red."""
        ...

    def red_ledger(self, story: str) -> str:
        """The red proof's place, as a person reads it."""
        ...

    def bump(self, story: str) -> Rounds:
        """One more round counted."""
        ...

    def resumes(self, story: str) -> typing.Optional[StageName]:
        """Where the story's state says it runs from now; None where it runs nowhere."""
        ...

    def verdict(self, story: str) -> Judged:
        ...

    def judge_rows(self, story: str) -> typing.Tuple[JudgeRow, ...]:
        """The judge's confirmed defects with their origin against the story's diff."""
        ...

    def keep_judged(self, story: str) -> None:
        """Keep what a verdict that sent the story back was given on, for the next round to weigh against."""
        ...

    def record_verdict(self, story: str) -> None:
        """Journal the verdict as it stands and what became of the findings of the one before."""
        ...

    def record_judge_round(self, story: str) -> None:
        """A line in the round record for a verdict that sent the story back."""
        ...

    def judge_progress(self, story: str) -> typing.Optional[JudgeProgress]:
        """What the newest verdict did to the one before — None before any verdict."""
        ...

    def ask_how_on(self, story: str, stage: str, why: str) -> str:
        """A decision record beside the story for a person, where its rounds did not converge: the judge's open
        findings, one more go or the story corrected — its id, "" where it could not be kept."""
        ...

    def in_worktree(self) -> bool:
        """The story runs in its worktree, integrated once delivered."""
        ...

    def jumped(self, story: str, jump: Jumped) -> None:
        """The run sends the story back: kept in its journal as the runner decided it."""
        ...

    def restarted(self, story: str, restart: Restarted) -> None:
        """The run starts the story anew at a stage: kept in its journal as the runner decided it."""
        ...

    def refusal_history(self, story: str) -> RefusalHistory:
        """The refusals of the story's gates the runner met and its fresh restarts, since its rounds were last
        counted from nought."""
        ...

    def record_round(self, story: str, stage: StageName) -> None:
        """The refused round in the story's round record (`rounds.md`): the stage, its failed checks and tests, the
        files it changed, the one line its hand-over gives — written by the runner, never by a stage."""
        ...

    def restart_fresh(self, story: str, stage: StageName) -> None:
        """The next round at <stage> starts fresh: kept in the journal, the stage's earlier hand-over set aside, and
        the stage told to work from the story, the plan, the gate's report and the round record alone."""
        ...

    def stopped_by_repetition(self, story: str, stage: StageName) -> None:
        """The fresh restart at <stage> was refused as the attempt before it: the stop kept in the journal."""
        ...
