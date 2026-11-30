"""What a stage that changes files must keep: its hand-overs list every file it changed, the tests that existed before
the story still expect what they did, and every test is the version the test stage saw fail."""

from __future__ import annotations

import enum
import typing

from ....building_blocks import DomainService
from ..gateway.stage_evidence import StageEvidence
from ..model.stage import Role, StageName, Trait
from ..model.story import Story
from ..model.delivery_facts import Unobserved
from ..model.judge_rows import BLOCKING
from ..model.test_facts import MappedTest, TestChange
from ..model.story_state import Detail
from ..model.verdict import CheckName, Finding, Findings, Said
from ..model.workflow import Workflow

FILES_LISTED = CheckName("files-listed")
TESTS_KEPT = CheckName("tests-kept")
RED_PROOF = CheckName("red-proof")
ROUND_SCOPE = CheckName("round-scope")
FIX_CAUSE = CheckName("fix-cause")

#: How a changed test is named in a finding.
SUFFIX = {TestChange.CHANGED: "", TestChange.REMOVED: " (removed)", TestChange.SWITCHED_OFF: " (switched off)"}


class ProofExcuse(enum.Enum):
    """Why tests changed since the test stage saw them fail still stand on their red proof: an answered decision of
    the test stage changed what they expect, a tidy re-proves them on the tree the test stage left — or nothing."""

    NONE = "none"
    DECIDED = "decided"
    REPROVEN = "reproven"


def stale(moved: typing.Tuple[Detail, ...], excuse: ProofExcuse) -> typing.Tuple[Detail, ...]:
    """The tests whose red proof no longer holds: changed since the test stage saw them fail, and nothing excuses
    them."""
    return moved if excuse is ProofExcuse.NONE else ()


class KeptChecks(DomainService):
    """The checks over what a stage changed, over the stages of <workflow>."""

    def __init__(self, workflow: Workflow) -> None:
        self._workflow = workflow

    def files_listed(self, story: Story, stage: StageName, tests: typing.Tuple[MappedTest, ...],
                     evidence: StageEvidence) -> Findings:
        """The test, build and tidy hand-overs name every file the stage changed, so the next stage can read those
        instead of searching — checked against what the stage changed, never against the claim. The gate wrote the
        list into an existing hand-over before this check; what is left to refuse is a hand-over it could not write. A test file the
        stage put back to the version the test stage saw red is not the stage's change to list: it was restored, not
        changed."""
        facts = evidence.stage_changes(story.id, stage, tests)
        name = stage.value
        own = self._workflow.hand_over(stage)
        hand_over = own.value if own else "?"
        if facts.unobserved is Unobserved.STAGE_OPEN:
            return (FILES_LISTED.skip(Said(f"the {name} stage is still open — its changed-files record is written at "
                                           f"its end, and the gate after the stage checks it")),)
        if facts.unobserved is Unobserved.NO_RECORD:
            return (FILES_LISTED.skip(Said(f"no changed-files record for {name} — the stage was not snapshotted")),)
        if facts.unobserved is Unobserved.NOT_OBSERVED:
            return (FILES_LISTED.skip(Said(f"the {name} stage's changes were not observed — {facts.reason.value}")),)
        changed = [p.value for p in facts.changed]
        if facts.listed is None:
            if not changed:
                # A tidy that found nothing to tidy has nothing to list; the record says so, not the hand-over.
                return (FILES_LISTED.ok(Said(f"the {name} stage changed no file, so {hand_over} has nothing to "
                                             f"list")),)
            return (FILES_LISTED.fail(Said(f"{hand_over} has no `## Files` section (nor a `## Changed` or `## Moves` "
                                           f"table) and the gate found no hand-over to write the stage's changed "
                                           f"files into — write {hand_over}; the gate lists the files")),)
        listed = {p.value for p in facts.listed}
        read = " / ".join(h.value for h in facts.hand_overs)
        missing = [p for p in changed if p not in listed and not any(p.endswith("/" + n) for n in listed)]
        restored = [p for p in missing if any(r.value == p for r in facts.restored)]
        missing = [p for p in missing if p not in restored]
        if missing:
            return (FILES_LISTED.fail(Said(f"{read} does not list what the stage changed: {', '.join(missing[:8])}"
                                           + (" …" if len(missing) > 8 else ""))),)
        found: typing.List[Finding] = []
        put_back = (f"; {', '.join(restored)} restored to the version the test stage saw red — a restoration is not "
                    f"this stage's change to list") if restored else ""
        unchanged = sorted(n for n in listed if "/" in n and n not in changed
                           and not any(p.endswith("/" + n) or p == n for p in changed))
        if unchanged:
            found.append(FILES_LISTED.note(Said(f"listed but not changed by this stage: {', '.join(unchanged[:5])}")))
        found.append(FILES_LISTED.ok(Said(f"{read} list(s) the {len(changed) - len(restored)} file(s) the stage "
                                          f"changed{put_back}")))
        return tuple(found)

    @staticmethod
    def round_scope(story: Story, stage: StageName, tests: typing.Tuple[MappedTest, ...],
                    evidence: StageEvidence) -> Findings:
        """In a round the judge sent back: the files the stage changed against the files of the blocking defects
        the verdict confirmed — those beyond them named. A count, never a refusal: a fix may need a file beside
        the one named, and how often a round reaches beyond is what decides whether more than a note is due."""
        if not evidence.judge_sent_back(story):
            return (ROUND_SCOPE.skip(Said("no round: the judge's last verdict did not send the story back")),)
        refused = sorted({d.where.value.rsplit(":", 1)[0] for d in evidence.judged_defects(story)
                          if d.severity.value in BLOCKING})
        if not refused:
            return (ROUND_SCOPE.skip(Said("the verdict that sent the story back names no blocking defect's file")),)
        facts = evidence.stage_changes(story.id, stage, tests)
        if facts.unobserved is not None:
            return (ROUND_SCOPE.skip(Said(f"the {stage.value} stage's changes were not observed")),)
        changed = [p.value for p in facts.changed if p not in facts.restored]
        beyond = [p for p in changed if p.replace("\\", "/").rsplit("/", 1)[-1] not in refused]
        named = f"; beyond: {', '.join(beyond[:8])}" + (" …" if len(beyond) > 8 else "") if beyond else ""
        return (ROUND_SCOPE.note(Said(
            f"round scope: {len(changed) - len(beyond)} of {len(changed)} changed file(s) within the verdict's "
            f"{len(refused)} file(s), {len(beyond)} beyond{named}")),)

    @staticmethod
    def fix_cause(story: Story, stage: StageName, evidence: StageEvidence) -> Findings:
        """In a round the judge sent back, the stage's hand-over names the cause of what it fixed — a fix that cannot
        say why the failure could happen hides it. That a `cause:` line is there is checked; whether it is the cause,
        the judge reads."""
        if not evidence.judge_sent_back(story):
            return (FIX_CAUSE.skip(Said("no round: the judge's last verdict did not send the story back")),)
        blocking = [d for d in evidence.judged_defects(story) if d.severity.value in BLOCKING]
        if not blocking:
            return (FIX_CAUSE.skip(Said("the verdict that sent the story back names no blocking defect")),)
        named = evidence.named_causes(story.id, stage)
        if named is None or named.value == 0:
            return (FIX_CAUSE.fail(Said(
                f"the round fixes {len(blocking)} blocking defect(s) and the {stage.value} hand-over names no cause — "
                f"write `cause: <why it could happen, and where it is fixed>` for each fix")),)
        return (FIX_CAUSE.ok(Said(f"the {stage.value} hand-over names {named.value} cause(s) for "
                                  f"{len(blocking)} blocking defect(s)")),)

    def tests_kept(self, story: Story, evidence: StageEvidence) -> Findings:
        """A test that existed before the story keeps every line it expected; it changes only where a decision is
        about it, or where the story says that behaviour changes and the plan lists the test with what backs it."""
        kept = evidence.kept_tests(story.id)
        if kept is None:
            return (TESTS_KEPT.skip(Said("no baseline of the tests that existed before this story (the plan gate "
                                         "records one in a git repository)")),)
        found: typing.List[Finding] = []
        if kept.lost:
            found.append(TESTS_KEPT.skip(Said(
                f"the baseline of {', '.join(p.value for p in kept.lost)} is gone from the object store (pruned by "
                f"`git gc`?) — not compared")))
        if kept.arranged:
            found.append(TESTS_KEPT.note(Said(
                f"{', '.join(p.value for p in kept.arranged)} changed only around its assertions — every assertion it "
                f"had is still there, at most with more arguments (a type the test builds gained a field)")))
        if kept.relocated:
            found.append(TESTS_KEPT.note(Said(
                f"{', '.join(p.value for p in kept.relocated)} changed only its locators — each finds the same stable "
                f"markers (`data-test`) on another path; every assertion, expected value and matcher as before")))
        for test in kept.renamed:
            names = ", ".join(f"{r.was.value} → {r.now.value} ("
                              + ("named in a glossary" if r.in_glossary else "in no glossary")
                              + ")" for r in test.renames)
            found.append(TESTS_KEPT.note(Said(
                f"{test.place.value} follows a rename the story made — {names}; every assertion it had holds under "
                f"the new name")))
        for went in kept.moved:
            to = ", ".join(p.value for p in went.to)
            found.append(TESTS_KEPT.note(Said(
                f"{went.place.value} moved: {went.place.value} → {to} — "
                + ("the file is gone; its tests carry on under their names there, every assertion they made as before"
                   if went.gone else
                   "every assertion it no longer makes itself is made there, unweakened, in what it calls"))))
        changed = list(kept.changed)
        for deduplicated in kept.deduplicated if story.cleans_tests() else ():
            changed = [c for c in changed if c.place != deduplicated.place]
            still = ", ".join(p.value for p in deduplicated.still)
            found.append(TESTS_KEPT.note(Said(
                f"{deduplicated.place.value}{SUFFIX[deduplicated.how]} dropped a duplicate — every assertion it no longer makes itself "
                f"is still made, unweakened, in {still}; a task that cleans its tests' class may")))
        if not changed:
            found.append(TESTS_KEPT.ok(Said("no test that existed before this story changed what it expects")))
            return tuple(found)
        entries = [(test.place.value, test.place.value + SUFFIX[test.how]) for test in changed]
        # A decision changes the tests it is about, not any test: one the test or the build stage asked about a
        # test, one whose record names the file, or — for a plan's question — the tests the re-plan lists.
        records = evidence.decision_records(story)
        tests = self._workflow.role(Role.TESTS)
        decided = [record for record in records if record.reaches(tests)]
        listing = frozenset(s.name for s in self._workflow.having(Trait.LISTS))
        planned = {change.place.value: change.cites.value for change in evidence.planned_test_changes(story.id)}

        def covers(rel: str) -> bool:
            return rel in planned or any(record.content.asked_by in listing
                                         or rel.rsplit("/", 1)[-1] in record.content.text.value for record in decided)

        named = [entry for _rel, entry in entries]
        if decided and all(covers(rel) for rel, _entry in entries):
            found.append(TESTS_KEPT.ok(Said(f"{', '.join(named)} changed on decision "
                                            f"{', '.join(r.id.value for r in decided)}")))
            return tuple(found)
        # The story may say itself that behaviour changes (`## Changed expectations`); the plan names the tests that
        # change with it (`## Changed tests`), each backed by that section or by a decision a human answered.
        story_says = story.content.changed_expectations.value > 0
        answered = {record.id.value for record in records if record.state.answered}
        backed, unbacked, unlisted = [], [], []
        for rel, entry in entries:
            if rel not in planned:
                unlisted.append(entry)
            elif story_says or any(rid in planned[rel] for rid in answered):
                backed.append(entry)
            else:
                unbacked.append(entry)
        if backed and not unbacked and not unlisted:
            found.append(TESTS_KEPT.ok(Said(
                f"{', '.join(backed)} changed as the plan lists, backed by "
                + ("the story's `## Changed expectations`" if story_says else "an answered decision"))))
            return tuple(found)
        if unlisted:
            found.append(TESTS_KEPT.fail(Said(
                f"{', '.join(unlisted)} existed before this story and no longer expects what it did, and the plan's "
                f"`## Changed tests` does not list it. Keep the old lines and add a case — or, where the story changes "
                f"that behaviour, the plan lists the test with what backs the change.")))
        if unbacked:
            found.append(TESTS_KEPT.fail(Said(
                f"{', '.join(unbacked)} is listed under the plan's `## Changed tests`, but nothing a human wrote backs "
                f"it: the story has no `## Changed expectations`, and the row cites no answered decision. The plan "
                f"stage asks (one record listing the tests), and the row cites its id.")))
        return tuple(found)

    def red_proof(self, story: Story, stage: StageName, tests: typing.Tuple[MappedTest, ...],
                  evidence: StageEvidence) -> Findings:
        """At build and tidy: every test's red proof was taken against the test as it is now."""
        proof = evidence.red_proof(story.id, stage, tests)
        if proof is None:
            return ()
        if proof.reproof:
            return (RED_PROOF.ok(Said("tidy changed a test it may rework — `red-reproof` runs it on the tree the "
                                      "test stage left")),)
        entries, unbound = proof.entries.value, proof.unbound.value
        if unbound and unbound == entries:
            return (RED_PROOF.skip(Said("the red record names no test-file digests (written by an older gate) — "
                                        "whether a test changed since it was seen failing is not checked")),)
        if not proof.moved:
            return (RED_PROOF.ok(Said(f"{entries - unbound} test(s) are the version that was seen failing")),)
        moved = ", ".join(m.value for m in proof.moved)
        tester = self._workflow.role(Role.TESTS)
        decided = [record for record in evidence.decision_records(story) if record.reaches(tester)]
        if not stale(proof.moved, ProofExcuse.DECIDED if decided else ProofExcuse.NONE):
            return (RED_PROOF.ok(Said(f"{moved} changed after it was seen failing, on decision "
                                      f"{', '.join(r.id.value for r in decided)}")),)
        return (RED_PROOF.fail(Said(
            f"{moved} changed after the test stage saw it fail — the red proof is about the earlier version, so its "
            f"green now proves nothing. The test stage runs again and records it red as it is; a change of what it "
            f"expects is a human's decision.")),)
