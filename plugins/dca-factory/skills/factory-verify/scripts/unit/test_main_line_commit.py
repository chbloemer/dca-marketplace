"""What the pipeline writes into a checkout outside a story's own commit is committed at once, those paths only."""

import os
import subprocess
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.delivery.adapter.outgoing.git.main_line import commit_on_main_line
from dca_factory.delivery.application.shared.backlog_changes import Committed


def git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *args], cwd=root,
                          capture_output=True, text=True).stdout


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


class MainLineCommitTest(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        git(self.root, "init", "-q")
        write(self.root, "product/epics/e/S-1/decisions/01.md", "# question\n")
        write(self.root, "product/epics/e/S-1/story.md", "# story\n")
        write(self.root, "notes.md", "a person's\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "start")

    def test_the_stamp_and_the_answered_line_are_committed_and_a_persons_change_stays(self):
        record = write(self.root, "product/epics/e/S-1/decisions/01.md", "# question\n\n## Applied\nstage: plan\n")
        story = write(self.root, "product/epics/e/S-1/story.md", "# story\n- answered: b (S-1-01)\n")
        write(self.root, "notes.md", "a person's, half written\n")
        git(self.root, "add", "notes.md")
        self.assertTrue(commit_on_main_line(os.path.dirname(story), [story, os.path.dirname(record)],
                                            "chore(S-1): apply S-1-01\n").head)
        self.assertEqual("chore(S-1): apply S-1-01", git(self.root, "log", "-1", "--format=%s").strip())
        self.assertEqual("M  notes.md", git(self.root, "status", "--porcelain").strip())

    def test_nothing_changed_commits_nothing(self):
        story = os.path.join(self.root, "product/epics/e/S-1/story.md")
        self.assertEqual(Committed("", ""), commit_on_main_line(self.root, [story], "chore: nothing\n"))
        self.assertEqual("start", git(self.root, "log", "-1", "--format=%s").strip())

    def test_outside_a_repository_it_commits_nothing(self):
        bare = tempfile.mkdtemp()
        self.assertEqual(Committed("", ""), commit_on_main_line(bare, [write(bare, "a.md", "x\n")], "chore: nothing\n"))


if __name__ == "__main__":
    unittest.main()
