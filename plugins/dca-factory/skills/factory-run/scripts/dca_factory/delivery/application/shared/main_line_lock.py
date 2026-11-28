"""The one writer of the main line: every commit the factory makes there, and a person's, holds one lock."""

from __future__ import annotations

import typing

from ....building_blocks import OutputPort, UseCaseException
from ...domain.model.story_state import Detail


class MainLineLock(OutputPort, typing.Protocol):
    """The main line's lock — the one integrate holds from its merge to its landing, so nothing moves the main line
    under a story held to the gate."""

    def held(self) -> typing.ContextManager[None]:
        """The lock held around a commit to the main line, waited for while another writer holds it; `MainLineHeld`
        when that writer still holds it once the wait is over."""
        ...

    def holder(self) -> typing.Optional[Detail]:
        """Who holds the lock once the wait is over — None when it is free or held by this process itself."""
        ...


class MainLineHeld(UseCaseException):
    """The main line's lock stayed with another writer for the whole wait; the message names it."""
