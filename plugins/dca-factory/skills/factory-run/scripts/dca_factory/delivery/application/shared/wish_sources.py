"""What a wish's thread reads besides the request (WP-234): the draft it wrote and the review of its readers — read
models, strings all, as the files hold them; the thread is built from them by the use case."""

from __future__ import annotations

import typing

from ....building_blocks import OutputPort

#: A read model: the draft (`id, title, epic, context, status, kind, path, criteria[{key, text, happy}],
#: files[name]`) or the review (`readers{name: state}, risk, rows[…], rounds[…]`).
Facts = typing.Dict[str, typing.Any]


class WishSources(OutputPort, typing.Protocol):
    """The draft a wish wrote and the review its readers left beside it."""

    def draft(self, path: str) -> typing.Optional[Facts]:
        """The item at the project path <path> (a story's or a task's file, an epic's), or None where there is none."""
        ...

    def draft_of(self, story_id: str) -> typing.Optional[Facts]:
        """The story with this id, or None."""
        ...

    def review(self, draft_path: str) -> typing.Optional[Facts]:
        """The review record beside the draft at <draft_path>, or None where its readers have not written one."""
        ...
