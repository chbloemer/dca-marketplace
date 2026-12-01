"""A selected run whose report shows far more cases than its selection named is reported: the filter does not
narrow the command (nextest joins a second -E with OR), and every single-test run — a break's included — runs the
whole suite."""

import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.stack.test_runs import unnamed_cases
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.delivery.domain.model.story_words import Count
from dca_factory.delivery.domain.model.story_words import Selector
from dca_factory.delivery.domain.model.suite_run import RunEnd
from dca_factory.delivery.domain.model.test_identity import TestIdentity

GROUP = [("k", "a::Tests#shows", TestIdentity(Selector("a::Tests#shows"), None), None, "test", "p")]


class UnnarrowedFilterTest(unittest.TestCase):

    def test_cases_the_selection_did_not_name_are_counted(self):
        ran = {("a::Tests", "shows"): "passed", ("a::Tests", "shows[2]"): "passed",
               ("b::Other", "other"): "failed", ("b::Other", "skipped_one"): "skipped"}
        self.assertEqual(1, unnamed_cases(ran, GROUP))

    def test_a_whole_suite_behind_one_selector_is_unnarrowed(self):
        self.assertTrue(RunEnd(Detail("cargo nextest run -E a -E b"), False, Count(1), Count(256)).unnarrowed)

    def test_a_few_extra_cases_are_not(self):
        self.assertFalse(RunEnd(Detail("run"), False, Count(1), Count(3)).unnarrowed)
        self.assertFalse(RunEnd(Detail("run"), True, Count(5), Count(18)).unnarrowed)


if __name__ == "__main__":
    unittest.main()
