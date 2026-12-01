"""Which rules the skills installed in a project name for citation — `{#<skill>/<slug>}` beside a rule, read from the
skills' files in every tool's skill folder, never from a list of names. Of the skills the stages that write the change
carry, those that name any are the project's rule sets. Light on purpose: the profile's questions read it."""

from __future__ import annotations

import os
import re
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from ....application.shared.rule_skills import RuleSkills
from ..tools.agents import TOOLS

#: Where a tool keeps the project's skills — the knowledge catalog is one's `catalog/` folder.
SKILL_FOLDERS = tuple(dict.fromkeys([tool.skills for tool in TOOLS if tool.skills] + [".agents/skills"]))
#: A rule a skill names for citation: `{#<skill>/<slug>}` beside it, `<skill>` the skill's folder — lowercase words
#: joined by `-` on both sides; a placeholder (`{#<id>}`) is no id.
SKILL_RULE_ID = re.compile(r"\{#([a-z0-9]+(?:-[a-z0-9]+)*)/([a-z0-9]+(?:-[a-z0-9]+)*)\}")


def skill_rules(cwd: str) -> typing.Dict[str, typing.Set[str]]:
    """The rule ids each skill installed in the project at <cwd> names: in every tool's skill folder, each skill — a
    folder or a link to one — with the ids its Markdown files declare under its own name (`{#<skill>/<slug>}`, <skill>
    the folder's name); a skill that names none is not listed. An id declared under another skill's name names nothing
    here."""
    found: typing.Dict[str, typing.Set[str]] = {}
    for folder in SKILL_FOLDERS:
        for name, ids in folder_rules(os.path.join(cwd, folder)).items():
            found.setdefault(name, set()).update(ids)
    return found


class InstalledRuleSkills(RuleSkills):
    """The skills installed in the project at <cwd> that declare rule ids (`skill_rules`)."""

    def __init__(self, cwd: str) -> None:
        self._cwd = cwd

    def declaring(self) -> typing.FrozenSet[str]:
        return frozenset(skill_rules(self._cwd))


def folder_rules(base: str) -> typing.Dict[str, typing.Set[str]]:
    """The rule ids each skill of one skill folder <base> names under its own name (`skill_rules`)."""
    found: typing.Dict[str, typing.Set[str]] = {}
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else ():
        skill = os.path.join(base, name)
        for root, dirs, files in os.walk(skill):
            dirs.sort()
            for file in sorted(f for f in files if f.endswith(".md")):
                try:
                    text = read_text(os.path.join(root, file))
                except UnicodeDecodeError:
                    continue
                ids = {f"{m.group(1)}/{m.group(2)}" for m in SKILL_RULE_ID.finditer(text) if m.group(1) == name}
                if ids:
                    found.setdefault(name, set()).update(ids)
    return found
