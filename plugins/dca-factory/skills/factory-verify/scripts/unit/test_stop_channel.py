"""One cooperative stop channel on every OS (WP-243 #30): `down`, `drain` and `up` write one desired-state record, the
runner reads it between stages and between stories, and no meaning rides on a signal — `down` is the same on the
Windows path as on POSIX; only `--now` interrupts. The page runs verbs and calls no use case that writes."""

import ast
import contextlib
import os
import shutil
import tempfile
import unittest
from unittest import mock

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.process import desired_state, factory_process, runner_process
from dca_factory.delivery.adapter.outgoing.process.desired_state import StopAsked
from dca_factory.delivery.application.shared.run_stop import DOWN_EXIT, Stopped


class Folder(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.dir = os.path.join(self.root, ".dca-factory")
        os.makedirs(self.dir)
        for name, value in (("factory_dir", self.dir), ("stamp_utc", "2026-11-30T10:00:00Z")):
            patcher = mock.patch.object(factory_process, name, lambda value=value: value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.owner = "runner:host:4242"
        self.alive = dict(owner=self.owner, alive=True, pid=4242, since="", how="up", stopping=False, backlog=True)

    def stop(self):
        return os.path.join(self.dir, "stop")

    def backlog(self):
        return os.path.join(self.dir, "backlog")


class DownOnEveryOs(Folder):

    def test_down_writes_the_stage_record_and_sends_no_signal_on_either_os_path(self):
        for system in ("posix", "nt"):
            with contextlib.suppress(OSError):
                os.remove(self.stop())
            desired_state.switch_backlog(self.backlog(), True, "ann", "t")
            with mock.patch.object(factory_process.os, "name", system), \
                    mock.patch.object(factory_process, "worker", lambda cwd: dict(self.alive)), \
                    mock.patch.object(factory_process.os, "kill") as kill, \
                    mock.patch.object(factory_process, "interrupt_runner") as interrupt:
                self.assertEqual(0, factory_process.down(self.root, wait=False, by="ann"))
            self.assertIs(StopAsked.STAGE, desired_state.stop_record(self.stop(), self.owner), system)
            self.assertFalse(os.path.isfile(self.backlog()), system)
            kill.assert_not_called()
            interrupt.assert_not_called()

    def test_down_no_longer_spares_a_factory_whose_page_is_open(self):
        with mock.patch.object(factory_process, "worker", lambda cwd: dict(self.alive)), \
                mock.patch.object(factory_process, "running_page", lambda cwd: {"port": 1, "pid": 1}):
            factory_process.down(self.root, wait=False)
        self.assertIs(StopAsked.STAGE, desired_state.stop_record(self.stop(), self.owner))

    def test_the_runner_stops_at_its_next_checkpoint_on_the_record_alone(self):
        desired_state.write_stop(self.stop(), StopAsked.STAGE, "ann", "t", self.owner)
        run = runner_process.Run.__new__(runner_process.Run)
        run.pending, run.stop_file, run.worker = None, self.stop(), self.owner
        with self.assertRaises(Stopped) as stopped:
            run.checkpoint()
        self.assertEqual(DOWN_EXIT, stopped.exception.code)

    def test_a_record_for_another_worker_asks_nothing_of_this_one(self):
        desired_state.write_stop(self.stop(), StopAsked.STAGE, "ann", "t", "runner:host:1")
        run = runner_process.Run.__new__(runner_process.Run)
        run.pending, run.stop_file, run.worker = None, self.stop(), self.owner
        run.checkpoint()


class DrainAndUp(Folder):

    def test_drain_takes_the_backlog_away_and_leaves_the_worker_up(self):
        desired_state.switch_backlog(self.backlog(), True, "ann", "t")
        with mock.patch.object(factory_process, "worker", lambda cwd: dict(self.alive)):
            self.assertEqual(0, factory_process.drain(self.root))
        self.assertFalse(os.path.isfile(self.backlog()))
        self.assertIsNone(desired_state.stop_record(self.stop(), self.owner))

    def test_drain_down_asks_the_worker_down_after_its_stories(self):
        with mock.patch.object(factory_process, "worker", lambda cwd: dict(self.alive)):
            factory_process.drain(self.root, down_after=True)
        self.assertIs(StopAsked.STORIES, desired_state.stop_record(self.stop(), self.owner))

    def test_up_takes_a_verbs_stop_back_but_never_a_hand_touch(self):
        desired_state.write_stop(self.stop(), StopAsked.STORIES, "ann", "t", self.owner)
        self.assertTrue(desired_state.take_back_stop(self.stop()))
        open(self.stop(), "w").close()
        self.assertFalse(desired_state.take_back_stop(self.stop()))
        self.assertIs(StopAsked.STORIES, desired_state.stop_record(self.stop(), self.owner))


class ThePageRunsVerbs(unittest.TestCase):

    def test_the_web_adapter_imports_no_use_case_that_writes(self):
        web = os.path.join(os.path.dirname(factory_process.__file__), "..", "..", "incoming", "web")
        found = []
        for name in sorted(os.listdir(web)):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(web, name), encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and "application" in (node.module or ""):
                    found += [f"{name}: {alias.name}" for alias in node.names if alias.name.endswith("Command")]
        self.assertEqual([], found, "a press runs the factory's verb, never a use case in the page's process")


if __name__ == "__main__":
    unittest.main()
