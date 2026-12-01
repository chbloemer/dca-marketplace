"""A fix names its cause: in a round the judge sent back, the build hand-over carries a `cause:` line
(GATE-FIX-CAUSE), and the factory's own `fix(…)` commits of the plugins carry a `Cause:` line (check-commits)."""

import importlib.util
import os
import subprocess
import tempfile
import unittest

from support import SCRIPTS, project, write
from dca_factory.delivery.adapter.outgoing.files.stage_evidence_files import StageEvidenceFiles
from dca_factory.delivery.domain.model.decision_record import JudgedDefect
from dca_factory.delivery.domain.model.stage import StageName
from dca_factory.delivery.domain.model.story import StoryId
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.delivery.domain.model.story_words import Count
from dca_factory.delivery.domain.service.kept_checks import KeptChecks
from dca_factory.sharedkernel.adapter.outgoing.profile import profile_files as profiles

REPOSITORY = os.path.abspath(os.path.join(SCRIPTS, "..", "..", "..", "..", ".."))
spec = importlib.util.spec_from_file_location("check_commits", os.path.join(REPOSITORY, "scripts", "check-commits.py"))
check_commits = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_commits)


class Story:
    id = StoryId("S-1")


class Evidence:
    def __init__(self, sent_back, defects, causes):
        self.sent_back, self.defects, self.causes = sent_back, defects, causes

    def judge_sent_back(self, story):
        return self.sent_back

    def judged_defects(self, story):
        return tuple(JudgedDefect(Detail(f"src/a.py:{n}"), Detail(s)) for n, s in enumerate(self.defects))

    def named_causes(self, story, stage):
        return None if self.causes is None else Count(self.causes)


def states(findings):
    return [f.state.value for f in findings]


class FixCauseGate(unittest.TestCase):

    def check(self, *evidence):
        return KeptChecks.fix_cause(Story(), StageName("build"), Evidence(*evidence))

    def test_a_round_whose_build_names_no_cause_is_refused(self):
        self.assertEqual(["fail"], states(self.check(True, ["major"], 0)))
        self.assertEqual(["fail"], states(self.check(True, ["major"], None)))

    def test_a_round_whose_build_names_a_cause_passes(self):
        self.assertEqual(["pass"], states(self.check(True, ["major", "minor"], 1)))

    def test_no_round_or_no_blocking_defect_is_skipped(self):
        self.assertEqual(["skip"], states(self.check(False, ["major"], 0)))
        self.assertEqual(["skip"], states(self.check(True, ["minor"], 0)))

    def test_the_hand_over_counts_the_causes_its_block_names(self):
        with project() as p:
            profiles.set_places({})
            write(os.path.join(p.runs, "S-1", "build.md"),
                  "---\ncauses:\n- two writers of the cart — one now\n- a stale read; read from the store\n---\n"
                  "# build\n\ncause: a line of prose is no cause\n")
            evidence = StageEvidenceFiles(p.root, p.runs, p.epics, {})
            self.assertEqual(Count(2), evidence.named_causes(StoryId("S-1"), StageName("build")))
            self.assertIsNone(evidence.named_causes(StoryId("S-2"), StageName("build")))
            write(os.path.join(p.runs, "S-1", "build.md"), "---\n---\n# build\n\ncause: a line of prose\n")
            self.assertEqual(Count(0), evidence.named_causes(StoryId("S-1"), StageName("build")))

    def test_an_older_hand_over_counts_its_cause_lines(self):
        with project() as p:
            profiles.set_places({"contract": "48"})
            write(os.path.join(p.runs, "S-1", "build.md"),
                  "# build\n\ncause: two writers of the cart — one now\n- Cause: a stale read; read from the store\n"
                  "because: not a cause line\n")
            evidence = StageEvidenceFiles(p.root, p.runs, p.epics, {"contract": "48"})
            self.assertEqual(Count(2), evidence.named_causes(StoryId("S-1"), StageName("build")))
            profiles.set_places({})


def git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *args], cwd=root,
                          capture_output=True, text=True, check=True).stdout


class CommitCheck(unittest.TestCase):

    def test_a_fix_of_the_plugins_without_a_cause_is_refused(self):
        self.assertIsNotNone(check_commits.refusal("fix(dca-factory): retry the push\n", ["plugins/x.py"]))
        self.assertIsNotNone(check_commits.refusal("fix: retry\n\nbecause: flaky\n", ["plugins/x.py"]))

    def test_a_fix_naming_its_cause_or_outside_the_plugins_or_no_fix_passes(self):
        self.assertIsNone(check_commits.refusal("fix(dca-factory): one writer\n\nCause: two writers of main.\n",
                                                ["plugins/x.py"]))
        self.assertIsNone(check_commits.refusal("fix: a typo\n", ["README.md"]))
        self.assertIsNone(check_commits.refusal("feat(dca-factory): more\n", ["plugins/x.py"]))

    def test_the_range_names_each_fix_without_a_cause(self):
        root = tempfile.mkdtemp()
        git(root, "init", "-q")
        write(os.path.join(root, "README.md"), "x\n")
        git(root, "add", "-A")
        git(root, "commit", "-qm", "start")
        base = git(root, "rev-parse", "HEAD").strip()
        write(os.path.join(root, "plugins", "a.py"), "a = 1\n")
        git(root, "add", "-A")
        git(root, "commit", "-qm", "fix(a): wait longer")
        write(os.path.join(root, "plugins", "a.py"), "a = 2\n")
        git(root, "add", "-A")
        git(root, "commit", "-qm", "fix(a): one writer\n\nCause: two writers.")
        here = os.getcwd()
        os.chdir(root)
        try:
            found = check_commits.in_range(f"{base}..HEAD")
        finally:
            os.chdir(here)
        self.assertEqual(1, len(found), found)
        self.assertIn("fix(a): wait longer", found[0])


if __name__ == "__main__":
    unittest.main()
