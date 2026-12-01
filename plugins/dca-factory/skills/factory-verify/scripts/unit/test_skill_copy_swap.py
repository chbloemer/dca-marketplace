"""A copy install replaces each skill folder by staging the copy beside it and swapping it in by renames: litter the
platform writes into a skill folder while it is replaced cannot meet the copy, and a copy that fails leaves every skill
the project held as it was, the failure named with the platform's reason."""

import contextlib
import io
import os
import shutil
import stat
import tempfile
import unittest
from unittest import mock

from support import SCRIPTS  # noqa: F401
from dca_factory.delivery.adapter.outgoing.install.skill_folders import InstallFailed, SkillFolder, write_placement

REAL_RMTREE = shutil.rmtree


def finder_rmtree(path, *args, **kwargs):
    """`shutil.rmtree`, then the platform writing its litter into a visible folder that just went — as Finder does
    with `.DS_Store` in a folder it shows."""
    REAL_RMTREE(path, *args, **kwargs)
    if not os.path.basename(path).startswith("."):
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, ".DS_Store"), "w") as litter:
            litter.write("finder")


class SkillCopySwap(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(REAL_RMTREE, self.root, True)
        cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, cwd)
        self.source = os.path.join(self.root, "pipeline", "skills")
        self.target = os.path.join(self.root, ".claude", "skills")
        for name in ("alpha", "beta"):
            self.write(os.path.join(self.source, name, "SKILL.md"), f"{name} new\n")
            self.write(os.path.join(self.target, name, "SKILL.md"), f"{name} old\n")
        write_placement(self.target, "copy", "checkout", ["alpha", "beta"])

    @staticmethod
    def write(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as out:
            out.write(text)

    def read(self, name):
        with open(os.path.join(self.target, name, "SKILL.md")) as text:
            return text.read()

    def copy(self):
        folder = SkillFolder(self.target, self.source, "checkout", True, lambda: [], [])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            folder.copy("")

    def test_litter_written_while_replacing_does_not_stop_the_copy(self):
        with mock.patch("shutil.rmtree", finder_rmtree):
            self.copy()
        self.assertEqual(self.read("alpha"), "alpha new\n")
        self.assertEqual(self.read("beta"), "beta new\n")
        self.assertEqual(sorted(n for n in os.listdir(self.target) if n.startswith(".") and n != ".gitignore"), [])

    def test_a_failing_copy_leaves_every_skill_and_names_the_reason(self):
        unreadable = os.path.join(self.source, "beta", "SKILL.md")
        os.chmod(unreadable, 0)
        self.addCleanup(os.chmod, unreadable, stat.S_IRUSR | stat.S_IWUSR)
        if os.access(unreadable, os.R_OK):
            self.skipTest("the platform reads a file without read permission (root)")
        with self.assertRaises(InstallFailed) as raised:
            self.copy()
        self.assertIn("Permission denied", raised.exception.what)
        self.assertEqual(raised.exception.changed, [])
        self.assertEqual(self.read("alpha"), "alpha old\n")
        self.assertEqual(self.read("beta"), "beta old\n")
        self.assertEqual([n for n in os.listdir(self.target) if n.endswith((".new", ".old"))], [])


if __name__ == "__main__":
    unittest.main()
