"""A refused gate's journal line names the rules its checks reported, so a refusal lesson counts by rule."""

import types
import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.delivery.adapter.outgoing.files.gate_journal import gate_fields


def verdict(entries):
    """A gate's verdict holding <entries> as its checks reported them."""
    from dca_factory.delivery.application.delivery.check_stage import Verdict
    found = Verdict()
    found.entries.extend(entries)
    return found


class GateJournalRulesTest(unittest.TestCase):

    def test_the_rules_a_refused_check_names_go_into_the_journal_line(self):
        result = verdict([
            ("fail", "architecture", "[DCA-USE-021] installation_application::pin::PinUseCase changes its state"),
            ("fail", "architecture", "[DCA-TAC-025] a bare str in the domain; [DCA-USE-021] again"),
            ("pass", "compile", "built")])
        fields = gate_fields(result, types.SimpleNamespace(record_suites=False), 1)
        self.assertIn("fail=architecture", fields)
        self.assertIn("rules=architecture/DCA-USE-021,architecture/DCA-TAC-025", fields)

    def test_a_refusal_without_rule_ids_writes_no_rules(self):
        result = verdict([("fail", "brief", "names no brief")])
        fields = gate_fields(result, types.SimpleNamespace(record_suites=False), 1)
        self.assertFalse(any(f.startswith("rules=") for f in fields))


if __name__ == "__main__":
    unittest.main()
