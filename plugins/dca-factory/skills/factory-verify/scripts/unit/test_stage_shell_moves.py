"""A stage moves a file its plan removes at one path and adds at another with `git mv` — its bytes kept — and never
gets `mkdir`: the destination folder comes with the first new file it writes there. The shell is the stage table's."""

import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.application.shared.pipeline_workflow import workflow
from dca_factory.delivery.domain.model.reach import ShellHead
from dca_factory.delivery.domain.model.stage import StageName


class StageShellMoves(unittest.TestCase):

    def test_git_mv_is_allowed_where_a_plan_moves_files_and_mkdir_nowhere(self):
        for stage in ("test", "build", "tidy"):
            self.assertIn(ShellHead("git mv"), workflow().shell((StageName(stage),)))
        every = workflow().shell([s.name for s in workflow().stages])
        self.assertNotIn(ShellHead("mkdir"), every)
        self.assertNotIn(ShellHead("mv"), every)


if __name__ == "__main__":
    unittest.main()
