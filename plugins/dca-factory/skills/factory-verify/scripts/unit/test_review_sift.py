"""The sift of the review report (WP-235, GATE-REVIEW-ANCHORS): the one review process's report is read in the
factory's one form, and a finding reaches tidy and the judge only with an anchor the project holds, on a line the
story's diff adds or changes, filed under the rule set its anchor names. What is dropped is journaled with its reason; a
nit section is never read; a report in a review skill's own format is refused, back to the reviewer. A rule set's rule
anchors a finding by the id the installed skill names beside it — a published one or the project's own alike —, never
by a line of the skill, and only where a stage that writes the change carries the skill: an installed skill no such
stage carries is a rule this project does not write by, dropped as `not-a-stage-carrier`."""

import os
import shutil
import tempfile
import unittest

import support  # noqa: F401  the package on the path, the workflow loaded

from dca_factory.delivery.adapter.outgoing.files.journal_files import journal_events
from dca_factory.delivery.adapter.outgoing.files.review_report_files import (
    KEPT_FILE, SKILL_RULE_ID, ProjectAnchors, ReviewReportFiles, read_report, refused_reviews)
from dca_factory.delivery.adapter.outgoing.files.signals import latest_signal
from dca_factory.delivery.adapter.outgoing.files.stage_evidence_files import StageEvidenceFiles
from dca_factory.delivery.application.delivery.sift_reviews import SiftReviewsCommand, SiftReviewsUseCase
from dca_factory.delivery.domain.model.review_report import AnchorStanding, Dropped, ReportForm
from dca_factory.delivery.domain.model.story import StoryId
from dca_factory.delivery.domain.model.verdict import FindingState

#: Where the marketplace keeps the craft skills, beside the pipeline — absent where the pipeline is installed alone.
CRAFT_SKILLS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "..", "..",
                                             "dca-craft", "skills"))
#: An installed skill's text: its rules named beside them, one a placeholder, one under another skill's name.
CLEAN_CODE = "# /clean-code\n\n## Duplication and decisions\n\n- {#clean-code/decision-once} One decision in one place.\n" \
             "- {#clean-code/no-flag-parameter} No flag parameters.\n\nA citation reads `rule:<id>` for `{#<id>}`.\n"
AGENTS = "# AGENTS.md\n\n## Code\n\n- A rule over a value lives in the value, never beside it.\n"
GLOSSARY = "# orders — glossary\n\n### Order (OrderEntry)\n\n**Definition:** what was asked for.\n\n" \
           "| Term | Definition |\n|---|---|\n| Line item | one position |\n"
RULE_NODE = "---\ntype: Rule\nid: DCA-HEX-002\ntitle: x\n---\n\n# x\n"
#: The story's change: `src/Order.java` is new (lines 1–5), `src/Old.java` changes line 3 alone.
DIFF = """diff --git a/src/Order.java b/src/Order.java
new file mode 100644
--- /dev/null
+++ b/src/Order.java
@@ -0,0 +1,5 @@
+class Order {
+  int quantity;
+  void add() {}
+  void remove() {}
+}
diff --git a/src/Old.java b/src/Old.java
--- a/src/Old.java
+++ b/src/Old.java
@@ -1,4 +1,4 @@
 class Old {
   int a;
-  int b;
+  int c;
 }
"""

FORM = """# DDD Review

## Findings

- place: src/Order.java:2
  anchor: AGENTS.md:5
  severity: should-fix
  defect: the quantity's rule stands beside the value
- place: src/Order.java:3
  anchor:
  severity: should-fix
  defect: taste — nothing anchors it
- place: src/Order.java:4
  anchor: .claude/skills/clean-code/SKILL.md:45
  severity: must-fix
  defect: anchored to the reviewer's own skill
- place: src/Old.java:1
  anchor: term:Order
  severity: should-fix
  defect: a line the story did not write
- place: src/Order.java:1
  anchor: rule:DCA-HEX-002
  severity: must-fix
  defect: a rule the catalog names

### nits

- place: src/Order.java:5
  anchor: AGENTS.md:5
  severity: should-fix
  defect: under a nit heading — never read

## Strengths

- nice names
"""

SKILL_FORMAT = """# Clean Code Review

## Findings

### must-fix (0)

Nothing found.

### should-fix (1)

- **src/Order.java:2** — quantity is a primitive
  anchor: .claude/skills/clean-code/SKILL.md:45

### nits (0)

Nothing found.
"""


class ReviewSiftCase(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.runs = os.path.join(self.root, ".dca-factory", "runs")
        self.write("AGENTS.md", AGENTS)
        self.write("product/spec/orders/glossary.md", GLOSSARY)
        self.write(".claude/skills/clean-code/SKILL.md", "\n".join(f"line {n}" for n in range(1, 60)))
        self.write(".claude/skills/knowledge/catalog/rule/hexagonal/dca-hex-002.md", RULE_NODE)
        self.write(".claude/skills/knowledge/catalog/pitfall/god-port.md", "---\ntype: Pitfall\n---\n# x\n")
        self.write(".dca-factory/evidence/S-1/story.diff", DIFF)
        self.write("docs/decisions/0001-values.md", "# A value owns its rule\n")
        self.write("src/Order.java", "class Order {\n  int quantity;\n}\n")
        self.write("tools/lint/rules.json", '{"rules": [{"id": "LINT-7"}]}')
        self.profile = {"knowledge": "knowledge", "carrier.test": "testing", "carrier.tidy": "clean-code"}

    def read(self, path):
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def sift(self):
        return SiftReviewsUseCase(ReviewReportFiles(self.root, self.runs, self.profile)).execute(
            SiftReviewsCommand("S-1"))

    def test_the_form_is_read_and_a_nit_section_is_not(self):
        form, findings, _said = read_report(FORM)
        self.assertIs(form, ReportForm.FINDINGS)
        self.assertEqual([f.place.value for f in findings],
                         ["src/Order.java:2", "src/Order.java:3", "src/Order.java:4", "src/Old.java:1",
                          "src/Order.java:1"])

    def test_none_is_a_report_and_a_skill_format_is_not(self):
        self.assertIs(read_report("# Review\n\n## Findings\n\nnone\n")[0], ReportForm.NONE)
        self.assertIs(read_report(SKILL_FORMAT)[0], ReportForm.MALFORMED)
        self.assertIs(read_report("# Review\n\nLooks fine.\n")[0], ReportForm.MALFORMED)

    def test_each_kind_of_anchor_resolves_where_the_project_holds_it(self):
        anchors = ProjectAnchors(self.root, self.profile)
        for anchor in ("AGENTS.md:5", "docs/decisions/0001-values.md:1", "product/spec/orders/glossary.md:3",
                       ".claude/skills/knowledge/catalog/pitfall/god-port.md:2", "rule:DCA-HEX-002", "rule:LINT-7",
                       "term:Order", "term:OrderEntry", "term:line item", "term:product/spec/orders/glossary.md#Order"):
            self.assertIs(anchors.resolve(anchor)[0], AnchorStanding.RESOLVES, anchor)
        for anchor in ("AGENTS.md:4", "AGENTS.md:99", ".claude/skills/clean-code/SKILL.md:45", "src/Order.java:2",
                       "../outside.md:1", "rule:DCA-HEX-999", "DCA-HEX-002", "Order", "term:Invoice",
                       "term:AGENTS.md#Order", "pitfall/god-port.md"):
            self.assertIs(anchors.resolve(anchor)[0], AnchorStanding.UNRESOLVED, anchor)
        self.assertIs(anchors.resolve("")[0], AnchorStanding.ABSENT)

    def test_a_skills_rule_anchors_by_its_id_and_never_by_its_line(self):
        self.write(".claude/skills/clean-code/SKILL.md", CLEAN_CODE)
        self.write(".agents/skills/testing/reference/unit.md", "- {#testing/existing-helper} Reuse the helper.\n")
        self.write(".codex/skills/testing/SKILL.md", "- {#clean-code/borrowed} Declared under another skill's name.\n")
        anchors = ProjectAnchors(self.root, self.profile)
        for anchor in ("rule:clean-code/decision-once", "rule:clean-code/no-flag-parameter",
                       "rule:testing/existing-helper"):
            self.assertIs(anchors.resolve(anchor)[0], AnchorStanding.RESOLVES, anchor)
        for anchor in ("rule:clean-code/no-such-rule", "rule:clean-code/borrowed", "rule:<id>", "rule:testing",
                       ".claude/skills/clean-code/SKILL.md:5", ".agents/skills/testing/reference/unit.md:1"):
            self.assertIs(anchors.resolve(anchor)[0], AnchorStanding.UNRESOLVED, anchor)
        self.assertIn("cited by its id", anchors.resolve(".claude/skills/clean-code/SKILL.md:5")[1])

    def test_a_finding_on_a_skills_rule_id_is_kept_and_one_on_its_line_dropped(self):
        self.write(".claude/skills/clean-code/SKILL.md", CLEAN_CODE)
        block = "- place: src/Order.java:{n}\n  anchor: {anchor}\n  severity: should-fix\n  defect: decided twice\n"
        self.write(".dca-factory/runs/S-1/reviews/review.md", "## Findings\n\n"
                   + block.format(n=3, anchor="rule:clean-code/decision-once")
                   + block.format(n=4, anchor=".claude/skills/clean-code/SKILL.md:5")
                   + block.format(n=5, anchor="rule:clean-code/no-such-rule"))
        self.sift()
        kept = self.read(os.path.join(self.runs, "S-1", KEPT_FILE))
        self.assertIn("| clean-code | src/Order.java:3 | should-fix | rule:clean-code/decision-once |", kept)
        _head, items = latest_signal(journal_events(self.runs, "S-1"), "reviews", "review")
        self.assertEqual({fields["place"]: fields.get("dropped", "kept") for _n, fields in items},
                         {"src/Order.java:3": "kept", "src/Order.java:4": Dropped.UNRESOLVED.value,
                          "src/Order.java:5": Dropped.UNRESOLVED.value})

    def test_a_projects_own_skill_named_as_a_build_carrier_anchors_like_a_published_one(self):
        # a team's conventions written as a skill with rule ids, in the project's own skill folder, carried by build
        self.write(".claude/skills/team-conventions/SKILL.md",
                   "# Team conventions\n\n- {#team-conventions/money-is-a-value} An amount is a `Money`, never a number.\n")
        self.write(".claude/skills/clean-code/SKILL.md", CLEAN_CODE)
        self.profile = {"knowledge": "knowledge", "carrier.build": "dca-modelling, clean-code, team-conventions"}
        self.assertEqual(ProjectAnchors(self.root, self.profile).rule_sets(), ["clean-code", "team-conventions"])
        block = "- place: src/Order.java:{n}\n  anchor: {anchor}\n  severity: should-fix\n  defect: an amount as a number\n"
        self.write(".dca-factory/runs/S-1/reviews/review.md", "## Findings\n\n"
                   + block.format(n=2, anchor="rule:team-conventions/money-is-a-value")
                   + block.format(n=3, anchor="rule:team-conventions/no-such-rule"))
        self.sift()
        kept = self.read(os.path.join(self.runs, "S-1", KEPT_FILE))
        self.assertIn("| team-conventions | src/Order.java:2 | should-fix | rule:team-conventions/money-is-a-value |", kept)
        self.assertNotIn("src/Order.java:3", kept)
        _head, items = latest_signal(journal_events(self.runs, "S-1"), "reviews", "review")
        self.assertEqual([(name, fields.get("dropped", "kept")) for name, fields in items],
                         [("team-conventions", "kept"), ("team-conventions", Dropped.UNRESOLVED.value)])

    def test_a_rule_of_a_skill_no_writing_stage_carries_is_dropped(self):
        # installed alike — a published craft skill and the project's own — but no stage that writes the change carries
        # it: no rule this project writes by, whatever the reviewer loaded; nor is a skill of a stage that writes no
        # code, product discovery, a rule set
        self.write(".claude/skills/clean-code/SKILL.md", CLEAN_CODE)
        self.write(".codex/skills/team-conventions/SKILL.md", "- {#team-conventions/money-is-a-value} Money.\n")
        self.write(".claude/skills/product-discovery/SKILL.md", "- {#product-discovery/one-outcome} One outcome.\n")
        self.profile = {"knowledge": "knowledge", "carrier.test": "testing", "carrier.discover": "product-discovery"}
        anchors = ProjectAnchors(self.root, self.profile)
        for anchor in ("rule:clean-code/decision-once", "rule:team-conventions/money-is-a-value",
                       "rule:product-discovery/one-outcome"):
            standing, said = anchors.resolve(anchor)
            self.assertIs(standing, AnchorStanding.NOT_CARRIED, anchor)
            self.assertIn("carrier.<stage>", said)
        self.assertEqual(anchors.rule_sets(), [])           # testing is carried, but not installed here
        self.assertIs(anchors.resolve("rule:DCA-HEX-002")[0], AnchorStanding.RESOLVES)   # the project's own rules stay
        block = "- place: src/Order.java:{n}\n  anchor: {anchor}\n  severity: should-fix\n  defect: decided twice\n"
        self.write(".dca-factory/runs/S-1/reviews/review.md", "## Findings\n\n"
                   + block.format(n=3, anchor="rule:clean-code/decision-once")
                   + block.format(n=2, anchor="AGENTS.md:5"))
        findings = self.sift()
        kept = self.read(os.path.join(self.runs, "S-1", KEPT_FILE))
        self.assertNotIn("src/Order.java:3", kept)
        self.assertIn("| project | src/Order.java:2 |", kept)
        _head, items = latest_signal(journal_events(self.runs, "S-1"), "reviews", "review")
        self.assertEqual([(name, fields["place"], fields.get("dropped", "kept")) for name, fields in items],
                         [("clean-code", "src/Order.java:3", Dropped.NOT_A_STAGE_CARRIER.value),
                          ("project", "src/Order.java:2", "kept")])
        self.assertEqual(Dropped.NOT_A_STAGE_CARRIER.value, "not-a-stage-carrier")
        self.assertTrue(any("carrier.<stage>" in f.said.value and "src/Order.java:3" in f.said.value for f in findings))

    @unittest.skipUnless(os.path.isdir(os.path.join(CRAFT_SKILLS, "clean-code")),
                         "the craft skills are not beside this pipeline")
    def test_the_craft_skills_ids_resolve_as_they_are_written(self):
        # the skills' markup and the sift's reader are one format: every id the installed clean-code skill names
        # resolves, and the ones the review skill cites as examples are among them
        installed = os.path.join(self.root, ".claude/skills/clean-code")
        shutil.rmtree(installed)
        shutil.copytree(os.path.join(CRAFT_SKILLS, "clean-code"), installed)
        anchors = ProjectAnchors(self.root, self.profile)
        declared = {f"rule:{m.group(0)[2:-1]}" for m in
                    SKILL_RULE_ID.finditer(self.read(os.path.join(CRAFT_SKILLS, "clean-code", "SKILL.md")))}
        self.assertIn("rule:clean-code/decision-once", declared)
        for anchor in sorted(declared):
            self.assertIs(anchors.resolve(anchor)[0], AnchorStanding.RESOLVES, anchor)

    def test_the_reviewers_prompt_names_the_catalog_where_the_project_has_one(self):
        said = ProjectAnchors(self.root, self.profile).sources()
        self.assertIn(".claude/skills/knowledge/catalog/", said)
        self.assertIn("`rule:<id>`", said)
        self.assertEqual(ProjectAnchors(self.root, {}).sources(), "")

    def test_an_unanchored_finding_never_reaches_the_kept_findings_tidy_reads(self):
        self.write(".dca-factory/runs/S-1/reviews/review.md", FORM)
        findings = self.sift()
        self.assertFalse(any(f.state is FindingState.FAIL for f in findings), findings)
        kept = self.read(os.path.join(self.runs, "S-1", KEPT_FILE))
        self.assertIn("| project | src/Order.java:2 | should-fix | AGENTS.md:5 |", kept)
        self.assertIn("| project | src/Order.java:1 | must-fix | rule:DCA-HEX-002 |", kept)
        for dropped in ("src/Order.java:3", "src/Order.java:4", "src/Old.java:1", "src/Order.java:5"):
            self.assertNotIn(dropped, kept)
        head, items = latest_signal(journal_events(self.runs, "S-1"), "reviews", "review")
        self.assertEqual((head["kept"], head["dropped"], head["refused"]), ("2", "3", "-"))
        reasons = {fields["place"]: fields.get("dropped", "kept") for _name, fields in items}
        self.assertEqual(reasons, {"src/Order.java:2": "kept", "src/Order.java:1": "kept",
                                   "src/Order.java:3": Dropped.NO_ANCHOR.value,
                                   "src/Order.java:4": Dropped.UNRESOLVED.value,
                                   "src/Old.java:1": Dropped.OFF_CHANGE.value})

    def test_a_nit_is_dropped_and_a_finding_without_a_recorded_change_too(self):
        self.write(".dca-factory/runs/S-1/reviews/review.md",
                   "## Findings\n\n- place: src/Order.java:2\n  anchor: AGENTS.md:5\n  severity: nit\n  defect: x\n")
        self.sift()
        _head, items = latest_signal(journal_events(self.runs, "S-1"), "reviews", "review")
        self.assertEqual([fields.get("dropped") for _n, fields in items], [Dropped.SEVERITY.value])
        os.remove(os.path.join(self.root, ".dca-factory/evidence/S-1/story.diff"))
        self.write(".dca-factory/runs/S-1/reviews/review.md",
                   "## Findings\n\n- place: src/Order.java:2\n  anchor: AGENTS.md:5\n  severity: must-fix\n  defect: x\n")
        self.sift()
        _head, items = latest_signal(journal_events(self.runs, "S-1"), "reviews", "review")
        self.assertEqual([fields.get("dropped") for _n, fields in items], [Dropped.NO_CHANGE.value])

    def test_a_report_in_a_skills_own_format_is_refused_back_to_its_reviewer(self):
        self.write(".dca-factory/runs/S-1/reviews/review.md", SKILL_FORMAT)
        findings = self.sift()
        failed = [f for f in findings if f.state is FindingState.FAIL]
        self.assertEqual(len(failed), 1)
        self.assertIn("reviews/review.md is not in the review skill's format", failed[0].said.value)
        self.assertEqual(refused_reviews(self.runs, "S-1"), ["review"])
        kept = self.read(os.path.join(self.runs, "S-1", KEPT_FILE))
        self.assertIn("- no report in the review skill's format", kept)
        self.assertIn("## Kept\n\nnone\n", kept)

    def test_one_report_per_story_whatever_the_rule_sets_and_the_document_gate_reads_what_the_sift_made_of_it(self):
        self.profile = {"carrier.build": "review-ddd, review-hexagonal, clean-code, team-conventions"}
        os.makedirs(os.path.join(self.runs, "S-1"))
        self.sift()
        self.assertEqual(StageEvidenceFiles(self.root, self.runs, "", self.profile).reviews(StoryId("S-1")).missing[0].value,
                         "review")
        self.write(".dca-factory/runs/S-1/reviews/review.md", SKILL_FORMAT)
        self.sift()
        facts = StageEvidenceFiles(self.root, self.runs, "", self.profile).reviews(StoryId("S-1"))
        self.assertEqual(([d.value for d in facts.read], [d.value for d in facts.missing],
                          [d.value for d in facts.refused], facts.malformed), ([], [], ["review"], ()))
        self.write(".dca-factory/runs/S-1/reviews/review.md", "## Findings\n\nnone\n")
        self.sift()
        facts = StageEvidenceFiles(self.root, self.runs, "", self.profile).reviews(StoryId("S-1"))
        self.assertEqual([d.value for d in facts.read], ["review"])


if __name__ == "__main__":
    unittest.main()
