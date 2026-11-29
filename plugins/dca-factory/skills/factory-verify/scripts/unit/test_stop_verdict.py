"""A stop is a verdict on its inputs (WP-243 #4): a story set aside by --keep-going and a story whose commit the main
checkout could not take hold only while what they were taken on holds — the story, its epic, the main checkout. A
changed input voids the stop and the story runs again by itself; an unchanged one stays stopped."""

import os
import subprocess
import unittest

from support import project, schedule
from dca_factory.delivery.adapter.outgoing.files import run_marks
from dca_factory.delivery.adapter.outgoing.files import journal_files as journal
from dca_factory.delivery.application.backlog.run_backlog import RunBacklogCommand, RunBacklogUseCase
from dca_factory.delivery.application.shared.backlog_schedule import ScheduleRead
from dca_factory.delivery.domain.model.story_state import Mark
from test_backlog_run import Lines, Records, Starts, Store, queue_of


def scheduled(p, **kwargs):
    return schedule.schedule_data(p.root, p.epics, p.runs, **kwargs)


class SkipOnItsDigest(unittest.TestCase):
    """The schedule's side: `--skip <story>@<digest>` holds while the story reads as it did."""

    def test_a_skip_holds_on_its_digest_and_is_void_once_the_story_changed(self):
        with project() as p:
            path = p.story("A-1")
            p.story("B-1", deps=("A-1",))
            taken = run_marks.backlog_digest(path)
            data = scheduled(p, slots=1, skip=(f"A-1@{taken}",))
            self.assertEqual(data["stories"]["A-1"]["state"], "stopped")
            self.assertEqual(data["stories"]["B-1"]["state"], "blocked")
            self.assertTrue(data["wait"], "a story set aside on its digest waits for its change")
            with open(path, "a", encoding="utf-8") as handle:
                handle.write("\nA criterion the person repaired.\n")
            data = scheduled(p, slots=1, skip=(f"A-1@{taken}",))
            self.assertEqual(data["stories"]["A-1"]["state"], "ready")
            self.assertEqual(data["next"], "A-1")

    def test_a_change_of_the_epic_voids_the_skip_too(self):
        with project() as p:
            path = p.story("A-1")
            taken = run_marks.backlog_digest(path)
            with open(os.path.join(os.path.dirname(os.path.dirname(path)), "epic.md"), "a", encoding="utf-8") as h:
                h.write("\nThe epic's outcome, sharpened.\n")
            self.assertEqual(scheduled(p, slots=1, skip=(f"A-1@{taken}",))["stories"]["A-1"]["state"], "ready")


class WatchedSchedule:
    """A schedule that voids a skip whose story's digest changed, as the real one does."""

    def __init__(self, *stories):
        self.stories = list(stories)
        self.digests = {s: "d1" for s in stories}
        self.skips = []

    def read(self, slots, busy, skip):
        self.skips.append(tuple(skip))
        held = {e.partition("@")[0] for e in skip if e.partition("@")[2] == self.digests[e.partition("@")[0]]}
        named = [(s, "plan") for s in self.stories if s not in busy and s not in held][:max(slots, 1)]
        text = "\n".join(f"next: {s} {start}" for s, start in named) or "next: none — nothing ready"
        return ScheduleRead(True, text, tuple(named), bool(held))

    def digest(self, story):
        return self.digests[story]


class Worker:
    """A-1 stops (exit 1) until its digest is d2; each wait is one look, the second look after the person's repair."""

    def __init__(self, schedule, looks):
        self.schedule, self.looks, self.ran, self.waited = schedule, looks, [], 0

    def prune(self):
        pass

    def renew(self):
        return True

    def stop_asked(self):
        return None

    def stop_place(self):
        return "stop"

    def claims(self):
        return ""

    def wait(self, interval):
        self.waited += 1
        if self.waited > self.looks:
            raise StopIteration
        if self.waited == 2:
            self.schedule.digests["A-1"] = "d2"         # the person repaired the story between two looks

    def run(self, story, start):
        self.ran.append(story)
        if story == "A-1" and self.schedule.digests["A-1"] == "d1":
            return 1
        self.schedule.stories.remove(story)
        return 0

    def work(self, busy):
        pass

    def capped(self):
        return False


class WatchRunsAChangedStoryAgain(unittest.TestCase):

    def run_watch(self, looks):
        schedule = WatchedSchedule("A-1")
        worker = Worker(schedule, looks)
        lines = Lines()
        use_case = RunBacklogUseCase(schedule, worker, worker, queue_of(Store(), Records(), Starts(), lines), lines)
        try:
            code = use_case.execute(RunBacklogCommand(1, watch=True, keep_going=True, interval=0))
        except StopIteration:
            code = None
        return schedule, worker, code

    def test_a_stopped_story_runs_again_within_the_watch_once_its_digest_changed(self):
        schedule, worker, code = self.run_watch(looks=3)
        self.assertEqual(worker.ran, ["A-1", "A-1"])
        self.assertIn(("A-1@d1",), schedule.skips, "the skip carries the digest the story stopped on")
        self.assertEqual(code, 0, "the story that ran again and went on is no stop of the run any more")

    def test_an_unchanged_stopped_story_stays_stopped(self):
        _schedule, worker, code = self.run_watch(looks=1)
        self.assertEqual(worker.ran, ["A-1"])
        self.assertIsNone(code, "the watch keeps waiting on the story set aside")


def git(root, *args):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=root, capture_output=True,
                          text=True, check=True).stdout


class CheckoutRefusalOnItsInputs(unittest.TestCase):
    """The integrate step's CHECKOUT refusal carries what the main checkout and the story were; a change asks again."""

    def refused(self, p, path):
        p.run_file("A-1", ".gate-integrate.txt", "gate:fail checkout\n")
        journal.journal_append(p.runs, "A-1", "gate", "integrate", "exit=1", "fail=checkout",
                               f"checkout={run_marks.checkout_digest(path, p.root)}")

    def test_the_refusal_holds_on_an_unchanged_checkout_and_is_void_once_it_changed(self):
        with project() as p:
            git(p.root, "init", "-q")
            with open(os.path.join(p.root, ".gitignore"), "w", encoding="utf-8") as handle:
                handle.write("/.dca-factory/\n")
            path = p.story("A-1")
            git(p.root, "add", "-A")
            git(p.root, "commit", "-qm", "base")
            with open(os.path.join(p.root, "in-the-way.txt"), "w", encoding="utf-8") as handle:
                handle.write("a person's work\n")
            self.refused(p, path)
            self.assertNotIn(Mark.CHECKOUT_CHANGED, facts_marks(p, "A-1", path))
            os.remove(os.path.join(p.root, "in-the-way.txt"))           # the person moved it out of the way
            self.assertIn(Mark.CHECKOUT_CHANGED, facts_marks(p, "A-1", path))


def facts_marks(p, story_id, path):
    from dca_factory.delivery.adapter.outgoing.files.story_facts_files import StoryFactsFiles
    from dca_factory.delivery.adapter.outgoing.files.story_files import story_of
    from dca_factory.sharedkernel.adapter.outgoing.markdown.front_matter import read_front_matter
    front, body = read_front_matter(path)
    facts = StoryFactsFiles(p.root, p.runs, story_id, front, path, story_of(path, front, body))
    return facts.marks({}, {})


if __name__ == "__main__":
    unittest.main()
