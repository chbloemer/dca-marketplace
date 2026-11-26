"""A stage moves a file its plan removes at one path and adds at another with `git mv` — its bytes kept — and never
gets `mkdir`: the destination folder comes with the first new file it writes there."""

import unittest

from dca_factory.delivery.domain.model.reach import STAGE_SHELL_HEADS, ShellHead


class StageShellMoves(unittest.TestCase):

    def test_git_mv_is_allowed_and_mkdir_is_not(self):
        self.assertIn(ShellHead("git mv"), STAGE_SHELL_HEADS)
        self.assertNotIn(ShellHead("mkdir"), STAGE_SHELL_HEADS)
        self.assertNotIn(ShellHead("mv"), STAGE_SHELL_HEADS)


if __name__ == "__main__":
    unittest.main()
