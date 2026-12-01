"""A hand-over says its facts in its block, read by one parser (WP-243 #22).

The runner and the gate used to guess a hand-over's facts from its prose: `None.` and `(none)` under `## needs-human`
read as a stop, a decision id taken from any word on the line, a `—` row of "Documents updated" read as a path, a
leading `/` read as a citation. The cause was that a hand-over had no shape of its own. Now every hand-over begins with
a block whose fields the stage table declares (`carries:`), one parser reads it, an absent field is empty, and nothing
the factory decides is read from the prose. A story held to an older contract reads its hand-overs as before."""

import ast
import os
import unittest

import support
from support import project

from dca_factory.delivery.adapter.outgoing.files import hand_over_files
from dca_factory.delivery.adapter.outgoing.files.hand_over_files import (
    hand_over_contract, leaves_open, read_hand_over, skeleton_block, with_field)
from dca_factory.delivery.application.shared.pipeline_workflow import workflow
from dca_factory.delivery.domain.model.decision_record import RecordId
from dca_factory.delivery.adapter.outgoing.files.plan_stamp import plan_digest
from dca_factory.delivery.domain.model.hand_over import (
    DocumentClaim, HAND_OVER_BLOCK_CONTRACT, HandOverField, OpenTerm)
from dca_factory.delivery.domain.model.profile_facts import ContractNumber
from dca_factory.delivery.domain.model.stage import StageName
from dca_factory.delivery.domain.model.story_words import Detail, Place

NOW = HAND_OVER_BLOCK_CONTRACT
OLDER = ContractNumber(HAND_OVER_BLOCK_CONTRACT.value - 1)

#: Prose that every earlier reader took for a fact: an empty question section, a decision id inside a sentence, a stray
#: `back:`, `verdict:` and `cause:` line, a nothing row of "Documents updated", a catalog citation with a leading `/`.
TRAPS = """
# Document — S-1

## needs-human
None.

(none)

decision: S-1-07. The browser test could not be run.
contradiction: the story and the plan disagree
back: weak-test
verdict: changes-requested
cause: two writers of the cart
brief: 0123456789ab

## Documents updated
| File | What changed | Verified by |
|---|---|---|
| — | none | |
| `/rule/hexagonal/dca-hex-007.md` | cited | |

## Not documented
- Lieferzone: waits for the shipping glossary

As decided in S-1-02, see `/recipe/add-an-aggregate.md`.
"""


def fields(block):
    """Every field the parser yields, by name — what a reader may take from the hand-over."""
    return dict(brief=block.brief, asks=block.asks, contradiction=block.contradiction, applied=block.applied,
                back=block.back, verdict=block.verdict, causes=block.causes, documents=block.documents,
                undocumented=block.undocumented, malformed=block.malformed, undeclared=block.undeclared)


def parse(text, stage="document", contract=NOW, story="S-1"):
    return read_hand_over(text, StageName(stage), Place(f"runs/{story}/{stage}.md"), story, contract)


class TheBlockIsAllThatIsRead(unittest.TestCase):

    def test_prose_that_looks_like_a_fact_yields_nothing(self):
        block = parse("---\nbrief: abc123def456\n---\n" + TRAPS)
        self.assertEqual(dict(fields(parse("---\n---\n")), brief=Detail("abc123def456")), fields(block))

    def test_a_hand_over_without_a_block_says_nothing_under_the_contract(self):
        self.assertEqual(fields(parse("---\n---\n")), fields(parse(TRAPS)))
        self.assertIsNone(parse(TRAPS).said, "no older reading reaches a story under the contract")

    def test_the_declared_fields_are_yielded_exactly(self):
        block = parse("---\nbrief: abc123def456\nneeds_human:\n- S-1-03\ncontradiction: a and b\napplied: [S-1-01, S-1-02]\n"
                      "documents:\n  README.md: read after the change\n  none: the tech description\n"
                      "undocumented:\n  Lieferzone (DeliveryZone): the shipping glossary\n---\n" + TRAPS)
        self.assertEqual(dict(fields(parse("---\n---\n")), brief=Detail("abc123def456"),
                              asks=(RecordId("S-1-03"),), contradiction=Detail("a and b"),
                              applied=(RecordId("S-1-01"), RecordId("S-1-02")),
                              documents=(DocumentClaim(Place("README.md"), Detail("read after the change")),
                                         DocumentClaim(None, Detail("the tech description"))),
                              undocumented=(OpenTerm(Detail("Lieferzone (DeliveryZone)"), Detail("the shipping glossary")),)),
                         fields(block))
        self.assertTrue(block.cites(RecordId("S-1-01")))
        self.assertFalse(block.cites(RecordId("S-1-07")), "an id in the prose cites nothing")
        self.assertTrue(leaves_open(block, "DeliveryZone"))
        self.assertFalse(leaves_open(parse("---\n---\n" + TRAPS), "Lieferzone"), "the prose leaves no term open")

    def test_an_empty_field_is_empty_in_every_form(self):
        for empty in ("needs_human:\n", "needs_human: []\n", ""):
            self.assertIsNone(parse(f"---\n{empty}---\n").asks, empty)

    def test_a_word_where_a_record_id_belongs_is_malformed_never_a_question(self):
        for word in ("None.", "(none)", "—", "none", "n/a"):
            block = parse(f"---\nneeds_human: {word}\n---\n")
            self.assertIsNone(block.asks, word)
            self.assertEqual(1, len(block.malformed), word)
            self.assertEqual("fail", block.form_findings()[0].state.value)
        self.assertEqual(1, len(parse("---\nneeds_human:\n- S-2-01\n---\n").malformed), "another story's record")

    def test_a_back_that_is_no_refusal_class_routes_nowhere(self):
        block = parse("---\nverdict: changes-requested\nback: test\n---\n", stage="judge")
        self.assertIsNone(block.back)
        self.assertEqual(1, len(block.malformed))
        self.assertEqual(Detail("weak-test"), parse("---\nback: weak-test\n---\n", stage="judge").back)

    def test_a_field_the_stage_does_not_carry_is_never_read(self):
        block = parse("---\nverdict: pass\nback: weak-test\ndocuments:\n  README.md: read\n---\n", stage="plan")
        self.assertEqual(Detail(""), block.verdict)
        self.assertIsNone(block.back)
        self.assertEqual((), block.documents)
        self.assertEqual({"verdict", "back", "documents"}, {u.value for u in block.undeclared})
        self.assertEqual("fail", block.form_findings()[0].state.value)


#: A value each field's form takes, and what the parser yields for it.
SAMPLES = {
    HandOverField.BRIEF: ("brief: abc123def456", lambda b: b.brief == Detail("abc123def456")),
    HandOverField.NEEDS_HUMAN: ("needs_human:\n- S-1-01", lambda b: b.asks == (RecordId("S-1-01"),)),
    HandOverField.CONTRADICTION: ("contradiction: both cannot hold", lambda b: b.contradiction is not None),
    HandOverField.APPLIED: ("applied:\n- S-1-02", lambda b: b.applied == (RecordId("S-1-02"),)),
    HandOverField.BACK: ("back: test-defect", lambda b: b.back == Detail("test-defect")),
    HandOverField.VERDICT: ("verdict: pass", lambda b: b.verdict == Detail("pass")),
    HandOverField.CAUSES: ("causes:\n- two writers; one now", lambda b: len(b.causes) == 1),
    HandOverField.DOCUMENTS: ("documents:\n  README.md: read", lambda b: len(b.documents) == 1),
    HandOverField.UNDOCUMENTED: ("undocumented:\n  Term: waits", lambda b: len(b.undocumented) == 1),
}


class EveryStagesFieldsAreParsed(unittest.TestCase):

    def test_every_field_a_stage_declares_is_read_and_no_other(self):
        written = [s for s in workflow().stages if s.hand_over is not None]
        self.assertTrue(written)
        for stage in written:
            self.assertIn(HandOverField.BRIEF, stage.carries, stage.name.value)
            self.assertIn(HandOverField.NEEDS_HUMAN, stage.carries, stage.name.value)
            if stage.raises:
                self.assertIn(HandOverField.BACK, stage.carries, f"{stage.name.value} raises classes")
            text = "---\n" + "\n".join(SAMPLES[f][0] for f in HandOverField) + "\n---\n# prose\n"
            block = parse(text, stage=stage.name.value)
            for field in HandOverField:
                read = SAMPLES[field][1](block)
                self.assertEqual(field in stage.carries, read, (stage.name.value, field.value))
            self.assertEqual({f.value for f in HandOverField} - {f.value for f in stage.carries},
                             {u.value for u in block.undeclared}, stage.name.value)

    def test_the_skeletons_block_holds_every_declared_field_empty(self):
        for stage in (s for s in workflow().stages if s.hand_over is not None):
            block = parse(skeleton_block(stage.name, "abc123def456"), stage=stage.name.value)
            self.assertEqual(dict(fields(parse("---\n---\n")), brief=Detail("abc123def456")), fields(block),
                             stage.name.value)

    def test_writing_a_field_keeps_the_rest_of_the_block_and_the_prose(self):
        text = "---\nbrief: 000000000000\nneeds_human:\n- S-1-01\n---\n\n# Build\nprose\n"
        named = with_field(text, StageName("build"), HandOverField.BRIEF, "abc123def456")
        self.assertEqual("---\nbrief: abc123def456\nneeds_human:\n- S-1-01\n---\n\n# Build\nprose\n", named)
        older = with_field("brief: 000000000000\n\n# Build\n", StageName("build"), HandOverField.BRIEF, "abc123def456")
        self.assertEqual(Detail("abc123def456"), parse(older, stage="build").brief)
        self.assertEqual(1, older.count("brief:"))


class AnOlderContractReadsAsBefore(unittest.TestCase):

    def test_an_older_hand_over_is_read_by_its_sections_and_lines(self):
        block = parse(TRAPS, contract=OLDER)
        self.assertEqual((RecordId("S-1-07"),), block.asks)
        self.assertEqual(Detail("the story and the plan disagree"), block.contradiction)
        self.assertEqual(Detail("weak-test"), block.back)
        self.assertEqual(Detail("changes-requested"), block.verdict)
        self.assertEqual(1, len(block.causes))
        self.assertEqual(Detail("0123456789ab"), block.brief)
        self.assertEqual(DocumentClaim(None, Detail("")), block.documents[0])
        self.assertTrue(block.cites(RecordId("S-1-02")), "an older hand-over cited an answer by naming its id")
        self.assertTrue(leaves_open(block, "Lieferzone"))

    def test_an_older_empty_section_asks_nobody(self):
        for empty in ("None.", "(none)", "- None.", "_None._", "—", "n/a", ""):
            self.assertIsNone(parse(f"# Plan\n\n## needs-human\n{empty}\n", contract=OLDER).asks, empty)

    def test_an_older_story_reads_a_block_where_a_newer_stage_wrote_one(self):
        block = parse("---\nverdict: pass\n---\n" + TRAPS, stage="judge", contract=OLDER)
        self.assertEqual(Detail("pass"), block.verdict)
        self.assertIsNone(block.asks)
        self.assertIsNone(block.said)

    def test_the_contract_is_the_one_the_plan_came_about_under(self):
        with project() as p:
            p.run_file("S-1", "plan.md", "# Plan\n")
            with support.held_to(NOW.value):
                self.assertEqual(NOW, hand_over_contract(p.runs, "S-1"), "a new plan: the profile's")
            digest = plan_digest(p.runs, "S-1")
            p.evidence("S-1", "journal.tsv", f"t\tgate\tplan\texit=0\tbefore=1\tread=\tseq=1\n"
                                             f"t\tgate\tplan\texit=0\tcontract={OLDER.value}\tread=plan.md@{digest}"
                                             f"\tseq=2\n")
            with support.held_to(NOW.value):
                self.assertEqual(OLDER, hand_over_contract(p.runs, "S-1"), "a plan stamped under an older contract")
                block = hand_over_files.story_hand_over(p.runs, "S-1", "plan")
                self.assertIsNotNone(block.said)


#: The keys a hand-over's facts were once read by — no code outside the parser matches them in a hand-over's text.
FACT_WORDS = ("needs-human", "needs_human", "verdict:", "back:", "cause:", "causes:", "brief:", "decision:",
              "contradiction:", "documents updated", "not documented", "applied:")
#: The calls a text is matched with — and a comparison, which a section heading was matched by.
MATCHERS = {"compile", "search", "match", "fullmatch", "findall", "finditer", "sub", "split", "startswith",
            "endswith", "section_of", "fields_of"}


class NoProseIsMatchedOutsideTheParser(unittest.TestCase):

    def test_no_regex_or_prefix_over_a_hand_overs_fact_words_outside_the_parser(self):
        package = os.path.join(support.SCRIPTS, "dca_factory")
        parser = os.path.realpath(hand_over_files.__file__)
        found = []
        for folder, _dirs, names in os.walk(package):
            for name in names:
                path = os.path.join(folder, name)
                if not name.endswith(".py") or os.path.realpath(path) == parser:
                    continue
                with open(path, encoding="utf-8") as handle:
                    tree = ast.parse(handle.read(), path)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Call):
                        called = node.func.attr if isinstance(node.func, ast.Attribute) else \
                            node.func.id if isinstance(node.func, ast.Name) else ""
                        if called not in MATCHERS:
                            continue
                        args = list(node.args)
                    elif isinstance(node, ast.Compare):
                        called, args = "==", [node.left, *node.comparators]
                    else:
                        continue
                    for arg in ast.walk(ast.Tuple(elts=args, ctx=ast.Load())):
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str) \
                                and any(word in arg.value.lower() for word in FACT_WORDS):
                            found.append(f"{os.path.relpath(path, package)}:{node.lineno} {called}({arg.value!r})")
        self.assertEqual([], found)


if __name__ == "__main__":
    unittest.main()
