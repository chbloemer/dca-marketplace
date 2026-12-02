"""Runtime state stays out of the shared tree (WP-243 #8): a story that is not delivered writes its journal where git
does not look, so the main checkout holds no tracked file a running process keeps changing; the delivery commit
makes it the story's committed record, and the readers read the running journal while it is there."""

import os
import subprocess
import unittest

from support import project
from dca_factory.delivery.adapter.outgoing.files import journal_files as journal
from dca_factory.delivery.adapter.outgoing.files import run_marks, status_facts
from dca_factory.delivery.adapter.outgoing.files.delivery_writes import story_journals
from dca_factory.delivery.adapter.outgoing.files.story_record import journal_ignore_lines
from dca_factory.sharedkernel.adapter.outgoing.profile import profile_files as profiles


def git(root, *args):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=root, capture_output=True,
                          text=True, check=True).stdout


def checkout(p):
    git(p.root, "init", "-q")
    with open(os.path.join(p.root, ".gitignore"), "w", encoding="utf-8") as handle:
        handle.write("\n".join(journal_ignore_lines(profiles.evidence_rel())) + "\n")
    p.story("A-1")
    git(p.root, "add", "-A")
    git(p.root, "commit", "-qm", "base")


class RunningStory(unittest.TestCase):

    def test_a_running_story_leaves_the_main_checkout_clean(self):
        with project() as p:
            checkout(p)
            journal.journal_append(p.runs, "A-1", "stage-start", "plan", "tool=claude")
            journal.journal_append(p.runs, "A-1", "gate", "plan", "exit=0")
            self.assertEqual(git(p.root, "status", "--porcelain", "--untracked-files=all"), "")
            self.assertEqual(story_journals(p.root), [], "no commit takes a running story's journal along")

    def test_a_story_with_a_committed_journal_from_before_keeps_it_unchanged_while_it_runs_again(self):
        with project() as p:
            checkout(p)
            p.evidence("A-1", profiles.JOURNAL, "2026-11-01T10:00:00Z\tstage-start\tplan\tseq=1\n")
            git(p.root, "add", "-A")
            git(p.root, "commit", "-qm", "an older journal")
            journal.journal_append(p.runs, "A-1", "stage-end", "plan")
            self.assertEqual(git(p.root, "status", "--porcelain"), "")
            self.assertEqual([e["kind"] for e in journal.journal_events(p.runs, "A-1")], ["stage-start", "stage-end"])

    def test_the_readers_read_a_running_storys_journal(self):
        with project() as p:
            p.story("A-1")
            journal.journal_append(p.runs, "A-1", "stage-start", "build", "tool=claude")
            self.assertTrue(run_marks.stage_open(p.runs, "A-1", "build"))
            self.assertTrue(status_facts.journal_timeline(p.runs, "A-1"))
            self.assertEqual([os.path.basename(os.path.dirname(j))
                              for j in profiles.journals_under(profiles.evidence_dir(p.runs))], ["A-1"])


class DeliveredStory(unittest.TestCase):

    def test_the_delivery_commit_takes_the_whole_journal_into_evidence(self):
        with project() as p:
            checkout(p)
            journal.journal_append(p.runs, "A-1", "stage-start", "plan")
            journal.journal_append(p.runs, "A-1", "event", journal.DELIVERED_EVENTS[0])
            taken = story_journals(p.root)
            self.assertEqual(taken, [f"{profiles.evidence_rel()}/A-1/{profiles.JOURNAL}"])
            git(p.root, "add", "--", *taken)
            git(p.root, "commit", "-qm", "deliver A-1")
            committed = git(p.root, "show", f"HEAD:{taken[0]}")
            self.assertIn("\tstage-start\tplan", committed)
            self.assertIn(f"\tevent\t{journal.DELIVERED_EVENTS[0]}", committed)
            self.assertFalse(os.path.isfile(os.path.join(profiles.evidence_dir(p.runs, "A-1"),
                                                         profiles.RUNNING_JOURNAL)))

    def test_a_reopened_story_runs_on_a_running_journal_again(self):
        with project() as p:
            checkout(p)
            journal.journal_append(p.runs, "A-1", "event", journal.DELIVERED_EVENTS[0])
            journal.fold_journal(profiles.evidence_dir(p.runs, "A-1"))
            journal.journal_append(p.runs, "A-1", "event", journal.REOPENED_EVENT)
            journal.journal_append(p.runs, "A-1", "stage-start", "build")
            folder = profiles.evidence_dir(p.runs, "A-1")
            self.assertNotIn("stage-start", open(os.path.join(folder, profiles.JOURNAL), encoding="utf-8").read())
            self.assertIn("stage-start", open(os.path.join(folder, profiles.RUNNING_JOURNAL), encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
