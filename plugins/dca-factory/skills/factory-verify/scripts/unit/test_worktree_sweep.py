"""The sweep at a run's start removes the worktrees no story comes back to — and reads only what can be one: a folder
named by a story's id. A file the desktop leaves there (`.DS_Store`) is no story, and nothing is removed for it."""

import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.git.worktree_steps import worktree_folders, worktree_prune
from dca_factory.delivery.adapter.outgoing.git.worktrees import worktrees_dir


class WorktreeSweep(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        subprocess.run(["git", "init", "-q", self.root], check=True, capture_output=True)
        os.makedirs(os.path.join(self.root, "product", "epics"))
        self.folder = os.path.join(self.root, worktrees_dir())
        os.makedirs(os.path.join(self.folder, "GONE-1"))
        with open(os.path.join(self.folder, ".DS_Store"), "wb") as handle:
            handle.write(b"\0\0\0\1Bud1")

    def test_only_folders_a_story_can_be_named_by_are_read(self):
        self.assertEqual(worktree_folders(self.folder), ["GONE-1"])

    def test_a_file_in_the_worktrees_folder_is_no_story_and_stays(self):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            worktree_prune(self.root, os.path.join(self.root, "product", "epics"))
        self.assertNotIn(".DS_Store", said.getvalue())
        self.assertIn("worktree: GONE-1 — no story of that id", said.getvalue())
        self.assertTrue(os.path.isfile(os.path.join(self.folder, ".DS_Store")))
        self.assertFalse(os.path.exists(os.path.join(self.folder, "GONE-1")))


if __name__ == "__main__":
    unittest.main()
