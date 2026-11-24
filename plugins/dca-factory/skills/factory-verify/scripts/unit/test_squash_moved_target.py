"""A main line that moves while a story is integrated keeps what it gained: the story's squash merges it again
instead of taking its newest commits back (a decision record committed on the main line during the integrate stage
was deleted by the story's commit)."""

import os
import subprocess
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.git import worktree_steps


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout.strip()


def write(cwd, rel, text):
    os.makedirs(os.path.dirname(os.path.join(cwd, rel)) or cwd, exist_ok=True)
    with open(os.path.join(cwd, rel), "w") as handle:
        handle.write(text)


class SquashMovedTargetTest(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        git(self.home, "init", "-q", "-b", "main")
        write(self.home, "README.md", "a project\n")
        git(self.home, "add", ".")
        git(self.home, "commit", "-qm", "start")
        self.tree = os.path.join(tempfile.mkdtemp(), "story")
        git(self.home, "worktree", "add", "-q", "-b", "story/A-1", self.tree)
        write(self.tree, "src/a.txt", "the story's code\n")
        git(self.tree, "add", ".")
        git(self.tree, "commit", "-qm", "wip")
        self.runs = tempfile.mkdtemp()

    def squash(self):
        return worktree_steps.squash_story(self.tree, self.runs, "A-1", "main", {"context": "delivery"},
                                           "# Do a thing\n")

    def test_a_record_committed_on_the_main_line_during_integration_stays(self):
        git(self.tree, "merge", "-q", "--no-edit", "main")
        write(self.home, "product/epics/x/A-2/decisions/01.md", "an answer\n")
        git(self.home, "add", ".")
        git(self.home, "commit", "-qm", "answer A-2-01")
        self.assertEqual(0, self.squash())
        files = git(self.tree, "ls-tree", "-r", "--name-only", "HEAD").splitlines()
        self.assertIn("product/epics/x/A-2/decisions/01.md", files)
        self.assertIn("src/a.txt", files)
        self.assertEqual(git(self.home, "rev-parse", "main"), git(self.tree, "rev-parse", "HEAD^"))

    def test_a_main_line_that_does_not_merge_cleanly_is_not_squashed(self):
        write(self.home, "src/a.txt", "main's own\n")
        git(self.home, "add", ".")
        git(self.home, "commit", "-qm", "conflict")
        before = git(self.tree, "rev-parse", "HEAD")
        self.assertEqual(1, self.squash())
        self.assertEqual(before, git(self.tree, "rev-parse", "HEAD"))
        self.assertEqual("", git(self.tree, "status", "--porcelain"))


if __name__ == "__main__":
    unittest.main()
