"""The runner's record of its green suite runs (WP-79 A3) is keyed by the content of the tree an invocation runs on and
by the version of the reading that made the row (WP-243 #29): the tree it was made on is answered from it; another
content — a break's scratch copy, a patched file — runs the invocation itself, and so does a newer reading."""

import os
import tempfile
import unittest
from unittest import mock

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.stack import commands


class SuitesRecordTest(unittest.TestCase):

    def setUp(self):
        self.tree = tempfile.mkdtemp()
        self.write(self.tree, "src/Thing.txt", "the thing\n")
        self.record = {"path": os.path.join(tempfile.mkdtemp(), "suites.tsv"), "key": "fixture-key",
                       "runs": ".dca-factory/runs", "rows": {}, "checkouts": None}

    def write(self, root, rel, text):
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        with open(os.path.join(root, rel), "w", encoding="utf-8") as handle:
            handle.write(text)

    def run_in(self, cwd, invocation="true"):
        with mock.patch.object(commands, "SUITES_RECORD", self.record):
            return commands.recorded_run(invocation, cwd)

    def recorded_green(self):
        """A green run recorded on the tree as it is now, then the invocation turned red: only a record answers 0."""
        self.assertEqual(("", 0), (self.run_in(self.tree)[3], self.run_in(self.tree)[0]))
        tree = commands.suites_tree_key(self.tree, self.record["runs"])
        when, code, ran = self.record["rows"].pop((tree, "true"))
        self.record["rows"][(tree, "false")] = (when, code, ran)

    def test_the_tree_the_record_was_made_on_reads_it(self):
        self.recorded_green()
        code, _output, _ran, reused, _timed_out = self.run_in(self.tree, "false")
        self.assertEqual(0, code)
        self.assertIn("recorded at", reused)

    def test_another_content_runs_the_invocation_itself(self):
        self.recorded_green()
        self.write(self.tree, "src/Thing.txt", "the thing, broken\n")
        code, _output, _ran, reused, _timed_out = self.run_in(self.tree, "false")
        self.assertNotEqual(0, code)
        self.assertEqual("", reused)

    def test_a_scratch_copy_with_a_change_runs_the_invocation_itself(self):
        self.recorded_green()
        copy = tempfile.mkdtemp()
        self.write(copy, "src/Thing.txt", "the thing, broken\n")
        self.assertEqual(("", True), (self.run_in(copy, "false")[3], self.run_in(copy, "false")[0] != 0))

    def test_a_newer_reading_runs_the_invocation_again(self):
        self.recorded_green()
        with mock.patch.object(commands, "SUITES_READER", commands.SUITES_READER + 1):
            code, _output, _ran, reused, _timed_out = self.run_in(self.tree, "false")
        self.assertNotEqual(0, code)
        self.assertEqual("", reused)


if __name__ == "__main__":
    unittest.main()
