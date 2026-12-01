"""Every question a story raised is recorded, and every answer it got has been applied."""

from __future__ import annotations

from ..model.stage import Role, StoryKind

from ..model.workflow import Workflow

import typing

from ....building_blocks import DomainService, Value
from ..gateway.stage_evidence import StageEvidence
from ..model.decision_record import Asker, DecisionState, RecordId, RecordKind
from ..model.question_tag import QuestionTag
from ..model.stage import StageName
from ..model.story import Story
from ..model.story_words import Detail, Place
from ..model.verdict import CheckName, Finding, Said

DECISIONS = CheckName("decisions")
MINOR_QUESTION = CheckName("minor-question")
#: The severities that hold a story back; every other one the judge records without blocking.
BLOCKING = ("blocker", "major")


class Applying(Value):
    """An answer its stage applied: the record is stamped applied, and the answer becomes an `answered:` line of the
    story — effects the gate's run carries out before the finding is said."""

    record: RecordId
    stage: StageName
    #: the answer and who gave it, as the finding quotes them
    said: Detail
    #: the record's file
    place: Place
    #: who applies it where it is no stage of its own — the integrate step; "" for a stage
    by: Detail = Detail("")

    def finding(self, written: typing.Optional[Place]) -> Finding:
        """The finding once the record is stamped — `written` the story where the answer became an `answered:` line."""
        by = self.by.value or f"stage {self.stage.value}"
        return DECISIONS.ok(Said(
            f"{self.record.value} applied by {by} ({self.said.value}) — stamped in {self.place.value}"
            + (f", the answer an `answered:` line in {written.value}" if written else "")))


class DecisionsChecked(Value):
    """What the check found, in order: findings, and the answers to apply where they stand."""

    items: typing.Tuple[typing.Union[Finding, Applying], ...]



class DecisionChecks(DomainService):
    """Runs on every stage: an open question blocks the story wherever it stands, and a stage file that escalates
    without a record has asked nobody. `gating` is the stage this gate is for: the plan gate runs *before* its
    stage, so there an answered plan question is the stage's input, not yet something it failed to apply. `order` is a
    story's run order."""

    @staticmethod
    def check(story: Story, gating: StageName, evidence: StageEvidence, workflow: Workflow) -> DecisionsChecked:
        order = workflow.order(StoryKind.STORY)
        integrate = workflow.role(Role.INTEGRATES)
        plans = workflow.role(Role.PLANS)
        facts = evidence.decisions(story)
        records = evidence.decision_records(story)
        if facts.unreadable is not None:
            return DecisionsChecked((DECISIONS.fail(Said(facts.unreadable.value)),))
        known = {record.id for record in records}
        items: typing.List[typing.Union[Finding, Applying]] = []
        # 1. a stage that stopped must have written a record for its question
        for hand_over in facts.hand_overs:
            if hand_over.asks is None:
                continue
            if not hand_over.asks:
                items.append(DECISIONS.fail(Said(
                    f"{hand_over.place.value}: `## needs-human` names no `decision: <id>` — the question has to be a "
                    f"record under {facts.store.value}/ so an answer has a place to land; without one, nobody was "
                    f"asked.")))
            for wanted in hand_over.asks:
                if wanted not in known:
                    items.append(DECISIONS.fail(Said(
                        f"{hand_over.place.value}: `## needs-human` names decision {wanted.value!r}, but "
                        f"{evidence.record_place(story, wanted).value} does not exist or names another story.")))
        # 1b. a stage's question names its kind from the factory's list — counted, so a question asked again and again
        # becomes a lesson
        by_id = {record.id: record for record in records}
        for hand_over in facts.hand_overs:
            for wanted in hand_over.asks or ():
                asked = by_id.get(wanted)
                if asked is None or asked.kind is not RecordKind.QUESTION or asked.asker is not Asker.STAGE \
                        or not asked.waits() or asked.content.known_tag() is not None:
                    continue
                written = asked.content.tag.value
                items.append(DECISIONS.fail(Said(
                    f"{evidence.record_place(story, wanted).value}: "
                    + (f"`tag: {written}` is none of the factory's list" if written else "names no `tag:`")
                    + f" — one word for the kind of question: {QuestionTag.listed().value}. It is counted across "
                      f"stories, never used to answer.")))
        # 1c. a stage's question names, as the stage to apply its answer, one the story's kind runs: the kind's route
        # in the stage table is the one answer — no such name is mapped onto another stage
        for hand_over in facts.hand_overs:
            for wanted in hand_over.asks or ():
                asked = by_id.get(wanted)
                if asked is None or asked.asker is not Asker.STAGE or not asked.waits() \
                        or asked.content.stage is None or workflow.runs(story.kind, asked.content.stage):
                    continue
                items.append(DECISIONS.fail(Said(
                    f"{evidence.record_place(story, wanted).value}: `stage: {asked.content.stage.value}` — a "
                    f"{story.kind.value} runs no such stage; name the one that applies the answer: "
                    f"{' '.join(s.value for s in workflow.route(story.kind))}.")))
        failed_asking = bool(items)
        # 2. every record: open blocks, a draft is still open, answered must be applied by its stage. An acceptance
        # record is the document gate's own question; that gate reads it.
        texts = {hand_over.stage: hand_over for hand_over in facts.hand_overs}
        for record in records:
            if record.kind is RecordKind.ACCEPTANCE:
                continue
            rid, stage = record.id.value, record.content.stage
            where = evidence.record_place(story, record.id).value
            named = stage.value if stage else ""
            if record.state is DecisionState.OPEN:
                items.append(DECISIONS.asks(Said(
                    f"{rid} is open — {record.content.question.value!r} (asked by stage {named or '?'}). Answer it in {where} "
                    f"under `## Answer` with `answer:`, `by:` and `at:`; the story waits until then.")))
            elif record.state is DecisionState.DRAFT:
                missing = ", ".join(f"`{f.value}:`" for f in record.content.missing)
                items.append(DECISIONS.asks(Said(
                    f"{rid} has an `## Answer` that is not confirmed — {missing} missing in {where}. A draft unblocks "
                    f"nothing; the person deciding signs it with a name and a time.")))
            elif record.state is DecisionState.ANSWERED and stage == integrate:
                # The integrate step has no stage file of its own to cite an answer in, and its agent runs only on a
                # conflict: the step applies the answer when it runs — its gate stamps it; every gate before it waits.
                if gating == integrate:
                    items.append(Applying(record.id, integrate, record.answer_said(), Place(where), Detail(
                        "the integrate step")))
                else:
                    items.append(DECISIONS.note(Said(f"{rid} is answered ({record.answer_said().value}) — the integrate step "
                                                     f"applies it; its gate stamps it.")))
            elif record.state is DecisionState.ANSWERED:
                written_by = texts.get(stage) if stage else None
                text = written_by.text.value if written_by else None
                still_asking = written_by is not None and record.id in (written_by.asks or ())
                unapplied = text is None or still_asking or rid not in text
                # Before the plan stage runs, an answer it has to apply is its input — also one a judge's story
                # conflict routed here, which the plan written before the conflict cannot cite yet.
                if gating == plans and stage == plans and unapplied:
                    items.append(DECISIONS.note(Said(
                        f"{rid} is answered ({record.answer_said().value}) — the plan stage runs next and applies it; the gate "
                        f"after it checks that it did.")))
                # A stage before the one that applies the answer ran first — the test stage recording a red proof a
                # merge left stale: the answer waits for its own stage, whose gate checks that it was applied.
                elif gating in order and stage in order and order.index(gating) < order.index(stage) and unapplied:
                    items.append(DECISIONS.note(Said(
                        f"{rid} is answered ({record.answer_said().value}) — stage {named} comes after {gating.value} and "
                        f"applies it; its gate checks that it did.")))
                elif text is None or still_asking:
                    items.append(DECISIONS.fail(Said(
                        f"{rid} is answered ({record.answer_said().value}), but stage {named or '?'} has not run with it yet — "
                        f"re-run that stage (`--from {named}`); it applies the answer and cites `decision: {rid}`.")))
                elif rid not in text:
                    where_cited = written_by.place.value if written_by else "?"
                    items.append(DECISIONS.fail(Said(
                        f"{rid} is answered and stage {named} ran again, but {where_cited} does not cite {rid} — say "
                        f"where the answer landed, so the record can be stamped applied.")))
                elif stage is not None:
                    items.append(Applying(record.id, stage, record.answer_said(), Place(where)))
            else:
                items.append(DECISIONS.ok(Said(f"{rid} applied ({record.answer_said().value})")))
        if not records and not failed_asking:
            items.append(DECISIONS.note(Said("no decision record for this story")))
        return DecisionsChecked(tuple(items))

    @staticmethod
    def minor_questions(story: Story, evidence: StageEvidence) -> typing.Tuple[Finding, ...]:
        """In a round, a stage repairs what sent the story back; a minor the judge recorded stays in the findings and
        is shown at the acceptance. A question that cites only places the judge ranked minor — none it ranked blocker
        or major — asks a person about what blocks nothing: the stage takes it back and notes the minor instead."""
        questions = evidence.round_questions(story)
        if not questions:
            return ()
        defects = evidence.judged_defects(story)
        minor = {d.where.value for d in defects if d.severity.value not in BLOCKING}
        blocking = {d.where.value for d in defects if d.severity.value in BLOCKING}
        wrong = [q.record.value for q in questions
                 if q.cited and all(c.value in minor and c.value not in blocking for c in q.cited)]
        if wrong:
            return (MINOR_QUESTION.fail(Said(
                "a question in a round about what the judge ranked minor only — " + ", ".join(sorted(wrong))
                + ": a minor blocks nothing and is no person's question now. Delete the record, drop the "
                  "`## needs-human` section, repair what the round is about, and name the minor in your file — it "
                  "stays in the findings and is shown at the acceptance.")),)
        return (MINOR_QUESTION.ok(Said("no question of the round asks about a minor alone")),)
