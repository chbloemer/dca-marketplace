"""Which skills installed in the project declare rule ids — read from the skills' files, never from a list of names:
of the skills the stages that write the change carry, those are the project's rule sets."""

from __future__ import annotations

import typing

from ....building_blocks import OutputPort


class RuleSkills(OutputPort, typing.Protocol):
    def declaring(self) -> typing.FrozenSet[str]:
        """The skills, by folder name, that declare rule ids (`{#<skill>/<slug>}`) in any tool's skill folder of the
        project."""
        ...
