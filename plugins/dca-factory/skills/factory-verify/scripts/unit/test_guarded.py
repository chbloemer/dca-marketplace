"""What judges a stage is out of its reach: the guarded set — the profile and the `guarded:` globs —, the paths the
runner walls off for a stage, the announced ones opened, and the setup's proposal of `guarded:`."""

import os
import tempfile
import unittest

from support import write
from dca_factory.delivery.adapter.outgoing.install.presets import Detection
import json

from dca_factory.delivery.adapter.outgoing.tools.agents import TOOL, checkout_walls, tool_command
from dca_factory.delivery.domain.model.guarded import GuardedChange, GuardedPattern, GuardedSet
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.delivery.domain.model.story_words import Place

SET = GuardedSet.of(Place("dca-factory.profile.yaml"), Detail("src/test-architecture/** .githooks/**"))
RULES = Place("src/test-architecture/resources/dca-archunit.properties")


class GuardedSetTest(unittest.TestCase):

    def test_the_profile_is_guarded_without_a_key(self):
        alone = GuardedSet.of(Place("dca-factory.profile.yaml"), Detail(""))
        self.assertTrue(alone.covers(Place("dca-factory.profile.yaml")))
        self.assertFalse(alone.covers(Place("src/main/App.java")))

    def test_a_glob_covers_what_lies_below_it_and_nothing_beside_it(self):
        self.assertTrue(SET.covers(RULES))
        self.assertTrue(SET.covers(Place(".githooks/pre-commit")))
        self.assertFalse(SET.covers(Place("src/test/java/AppTest.java")))
        self.assertTrue(GuardedPattern("**/dca-archunit.properties").covers(RULES))
        self.assertTrue(GuardedPattern("src/test-architecture").covers(RULES))

    def test_nothing_announced_walls_every_glob(self):
        self.assertEqual(SET.walled((), ()), SET.patterns)

    def test_an_announced_path_opens_exactly_itself(self):
        announced = (GuardedChange(RULES, Detail("the scaffold entry goes")),)
        other = Place("src/test-architecture/java/ArchitectureTest.java")
        walls = SET.walled(announced, (RULES, other))
        self.assertIn(GuardedPattern(other.value), walls)
        self.assertNotIn(GuardedPattern(RULES.value), walls)
        self.assertNotIn(GuardedPattern("src/test-architecture/**"), walls)
        self.assertIn(GuardedPattern(".githooks/**"), walls)
        self.assertIn(GuardedPattern("dca-factory.profile.yaml"), walls)


class WallTest(unittest.TestCase):

    def test_claude_is_denied_every_edit_of_a_guarded_path(self):
        _env, argv = tool_command(TOOL["claude"], guarded=["/w/src/test-architecture/**", "/h/dca-factory.profile.yaml"])
        denied = argv[argv.index("--disallowedTools") + 1]
        self.assertIn("Edit(//w/src/test-architecture/**)", denied)
        self.assertIn("Edit(//h/dca-factory.profile.yaml)", denied)


class MainCheckoutWallTest(unittest.TestCase):
    """WP-243 #38: a stage working in its worktree cannot change the main checkout — every path of it but the
    worktree, the linked folders and git's own folder is refused to every editing tool, not told."""

    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        home = self.home = os.path.realpath(self.scratch.name)
        for rel in ("src/main/App.txt", "README.md", ".git/HEAD", ".dca-factory/runs/S-1/plan.md",
                    ".dca-factory/evidence/S-1/journal.tsv", ".dca-factory/worktrees/S-1/src/main/App.txt",
                    ".dca-factory/worktrees/S-2/src/main/App.txt", "product/epics/sample/S-1/story.md"):
            write(os.path.join(home, rel), "x\n")
        self.cwd = os.path.join(home, ".dca-factory", "worktrees", "S-1")
        self.linked = [os.path.join(home, ".dca-factory", "runs"), os.path.join(home, "product", "epics")]

    def tearDown(self):
        self.scratch.cleanup()

    def covered(self, walls, path):
        path = path.replace(os.sep, "/")
        return any(path == w or (w.endswith("/**") and path.startswith(w[:-2])) for w in walls)

    def test_every_path_of_the_main_checkout_but_the_worktree_and_the_linked_folders_is_walled(self):
        walls = checkout_walls(self.home, self.cwd, self.linked)
        home = self.home
        for rel in ("src/main/App.txt", "README.md", ".dca-factory/evidence/S-1/journal.tsv",
                    ".dca-factory/worktrees/S-2/src/main/App.txt"):
            self.assertTrue(self.covered(walls, os.path.join(home, rel)), rel)
        for rel in (".dca-factory/worktrees/S-1/src/main/App.txt", ".dca-factory/runs/S-1/plan.md",
                    "product/epics/sample/S-1/story.md", ".git/HEAD"):
            self.assertFalse(self.covered(walls, os.path.join(home, rel)), rel)

    def test_a_stage_in_the_main_checkout_is_walled_nowhere(self):
        self.assertEqual([], checkout_walls(self.home, self.home, self.linked))

    def test_the_walls_reach_every_editing_tool_that_can_refuse(self):
        walls = checkout_walls(self.home, self.cwd, self.linked)
        _env, argv = tool_command(TOOL["claude"], walled=walls)
        denied = argv[argv.index("--disallowedTools") + 1]
        self.assertIn(f"Edit(//{self.home.replace(os.sep, '/').lstrip('/')}/src/**)", denied)
        env, _argv = tool_command(TOOL["opencode"], walled=walls)
        external = json.loads(next(v for v in env.values() if v.startswith("{")))["permission"]["external_directory"]
        self.assertEqual("deny", external[f"{self.home}/src/**".replace(os.sep, "/")])


class ProposalTest(unittest.TestCase):

    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.root = self.scratch.name
        self.cwd = os.getcwd()

    def tearDown(self):
        os.chdir(self.cwd)
        self.scratch.cleanup()

    def proposal(self):
        os.chdir(self.root)
        return Detection(os.path.join(self.root, "presets"), "python3", "", ()).guarded()

    def test_setup_proposes_the_hook_the_rule_selection_and_the_suite(self):
        write(os.path.join(self.root, ".githooks", "pre-commit"), "#!/bin/sh\n")
        write(os.path.join(self.root, "src", "test-architecture", "resources", "dca-archunit.properties"), "x = y\n")
        write(os.path.join(self.root, "src", "test-architecture", "java", "com", "example", "app",
                           "ArchitectureTest.java"), "class ArchitectureTest extends DcaArchitectureTest {}\n")
        proposed = self.proposal().split()
        self.assertEqual(proposed, [".githooks/**", "src/test-architecture/resources/dca-archunit.properties",
                                    "src/test-architecture/java/com/example/app/ArchitectureTest.java"])

    def test_a_project_without_them_gets_nothing_proposed(self):
        write(os.path.join(self.root, "src", "main", "App.java"), "class App {}\n")
        self.assertEqual(self.proposal(), "")


if __name__ == "__main__":
    unittest.main()
