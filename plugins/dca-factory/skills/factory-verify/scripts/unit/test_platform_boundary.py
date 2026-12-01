"""The factory's one boundary to the platform and the environment (WP-243 #21) holds its invariants on every platform:
a file with `\\r\\n` reads as the one with `\\n`, a person's file keeps its line end when written back, a child inherits
no variable that locates another repository or index unless it is passed, no child inherits an ignored interrupt, a
Windows path names a file with `/`, a folder the factory writes into takes no name an ignore file drops — and no module
beside the boundary reaches the platform itself."""

import os
import signal
import subprocess
import sys
import tempfile
import textwrap
import unittest

import support  # noqa: F401 — the package on the path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import architecture  # noqa: E402

from dca_factory.sharedkernel.adapter.outgoing.platform import files, paths, processes  # noqa: E402

PACKAGE = os.path.join(support.SCRIPTS, "dca_factory")
SHOW = "import os, sys; print(repr(os.environ.get(sys.argv[1])))"


class Text(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.folder, True)

    def path(self, name, data):
        path = os.path.join(self.folder, name)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def test_a_file_with_crlf_reads_as_the_one_with_lf(self):
        lf = self.path("lf.md", "---\nid: STORY-1\n---\nä → b\n".encode("utf-8"))
        crlf = self.path("crlf.md", "---\r\nid: STORY-1\r\n---\r\nä → b\r\n".encode("utf-8"))
        self.assertEqual(files.read_utf8(lf), files.read_utf8(crlf))
        self.assertEqual("---\nid: STORY-1\n---\nä → b\n", files.read_utf8(crlf))
        with files.open_utf8(crlf) as handle:
            self.assertEqual(["---\n", "id: STORY-1\n", "---\n", "ä → b\n"], handle.readlines())

    def test_text_is_utf8_whatever_the_locale(self):
        path = self.path("umlaut.md", "Größe → 3\n".encode("utf-8"))
        self.assertEqual("Größe → 3\n", files.read_utf8(path))
        files.write_utf8(path, "Größe → 4\n")
        self.assertEqual("Größe → 4\n".encode("utf-8"), files.read_raw(path))

    def test_written_text_ends_its_lines_in_lf_on_every_platform(self):
        path = os.path.join(self.folder, "out.md")
        files.write_utf8(path, "a\r\nb\n")
        files.append_utf8(path, "c\n")
        with files.open_utf8(path, "a") as handle:
            handle.write("d\n")
        self.assertEqual(b"a\nb\nc\nd\n", files.read_raw(path))

    def test_a_persons_file_keeps_its_line_end_when_written_back(self):
        path = self.path("story.md", b"---\r\nstatus: ready\r\n---\r\n")
        kept = files.read_utf8_kept(path)
        self.assertEqual(("---\nstatus: ready\n---\n", "\r\n"), tuple(kept))
        files.write_utf8(path, kept.text.replace("ready", "done"), newline=kept.newline)
        self.assertEqual(b"---\r\nstatus: done\r\n---\r\n", files.read_raw(path))

    def test_litter_is_named_once(self):
        for name in ("__pycache__", ".DS_Store", "Thumbs.db", "module.pyc"):
            self.assertTrue(files.is_litter(name), name)
        self.assertFalse(files.is_litter("story.md"))


class Paths(unittest.TestCase):

    def test_a_windows_path_names_a_file_with_slashes(self):
        self.assertEqual("product/epics/EPIC-1/STORY-1.md", paths.posix("product\\epics\\EPIC-1\\STORY-1.md"))
        self.assertEqual("C:/work/project/.dca-factory", paths.posix("C:\\work\\project\\.dca-factory"))
        self.assertEqual("product/epics/STORY-1", paths.posix_join("product", "epics", "STORY-1"))

    def test_a_path_in_the_project_is_named_from_its_root(self):
        root = os.path.join(tempfile.gettempdir(), "project")
        inner = os.path.join(root, "product", "spec", "cart", "scenarios.md")
        self.assertEqual("product/spec/cart/scenarios.md", paths.relative(inner, root))
        self.assertEqual("product", paths.first_folder(paths.relative(inner, root)))
        self.assertTrue(paths.below(inner, root))
        self.assertFalse(paths.below(root, root))
        self.assertTrue(paths.at_or_below(root, root))
        self.assertFalse(paths.below(root + "-other", root))       # a sibling that shares the prefix

    def test_no_output_folder_takes_a_name_an_ignore_file_drops(self):
        for name in ("build", "Build", "dist", "out", "target", "logs"):
            with self.assertRaises(ValueError):
                paths.output_folder(name)
        self.assertEqual("stack", paths.output_folder("stack"))

    def test_the_factorys_own_folders_avoid_them(self):
        """What the factory writes into a project — the installed pipeline, the run folder and the places beside it —
        lies in no folder a project's ignore file would swallow (a pipeline folder `build/` did once)."""
        from dca_factory.sharedkernel.adapter.outgoing.profile import profile_files
        from dca_factory.delivery.adapter.outgoing.files import brief_files, request_files, story_layout
        from dca_factory.delivery.adapter.outgoing.git import worktrees
        named = [*profile_files.DEFAULTS.values(), profile_files.EVIDENCE, profile_files.PROJECT_FINDINGS,
                 profile_files.FLAKY_FINDINGS, brief_files.BRIEF, request_files.REQUESTS, story_layout.DECISIONS_DIR,
                 worktrees.worktrees_dir()]
        for top, dirs, _files in os.walk(support.SCRIPTS):
            dirs[:] = [d for d in dirs if not files.is_litter(d)]
            named += [paths.relative(os.path.join(top, d), support.SCRIPTS) for d in dirs]
        for place in named:
            for part in paths.posix(place).split("/"):
                if part and not part.endswith((".md", ".yaml")):
                    paths.output_folder(part)


class Environment(unittest.TestCase):

    def child(self, name, env=None):
        return processes.run([sys.executable, "-c", SHOW, name], env=env).out.strip()

    def test_a_child_inherits_no_locating_variable(self):
        saved = {k: os.environ.get(k) for k in ("GIT_DIR", "GIT_INDEX_FILE", "PYTHONDONTWRITEBYTECODE")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        os.environ.update(GIT_DIR="/elsewhere/.git", GIT_INDEX_FILE="/elsewhere/index", PYTHONDONTWRITEBYTECODE="1")
        for name in ("GIT_DIR", "GIT_INDEX_FILE", "PYTHONDONTWRITEBYTECODE"):
            self.assertEqual("None", self.child(name), name)
            started = processes.start([sys.executable, "-c", SHOW, name], stdout=processes.PIPE)
            self.assertEqual(b"None", started.communicate()[0].strip(), name)

    def test_a_child_gets_what_is_passed_on_purpose(self):
        self.addCleanup(os.environ.pop, "GIT_INDEX_FILE", None)
        os.environ["GIT_INDEX_FILE"] = "/commit/index"
        meant = processes.child_environment(processes.inherited("GIT_INDEX_FILE"))
        self.assertEqual("'/commit/index'", self.child("GIT_INDEX_FILE", meant))
        self.assertEqual("'1'", self.child("PYTHONDONTWRITEBYTECODE",
                                           processes.child_environment({"PYTHONDONTWRITEBYTECODE": "1"})))
        self.assertEqual("None", self.child("PATH", processes.child_environment({"PATH": None})))

    def test_a_git_child_reads_its_own_repository_not_the_one_a_hook_runs_in(self):
        with tempfile.TemporaryDirectory() as outer, tempfile.TemporaryDirectory() as own:
            for folder in (outer, own):
                subprocess.run(["git", "init", "-q", folder], check=True, capture_output=True)
            self.addCleanup(os.environ.pop, "GIT_DIR", None)
            os.environ["GIT_DIR"] = os.path.join(outer, ".git")
            asked = processes.run(["git", "rev-parse", "--absolute-git-dir"], own)
            self.assertEqual(os.path.realpath(os.path.join(own, ".git")), os.path.realpath(asked.out.strip()))

    def test_the_commit_index_reaches_the_change_check_alone(self):
        """Inside a commit hook git hands over the index of the commit being made (`git commit -a` makes a temporary
        one): the change check reads that index, a project command the check runs reads the repository's own."""
        from dca_factory.delivery.adapter.outgoing.git.change import ChangeIndexFiles
        from dca_factory.delivery.adapter.outgoing.stack.commands import run as run_command
        with tempfile.TemporaryDirectory() as repo:
            git = lambda *args, **kw: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                                                     cwd=repo, check=True, capture_output=True, text=True, **kw)
            git("init", "-q")
            files.write_utf8(os.path.join(repo, "a.txt"), "a\n")
            git("add", "a.txt")
            git("commit", "-q", "-m", "a")
            files.write_utf8(os.path.join(repo, "b.txt"), "b\n")
            temporary = os.path.join(repo, ".git", "next-index")
            hook = dict(os.environ, GIT_INDEX_FILE=temporary)
            git("read-tree", "HEAD", env=hook)
            git("add", "b.txt", env=hook)
            self.addCleanup(os.environ.pop, "GIT_INDEX_FILE", None)
            os.environ["GIT_INDEX_FILE"] = temporary
            self.assertEqual(git("write-tree", env=hook).stdout.strip(), ChangeIndexFiles(repo).tree())
            code, listed = run_command("git ls-files", repo)
            self.assertEqual((0, ["a.txt"]), (code, listed.split()))

    def test_the_answer_is_stdout_alone_with_lf(self):
        done = processes.run([sys.executable, "-c",
                              "import sys; sys.stdout.buffer.write(b'a\\r\\nb\\r\\n'); sys.stderr.write('warn')"])
        self.assertEqual(("a\nb\n", "warn"), (done.out, done.err))


@unittest.skipIf(os.name == "nt", "a POSIX signal disposition")
class Signals(unittest.TestCase):

    def test_no_child_inherits_an_ignored_interrupt(self):
        """A factory process started with SIGINT ignored (in the background) hears it after it entered, and the
        children it starts get the default — not the ignored signal `exec` would hand on."""
        script = textwrap.dedent(f"""
            import signal, sys
            sys.path.insert(0, {support.SCRIPTS!r})
            from dca_factory.sharedkernel.adapter.outgoing.platform import processes
            processes.enter_process()
            print(signal.getsignal(signal.SIGINT) is signal.default_int_handler)
            print(processes.run([sys.executable, "-c",
                                 "import signal; print(signal.getsignal(signal.SIGINT) is signal.SIG_IGN)"]).out.strip())
        """)
        ignored = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                                 preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_IGN))
        self.assertEqual(["True", "False"], ignored.stdout.split(), ignored.stderr)


class Lookup(unittest.TestCase):

    def test_a_tool_is_found_on_the_path_it_is_given(self):
        with tempfile.TemporaryDirectory() as folder:
            name = "dca-probe-tool"
            tool = os.path.join(folder, name + (".exe" if os.name == "nt" else ""))
            with open(tool, "wb") as handle:
                handle.write(b"#!/bin/sh\n")
            os.chmod(tool, 0o755)
            found = processes.which(name, {"PATH": folder, "PATHEXT": ".EXE"})
            self.assertEqual(os.path.normcase(tool), os.path.normcase(found or ""))
            self.assertIsNone(processes.which(name, {"PATH": os.path.join(folder, "none")}))


class OneBoundary(unittest.TestCase):

    def test_no_module_beside_the_boundary_reaches_the_platform(self):
        self.assertEqual([], architecture.platform_findings(PACKAGE))

    def test_each_raw_reach_is_found_and_the_boundary_itself_is_not(self):
        with tempfile.TemporaryDirectory() as root:
            for rel, text in {
                "__init__.py": "open('x')\n",
                "sharedkernel/adapter/outgoing/platform/files.py": "import subprocess\nopen('x')\nimport os\nos.sep\n",
                "delivery/adapter/outgoing/files/reader.py":
                    "import os, shutil, socket\nfrom subprocess import run\n"
                    "text = open('x').read()\nname = path.replace(os.sep, '/')\nother = path.replace('\\\\', '/')\n"
                    "env = dict(os.environ, A='1')\nshutil.which('git')\nos.symlink('a', 'b')\nsocket.getfqdn()\n"
                    "env2 = os.environ.copy()\nenv3 = {**os.environ}\nrun(['git'], env=os.environ)\n"
                    "windows = os.name == 'nt'\n",
                "delivery/domain/model/written.py": "def of(text): return text.replace('\\\\', '/')\n",
            }.items():
                path = os.path.join(root, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(text)
            found = architecture.platform_findings(root)
        self.assertTrue(all(f.startswith("delivery/adapter/outgoing/files/reader.py:") for f in found), found)
        said = " ".join(found)
        for part in ("subprocess module", "raw open(", "os.sep", "backslashes replaced", "shutil.which",
                     "os.symlink", "socket.getfqdn", "os.environ handed", "os.name"):
            self.assertIn(part, said)
        self.assertEqual(3, said.count("an environment built from os.environ"), found)


if __name__ == "__main__":
    unittest.main()
