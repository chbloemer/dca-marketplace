"""Whether a scenario's `Then` names something only an incoming adapter produces (`adapter-shape`)."""

import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.delivery.domain.model.story_words import Clause, Count, ScenarioClauses, ScenarioKey
from dca_factory.delivery.domain.service.then_checks import adapter_produced


def scenario(when, *thens):
    return ScenarioClauses(ScenarioKey("k"), tuple(Clause(Count(n), Detail(t)) for n, t in enumerate(thens, 1)),
                           (Detail(when),))


class AdapterProducedTest(unittest.TestCase):

    def test_a_value_entered_with_spaces_and_shown_trimmed_is_the_use_cases(self):
        self.assertFalse(adapter_produced(scenario("the person records „  Alpha  “", "the list shows „Alpha“")))

    def test_a_value_shown_as_entered_is_the_use_cases(self):
        self.assertFalse(adapter_produced(scenario("the person records „A  B“", "the list shows „A  B“")))

    def test_a_then_without_a_quote_a_status_or_a_surface_is_the_use_cases(self):
        self.assertFalse(adapter_produced(scenario("the person records 200 letters", "the list shows one entry")))

    def test_a_text_the_when_did_not_enter_is_the_adapters(self):
        self.assertTrue(adapter_produced(scenario("the person records „Alpha“", "„1 entry, 1 open“ is shown")))

    def test_a_status_is_the_adapters(self):
        self.assertTrue(adapter_produced(scenario("the person opens entry 7", "the answer has status 404")))

    def test_a_number_the_when_named_is_no_status(self):
        self.assertFalse(adapter_produced(scenario("the person records 200 letters", "the list shows 200 letters")))

    def test_a_control_or_a_message_is_the_adapters(self):
        self.assertTrue(adapter_produced(scenario("the person presses „Done“", "„Alpha“ carries no button „Done“")))
        self.assertTrue(adapter_produced(scenario("the person records „Alpha“", "no message is shown")))
        self.assertTrue(adapter_produced(scenario("the person records „Alpha“", "das Feld Titel ist leer")))

    def test_a_command_lines_exit_status_streams_and_rendering_are_the_adapters(self):
        for then in ("it explains the verbs and exits with 0", "it names the flag on stderr", "the exit code is 2",
                     "it prints the version line", "it answers as JSON with a `schema` field",
                     "es beendet sich mit 1"):
            with self.subTest(then=then):
                self.assertTrue(adapter_produced(scenario("the person runs `dcf help`", then)))

    def test_a_use_cases_outcome_on_a_command_line_stays_the_ports(self):
        self.assertFalse(adapter_produced(scenario("the person runs `dcf pin 0.2.0`", "the lock holds version 0.2.0")))


if __name__ == "__main__":
    unittest.main()
