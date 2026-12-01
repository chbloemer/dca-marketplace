"""What the pipeline writes into a hand-over before its stage — the block naming the brief, first, and the tests'
invariant rows as the plan now holds them — and the plan gate's half of the invariants.

The document gate refused the factory's own skeleton for want of the brief it names, and the test gate refused a plan
whose domain type had no `## Invariants` line that its own gate had passed, and a table row the plan had dropped."""

import os
import subprocess
import unittest

import support
from support import gate_story, verdict

from dca_factory.contract import CONTRACT
from dca_factory.delivery.adapter.outgoing.files.brief_files import write_brief
from dca_factory.delivery.adapter.outgoing.files.hand_over_files import hand_over_at
from dca_factory.delivery.domain.model.stage import StageName
from dca_factory.delivery.adapter.outgoing.files.skeletons import (document_skeleton, files_skeleton,
                                                                   invariants_skeleton, plan_skeleton)
from dca_factory.delivery.adapter.outgoing.files.design_files import read_invariant_rows
from dca_factory.delivery.adapter.outgoing.files import snapshots
from dca_factory.delivery.application.delivery.check_stage import CHECKS
from dca_factory.delivery.domain.model.brief_facts import BriefFacts
from dca_factory.delivery.domain.model.profile_facts import ContractNumber
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.delivery.domain.model.story_words import Place
from dca_factory.delivery.domain.service.design_checks import DesignChecks
from dca_factory.sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir

PLAN = """# Plan — S-1

## Changes
| Element | Kind | Location | New or changed | Evidence |
| --- | --- | --- | --- | --- |
| CommitRefusal | value object | src/domain/refusal.rs | new | story |
| RefuseCommit | use case | src/application/refuse.rs | new | story |

## Invariants
{invariants}
## Files
"""

TESTS = """# Tests — S-1

## Invariants
<!-- gate:invariants -->
| element | rule | invariant | test |
| --- | --- | --- | --- |
{rows}

## Notes
"""


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class SkeletonsNameTheBriefTest(unittest.TestCase):

    def test_every_skeleton_begins_with_the_brief_its_stage_was_given(self):
        with support.project() as p:
            p.story("S-1")
            digests = {stage: write_brief(p.runs, "S-1", stage, f"# the {stage} brief")[1]
                       for stage in ("plan", "test", "document")}
            self.assertEqual(0, plan_skeleton(p.runs, "S-1", p.root))
            # the test window's change, as the factory observes it: two trees, one file added between them
            subprocess.run(["git", "init", "-q"], cwd=p.root, capture_output=True, check=True)
            snapshots.observe_edge(p.root, evidence_dir(p.runs, "S-1"), snapshots.Edge.START, "test")
            support.write(os.path.join(p.root, "src", "a.rs"), "fn a() {}\n")
            snapshots.observe_edge(p.root, evidence_dir(p.runs, "S-1"), snapshots.Edge.END, "test")
            self.assertEqual(0, files_skeleton(p.runs, "S-1", "test", p.root))
            self.assertEqual(0, document_skeleton(p.runs, "S-1", p.root))
            for stage, name in (("plan", "plan.md"), ("test", "tests.md"), ("document", "document.md")):
                text = read(os.path.join(p.runs, "S-1", name))
                self.assertTrue(text.startswith(f"---\nbrief: {digests[stage]}\n"), text[:80])
                for contract in (48, 49):
                    block = hand_over_at(os.path.join(p.runs, "S-1", name), StageName(stage), "S-1",
                                         ContractNumber(contract))
                    self.assertEqual(Detail(digests[stage]), block.brief)
                    self.assertEqual((), block.malformed + block.undeclared)

    def test_a_skeleton_written_before_the_brief_names_it_once_the_brief_is_written(self):
        with support.project() as p:
            p.story("S-1")
            self.assertEqual(0, document_skeleton(p.runs, "S-1", p.root))
            target = os.path.join(p.runs, "S-1", "document.md")
            self.assertTrue(read(target).startswith("---\nbrief:\n"), read(target)[:80])
            kept = support.write(os.path.join(evidence_dir(p.runs, "S-1"), "document.skeleton"), read(target))
            _path, digest = write_brief(p.runs, "S-1", "document", "# the document brief")
            self.assertTrue(read(target).startswith(f"---\nbrief: {digest}\n"), read(target)[:80])
            self.assertIn("\n---\n\n# Document", read(target))
            self.assertEqual(read(kept), read(target), "the untouched skeleton is still told from a written file")
            # a brief written anew replaces the field, never adds a second
            _path, again = write_brief(p.runs, "S-1", "document", "# the document brief, changed")
            self.assertNotEqual(digest, again)
            self.assertTrue(read(target).startswith(f"---\nbrief: {again}\n"))
            self.assertEqual(1, read(target).count("brief: "))

    def test_the_refusal_asks_for_the_brief_in_the_block(self):
        found = BriefFacts(Place("runs/S-1/document.md"), Detail("abc123def456"), None).findings()
        self.assertIn("its block", found[0].said.value)
        self.assertIn("`brief: abc123def456`", found[0].said.value)


class InvariantsAtThePlanGateTest(unittest.TestCase):

    def judged(self, invariants):
        with support.project() as p:
            p.story("S-1")
            p.run_file("S-1", "plan.md", PLAN.format(invariants=invariants))
            return verdict(DesignChecks.invariants_named(gate_story("S-1", front={"status": "approved"}),
                                                         ContractNumber(CONTRACT), support.evidence(p.root, p.runs)))

    def test_a_domain_type_without_its_line_is_refused_at_the_plan_gate(self):
        result = self.judged("")
        self.assertIn(("fail", "invariants"), [(e[0], e[1]) for e in result.entries])
        self.assertIn("CommitRefusal", " ".join(e[2] for e in result.entries))
        self.assertNotIn("RefuseCommit", " ".join(e[2] for e in result.entries))

    def test_a_line_with_rules_or_none_passes_and_no_table_is_asked_for(self):
        for line in ("- CommitRefusal: names the refused commit\n", "- CommitRefusal: none — it carries a word only\n"):
            result = self.judged(line)
            self.assertEqual(["pass"], [e[0] for e in result.entries], result.entries)

    def test_a_plan_older_than_the_invariants_is_not_held_to_them(self):
        with support.project() as p:
            p.story("S-1")
            p.run_file("S-1", "plan.md", PLAN.format(invariants=""))
            self.assertEqual((), DesignChecks.invariants_named(gate_story("S-1", front={"status": "approved"}),
                                                               ContractNumber(12), support.evidence(p.root, p.runs)))

    def test_the_check_holds_at_the_plan_gate_and_the_red_gates(self):
        found = next(c for c in CHECKS if c.name == "invariants")
        self.assertEqual({"plan", "test"}, set(found.stages))
        self.assertNotIn("GATE-INVARIANTS", [b.rule for c in CHECKS if c.name == "test-design" for b in c.rules])


class StaleInvariantRowsTest(unittest.TestCase):

    def test_rows_the_plan_no_longer_holds_are_dropped_and_the_rest_kept(self):
        with support.project() as p:
            p.run_file("S-1", "plan.md", PLAN.format(invariants="- CommitRefusal: names the refused commit\n"
                                                                "- StoryDiffStore: none — it holds no rule\n"))
            tests = p.run_file("S-1", "tests.md", TESTS.format(rows="\n".join((
                "| StoryDiffStore | 1 | keeps the diff | StoryDiffStoreTest#keeps |",
                "| CommitRefusal | 1 | names the refused commit | CommitRefusalTest#names |",
                "| CommitRefusal | 2 | an old second rule | CommitRefusalTest#old |",
                "| Elsewhere | 1 | not the plan's | ElsewhereTest#rule |"))))
            invariants_skeleton(p.runs, "S-1")
            rows = read_invariant_rows(read(tests))
            self.assertEqual([("CommitRefusal", [1], "CommitRefusalTest#names"), ("Elsewhere", [1], "ElsewhereTest#rule")],
                             rows)
            self.assertIn("## Notes", read(tests))

    def test_a_plan_that_now_says_none_leaves_no_row_of_that_type(self):
        with support.project() as p:
            p.run_file("S-1", "plan.md", PLAN.format(invariants="- CommitRefusal: none — a word only\n"))
            tests = p.run_file("S-1", "tests.md", TESTS.format(
                rows="| CommitRefusal | 1 | names the refused commit | |"))
            invariants_skeleton(p.runs, "S-1")
            self.assertEqual([], read_invariant_rows(read(tests)))

    def test_rows_the_plan_still_holds_are_left_as_they_are(self):
        with support.project() as p:
            p.run_file("S-1", "plan.md", PLAN.format(invariants="- CommitRefusal: names the refused commit\n"))
            text = TESTS.format(rows="| CommitRefusal | 1 | names the refused commit | CommitRefusalTest#names |")
            tests = p.run_file("S-1", "tests.md", text)
            invariants_skeleton(p.runs, "S-1")
            self.assertEqual(text, read(tests))


if __name__ == "__main__":
    unittest.main()
