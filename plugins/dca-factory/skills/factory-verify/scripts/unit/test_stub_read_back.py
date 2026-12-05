"""A test that doubles what its plan says produces the scenario's observation asserts its own stub (WP-243 row 44)."""

import os
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.delivery.adapter.outgoing.files.test_files import plan_producers
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.delivery.domain.model.test_facts import DoublePattern, TestSource

MOCKITO = [DoublePattern(p) for p in ("mock(<T>.class)", "@Mock <T>", "@Mock private <T>")]
SUBSTITUTE = DoublePattern("Substitute.For<<T>>")


def doubled(type_name, source, patterns=MOCKITO):
    return any(p.doubles(Detail(type_name), TestSource(source)) for p in patterns)


class ADouble(unittest.TestCase):
    def test_a_mock_of_the_producer_is_a_double(self):
        self.assertTrue(doubled("TaskList", "var list = mock(TaskList.class);"))
        self.assertTrue(doubled("TaskList", "@Mock\n    private TaskList list;"))
        self.assertTrue(doubled("dev.example.TaskList", "mock(dev.example.TaskList.class)"))
        self.assertTrue(doubled("ITaskList", "Substitute.For<ITaskList>()", [SUBSTITUTE]))

    def test_another_type_or_a_longer_name_is_none(self):
        self.assertFalse(doubled("TaskList", "mock(TaskRepository.class)"))
        self.assertFalse(doubled("Task", "mock(TaskList.class)"))
        self.assertFalse(doubled("TaskList", "new TaskList(repository)"))


class ThePlanNamesTheProducer(unittest.TestCase):
    def test_produced_by_is_read_from_the_scenario_line(self):
        runs = tempfile.mkdtemp()
        os.makedirs(os.path.join(runs, "S-1"))
        with open(os.path.join(runs, "S-1", "plan.md"), "w", encoding="utf-8") as out:
            out.write("## Acceptance criteria\n"
                      "- clears-list  →  level: integration (port) — gradle, produced by: TaskList, `Counter`\n"
                      "- shows-empty  →  level: e2e — playwright\n")
        self.assertEqual([("clears-list", ["TaskList", "Counter"])], plan_producers(runs, "S-1"))


if __name__ == "__main__":
    unittest.main()
