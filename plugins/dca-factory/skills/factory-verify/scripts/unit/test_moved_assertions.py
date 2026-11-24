"""`tests-kept` sees an assertion that moved into another test file the story changed or added — called from the test
it left, or, for a file that is gone, carried on under its test names — and still refuses a move that weakened it."""

import os
import subprocess
import unittest

from support import evidence, gate_story, project, write
from dca_factory.delivery.adapter.outgoing.files.kept_files import TESTS_BASELINE
from dca_factory.delivery.domain.service.kept_checks import KeptChecks
from dca_factory.delivery.application.shared.pipeline_workflow import workflow


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


HEADER = "tests/Backoffice/BackofficeHeaderTest.cs"
FORMS = "tests/Support/Forms.cs"

HEADER_BEFORE = """public class BackofficeHeaderTest {
  [Fact] public async Task ShowsTheUser() {
    var page = await Form(client, "/backoffice");
    Assert.Contains("jane@example.com", page.Body);
  }
  private async Task<Page> Form(HttpClient client, string path) {
    var page = await client.GetAsync(path);
    Assert.Contains("__RequestVerificationToken", page.Body);
    return page;
  }
}
"""

HEADER_NOW = """public class BackofficeHeaderTest {
  [Fact] public async Task ShowsTheUser() {
    var page = await new Forms.Submission(client).Open("/backoffice");
    Assert.Contains("jane@example.com", page.Body);
  }
}
"""

FORMS_NOW = """public static class Forms {
  public sealed class Submission {
    public async Task<Page> Open(string path) {
      var page = await client.GetAsync(path);
      Assert.Contains("__RequestVerificationToken", page.Body, StringComparison.Ordinal);
      return page;
    }
  }
}
"""


def round_trip(name):
    return (f"public class {name} {{\n  [Fact] public async Task TakesTheFormOver() {{\n"
            f"    var form = await client.GetAsync(\"/cart\");\n"
            f"    Assert.Equal(HttpStatusCode.OK, form.StatusCode);\n  }}\n}}\n")


def calling_helper(name):
    return (f"public class {name} {{\n  [Fact] public async Task TakesTheFormOver() {{\n"
            f"    await Support.TakeOverForm(client, \"/cart\");\n  }}\n}}\n")


SUPPORT_NOW = """public static class Support {
  public static async Task TakeOverForm(HttpClient client, string path) {
    var form = await client.GetAsync(path);
    Assert.Equal(HttpStatusCode.OK, form.StatusCode);
  }
}
"""

OLD_REFERENCE = "src/test/java/checkout/PaymentReferenceTest.java"
NEW_REFERENCE = "src/test/java/checkout/CheckoutReferenceTest.java"


def reference_test(name):
    return (f"class {name} {{\n  @Test\n  void referenceIsShownOnTheReceipt() {{\n"
            f"    assertThat(receipt.reference()).isEqualTo(\"R-1\");\n  }}\n}}\n")


class Moved(unittest.TestCase):

    def baseline(self, p, files, tests):
        """The project before the story: `files` committed, the tests baseline and the base tree recorded."""
        git(p.root, "init", "-q")
        git(p.root, "config", "user.email", "jane@example.com")
        git(p.root, "config", "user.name", "Jane")
        for rel, text in files.items():
            write(os.path.join(p.root, rel), text)
        git(p.root, "add", "-A")
        git(p.root, "commit", "-q", "-m", "base")
        p.evidence("S-1", TESTS_BASELINE,
                   "".join(f"{git(p.root, 'rev-parse', f'HEAD:{t}')}  {t}\n" for t in tests))
        p.evidence("S-1", "base-tree", git(p.root, "rev-parse", "HEAD^{tree}") + "\n")

    def story(self, p, files, removed=()):
        for rel in removed:
            os.remove(os.path.join(p.root, rel))
        for rel, text in files.items():
            write(os.path.join(p.root, rel), text)
        return evidence(p.root, p.runs).kept_tests(gate_story("S-1").id)

    def said(self, p):
        return " ".join(f.said.value for f in KeptChecks(workflow()).tests_kept(gate_story("S-1"),
                                                                                  evidence(p.root, p.runs)))

    # what moved

    def test_a_helper_extracted_into_shared_support_keeps_its_assertion(self):
        with project() as p:
            self.baseline(p, {HEADER: HEADER_BEFORE}, [HEADER])
            kept = self.story(p, {HEADER: HEADER_NOW, FORMS: FORMS_NOW})
            self.assertEqual(kept.changed, ())
            self.assertEqual([(m.place.value, [d.value for d in m.to]) for m in kept.moved], [(HEADER, [FORMS])])
            self.assertIn(f"{HEADER} moved: {HEADER} → {FORMS}", self.said(p))
            self.assertIn("no test that existed before this story changed what it expects", self.said(p))

    def test_four_copies_of_one_round_trip_meet_in_one_helper(self):
        with project() as p:
            names = ["CartTakeOverTest", "LoginTakeOverTest", "CheckoutTakeOverTest", "AccountTakeOverTest"]
            files = {f"tests/Web/{n}.cs": round_trip(n) for n in names}
            self.baseline(p, files, list(files))
            now = {f"tests/Web/{n}.cs": calling_helper(n) for n in names}
            now["tests/Support/Support.cs"] = SUPPORT_NOW
            kept = self.story(p, now)
            self.assertEqual(kept.changed, ())
            self.assertEqual(sorted(m.place.value for m in kept.moved), sorted(files))
            self.assertTrue(all([d.value for d in m.to] == ["tests/Support/Support.cs"] for m in kept.moved))

    def test_a_renamed_test_file_carries_its_tests_under_their_names(self):
        with project() as p:
            self.baseline(p, {OLD_REFERENCE: reference_test("PaymentReferenceTest")}, [OLD_REFERENCE])
            kept = self.story(p, {NEW_REFERENCE: reference_test("CheckoutReferenceTest")}, removed=(OLD_REFERENCE,))
            self.assertEqual(kept.changed, ())
            self.assertEqual([(m.place.value, [d.value for d in m.to], m.gone) for m in kept.moved],
                             [(OLD_REFERENCE, [NEW_REFERENCE], True)])
            self.assertIn("the file is gone; its tests carry on under their names there", self.said(p))

    # what stays refused

    def test_an_assertion_made_elsewhere_but_no_longer_called_is_changed(self):
        with project() as p:
            self.baseline(p, {HEADER: HEADER_BEFORE}, [HEADER])
            kept = self.story(p, {HEADER: HEADER_NOW.replace("new Forms.Submission(client).Open", "client.GetAsync"),
                                  FORMS: FORMS_NOW})
            self.assertEqual([(c.place.value, c.how.value) for c in kept.changed], [(HEADER, "changed")])
            self.assertEqual(kept.moved, ())

    def test_a_moved_assertion_with_an_argument_fewer_is_changed(self):
        with project() as p:
            self.baseline(p, {HEADER: HEADER_BEFORE}, [HEADER])
            kept = self.story(p, {HEADER: HEADER_NOW,
                                  FORMS: FORMS_NOW.replace("Assert.Contains(\"__RequestVerificationToken\", page.Body,"
                                                           " StringComparison.Ordinal)",
                                                           "Assert.NotNull(page.Body)")})
            self.assertEqual([c.place.value for c in kept.changed], [HEADER])

    def test_a_moved_assertion_with_another_expected_value_is_changed(self):
        with project() as p:
            self.baseline(p, {HEADER: HEADER_BEFORE}, [HEADER])
            kept = self.story(p, {HEADER: HEADER_NOW,
                                  FORMS: FORMS_NOW.replace("__RequestVerificationToken", "__Token")})
            self.assertEqual([c.place.value for c in kept.changed], [HEADER])

    def test_a_gone_file_whose_tests_reappear_nowhere_is_removed(self):
        with project() as p:
            self.baseline(p, {OLD_REFERENCE: reference_test("PaymentReferenceTest")}, [OLD_REFERENCE])
            renamed = reference_test("CheckoutReferenceTest").replace("referenceIsShownOnTheReceipt", "shows")
            kept = self.story(p, {NEW_REFERENCE: renamed}, removed=(OLD_REFERENCE,))
            self.assertEqual([(c.place.value, c.how.value) for c in kept.changed], [(OLD_REFERENCE, "removed")])

    def test_a_name_the_test_only_declares_itself_is_no_call(self):
        with project() as p:
            self.baseline(p, {HEADER: HEADER_BEFORE}, [HEADER])
            own = HEADER_NOW.replace("new Forms.Submission(client).Open(\"/backoffice\")", "Open(\"/backoffice\")") \
                .replace("  }\n}\n", "  }\n  private Task<Page> Open(string path) => client.GetAsync(path);\n}\n")
            kept = self.story(p, {HEADER: own, FORMS: FORMS_NOW})
            self.assertEqual([c.place.value for c in kept.changed], [HEADER])


PRICES = "src/test/java/catalogue/PricesTest.java"
OTHER_PRICES = "src/test/java/catalogue/PriceFormatTest.java"
CLEANS_TESTS = {"kind": "task", "cleans": "clean-code/test/duplication/extraneous"}

PRICES_BEFORE = """class PricesTest {
  @Test
  void showsThePrice() {
    assertThat(format(price)).isEqualTo("1,00 €");
  }
  @Test
  void showsThePriceAgain() {
    assertThat(format(price)).isEqualTo("1,00 €");
  }
  @Test
  void showsNoPrice() {
    assertThat(format(null)).isEqualTo("—");
  }
}
"""

PRICES_DEDUPLICATED = """class PricesTest {
  @Test
  void showsThePrice() {
    assertThat(format(price)).isEqualTo("1,00 €");
  }
  @Test
  void showsNoPrice() {
    assertThat(format(null)).isEqualTo("—");
  }
}
"""


class Deduplicated(unittest.TestCase):
    """A duplicate test dropped: every assertion still made, by the copy beside it or a test of the tree — a note for a
    task that cleans its tests' class, refused for any other story."""

    baseline = Moved.baseline
    story = Moved.story

    def said_for(self, p, front):
        return [(f.state.value, f.said.value) for f in KeptChecks(workflow()).tests_kept(
            gate_story("S-1", front=front), evidence(p.root, p.runs))]

    def test_a_duplicate_dropped_beside_its_copy_passes_a_task_that_cleans_the_tests(self):
        with project() as p:
            self.baseline(p, {PRICES: PRICES_BEFORE}, [PRICES])
            kept = self.story(p, {PRICES: PRICES_DEDUPLICATED})
            self.assertEqual([c.place.value for c in kept.changed], [PRICES])
            self.assertEqual([(d.place.value, d.how.value, [s.value for s in d.still]) for d in kept.deduplicated],
                             [(PRICES, "changed", [PRICES])])
            said = self.said_for(p, CLEANS_TESTS)
            self.assertNotIn("fail", [state for state, _ in said])
            self.assertTrue(any("dropped a duplicate" in text for _, text in said), said)

    def test_a_duplicate_dropped_is_refused_for_a_story_and_for_a_task_of_another_class(self):
        with project() as p:
            self.baseline(p, {PRICES: PRICES_BEFORE}, [PRICES])
            self.story(p, {PRICES: PRICES_DEDUPLICATED})
            for front in ({}, {"kind": "task", "cleans": "clean-code/code/duplication/extraneous"}):
                with self.subTest(front=front):
                    self.assertIn("fail", [state for state, _ in self.said_for(p, front)])

    def test_a_duplicate_file_gone_whose_assertions_another_test_file_makes_passes(self):
        with project() as p:
            self.baseline(p, {PRICES: PRICES_DEDUPLICATED, OTHER_PRICES: PRICES_DEDUPLICATED.replace(
                "PricesTest", "PriceFormatTest")}, [PRICES, OTHER_PRICES])
            kept = self.story(p, {}, removed=(OTHER_PRICES,))
            self.assertEqual([(d.place.value, d.how.value, [s.value for s in d.still]) for d in kept.deduplicated],
                             [(OTHER_PRICES, "removed", [PRICES])])
            self.assertNotIn("fail", [state for state, _ in self.said_for(p, CLEANS_TESTS)])

    def test_a_dropped_test_whose_assertion_is_made_nowhere_stays_changed(self):
        with project() as p:
            self.baseline(p, {PRICES: PRICES_BEFORE}, [PRICES])
            kept = self.story(p, {PRICES: PRICES_DEDUPLICATED.replace(
                "  @Test\n  void showsNoPrice() {\n    assertThat(format(null)).isEqualTo(\"—\");\n  }\n", "")})
            self.assertEqual([c.place.value for c in kept.changed], [PRICES])
            self.assertEqual(kept.deduplicated, ())
            self.assertIn("fail", [state for state, _ in self.said_for(p, CLEANS_TESTS)])


if __name__ == "__main__":
    unittest.main()
