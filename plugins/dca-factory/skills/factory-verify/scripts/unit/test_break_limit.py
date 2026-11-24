"""A test that hangs under its break is stopped at the break's limit — it and what it started — and counts as red:
it did not pass under its break, and the gate run goes on instead of waiting for the stage's own limit."""

import os
import subprocess
import tempfile
import time
import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.stack import breaks, commands
from dca_factory.delivery.domain.model.story_words import Count
from dca_factory.delivery.domain.service.break_checks import BreakOutcome, BreakResult


class BreakLimitTest(unittest.TestCase):

    def project(self, tree):
        subprocess.run(["git", "init", "-q"], cwd=tree, check=True)
        with open(os.path.join(tree, "README.md"), "w") as handle:
            handle.write("a project\n")

    def test_a_command_on_the_scratch_copy_is_stopped_at_the_limit(self):
        with tempfile.TemporaryDirectory() as tree:
            self.project(tree)
            with breaks.break_copy(tree, limit=1) as (copy, _scratch):
                started = time.monotonic()
                code, output = commands.run("sleep 30 & sleep 30; wait", copy)
                took = time.monotonic() - started
                self.assertEqual(1, breaks.stopped_at(copy))
                self.assertIsNone(breaks.stopped_at(copy))
        self.assertEqual(124, code)
        self.assertLess(took, 10)
        self.assertIn("stopped after 1s", output)

    def test_the_tree_itself_runs_without_a_limit(self):
        with tempfile.TemporaryDirectory() as tree:
            self.project(tree)
            with breaks.break_copy(tree, limit=1):
                code, _output = commands.run("sleep 2", tree)
            self.assertEqual(0, code)
            self.assertIsNone(breaks.stopped_at(tree))

    def test_the_limit_ends_with_the_copy(self):
        with tempfile.TemporaryDirectory() as tree:
            self.project(tree)
            with breaks.break_copy(tree, limit=1) as (copy, _scratch):
                commands.run("sleep 5", copy)
            self.assertEqual({}, {t: v for t, v in commands.STOPPED_TREES.items() if t.startswith(
                os.path.realpath(os.path.dirname(copy)))})
            self.assertNotIn(os.path.realpath(os.path.dirname(copy)), commands.LIMITED_TREES)

    def test_the_profile_names_the_limit(self):
        self.assertEqual(120, breaks.break_limit({"breakTimeout": 120}))
        self.assertEqual(breaks.BREAK_TIMEOUT, breaks.break_limit({}))

    def test_a_hung_break_is_red(self):
        result = BreakResult.hung(Count(900))
        self.assertIs(BreakOutcome.RED, result.outcome)
        self.assertIn("stopped after 900s", result.said.value)


if __name__ == "__main__":
    unittest.main()
