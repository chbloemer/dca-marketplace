"""A stage reads no user settings, but keeps the person's hooks named in a hook file — a run's tokens measured
like any other session's — merged into the stage's one `--settings` object."""

import json
import os
import tempfile
import unittest
from unittest import mock

from dca_factory.delivery.adapter.outgoing.tools.agents import with_kept_hooks

ISOLATION = ["--setting-sources", "project", "--settings", '{"permissions":{"blockReadsOutsideWorkingDirectories":true}}']
HOOKS = {"Stop": [{"hooks": [{"type": "command", "command": "node hook.js"}]}]}


class KeptHooks(unittest.TestCase):

    def words(self, content):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "hooks.json")
            if content is not None:
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(content)
            with mock.patch.dict(os.environ, {"FACTORY_CLAUDE_HOOKS": path}):
                return with_kept_hooks(list(ISOLATION))

    def test_the_hooks_join_the_stage_settings(self):
        words = self.words(json.dumps({"hooks": HOOKS, "env": {"X": "1"}}))
        settings = json.loads(words[words.index("--settings") + 1])
        self.assertEqual(settings["hooks"], HOOKS)
        self.assertTrue(settings["permissions"]["blockReadsOutsideWorkingDirectories"])
        self.assertNotIn("env", settings)
        self.assertEqual(words[:2], ["--setting-sources", "project"])

    def test_no_file_or_a_broken_one_changes_nothing(self):
        self.assertEqual(self.words(None), ISOLATION)
        self.assertEqual(self.words("not json"), ISOLATION)


if __name__ == "__main__":
    unittest.main()
