"""Show one file of a wish's (WP-234): a file the person handed over beside the words, or one the draft keeps in its
`files/` — by the name the factory kept it under, from those two folders alone."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import UseCase
from ...domain.model.handed_file import FileBytes, FileRefused, HandedFileId
from ...domain.model.project_path import ProjectPath
from ...domain.model.story_words import Detail
from ...domain.model.shown_file import KeptName, ShownFile, ShownPath, not_kept, shown_places
from ..shared.decision_inbox import DecisionInbox
from ..shared.handed_file_store import HandedFileStore
from ..shared.requests import RequestStore
from ..shared.shown_file_source import ShownFileSource
from ..shared.wish_sources import WishSources
from .show_wish import WishNotFound, find_wish

#: The folder beside a draft that keeps what it took over from the wish.
KEPT = "files"


@dataclasses.dataclass(frozen=True)
class ShowWishFileQuery:
    wish: str
    name: str


class ShowWishFileInputPort(UseCase[ShowWishFileQuery, ShownFile], typing.Protocol):
    """One file of a wish's."""


class ShowWishFileUseCase(ShowWishFileInputPort):
    """The name checked to be one the factory reduced, looked up among the wish's handed files, then in its draft's
    `files/` — FileNotShown with its refusal otherwise; the bytes read and shown as `ShowProjectFile` shows them."""

    def __init__(self, store: RequestStore, sources: WishSources, inbox: DecisionInbox, files: HandedFileStore,
                 source: ShownFileSource) -> None:
        self._store, self._sources, self._inbox, self._files, self._source = store, sources, inbox, files, source

    def execute(self, query: ShowWishFileQuery) -> ShownFile:
        name = KeptName(query.name).value
        try:
            request = find_wish(self._store, query.wish)
        except WishNotFound as missing:
            raise not_kept(Detail(str(missing))) from None
        path = self._handed(request, name) or self._kept(request, name)
        if path is None:
            raise not_kept(Detail(f"the wish {request['id']} has no file {name}"))
        shown = ShownPath(ProjectPath(path), shown_places(self._source.factory_folder()))
        data = self._source.read(shown)
        return ShownFile.of(shown, None if data is None else FileBytes(data))

    def _handed(self, request: typing.Mapping[str, typing.Any], name: str) -> typing.Optional[str]:
        for word in str(request.get("files") or "").split():
            try:
                file_id = HandedFileId(word)
            except FileRefused:
                continue
            ref = self._files.find(file_id)
            where = self._files.readable(file_id) if ref is not None and ref.name.value == name else None
            if where is not None:
                return where.value
        return None

    def _kept(self, request: typing.Mapping[str, typing.Any], name: str) -> typing.Optional[str]:
        paths = str(request.get("wrote") or "").split()
        drafts = [self._sources.draft(p) for p in paths]
        stories = {str(request.get("story") or "")} | {str(f.get("story") or "") for f in self._inbox.records()
                                                        if f["error"] is None and f.get("request") == request["id"]}
        drafts += [self._sources.draft_of(story) for story in sorted(stories) if story]
        for draft in drafts:
            if draft and name in draft["files"]:
                return "/".join((draft["path"].rsplit("/", 1)[0], KEPT, name))
        return None
