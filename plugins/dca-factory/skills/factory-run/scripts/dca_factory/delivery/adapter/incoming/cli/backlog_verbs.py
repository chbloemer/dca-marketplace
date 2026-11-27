"""The backlog verbs dcf shares (WP-237): `backlog release` and `backlog supersede`."""

from __future__ import annotations

import os
import sys
import typing

from .....sharedkernel.adapter.outgoing.profile.profile_files import place, read_profile, resolve_profile
from ....application.backlog.release_checked import ReleaseCheckedCommand
from ....application.backlog.supersede_story import SupersedeRefused, Superseded, SupersedeStoryCommand
from ....application.shared.backlog_changes import Committed
from ....domain.model.story import StoryId
from . import root
from .verb_common import VerbUsage, committed_line, now, person, refused, split


def release(args: typing.Sequence[str]) -> int:
    words, named = split("release", args, ("--by",))
    if not words:
        raise VerbUsage("release")
    profile = read_profile(resolve_profile(None, os.getcwd()))
    result = root.wiring.release_checked(os.getcwd(), place("epics"), place("runs"), profile).execute(
        ReleaseCheckedCommand(tuple(StoryId(w) for w in words), person(named.get("--by", "")), now()))
    for line in result.lines:
        if line.refused:
            sys.stdout.flush()
            sys.stderr.write(line.said + "\n")
        else:
            print(line.said)
    committed_line(Committed(result.commit, result.refusal))
    return 1 if any(line.refused for line in result.lines) else 0


def supersede(args: typing.Sequence[str]) -> int:
    words, named = split("supersede", args, ("--for",))
    if len(words) != 1:
        raise VerbUsage("supersede")
    replacement = named.get("--for", "").strip()
    result = root.wiring.supersede_story(os.getcwd(), place("epics"), place("runs")).execute(SupersedeStoryCommand(
        StoryId(words[0]), StoryId(replacement) if replacement else None, now()))
    match result:
        case SupersedeRefused():
            return refused(result.why)
        case Superseded():
            print(f"superseded: {words[0]}" + (f" — superseded_by: {replacement}" if replacement else ""))
            for other in result.dependents:
                print(f"waits: {other.value} depends on the superseded story {words[0]}")
            committed_line(Committed(result.commit, result.refusal))
            return 0
        case _:
            typing.assert_never(result)
