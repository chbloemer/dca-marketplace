"""The lines a story's change added more than once, for the tidy stage to lift into one place."""

import os
import subprocess
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.delivery.adapter.outgoing.files.repeats import repeats


def git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *args], cwd=root,
                          capture_output=True, text=True).stdout


class RepeatsTest(unittest.TestCase):

    def test_a_sentence_written_twice_is_listed_and_a_short_code_line_is_not(self):
        root = tempfile.mkdtemp()
        git(root, "init", "-q")
        with open(os.path.join(root, "a.rs"), "w") as handle:
            handle.write("fn a() {}\n")
        git(root, "add", "-A")
        git(root, "commit", "-qm", "start")
        with open(os.path.join(root, "a.rs"), "a") as handle:
            handle.write('// work done in the calling thread before anyone waits\nlet x = 1;\nlet x = 1;\n')
        with open(os.path.join(root, "b.rs"), "w") as handle:
            handle.write('// work done in the calling thread before anyone waits\n'
                         'fail("the binary could not be fetched from the server");\n'
                         'fail("the binary could not be fetched from the server");\n')
        found = repeats(root, os.path.join(root, ".dca-factory", "runs"), "S-1")
        said = {line: (count, paths) for line, count, paths in found}
        self.assertEqual((2, ["a.rs", "b.rs"]), said["// work done in the calling thread before anyone waits"])
        self.assertEqual(2, said['fail("the binary could not be fetched from the server");'][0])
        self.assertNotIn("let x = 1;", said)


if __name__ == "__main__":
    unittest.main()
