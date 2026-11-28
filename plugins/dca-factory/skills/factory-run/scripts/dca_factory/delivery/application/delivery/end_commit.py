"""End a person's commit: the main line's lock its pre-commit hook took is given back when its ref update ends."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import UseCase
from ..shared.main_line_lock import MainLineLock


@dataclasses.dataclass(frozen=True)
class EndCommitCommand:
    """The ref update of the commit whose hook calls ended — committed or aborted alike."""


class EndCommitInputPort(UseCase[EndCommitCommand, None], typing.Protocol):
    """End a commit."""


class EndCommitUseCase(EndCommitInputPort):
    """The lock is the commit's only while its ref update runs; what another writer holds stays theirs."""

    def __init__(self, main_line: MainLineLock) -> None:
        self._main_line = main_line

    def execute(self, command: EndCommitCommand) -> None:
        self._main_line.end_commit()
