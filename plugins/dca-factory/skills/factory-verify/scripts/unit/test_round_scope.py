"""`round-scope` counts a round the judge sent back against the files of the blocking defects its verdict named —
a note, never a refusal."""

import unittest

from support import gate_story
from dca_factory.delivery.domain.model.decision_record import JudgedDefect
from dca_factory.delivery.domain.model.delivery_facts import StageChanges, Unobserved
from dca_factory.delivery.domain.model.stage import StageName
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.delivery.domain.model.story_words import Place
from dca_factory.delivery.domain.model.verdict import FindingState
from dca_factory.delivery.domain.service.kept_checks import KeptChecks

TEST = "src/test/java/web/TaskListPageControllerTest.java"
RESULT = "src/main/java/app/ClearTaskListResult.java"


class Evidence:

    def __init__(self, sent_back=True, defects=(), changed=(), unobserved=None, restored=()):
        self.sent_back, self.defects = sent_back, defects
        self.changes = StageChanges(unobserved, Detail(""), tuple(Place(p) for p in changed), (), None,
                                    frozenset(Place(p) for p in restored))

    def judge_sent_back(self, story):
        return self.sent_back

    def judged_defects(self, story):
        return tuple(JudgedDefect(Detail(where), Detail(severity)) for where, severity in self.defects)

    def stage_changes(self, story, stage, tests):
        return self.changes


class RoundScope(unittest.TestCase):

    def said(self, evidence):
        return " ".join(f.said.value for f in KeptChecks.round_scope(gate_story("S-1"), StageName("build"), (),
                                                                       evidence))

    def test_a_round_inside_the_named_files_counts_none_beyond(self):
        said = self.said(Evidence(defects=[("TaskListPageControllerTest.java:244", "major")], changed=[TEST]))
        self.assertIn("round scope: 1 of 1 changed file(s) within the verdict's 1 file(s), 0 beyond", said)

    def test_a_file_beyond_the_named_ones_is_counted_and_named(self):
        said = self.said(Evidence(defects=[("TaskListPageControllerTest.java:244", "major")], changed=[TEST, RESULT]))
        self.assertIn("1 of 2 changed file(s)", said)
        self.assertIn(f"1 beyond; beyond: {RESULT}", said)

    def test_a_minor_does_not_widen_the_scope(self):
        said = self.said(Evidence(defects=[("TaskListPageControllerTest.java:244", "major"),
                                           ("ClearTaskListResult.java:12", "minor")], changed=[TEST, RESULT]))
        self.assertIn(f"beyond: {RESULT}", said)

    def test_it_never_refuses(self):
        findings = KeptChecks.round_scope(gate_story("S-1"), StageName("build"), (),
                                          Evidence(defects=[("A.java:1", "blocker")], changed=["x/B.java", "x/C.java"]))
        self.assertEqual([f.state for f in findings], [FindingState.NOTE])
        self.assertIn("2 beyond", findings[0].said.value)

    def test_no_round_is_skipped(self):
        self.assertIn("no round", self.said(Evidence(sent_back=False)))

    def test_unobserved_changes_are_skipped(self):
        self.assertIn("not observed", self.said(Evidence(defects=[("A.java:1", "major")],
                                                         unobserved=Unobserved.NOT_OBSERVED)))

    def test_a_restored_file_is_not_the_rounds_change(self):
        said = self.said(Evidence(defects=[("A.java:1", "major")], changed=["x/A.java", "x/T.java"],
                                  restored=["x/T.java"]))
        self.assertIn("1 of 1 changed file(s)", said)


if __name__ == "__main__":
    unittest.main()
