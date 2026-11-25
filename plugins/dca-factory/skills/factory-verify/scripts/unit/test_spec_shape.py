"""Every context's spec keeps its shape: a problem the story brings costs a round, one the main line had already
stops the run without a round (GATE-SPEC-SHAPE)."""

import os
import subprocess
import unittest

from support import evidence, gate_story, project, write
from dca_factory.delivery.domain.model.story_state import GateReport
from dca_factory.delivery.domain.model.story_words import Detail
from dca_factory.delivery.domain.model.test_facts import SpecShape
from dca_factory.delivery.domain.service.spec_checks import SpecChecks
from dca_factory.sharedkernel.adapter.outgoing.profile import profile_files as profiles

GLOSSARY = "# Glossary\n\n### Listing (listing)\n\n**Definition:** The list.\n\n**Type:** Feature\n"
SCENARIOS = "# delivery — listing\n\n- lists: the list is shown\n"


class Shapes:
    def __init__(self, before=(), brought=()):
        self.found = SpecShape(tuple(Detail(p) for p in before), tuple(Detail(p) for p in brought))

    def spec_shape(self, story):
        return self.found


def git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


class SpecShapeCheck(unittest.TestCase):

    def said(self, findings):
        return [(f.check.value, f.state.value) for f in findings]

    def test_a_spec_in_shape_passes(self):
        self.assertEqual(self.said(SpecChecks.shape(gate_story("S-1"), Shapes())), [("spec-shape", "pass")])

    def test_a_problem_the_story_brings_is_the_storys(self):
        found = SpecChecks.shape(gate_story("S-1"), Shapes(brought=["delivery/listing/scenarios.md: no entry"]))
        self.assertEqual(self.said(found), [("spec-shape", "fail")])

    def test_a_problem_the_main_line_had_is_no_storys(self):
        found = SpecChecks.shape(gate_story("S-1"), Shapes(before=["delivery/listing/scenarios.md: no entry"]))
        self.assertEqual(self.said(found), [("main-spec", "fail")])

    def test_the_report_names_a_main_line_refusal(self):
        report = GateReport("gate:fail main-spec — the main line's spec is broken already\ngate:fail story S-1 stage x")
        self.assertEqual(report.main_spec().value, "the main line's spec is broken already")
        self.assertIsNone(GateReport("gate:fail spec-shape — out of shape").main_spec())

    def test_the_evidence_tells_a_moved_glossary_entry_from_a_broken_main_line(self):
        with project() as p:
            profiles.set_places({})
            write(os.path.join(p.root, "product", "spec", "delivery", "glossary.md"), GLOSSARY)
            write(os.path.join(p.root, "product", "spec", "delivery", "listing", "scenarios.md"), SCENARIOS)
            git(p.root, "init", "-q")
            git(p.root, "add", "-A")
            git(p.root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "base")
            tree = subprocess.run(["git", "rev-parse", "HEAD^{tree}"], cwd=p.root, capture_output=True,
                                  text=True).stdout.strip()
            p.evidence("S-1", "base-tree", tree + "\n")
            story = gate_story("S-1")
            self.assertEqual(evidence(p.root, p.runs).spec_shape(story), SpecShape((), ()))
            write(os.path.join(p.root, "product", "spec", "delivery", "glossary.md"), "# Glossary\n")
            moved = evidence(p.root, p.runs).spec_shape(story)
            self.assertEqual(moved.before, ())
            self.assertTrue(any("feature `listing`" in d.value for d in moved.brought), moved)
            git(p.root, "add", "-A")
            git(p.root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "broken")
            tree = subprocess.run(["git", "rev-parse", "HEAD^{tree}"], cwd=p.root, capture_output=True,
                                  text=True).stdout.strip()
            p.evidence("S-1", "base-tree", tree + "\n")
            self.assertEqual(evidence(p.root, p.runs).spec_shape(story), SpecShape((), ()))   # not touched
            write(os.path.join(p.root, "product", "spec", "delivery", "listing", "scenarios.md"),
                  SCENARIOS + "- shows: one more\n")
            broken = evidence(p.root, p.runs).spec_shape(story)
            self.assertEqual(broken.brought, ())
            self.assertTrue(any("feature `listing`" in d.value for d in broken.before), broken)


if __name__ == "__main__":
    unittest.main()
