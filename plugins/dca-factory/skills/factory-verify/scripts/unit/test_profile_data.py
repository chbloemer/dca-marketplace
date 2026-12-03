"""Language and layout knowledge is profile data read by one general rule (WP-243 #5, #39): a new module's tests are
covered by the layout's pattern without a profile line, and the plan's facts come from the project's files."""

import os
import shutil
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.stack.commands import command_for
from dca_factory.delivery.adapter.outgoing.files import plan_fact_files
from dca_factory.delivery.domain.model.plan_facts import ChangeRow, DeclaredSuffix, PlanFactsHeld
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.sharedkernel.adapter.outgoing.profile import profile_files

PROFILE = {
    "test": "cargo nextest run --workspace --lib --bins",
    "covers.test": "**",
    "test.integration": "cargo nextest run --workspace --test '*'",
    "covers.test.integration": "crates/*-adapters/tests/, tests/",
    "e2eTest": "cargo nextest run -E package(e2e)",
    "covers.e2eTest": "crates/e2e/",
}


class CoveredByTheLayout(unittest.TestCase):

    def test_a_new_contexts_adapter_tests_are_covered_without_a_profile_edit(self):
        self.assertEqual("test.integration", command_for(PROFILE, "crates/billing-adapters/tests/answer.rs")[0])

    def test_a_named_folder_wins_over_the_convention_and_the_convention_over_everything(self):
        profile = dict(PROFILE, **{"covers.test.integration": "crates/*/tests/"})
        self.assertEqual("e2eTest", command_for(profile, "crates/e2e/tests/flow.rs")[0])
        self.assertEqual("test.integration", command_for(profile, "crates/new/tests/a.rs")[0])
        self.assertEqual("test", command_for(profile, "crates/new/src/a.rs")[0])

    def test_an_explicit_list_keeps_working(self):
        profile = {"test": "t", "covers.test": "tests/, src/it/"}
        self.assertEqual("test", command_for(profile, "src/it/A.java")[0])
        self.assertIsNone(command_for(profile, "tests2/a.py")[0])


class PlanFacts(unittest.TestCase):

    def project(self, files):
        root = tempfile.mkdtemp()
        for name, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(root, name)) or root, exist_ok=True)
            with open(os.path.join(root, name), "w", encoding="utf-8") as handle:
                handle.write(text)
        self.addCleanup(shutil.rmtree, root)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(root)                          # a factory process works in the project it reads
        profile_files.PLACES["tech"] = "product/tech.md"
        self.addCleanup(profile_files.PLACES.pop, "tech", None)
        return root

    def test_the_skeleton_renders_suffixes_refusals_and_refused_types_from_data(self):
        for selection, spec in (
                ("Cargo.toml", ("[workspace.metadata.dca]\nexperimental = \"all\"\n",
                                "Cargo.toml :: ^\\s*experimental\\s*=\\s*(.+)$")),
                ("src/test/resources/dca-archunit.properties", ("dca.rules.experimental = true\n",
                 "**/dca-archunit.properties :: ^\\s*dca\\.rules\\.experimental\\s*=\\s*(\\S+)"))):
            root = self.project({"dca.profile.yaml": "use_case_suffix: UseCase\nrepository_suffix: Repository\n",
                                 "product/tech.md": "Refusals: thrown\nRefusals (billing): returned\n",
                                 selection: spec[0]})
            refusing = {"refusedTypes.DCA-TAC-025": "experimental :: a bare type in a domain type"}
            facts = plan_fact_files.rendered_facts(root, {"experimentalRules": spec[1], **refusing}, "billing")
            self.assertIn("suffixes: repository `Repository`, use case `UseCase` — dca.profile.yaml", facts)
            self.assertTrue(any(f.startswith("refusals: returned") for f in facts), facts)
            self.assertTrue(any("(DCA-TAC-025)" in f for f in facts), facts)
            unnamed = plan_fact_files.rendered_facts(root, {"experimentalRules": spec[1]}, "billing")
            self.assertFalse(any(f.startswith("refused by the rule suite") for f in unnamed),
                             "a profile without `refusedTypes.` names no refused type")
            other = plan_fact_files.rendered_facts(root, {}, "orders")
            self.assertTrue(any(f.startswith("refusals: thrown") for f in other), other)
            self.assertFalse(any("DCA-TAC-025" in f for f in other), "no selection read, nothing refused")

    def test_the_gate_holds_the_rendered_facts_and_the_declared_suffixes(self):
        held = PlanFactsHeld((Detail("refusals: returned — product/tech.md"),),
                             (DeclaredSuffix(Detail("use case"), Detail("UseCase")),),
                             (Detail("refusals: returned — product/tech.md"),),
                             (ChangeRow(Detail("`AnswerQuestion`"), Detail("Use case")),
                              ChangeRow(Detail("Question"), Detail("aggregate"))))
        self.assertEqual(("AnswerQuestion",), tuple(r.element.value.strip("`") for r in held.unsuffixed()))
        self.assertEqual((), held.missing_facts())
        dropped = PlanFactsHeld(held.facts, held.suffixes, (), ())
        self.assertEqual(held.facts, dropped.missing_facts())

    def test_the_plan_reads_its_context_and_changes(self):
        plan = ("# Plan\n\n## Context\n- refusals: returned — product/tech.md\n\n## Changes\n"
                "| Element | Kind | Location | New or changed | Evidence |\n| --- | --- | --- | --- | --- |\n"
                "| AnswerQuestionUseCase | use case | app | new | - |\n\n## Acceptance criteria\n")
        self.assertEqual(["refusals: returned — product/tech.md"], plan_fact_files.plan_context(plan))
        self.assertEqual([("AnswerQuestionUseCase", "use case")], plan_fact_files.plan_changes(plan))


if __name__ == "__main__":
    unittest.main()


class NoArchitectureRuleInTheFactory(unittest.TestCase):
    """The factory carries no architecture knowledge (WP-243 #39): a rule of a rule suite reaches it as profile data a
    governance preset writes, never as an id in its code. Comments and docstrings may cite one as an example."""

    def test_no_rule_suite_id_is_a_value_of_the_factorys_code(self):
        import ast
        import re
        package = os.path.dirname(os.path.abspath(plan_fact_files.__file__.split("dca_factory")[0] + "dca_factory/"))
        rule_id = re.compile(r"\bDCA-[A-Z]{2,}-\d{3}\b")
        found = []
        for folder, _dirs, files in os.walk(os.path.join(package, "dca_factory")):
            for name in (f for f in files if f.endswith(".py")):
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as handle:
                    tree = ast.parse(handle.read())
                documented = {id(node.body[0].value) for node in ast.walk(tree)
                              if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                              and node.body and isinstance(node.body[0], ast.Expr)
                              and isinstance(node.body[0].value, ast.Constant)}
                for node in ast.walk(tree):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in documented \
                            and rule_id.search(node.value):
                        found.append(f"{os.path.relpath(path, package)}:{node.lineno} {rule_id.search(node.value).group(0)}")
        self.assertEqual([], found, "a rule suite's id in the factory's code — it belongs in a preset's profile lines")
