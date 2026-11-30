"""One install manifest: what setup and update placed, as link or copy, at which version. The update's one input is
the manifest (a folder it does not record is never touched, a mode it records is never guessed), and the version is
read from one source — `dca_factory/contract.py` — with no second version literal anywhere in the pipeline."""

import inspect
import json
import os
import re
import tempfile
import unittest

import support  # noqa: F401 — the package on the path
from dca_factory import contract
from dca_factory.delivery.application.setup import refresh_pipeline
from dca_factory.delivery.application.setup.refresh_pipeline import RefreshPipeline, RefreshPipelineUseCase
from dca_factory.delivery.application.shared.pipeline_install import InstallManifest, Placement, SkillMode
from dca_factory.delivery.adapter.outgoing.files.install_manifest import read_manifest, write_manifest

PLUGIN = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(contract.__file__)), "..", "..", "..", ".."))


class Port:
    """The installer as the update sees it: records which folders it was asked to place and in which mode."""

    def __init__(self, manifest):
        self._manifest, self.placed = manifest, []

    def update_source(self, named):
        return "/source"

    def runner_of(self, source):
        return None

    def manifest(self):
        return self._manifest

    def tool_folders(self, tool):
        raise AssertionError("the update reads its folders from the manifest, not from the tools")

    def tools(self):
        raise AssertionError("the update reads its folders from the manifest, not from the tools")

    def skills_mode(self, folder):
        raise AssertionError("the update reads the mode from the manifest, never from a folder")

    def install_source(self, named):
        return named

    def prepare(self, source):
        pass

    def cache_source(self, source):
        return False

    def can_link(self):
        return True

    def fill(self, folder, source, mode, reason, adopt):
        self.placed.append((folder, mode))

    def holds_plugins(self, folder):
        return False

    def refresh_carriers(self, folder, source, mode):
        pass

    def write_ignores(self, folder, mode):
        pass

    def copy_pipeline(self, source):
        pass

    def allow_commands(self):
        pass

    def project_lines(self):
        pass

    def closing(self, folders, source, mode):
        pass

    def prune_renamed(self, source):
        pass

    def updated(self, before, source):
        self.before = before


class UpdateReadsTheManifest(unittest.TestCase):

    def test_the_manifest_is_the_only_update_input(self):
        manifest = InstallManifest("1.0.0", "45", placements=(
            Placement(".claude/skills", SkillMode.LINK, "checkout", ("factory-run",)),
            Placement(".codex/skills", SkillMode.COPY, "cache", ("factory-run",))))
        port = Port(manifest)
        RefreshPipelineUseCase(port).execute(RefreshPipeline(None, None))
        self.assertEqual(port.placed, [(".claude/skills", SkillMode.LINK), (".codex/skills", SkillMode.COPY)])
        self.assertIs(port.before, manifest)

    def test_the_mode_the_person_names_switches_every_recorded_folder(self):
        port = Port(InstallManifest(placements=(Placement(".claude/skills", SkillMode.LINK, "checkout"),)))
        RefreshPipelineUseCase(port).execute(RefreshPipeline(None, SkillMode.COPY))
        self.assertEqual(port.placed, [(".claude/skills", SkillMode.COPY)])

    def test_the_update_use_case_asks_no_folder_how_it_is_held(self):
        self.assertNotIn("skills_mode", inspect.getsource(refresh_pipeline))


class ManifestFile(unittest.TestCase):

    def test_written_and_read_back_whole(self):
        manifest = InstallManifest("1.2.3", "45", ("story-gate.py", "dca_factory/"), "abc", (
            Placement(".claude/skills", SkillMode.COPY, "cache", ("factory-run", "factory-help")),))
        with tempfile.TemporaryDirectory() as root:
            write_manifest(manifest, root)
            self.assertEqual(read_manifest(root), manifest)

    def test_a_stamp_from_before_the_placements_reads_as_a_manifest_without_them(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".agents", "factory"))
            with open(os.path.join(root, ".agents", "factory", "gate.installed"), "w", encoding="utf-8") as handle:
                handle.write("plugin: dca-factory\nversion: 0.9.0\ncontract: 40\nsha256: x\n")
            self.assertEqual(read_manifest(root), InstallManifest("0.9.0", "40", (), "x", ()))

    def test_the_diff_names_version_mode_and_skills(self):
        before = InstallManifest("1.0.0", "44", placements=(Placement("a", SkillMode.LINK, "checkout", ("x", "y")),))
        after = InstallManifest("1.1.0", "45", placements=(Placement("a", SkillMode.COPY, "checkout", ("x", "z")),))
        self.assertEqual(before.diff(after), ["pipeline 1.0.0 → 1.1.0 (file contract 44 → 45)", "a: link → copy",
                                              "a: + z", "a: - y"])


class OneVersionLiteral(unittest.TestCase):

    def test_no_second_version_literal_in_the_pipeline(self):
        """The version is `contract.VERSION`; every other file reads it from there. plugin.json is the plugin system's
        mirror of it and must say the same."""
        stamp = os.path.realpath(contract.__file__)
        assignment = re.compile(r"^\s*(?:readonly\s+|export\s+)?VERSION\s*[:=]", re.M)
        literal = re.compile(rf"[\"']{re.escape(contract.VERSION)}[\"']")
        found = []
        for top, dirs, files in os.walk(os.path.join(PLUGIN, "skills")):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "fixtures", "unit")]
            for name in files:
                path = os.path.join(top, name)
                if not name.endswith((".py", ".sh")) and name not in ("pre-commit", "reference-transaction"):
                    continue
                if os.path.realpath(path) == stamp:
                    continue
                with open(path, encoding="utf-8", errors="replace") as handle:
                    text = handle.read()
                if assignment.search(text) or literal.search(text):
                    found.append(os.path.relpath(path, PLUGIN))
        self.assertEqual(found, [], "a version literal beside dca_factory/contract.py")
        with open(os.path.join(PLUGIN, ".claude-plugin", "plugin.json"), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["version"], contract.VERSION)


if __name__ == "__main__":
    unittest.main()
