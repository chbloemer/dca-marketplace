"""The stack profile as delivery reads it: which model a tool runs a stage on, which commands a stage may run, which
skills carry the stages, the rule sets the project writes and is checked by — the skills the stages that write the
change carry —, and the judge's perspectives. The profile's file is the project's; what its keys mean for a run is
decided here, once."""

from __future__ import annotations

import re
import typing

from ....building_blocks import Value
from .stage import Stage, StageName, Trait
from .usage import ModelName

#: The profile's command keys whose first word a stage may run; every `test.<name>:` is one as well.
COMMAND_KEYS = ("compile", "test", "e2eTest", "architecture", "lint", "format", "formatFix")

#: The judge's own passes — part of the method, never switched off — and the rule set that carries each where a stage
#: that writes the change carries it. The one list of names: `factory.sh update` writes a profile's old perspectives
#: into the stage carriers by it. Any other rule set is a pass of its own name.
PERSPECTIVE_RULE_SETS = (("ddd", "review-ddd"), ("hexagonal", "review-hexagonal"), ("clean-code", "clean-code"))
BUILT_IN_PERSPECTIVES = tuple(perspective for perspective, _rule_set in PERSPECTIVE_RULE_SETS)

#: The keys that name skills: a stage's carriers or a role's (`carrier.<name>`, a list), the knowledge skill (one).
CARRIER_KEY = re.compile(r"^(carrier\.[a-z]+|knowledge)$")
KNOWLEDGE_KEY = "knowledge"
#: The carriers of a stage that writes production code (`Trait.GUARDED`) beside its own.
GUARD_KEY, FRONTEND_KEY = "carrier.guard", "carrier.frontend"


class ProfileKey(Value):
    """A key of the profile as the project wrote it — `model.claude.build`, `test.integration`, `carrier.build`."""

    value: str


class ProfileValue(Value):
    """What the profile says under a key, as written; empty where it says nothing."""

    value: str

    def head(self) -> ProfileValue:
        """The first word: a command's program, a model's name, a skill without what follows it."""
        parts = self.value.split()
        return ProfileValue(parts[0] if parts else "")

    def skill(self) -> SkillName:
        """The skill a carrier word names, without a `plugin:` prefix — one skill named twice is loaded once."""
        return SkillName(self.value.rsplit(":", 1)[-1])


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

    def carrier_words(self, key: ProfileKey) -> typing.Tuple[ProfileValue, ...]:
        """The skills a carrier key names, as written (a `plugin:` prefix kept), once each, in its order — a comma list,
        brackets around it or not; `knowledge:` names one."""
        words = [word for word in re.split(r"[,\s\[\]]+", self.get(key).value) if word]
        if key.value == KNOWLEDGE_KEY:
            words = words[:1]
        return tuple(ProfileValue(word) for word in dict.fromkeys(words))

    def stage_carriers(self, stage: Stage) -> typing.Tuple[typing.Tuple[ProfileKey, ProfileValue], ...]:
        """The skills <stage> loads, each with the key that names it: its own (`carrier.<stage>`), the guard and the
        frontend craft where it writes production code, the method's knowledge — in that order, a skill named under two
        keys once, under the first."""
        keys = [ProfileKey(f"carrier.{stage.name.value}")]
        if Trait.GUARDED in stage.traits:
            keys += [ProfileKey(GUARD_KEY), ProfileKey(FRONTEND_KEY)]
        keys.append(ProfileKey(KNOWLEDGE_KEY))
        found: typing.List[typing.Tuple[ProfileKey, ProfileValue]] = []
        for key in keys:
            for word in self.carrier_words(key):
                if word.skill() not in [earlier.skill() for _key, earlier in found]:
                    found.append((key, word))
        return tuple(found)

    def written_carriers(self, stages: typing.Iterable[Stage]) -> typing.Tuple[SkillName, ...]:
        """The skills the stages that decide or write the change (`Trait.WRITES`) load, without a `plugin:` prefix, once
        each, in the stages' order — the candidates for the project's rule sets."""
        return tuple(dict.fromkeys(word.skill() for stage in stages if Trait.WRITES in stage.traits
                                   for _key, word in self.stage_carriers(stage)))

    def rule_sets(self, stages: typing.Iterable[Stage],
                  declaring: typing.Collection[SkillName]) -> typing.Tuple[SkillName, ...]:
        """The project's rule sets: the skills the stages that write the change load (`written_carriers`) that declare
        rule ids (<declaring>, read from the skills' files) — what the one review loads beside the review skill and the
        only skills a finding's `rule:<skill>/<slug>` resolves in. What is checked is by construction what was loaded;
        none where no such stage carries one, and the review checks against the project's written rules alone."""
        return tuple(skill for skill in self.written_carriers(stages) if skill in declaring)

    def carrier_entries(self, stages: typing.Iterable[Stage]) -> typing.Tuple[typing.Tuple[ProfileKey, ProfileValue], ...]:
        """Every skill a key names, with the key and the skill as written (a `plugin:` prefix kept): each of a carrier
        key's skills, the knowledge skill — and the review skill beside them where a stage that writes the change
        carries a skill, its rule sets among them."""
        found = [(key, word) for key, _value in self.entries if CARRIER_KEY.match(key.value)
                 for word in self.carrier_words(key)]
        written = self.written_carriers(stages)
        if written and REVIEW_SKILL not in written:
            found.append((ProfileKey(REVIEW_SKILL.value), ProfileValue(REVIEW_SKILL.value)))   # the review process
        return tuple(found)

    def carriers(self, stages: typing.Iterable[Stage]) -> typing.Tuple[SkillName, ...]:
        """The skills the profile names, without a `plugin:` prefix, sorted and once each."""
        return tuple(sorted({value.skill() for _key, value in self.carrier_entries(stages)}, key=lambda skill: skill.value))

    def perspectives(self, rule_sets: typing.Sequence[SkillName]) -> typing.Tuple[Perspective, ...]:
        """The judge's three built-in passes, each with its rule set where it is among the project's <rule_sets> (else
        none), then every other rule set as a pass of its own name."""
        carried = dict(PERSPECTIVE_RULE_SETS)
        found = [Perspective(SkillName(name), SkillName(carried[name]) if SkillName(carried[name]) in rule_sets
                             else SkillName("")) for name in BUILT_IN_PERSPECTIVES]
        found += [Perspective(s, s) for s in rule_sets if s.value not in carried.values()]
        return tuple(found)

