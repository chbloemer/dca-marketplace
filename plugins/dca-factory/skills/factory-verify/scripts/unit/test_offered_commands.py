"""Every command a view offers comes from the one verb table the shell parses (WP-243 #19): an offer naming a verb,
a sub-verb, a flag or a skill that does not exist is refused where it is made, and the parser dispatches on exactly
the table's verbs."""

import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.application.shared import verb_table as commands
from dca_factory.delivery.application.shared.actions import make_action, RUNNER
from dca_factory.delivery.application.status.show_help import HELP_COMMANDS
from dca_factory.delivery.adapter.incoming.shell import shell_command


def story(word):
    return word.startswith("S-")


class Offers(unittest.TestCase):

    def test_an_offer_naming_an_unknown_verb_flag_or_skill_is_refused(self):
        for skill, shell in (("", f"{RUNNER} anwser S-1-01 a"), ("", f"{RUNNER} answer S-1-01 a --becuase x"),
                             ("", f"{RUNNER} backlog relase S-1"), ("", "python3 .agents/factory/factory-cli.py --x"),
                             ("/factory-decide", "")):
            with self.assertRaises(commands.UnknownVerb, msg=(skill, shell)):
                make_action(story, skill=skill, shell=shell)

    def test_an_offer_the_table_has_is_made(self):
        action = make_action(story, skill="/factory-decisions",
                             shell=f"{RUNNER} answer S-1-01 <option> --why \"<your words>\"")
        self.assertEqual(action["shell"], f"{RUNNER} answer S-1-01 <option> --why \"<your words>\"")
        self.assertEqual(commands.shell("backlog deliver-by-hand S-1 --by jane"),
                         f"{RUNNER} backlog deliver-by-hand S-1 --by jane")

    def test_every_command_the_help_lists_is_in_the_table(self):
        for _name, _what, skill, line in HELP_COMMANDS:
            commands.forms(skill, line)

    def test_the_parser_dispatches_on_the_table_s_verbs_alone(self):
        parsed = set(shell_command.PASSED_ON) | {"up", "drain", "down", "serve", "request", "requests", "setup", "update", "run"}
        self.assertEqual(parsed, set(commands.shell_verbs()))

    def test_the_parser_refuses_a_flag_the_table_does_not_give_its_verb(self):
        with self.assertRaises(shell_command.Usage):
            shell_command.status(["--becuase"])
        with self.assertRaises(shell_command.Usage):
            shell_command.flags("run", ["--watchh"])
        with self.assertRaises(shell_command.Usage):
            shell_command.command_line(["anwser", "S-1-01", "a"])

    def test_every_command_a_sentence_of_the_package_names_is_in_the_table(self):
        import ast, os, re
        package = os.path.dirname(os.path.dirname(commands.__file__))
        package = os.path.dirname(os.path.dirname(package))
        prose = {"and", "or", "is", "the", "a", "with", "in", "from", "itself"}
        unknown = []
        for folder, _dirs, files in os.walk(package):
            for name in (n for n in files if n.endswith(".py")):
                with open(os.path.join(folder, name), encoding="utf-8") as handle:
                    tree = ast.parse(handle.read())
                for node in ast.walk(tree):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str):
                        for words in re.findall(r"factory\.sh ([a-z][a-z-]*(?: [a-z][a-z-]*)?)", node.value):
                            split = words.split()
                            if split[0] not in prose and commands.verb_of(split) is None:
                                unknown.append(f"{name}: factory.sh {words}")
        self.assertEqual([], unknown)


if __name__ == "__main__":
    unittest.main()
