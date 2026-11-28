"""The main line has one writer (WP-243 #3, #7): every commit the factory makes there holds the lock integrate holds
from its merge to its landing, the commit hook refuses a person's commit while another writer holds it, naming the
holder, and a record is written and committed in one step — a refused commit is a failure, never a leftover."""

import os
import subprocess
import threading
import time
import unittest

from support import project, write
from dca_factory.building_blocks import UseCaseException
from dca_factory.delivery.adapter.outgoing.files.acceptance_record_files import AcceptanceRecordFiles
from dca_factory.delivery.adapter.outgoing.files.journal_events import JournalEventPublisher
from dca_factory.delivery.adapter.outgoing.git.backlog_changes import BacklogChangeFiles
from dca_factory.delivery.adapter.outgoing.git.main_line_lock import (
    HOLDER_FILE, TOKEN_VARIABLE, MainLineLockFolder, lock_path)
from dca_factory.delivery.adapter.outgoing.git.record_commits import MainLineRecordCommits
from dca_factory.delivery.application.delivery.ask_acceptance import AskAcceptanceCommand, AskAcceptanceUseCase
from dca_factory.delivery.application.delivery.check_change import CheckChangeCommand, CheckChangeUseCase
from dca_factory.delivery.application.shared.record_commits import RecordNotKept
from dca_factory.delivery.domain.model.moment import Moment
from dca_factory.delivery.domain.model.story import StoryId
from dca_factory.sharedkernel.adapter.outgoing.profile import profile_files as profiles

INTEGRATE = "runner:host:4242 integrating S-9"


def git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *args], cwd=root,
                          capture_output=True, text=True).stdout


def held_elsewhere(path, holder=INTEGRATE):
    """The lock as another process — integrate — holds it: its folder and its holder, a token not this process's."""
    os.makedirs(path)
    write(os.path.join(path, HOLDER_FILE), f"0123456789abcdef\n{holder}\n")


def given_back(path):
    os.remove(os.path.join(path, HOLDER_FILE))
    os.rmdir(path)


class Directly:
    def in_transaction(self, work):
        return work()


class Repository:
    def __init__(self, p):
        self.p = p
        git(p.root, "init", "-q")
        p.story("S-1")
        write(os.path.join(p.root, ".gitignore"), ".dca-factory/\n")
        git(p.root, "add", "-A")
        git(p.root, "commit", "-qm", "start")
        self.lock = lock_path(p.root, p.runs)


class MainLineLockTest(unittest.TestCase):

    def setUp(self):
        os.environ.pop(TOKEN_VARIABLE, None)

    def tearDown(self):
        os.environ.pop(TOKEN_VARIABLE, None)

    # (a) a verb's commit waits for the lock integrate holds, and is refused, naming it, once the wait is over
    def test_a_verbs_commit_is_refused_while_integrate_holds_the_main_line(self):
        with project() as p:
            r = Repository(p)
            held_elsewhere(r.lock)
            changes = BacklogChangeFiles(p.root, p.runs, lambda: None,
                                         MainLineLockFolder(r.lock, "a verb", 0.3, sleep=time.sleep).held)
            story = write(os.path.join(p.epics, "sample", "S-1", "story.md"), "# changed by a verb\n")
            committed = changes.commit([os.path.relpath(story, p.root)], "chore(S-1): answer\n")
            self.assertEqual("", committed.head)
            self.assertIn(INTEGRATE, committed.refusal)
            self.assertEqual("start", git(p.root, "log", "-1", "--format=%s").strip())
            self.assertTrue(os.path.isdir(r.lock), "the holder's lock is left as it is")

    def test_a_verbs_commit_waits_for_integrate_to_give_the_main_line_back(self):
        with project() as p:
            r = Repository(p)
            held_elsewhere(r.lock)
            threading.Timer(0.5, given_back, (r.lock,)).start()
            changes = BacklogChangeFiles(p.root, p.runs, lambda: None,
                                         MainLineLockFolder(r.lock, "a verb", 10, sleep=time.sleep).held)
            story = write(os.path.join(p.epics, "sample", "S-1", "story.md"), "# changed by a verb\n")
            committed = changes.commit([os.path.relpath(story, p.root)], "chore(S-1): answer\n")
            self.assertEqual("", committed.refusal)
            self.assertEqual("chore(S-1): answer", git(p.root, "log", "-1", "--format=%s").strip())
            self.assertFalse(os.path.exists(r.lock), "given back after the commit")

    def test_the_lock_is_one_for_the_process_holding_it_and_the_processes_it_starts(self):
        with project() as p:
            r = Repository(p)
            outer = MainLineLockFolder(r.lock, "integrate", None)
            with outer.held():
                with MainLineLockFolder(r.lock, "the delivery commit", 0).held():
                    pass
                self.assertTrue(os.path.isdir(r.lock), "the inner holder gives nothing back")
                self.assertIsNone(MainLineLockFolder(r.lock, "the commit hook", 0).holder())
            self.assertFalse(os.path.exists(r.lock))

    # (b) the commit hook refuses a commit while another writer holds the main line, naming it
    def test_the_commit_hook_refuses_a_commit_while_the_main_line_is_held_naming_the_holder(self):
        with project() as p:
            r = Repository(p)
            held_elsewhere(r.lock)
            verdict = CheckChangeUseCase({}, Index(), Runs(), MainLineLockFolder(r.lock, "the commit hook", 0.2)) \
                .execute(CheckChangeCommand(True, None))
            refused = [m for state, check, m in verdict.entries if state == "fail" and check == "main-line"]
            self.assertTrue(verdict.failed)
            self.assertEqual(1, len(refused), verdict.entries)
            self.assertIn(INTEGRATE, refused[0])
            given_back(r.lock)
            verdict = CheckChangeUseCase({}, Index(), Runs(), MainLineLockFolder(r.lock, "the commit hook", 0.2)) \
                .execute(CheckChangeCommand(True, None))
            self.assertFalse(verdict.failed, verdict.entries)

    # (c) an acceptance record is committed in the step that writes it
    def test_an_acceptance_record_is_committed_when_it_is_written(self):
        with project() as p:
            Repository(p)
            profiles.set_places({})
            asked = self.ask(p).execute(AskAcceptanceCommand(StoryId("S-1"), Moment("2026-11-28T10:00:00Z"))).record
            self.assertIn(asked.value, git(p.root, "log", "-1", "--format=%s"))
            self.assertEqual("", git(p.root, "status", "--porcelain", "--", "product").strip())

    # (d) a refused commit of a record is a failure, and the record is not left behind as a person's change
    def test_a_refused_record_commit_is_a_failure_and_leaves_no_record(self):
        with project() as p:
            Repository(p)
            profiles.set_places({})
            write(os.path.join(p.root, ".git", "index.lock"), "")   # git refuses every add and commit
            with self.assertRaises(RecordNotKept) as refused:
                self.ask(p).execute(AskAcceptanceCommand(StoryId("S-1"), Moment("2026-11-28T10:00:00Z")))
            self.assertIsInstance(refused.exception, UseCaseException)
            self.assertIn("could not be committed", str(refused.exception))
            self.assertFalse(os.listdir(os.path.join(p.epics, "sample", "S-1", "decisions"))
                             if os.path.isdir(os.path.join(p.epics, "sample", "S-1", "decisions")) else [])

    @staticmethod
    def ask(p):
        return AskAcceptanceUseCase(AcceptanceRecordFiles(p.root, p.epics, p.runs, {}), MainLineRecordCommits(p.epics),
                                    JournalEventPublisher(p.runs), Directly())


class Index:
    """A commit of the backlog alone, with nothing for `checks.backlog` to run."""

    def pipeline_paths(self):
        return None

    def backlog_paths(self):
        return ["product/epics/sample/S-1/story.md"]

    def detach(self):
        pass


class Runs:
    def test_keys(self):
        return []


if __name__ == "__main__":
    unittest.main()
