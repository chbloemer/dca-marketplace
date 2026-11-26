"""A pipeline `update` installed while the runner waited is the one the next story's process loads and compares
against — but only where the install's stamp records it; a file changed by hand still stops the run."""

import os
import tempfile
import types
import unittest

from dca_factory.delivery.adapter.outgoing.files.pipeline_digest import STAMP
from dca_factory.delivery.adapter.outgoing.process.runner_process import Run


def runner(home, started, now):
    fake = types.SimpleNamespace(home=home, pipeline_sha=started)
    fake.pipeline_hash = lambda folder=None: now
    return fake


class PipelineUpdatedWhileWaiting(unittest.TestCase):

    def stamp(self, home, sha):
        with open(os.path.join(home, STAMP), "w", encoding="utf-8") as handle:
            handle.write(f"version: x\nsha256: {sha}\n")

    def test_an_update_the_stamp_records_is_taken(self):
        with tempfile.TemporaryDirectory() as home:
            os.makedirs(os.path.dirname(os.path.join(home, STAMP)), exist_ok=True)
            self.stamp(home, "new")
            fake = runner(home, "old", "new")
            Run.take_updated_pipeline(fake)
            self.assertEqual(fake.pipeline_sha, "new")

    def test_a_change_by_hand_is_not_taken(self):
        with tempfile.TemporaryDirectory() as home:
            os.makedirs(os.path.dirname(os.path.join(home, STAMP)), exist_ok=True)
            self.stamp(home, "old")
            fake = runner(home, "old", "edited")
            Run.take_updated_pipeline(fake)
            self.assertEqual(fake.pipeline_sha, "old")


if __name__ == "__main__":
    unittest.main()
