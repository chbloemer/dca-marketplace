"""The stack profile as delivery reads it: which model a tool runs a stage on, which commands a stage may run, which
skills carry the stages, the rule sets the project writes and is checked by, and the judge's perspectives. The profile's file is the project's; what its
keys mean for a run is decided here, once."""

from __future__ import annotations

import re
import typing

from ....building_blocks import Value
from .stage import StageName
from .usage import ModelName

#: The profile's command keys whose first word a stage may run; every `test.<name>:` is one as well.
COMMAND_KEYS = ("compile", "test", "e2eTest", "architecture", "lint", "format", "formatFix")

#: The judge's own passes — part of the method, never switched off — and the rule set that carries each where the
#: profile names it. The one list of names: `factory.sh update` writes a profile's old perspectives into `rule_sets:` by
#: it, and setup proposes these rule sets where they are installed. Any other rule set is a pass of its own name.
PERSPECTIVE_RULE_SETS = (("ddd", "review-ddd"), ("hexagonal", "review-hexagonal"), ("clean-code", "clean-code"))
BUILT_IN_PERSPECTIVES = tuple(perspective for perspective, _rule_set in PERSPECTIVE_RULE_SETS)

#: The keys that name one skill: a stage's carrier, the knowledge skill.
CARRIER_KEY = re.compile(r"^(carrier\.[a-z]+|knowledge)$")
#: The key that names the rule sets — skills whose rules carry ids — this project writes and is checked by: the stages
#: that write the change load them, the one review process checks against them, and a finding's `rule:<skill>/<slug>`
#: resolves in them alone.
RULE_SETS_KEY = "rule_sets"


class ProfileKey(Value):
    """A key of the profile as the project wrote it — `model.claude.build`, `test.integration`, `rule_sets`."""

    value: str


class ProfileValue(Value):
    """What the profile says under a key, as written; empty where it says nothing."""

    value: str

    def head(self) -> ProfileValue:
        """The first word: a command's program, a model's name, a skill without what follows it."""
        parts = self.value.split()
        return ProfileValue(parts[0] if parts else "")


class ToolName(Value):
    """An agent tool by its record's name — `claude`, `codex`, `opencode`."""

    value: str


class SkillName(Value):
    """A skill by its folder's name, without the plugin prefix — `dca-modelling`, `clean-code`."""

    value: str


#: The skill that holds the review's procedure and its report; the rule sets are loaded beside it.
REVIEW_SKILL = SkillName("review")


#: The profile's key for the tool every unit runs with unless a `tool.<unit>` names another.
TOOL_KEY = ProfileKey("tool")


class Unit(Value):
    """What a tool process runs: a stage (`build`), a shared window (`builder`), the review (`review`)."""

    value: str

    def keys(self, family: ProfileKey) -> typing.Tuple[ProfileKey, ...]:
        """The profile's keys for it under <family>, most specific first: `tool` and `request:wish` →
        `tool.request.wish`, `tool.request`."""
        unit = self.value.replace(":", ".")
        head = unit.split(".")[0]
        return tuple(ProfileKey(f"{family.value}.{name}") for name in (unit,) + ((head,) if head != unit else ()))


class Perspective(Value):
    """One way the judge looks at a story, and the rule set it looks with — empty for a built-in pass the profile names
    no rule set for."""

    name: SkillName
    carrier: SkillName


class StackProfile(Value):
    """The profile's pairs, in the profile's order."""

    entries: typing.Tuple[typing.Tuple[ProfileKey, ProfileValue], ...]

    def get(self, key: ProfileKey) -> ProfileValue:
        """The value under a key; empty where the profile names none."""
        return next((value for k, value in self.entries if k == key), ProfileValue(""))

    def first_of(self, keys: typing.Iterable[ProfileKey]) -> ProfileValue:
        """The first word under the first of <keys> the profile fills; empty where it fills none."""
        return next((found for found in (self.get(key).head() for key in keys) if found.value), ProfileValue(""))

    def tool_for(self, unit: Unit) -> ToolName:
        """`tool.<unit>` (the review `tool.review`), else `tool`; empty where the profile names none and the run's tool
        stands."""
        return ToolName(self.first_of(unit.keys(TOOL_KEY) + (TOOL_KEY,)).value)

    def effort_for(self, tool: ToolName, unit: Unit) -> ProfileValue:
        """`effort.<tool>.<unit>`, most specific first, else `effort.<tool>`; empty where the profile names none."""
        family = ProfileKey(f"effort.{tool.value}")
        return self.first_of(unit.keys(family) + (family,))

    def model_for(self, tool: ToolName, stage: StageName) -> ModelName:
        """`model.<tool>.<stage>`, else `model.<tool>`, else none: the key names the tool, so a colleague's run with
        another tool is never handed a model it does not know."""
        for key in (f"model.{tool.value}.{stage.value}", f"model.{tool.value}"):
            found = self.get(ProfileKey(key)).head()
            if found.value:
                return ModelName(found.value)
        return ModelName("")

    def command_heads(self) -> typing.Tuple[ProfileValue, ...]:
        """The first word of every command the profile declares, once each, in its order — a template's `{{…}}`
        placeholder is none."""
        heads: typing.List[ProfileValue] = []
        for key, value in self.entries:
            if key.value in COMMAND_KEYS or key.value.startswith("test."):
                head = value.head()
                if head.value and not head.value.startswith("{{") and head not in heads:
                    heads.append(head)
        return tuple(heads)

    def carrier_entries(self) -> typing.Tuple[typing.Tuple[ProfileKey, ProfileValue], ...]:
        """Every key that names a skill, with the skill as written (a `plugin:` prefix kept): a stage's carrier, the
        knowledge skill, each rule set under `rule_sets:` — and the review skill beside them where one is named."""
        found = [(key, value.head()) for key, value in self.entries
                 if CARRIER_KEY.match(key.value) and value.head().value]
        named = self.rule_set_words()
        found += [(ProfileKey(RULE_SETS_KEY), word) for word in named]
        if named and REVIEW_SKILL not in self.rule_sets():
            found.append((ProfileKey(RULE_SETS_KEY), ProfileValue(REVIEW_SKILL.value)))
        return tuple(found)

    def carriers(self) -> typing.Tuple[SkillName, ...]:
        """The skills the profile names, without a `plugin:` prefix, sorted and once each."""
        return tuple(SkillName(name) for name in sorted({value.value.rsplit(":", 1)[-1]
                                                         for _key, value in self.carrier_entries()}))

    def rule_set_words(self) -> typing.Tuple[ProfileValue, ...]:
        """The rule sets `rule_sets:` names, as written (a `plugin:` prefix kept), once each, in its order — a comma
        list, brackets around it or not."""
        words = [word for word in re.split(r"[,\s\[\]]+", self.get(ProfileKey(RULE_SETS_KEY)).value) if word]
        return tuple(ProfileValue(word) for word in dict.fromkeys(words))

    def rule_sets(self) -> typing.Tuple[SkillName, ...]:
        """The rule sets of the project: the skills `rule_sets:` names, without a `plugin:` prefix, in its order — what
        the stages that write the change load, what the one review loads beside the review skill and the only skills a
        finding's `rule:<skill>/<slug>` resolves in. None where it names none: the review checks against the project's
        written rules alone."""
        return tuple(dict.fromkeys(SkillName(word.value.rsplit(":", 1)[-1]) for word in self.rule_set_words()))

    def perspectives(self) -> typing.Tuple[Perspective, ...]:
        """The judge's three built-in passes, each with its rule set where the profile names it (else none), then every
        other rule set as a pass of its own name."""
        sets = self.rule_sets()
        carried = dict(PERSPECTIVE_RULE_SETS)
        found = [Perspective(SkillName(name), SkillName(carried[name]) if SkillName(carried[name]) in sets
                             else SkillName("")) for name in BUILT_IN_PERSPECTIVES]
        found += [Perspective(s, s) for s in sets if s.value not in carried.values()]
        return tuple(found)
