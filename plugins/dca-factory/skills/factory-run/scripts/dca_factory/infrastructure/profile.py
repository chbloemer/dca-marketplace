"""The profile's questions, wired to the project's stack profile."""

from __future__ import annotations

import typing

from ..delivery.application.profile.ask_profile import AskProfileUseCase
from ..delivery.adapter.outgoing.files.skill_rules import InstalledRuleSkills
from ..sharedkernel.adapter.outgoing.profile.profile_files import ProfileFiles


def ask_profile(path: typing.Optional[str]) -> AskProfileUseCase:
    """The profile at <path>, and the skills installed in the project the command runs in."""
    return AskProfileUseCase(ProfileFiles(path), InstalledRuleSkills("."))
