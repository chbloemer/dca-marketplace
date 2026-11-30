"""The runner's pipeline identity is read from the install stamp at every story's start, never held from the run's
start: an `update` installed while the runner waited is the pipeline the next story runs on — taken, never refused —
and a pipeline on disk the stamp does not record (a change by hand) starts nothing."""

import inspect
import os
import tempfile
import types
import unittest

from dca_factory.delivery.adapter.outgoing.files.pipeline_digest import PIPELINE_FILES, STAMP, pipeline_digest
from dca_factory.delivery.adapter.outgoing.process import runner_process
from dca_factory.delivery.adapter.outgoing.process.runner_process import Run


def install(home, gate_text):
    """What setup and update leave: the pipeline's files and the stamp recording their hash."""
    folder = os.path.join(home, ".agents", "factory")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "story-gate.py"), "w", encoding="utf-8") as handle:
        handle.write(gate_text)
    with open(os.path.join(home, STAMP), "w", encoding="utf-8") as handle:
        handle.write(f"plugin: dca-factory\nsha256: {pipeline_digest(folder, PIPELINE_FILES)}\n")
    return pipeline_digest(folder, PIPELINE_FILES)


def runner(home):
    fake = types.SimpleNamespace(home=home, pipeline_sha="")
    fake.pipeline_hash = lambda folder=None, names=(): Run.pipeline_hash(fake, folder, names)
    return fake


class PipelineUpdatedWhileWaiting(unittest.TestCase):

    def test_an_update_while_the_runner_waits_is_the_pipeline_the_next_story_runs_on(self):
        with tempfile.TemporaryDirectory() as home:
            first = install(home, "# release 1\n")
            run = runner(home)
            self.assertEqual(Run.take_pipeline(run), 0)
            self.assertEqual(run.pipeline_sha, first)
            second = install(home, "# release 2\n")          # `update` while the runner waits
            self.assertEqual(Run.take_pipeline(run), 0)      # the next story's start: taken, not refused
            self.assertEqual(run.pipeline_sha, second)

    def test_a_change_by_hand_starts_nothing(self):
        with tempfile.TemporaryDirectory() as home:
            install(home, "# release 1\n")
            run = runner(home)
            Run.take_pipeline(run)
            with open(os.path.join(home, ".agents", "factory", "story-gate.py"), "a", encoding="utf-8") as handle:
                handle.write("# edited\n")
            self.assertEqual(Run.take_pipeline(run), 7)

    def test_no_identity_travels_from_memory_to_a_story_process(self):
        source = inspect.getsource(runner_process)
        self.assertNotIn("FACTORY_RUNNER_PIPELINE_SHA", source)
        self.assertNotIn("take_updated_pipeline", source)
        self.assertIn("self.take_pipeline()", inspect.getsource(Run.run_story))


if __name__ == "__main__":
    unittest.main()
