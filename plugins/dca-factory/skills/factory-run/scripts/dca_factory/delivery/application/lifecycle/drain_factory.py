"""Drain the factory: it takes no new story, the running ones finish — and with --down it goes down after the last."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import UseCase
from ..shared.factory_process import FactoryProcess


@dataclasses.dataclass(frozen=True)
class DrainFactoryCommand:
    down: bool = False
    by: str = ""


class DrainFactoryInputPort(UseCase[DrainFactoryCommand, int], typing.Protocol):
    """Its exit."""


class DrainFactoryUseCase(DrainFactoryInputPort):
    def __init__(self, process: FactoryProcess) -> None:
        self._process = process

    def execute(self, command: DrainFactoryCommand) -> int:
        return self._process.drain(command.down, command.by)
