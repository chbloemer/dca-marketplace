"""An answer reaches a check at one point (WP-243 #26): `DecisionRecord.reaches` decides whether a record's answer
changes or waives a check for a story — answered, at the stage it applies at, about the file it names. No gate, step
or reader decides it anew: the stage an answer applies at is read by that method alone."""

import ast
import os
import unittest

import support  # noqa: F401 — puts the package on the path
from support import write, project
from dca_factory.infrastructure import gate  # noqa: F401 — loads the workflow
from dca_factory.delivery.adapter.outgoing.files import decision_record_files as records
from dca_factory.delivery.domain.model.stage import StageName
from dca_factory.delivery.domain.model.story_words import Place

PACKAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                       "..", "factory-run", "scripts", "dca_factory")

ANSWER = "## Answer\nanswer: keep both\nby: jane\nat: 2026-11-30T10:00:00Z\n"


def record(stage, body, answered=True, applies=""):
    answer = {"answer": "keep both", "by": "jane", "at": "2026-11-30T10:00:00Z"} if answered else {}
    if applies:
        answer["applies"] = applies
    front = {"id": "S-1-01", "story": "S-1", "stage": stage}
    return records.record_of(records.DecisionFile("S-1-01", "01.md", front, body + (ANSWER if answered else ""),
                                                  "answered" if answered else "open", answer))


class Reaches(unittest.TestCase):

    def setUp(self):
        self.scratch = project()
        self.p = self.scratch.__enter__()
        self.p.story("S-1")

    def tearDown(self):
        self.scratch.__exit__(None, None, None)

    def test_an_answer_reaches_the_stage_it_applies_at_and_no_other(self):
        asked = record("integrate", "# keep the main line's lines in src/test/OrderTest.kt\n")
        self.assertTrue(asked.reaches(StageName("integrate")))
        self.assertFalse(asked.reaches(StageName("test")))
        moved = record("build", "# the order test changes\n", applies="test")
        self.assertTrue(moved.reaches(StageName("test")))
        self.assertFalse(moved.reaches(StageName("build")))

    def test_an_open_record_reaches_nothing(self):
        self.assertFalse(record("test", "# OrderTest.kt\n", answered=False).reaches(StageName("test")))

    def test_a_file_is_reached_by_its_path_or_its_name_in_any_language(self):
        for path in ("src/test/OrderTest.kt", "tests/order_test.py", "Shop.Tests/OrderTests.cs", "tests/order.rs"):
            name = path.rsplit("/", 1)[-1]
            by_path = record("integrate", f"# resolve {path}\n")
            by_name = record("integrate", f"# resolve {name} as the main line has it\n")
            for read in (by_path, by_name):
                self.assertTrue(read.reaches(StageName("integrate"), Place(path)), (path, read.content.text))
            self.assertFalse(by_name.reaches(StageName("integrate"), Place("src/other/" + name + "x")))

    def test_the_records_on_disk_reach_as_the_aggregate_says(self):
        store = records.decisions_store(self.p.story("S-1"))
        write(os.path.join(store, "01.md"), "---\nid: S-1-01\nstory: S-1\nstage: integrate\n---\n"
                                            "# keep OrderTest.kt as main has it\n" + ANSWER)
        self.assertEqual(records.reaching("S-1", "integrate", "src/OrderTest.kt", cwd=self.p.root), ["S-1-01"])
        self.assertEqual(records.reaching("S-1", "test", cwd=self.p.root), [])


class OnePoint(unittest.TestCase):

    def test_only_the_aggregate_reads_where_an_answer_applies(self):
        readers = []
        for folder, _dirs, files in os.walk(os.path.normpath(PACKAGE)):
            for name in files:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as handle:
                    tree = ast.parse(handle.read())
                if any(isinstance(n, ast.Attribute) and n.attr == "applies_at" and isinstance(n.ctx, ast.Load)
                       for n in ast.walk(tree)):
                    readers.append(os.path.relpath(path, PACKAGE))
        self.assertEqual(readers, [os.path.join("delivery", "domain", "model", "decision_record.py")])


if __name__ == "__main__":
    unittest.main()
