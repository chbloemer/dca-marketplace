"""Which hand-overs belong to a story's current pass, from what the gates recorded they judged (WP-243 #2/#25): a
stage holds while a gate that read its hand-over let the story on with every hand-over up to it as it stands now —
never from which file was written after which."""

import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.domain.model.journal_marks import (
    Digest, GateVerdict, HandOverNow, HandOverRead, MarkName, Seq)
from dca_factory.delivery.domain.model.stage import StageName
from dca_factory.delivery.application.shared.pipeline_workflow import workflow

ORDER = [StageName(s) for s in ("plan", "test", "build", "tidy", "judge")]
FILES = {"plan": "plan.md", "test": "tests.md", "build": "build.md", "tidy": "tidy.md", "judge": "judge.md"}


def now(seen=None, **digests):
    """{stage: its hand-over now}: `plan="a1"` its digest, `seen` {stage: the event that saw it written}."""
    seen = seen or {}
    return {StageName(stage): HandOverNow(MarkName(FILES[stage]), Digest(digest), Seq(seen.get(stage, 1)))
            for stage, digest in digests.items()}


def verdict(stage, seq, **reads):
    return GateVerdict(MarkName(stage), Seq(seq), tuple(HandOverRead(MarkName(FILES.get(name, name)), Digest(d))
                                                        for name, d in reads.items()))


def holding(present, verdicts, judging=None):
    return [s.value for s in workflow().holding_by_verdicts(ORDER, present, verdicts,
                                                            StageName(judging) if judging else None)]


class Pass(unittest.TestCase):

    def test_every_stage_its_gate_read_as_it_stands_holds_whatever_order_the_files_were_written_in(self):
        files = now(seen={"plan": 1, "build": 2, "test": 3, "tidy": 4}, plan="p1", test="t1", build="b1", tidy="d1")
        gates = [verdict("test", 5, plan="p1", test="t1"), verdict("build", 6, plan="p1", test="t1", build="b1"),
                 verdict("tidy", 7, plan="p1", test="t1", build="b1", tidy="d1")]
        self.assertEqual(holding(files, gates), ["plan", "test", "build", "tidy"])

    def test_a_later_change_of_an_earlier_file_undoes_the_stages_after_it(self):
        files = now(plan="p1", test="t2", build="b1", tidy="d1")
        gates = [verdict("test", 5, plan="p1", test="t1"), verdict("build", 6, plan="p1", test="t1", build="b1"),
                 verdict("tidy", 7, plan="p1", test="t1", build="b1", tidy="d1")]
        self.assertEqual(holding(files, gates), ["plan"])

    def test_a_gate_that_read_the_changed_file_again_makes_it_hold(self):
        files = now(plan="p1", test="t2", build="b1")
        gates = [verdict("test", 5, plan="p1", test="t1"), verdict("build", 6, plan="p1", test="t1", build="b1"),
                 verdict("test", 8, plan="p1", test="t2")]
        self.assertEqual(holding(files, gates), ["plan", "test"])
        self.assertEqual(holding(files, gates + [verdict("build", 9, plan="p1", test="t2", build="b1")]),
                         ["plan", "test", "build"])

    def test_an_amendment_changed_after_a_gate_reopens_no_stage(self):
        files = now(plan="p1", test="t1", build="b1")
        gates = [verdict("test", 5, plan="p1", test="t1", **{"amendments.md": "gone"}),
                 verdict("build", 6, plan="p1", test="t1", build="b1", **{"amendments.md": "a1"})]
        self.assertEqual(holding(files, gates), ["plan", "test", "build"])

    def test_a_file_no_gate_reads_holds_where_it_was_written_after_the_one_ahead_of_it(self):
        gates = [verdict("tidy", 7, plan="p1", tidy="d1")]
        self.assertEqual(holding(now(seen={"plan": 1, "tidy": 6, "judge": 8}, plan="p1", tidy="d1", judge="j1"), gates),
                         ["plan", "tidy", "judge"])
        self.assertEqual(holding(now(seen={"plan": 1, "tidy": 6, "judge": 3}, plan="p1", tidy="d1", judge="j1"), gates),
                         ["plan", "tidy"])

    def test_a_gated_stage_its_gates_read_otherwise_does_not_hold_by_being_written_last(self):
        files = now(seen={"plan": 1, "test": 2, "build": 9}, plan="p1", test="t1", build="b2")
        gates = [verdict("test", 3, plan="p1", test="t1"), verdict("build", 4, plan="p1", test="t1", build="b1")]
        self.assertEqual(holding(files, gates), ["plan", "test"])

    def test_a_stage_without_a_gate_whose_later_gate_read_it_before_holds_where_it_was_written_again(self):
        files = now(seen={"plan": 1, "tidy": 6, "judge": 8}, plan="p1", tidy="d2", judge="j1")
        gates = [verdict("tidy", 7, plan="p1", tidy="d2"), verdict("document", 5, plan="p1", tidy="d1", judge="j1")]
        self.assertEqual(holding(files, gates), ["plan", "tidy", "judge"])

    def test_the_stage_whose_gate_runs_now_holds_by_its_own_verdict(self):
        self.assertEqual(holding(now(plan="p1", judge="j1"), [], judging="judge"), ["plan", "judge"])

    def test_the_first_file_holds_as_it_is_and_a_missing_one_is_passed_over(self):
        self.assertEqual(holding(now(seen={"plan": 0, "build": 2}, plan="p1", build="b1"), []), ["plan", "build"])


if __name__ == "__main__":
    unittest.main()
