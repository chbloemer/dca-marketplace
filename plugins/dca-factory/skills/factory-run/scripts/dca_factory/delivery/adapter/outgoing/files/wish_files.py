"""The draft a wish wrote and the review beside it, as files hold them (WP-234) — the adapter of `WishSources`."""

from __future__ import annotations

import os
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import MarkdownError, read_front_matter
from .....sharedkernel.adapter.outgoing.platform.paths import posix
from ....application.shared.wish_sources import Facts, WishSources
from ....domain.model.story import StoryId
from ....application.shared.story_repository import StoryNotFound
from .criteria_files import scenarios_of
from .made_items import ITEM_FILES
from .review_files import REVIEW_FILE, reader_states, rows_of
from .story_files import StoryFiles

#: The folder beside a story that keeps the files it took over from a wish.
STORY_FILES = "files"
#: The readers in the order they are shown.
READERS = ("comprehension", "critic", "scout")


class WishFiles(WishSources):
    """`WishSources` on the project's files, relative to <cwd>."""

    def __init__(self, cwd: str) -> None:
        self._cwd = cwd

    def draft(self, path: str) -> typing.Optional[Facts]:
        full = os.path.join(self._cwd, path)
        name = os.path.basename(path)
        if name not in ITEM_FILES or not os.path.isfile(full):
            return None
        try:
            front, body = read_front_matter(full)
        except (MarkdownError, OSError, UnicodeDecodeError):
            return None
        folder = os.path.dirname(full)
        kind = ITEM_FILES[name] if name != "story.md" else str(front.get("kind") or "story")
        criteria = [dict(key=c["key"], happy=bool(c["happy"]),
                         text=c["text"] or " ".join(f"{s['word']} {s['text']}" for s in c["steps"]))
                    for c in scenarios_of(body)] if kind == "story" else []
        kept = os.path.join(folder, STORY_FILES)
        files = sorted(n for n in os.listdir(kept) if os.path.isfile(os.path.join(kept, n))
                       and not os.path.islink(os.path.join(kept, n))) if os.path.isdir(kept) else []
        return dict(id=str(front.get("id") or os.path.basename(folder)), kind=kind,
                    title=str(front.get("title") or os.path.basename(folder)), epic=str(front.get("epic") or ""),
                    context=str(front.get("context") or ""), status=str(front.get("status") or ""),
                    path=posix(path), criteria=criteria, files=files)

    def draft_of(self, story_id: str) -> typing.Optional[Facts]:
        try:
            path = StoryFiles(self._cwd).path_of(StoryId(story_id))
        except (StoryNotFound, ValueError):
            return None
        return self.draft(os.path.relpath(path, self._cwd))

    def review(self, draft_path: str) -> typing.Optional[Facts]:
        path = os.path.join(self._cwd, os.path.dirname(draft_path), REVIEW_FILE)
        if not os.path.isfile(path):
            return None
        try:
            front, body = read_front_matter(path)
        except (MarkdownError, OSError, UnicodeDecodeError):
            return None
        readers = front.get("readers")
        named = [str(i).partition(":")[0].strip() for i in readers] if isinstance(readers, list) \
            else list(readers) if isinstance(readers, dict) else []
        states = dict(zip(named, reader_states(readers)))
        return dict(readers={r: states.get(r, "") for r in READERS if r in states},
                    risk=str(front.get("risk") or "").strip(), rows=rows_of(body), readings=rows_of(body, "readings"))
