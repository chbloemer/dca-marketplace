"""A stage's pass and a round are journal entries with what they judged (WP-243 #2, #25): whether the round a
`back: test` asks for already ran is read from the entries alone — the test gate's pass after the build's hand-over, as
it says so now, was written —, never from where a window began; and a gate's pass stands for exactly the inputs it
judged."""

import os
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path, loads the workflow
from dca_factory.delivery.adapter.outgoing.files.journal_files import journal_append
from dca_factory.delivery.adapter.outgoing.files.run_marks import round_ran
from dca_factory.delivery.adapter.outgoing.files.verdicts import hand_over_digest, standing_pass


class JournalVerdicts(unittest.TestCase):

    def setUp(self):
        self.runs = os.path.join(tempfile.mkdtemp(), ".dca-factory", "runs")
        os.makedirs(os.path.join(self.runs, "S-1"))

    def event(self, kind, name, *fields):
        return journal_append(self.runs, "S-1", kind, name, *fields)

    def test_the_round_ran_once_the_test_gate_passed_after_the_build_hand_over(self):
        self.event("wrote", "build.md", "sha=a")
        self.assertFalse(round_ran(self.runs, "S-1", "build", "test"))
        self.event("gate", "test", "exit=0")
        self.assertTrue(round_ran(self.runs, "S-1", "build", "test"))

    def test_a_window_begun_after_the_round_does_not_reopen_it(self):
        self.event("wrote", "build.md", "sha=a")
        self.event("gate", "test", "exit=0")
        self.event("stage-start", "builder", "stages=tidy")
        self.assertTrue(round_ran(self.runs, "S-1", "build", "test"))

    def test_a_build_hand_over_written_again_asks_for_the_round_again(self):
        self.event("wrote", "build.md", "sha=a")
        self.event("gate", "test", "exit=0")
        self.event("wrote", "build.md", "sha=b")
        self.assertFalse(round_ran(self.runs, "S-1", "build", "test"))

    def test_a_pass_stands_for_exactly_the_inputs_it_judged(self):
        seq = self.event("gate", "build", "exit=0", "inputs=one", "hand_over=gone")
        self.assertEqual(seq, standing_pass(self.runs, "S-1", "build", "one"))
        self.assertIsNone(standing_pass(self.runs, "S-1", "build", "two"))
        self.assertIsNone(standing_pass(self.runs, "S-1", "build", ""))
        self.event("gate", "build", "exit=1", "fail=tests-green", "inputs=one", "hand_over=gone")
        self.assertIsNone(standing_pass(self.runs, "S-1", "build", "one"))

    def test_the_hand_over_is_named_as_it_stands(self):
        self.assertEqual("gone", hand_over_digest(self.runs, "S-1", "build"))
        with open(os.path.join(self.runs, "S-1", "build.md"), "w", encoding="utf-8") as handle:
            handle.write("brief: x\n")
        self.assertRegex(hand_over_digest(self.runs, "S-1", "build"), r"^[0-9a-f]{16}$")


if __name__ == "__main__":
    unittest.main()
