"""What a window changed is one answer (WP-243 #24): the window's tree after minus its tree before, a move one rename.
Every caller that asks "what changed" — the files check, the gate's list, the round record, the window's and the
story's records, the guarded set, the document's paths — gets that same set, while the window is open and after it
ended, committed or not."""

import os
import subprocess
import tempfile
import unittest

from support import evidence, write
from dca_factory.sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir
from dca_factory.delivery.adapter.outgoing.files import change_sets, guarded_files, round_files, skeletons, snapshots
from dca_factory.delivery.domain.model.stage import StageName
from dca_factory.delivery.domain.model.story import StoryId
from dca_factory.delivery.domain.model.tree_observation import TreeChange

STORY = "S-1"


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=cwd, capture_output=True,
                          text=True, check=True).stdout.strip()


class OneChangeSet(unittest.TestCase):

    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.root = self.scratch.name
        self.runs = os.path.join(self.root, ".dca-factory", "runs")
        self.folder = evidence_dir(self.runs, STORY)
        git(self.root, "init", "-q", "-b", "main")
        write(os.path.join(self.root, ".gitignore"), ".dca-factory/\n")
        for name, text in (("Kept.java", "class Kept {}\n"), ("Edited.java", "class Edited {}\n"),
                           ("Gone.java", "class Gone {}\n"),
                           ("Moved.java", "class Moved {\n  int a;\n  int b;\n  int c;\n  int d;\n}\n")):
            write(os.path.join(self.root, "src", name), text)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        self.cwd = os.getcwd()
        os.chdir(self.root)

    def tearDown(self):
        os.chdir(self.cwd)
        self.scratch.cleanup()

    def journal(self, *lines):
        os.makedirs(self.folder, exist_ok=True)
        with open(os.path.join(self.folder, "journal.tsv"), "a", encoding="utf-8") as handle:
            handle.writelines(line + "\n" for line in lines)

    def build_window(self, commit=False):
        """A build window that edits one file, removes one, adds one and moves one into another folder."""
        snapshots.observe_edge(self.root, self.folder, snapshots.Edge.START, "build")
        self.journal("2026-12-01T10:00:00.000Z\tstage-start\tbuild\ttool=claude")
        write(os.path.join(self.root, "src", "Edited.java"), "class Edited { int x; }\n")
        os.remove(os.path.join(self.root, "src", "Gone.java"))
        write(os.path.join(self.root, "src", "Added.java"), "class Added {}\n")
        os.makedirs(os.path.join(self.root, "lib"))
        os.replace(os.path.join(self.root, "src", "Moved.java"), os.path.join(self.root, "lib", "Moved.java"))
        if commit:
            git(self.root, "add", "-A")
            git(self.root, "commit", "-qm", "the stage committed")

    def end_window(self):
        snapshots.observe_edge(self.root, self.folder, snapshots.Edge.END, "build")
        self.journal("2026-12-01T10:05:00.000Z\tstage-end\tbuild\texit=0")
        change_sets.record_changes(self.root, self.runs, STORY, "build")

    def callers(self):
        """What every caller that asks "what the build stage changed" answers."""
        answers = {}
        answers["change_set"] = sorted(p.value for p in
                                       change_sets.stage_change(self.root, self.runs, STORY, "build").change.places())
        facts = evidence(self.root, self.runs).stage_changes(StoryId(STORY), StageName("build"), ())
        answers["files-listed"] = sorted(p.value for p in facts.changed)
        answers["files skeleton"] = sorted(skeletons.changed_for_skeleton(self.root, self.runs, STORY, "build"))
        return answers

    want = ["lib/Moved.java", "src/Added.java", "src/Edited.java", "src/Gone.java"]

    def test_a_move_is_one_rename_where_it_went(self):
        self.build_window()
        self.end_window()
        rows = change_sets.stage_change(self.root, self.runs, STORY, "build").change.rows
        moved = [r for r in rows if r.change is TreeChange.RENAMED]
        self.assertEqual([(r.place.value, r.origin.value) for r in moved], [("lib/Moved.java", "src/Moved.java")])
        self.assertNotIn("src/Moved.java", [r.place.value for r in rows], "a move is never a removal beside an addition")

    def test_every_caller_gets_the_same_set_while_the_window_is_open_and_after_it_ended(self):
        self.build_window()
        inside = self.callers()
        self.assertEqual(inside, {name: self.want for name in inside})
        self.end_window()
        after = self.callers()
        after["round record"] = sorted(round_files.changed_by(self.runs, STORY, "build"))
        after["window record"] = sorted(p.value for p in
                                        change_sets.read_view(os.path.join(self.folder, "changed-build.txt")).places())
        self.assertEqual(after, {name: self.want for name in after})

    def test_a_window_that_committed_answers_the_same_set(self):
        self.build_window(commit=True)
        self.end_window()
        self.assertEqual(self.callers(), {name: self.want for name in self.callers()})

    def test_the_story_level_callers_get_the_same_set(self):
        self.build_window()
        self.end_window()
        story = sorted(p.value for p in change_sets.story_change(self.root, self.runs, STORY).change.places())
        self.assertEqual(story, self.want)
        self.assertEqual(sorted(guarded_files.story_changed(self.root, self.runs, STORY)), self.want)
        self.assertEqual(sorted(p.value for p in
                                change_sets.read_view(os.path.join(self.folder, "changed.txt")).places()), self.want)
        present = sorted(p.value for p in change_sets.story_change(self.root, self.runs, STORY).change.present())
        self.assertEqual(present, [p for p in self.want if p != "src/Gone.java"])

    def test_a_shared_window_answers_for_the_stages_it_ran(self):
        snapshots.observe_edge(self.root, self.folder, snapshots.Edge.START, "builder")
        self.journal("2026-12-01T10:00:00.000Z\tstage-start\tbuilder\ttool=claude")
        write(os.path.join(self.root, "src", "Added.java"), "class Added {}\n")
        found = change_sets.stage_change(self.root, self.runs, STORY, "build")
        self.assertEqual((found.window, [p.value for p in found.change.places()]), ("builder", ["src/Added.java"]))


if __name__ == "__main__":
    unittest.main()
