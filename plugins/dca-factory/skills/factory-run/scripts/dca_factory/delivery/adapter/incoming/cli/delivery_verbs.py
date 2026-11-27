"""The delivery verbs dcf shares (WP-237): `reopen`, `confirm-owned`, `backlog deliver-by-hand | free-id | prove`."""

from __future__ import annotations

import os
import sys
import typing

from .....sharedkernel.adapter.outgoing.profile.profile_files import place
from ....application.delivery.confirm_owned import Confirmed, ConfirmOwnedCommand, NothingToConfirm
from ....application.delivery.next_free_story_id import NextFreeStoryIdQuery
from ....application.delivery.reopen_story import (CheckoutHeld, NewWish, NoCorrection, NotCited, Reopened,
                                                   ReopenStoryCommand)
from ....application.shared.commit_written import commit_written
from ....application.shared.story_repository import StoryNotFound
from ....domain.model.story import NotDelivered, StoryId
from . import delivery_commands, root
from .verb_common import VerbUsage, committed_line, now, person, refused, split


def reopen(args: typing.Sequence[str]) -> int:
    words, _named = split("reopen", args, ())
    if len(words) != 1:
        raise VerbUsage("reopen")
    sid = words[0]
    cwd = os.getcwd()

    def work() -> typing.Any:
        return root.wiring.reopen_story(cwd, place("epics"), place("runs")).execute(ReopenStoryCommand(StoryId(sid),
                                                                                                         now()))
    try:
        result, committed = commit_written(root.wiring.verb_changes(cwd, place("runs")), work,
                                           f"chore(decisions): reopen {sid}")
    except NotDelivered:
        return refused(f"{sid} is not delivered")
    except StoryNotFound:
        return refused(f"{sid} — no such story")
    match result:
        case NoCorrection():
            return refused(f"{sid} cites no answered correction")
        case NotCited():
            return refused(f"{sid} cites no answered correction — {result.record.value} is not named in the story")
        case CheckoutHeld():
            return refused(f"{', '.join(h.value for h in result.holders)} holds the checkout with unfinished code")
        case NewWish():
            return refused(f"{sid}'s correction changes {', '.join(result.changed)} — that is a new story")
        case Reopened():
            print(f"reopened: {sid} for {result.record.value} — status: approved; it runs again from plan")
            committed_line(committed)
            return 0
        case _:
            typing.assert_never(result)


def confirm_owned(args: typing.Sequence[str]) -> int:
    words, _named = split("confirm-owned", args, ())
    if len(words) != 1:
        raise VerbUsage("confirm-owned")
    sid = words[0]
    result = root.wiring.confirm_owned(os.getcwd(), place("runs")).execute(ConfirmOwnedCommand(StoryId(sid)))
    match result:
        case NothingToConfirm():
            return refused(f"{sid} waits for no confirmation")
        case Confirmed():
            print(f"owned: {sid} — {', '.join(result.parts)} confirmed as the person's; the story runs on")
            return 0
        case _:
            typing.assert_never(result)


def deliver_by_hand(args: typing.Sequence[str]) -> int:
    words, named = split("deliver-by-hand", args, ("--by",), ("--force",))
    if len(words) != 1:
        raise VerbUsage("deliver-by-hand")
    if not named.get("--by", "").strip():
        sys.stderr.write("deliver-by-hand: --by names who delivered it\n")
        return 2
    cwd = os.getcwd()
    code, committed = commit_written(
        root.wiring.verb_changes(cwd, place("runs")),
        lambda: delivery_commands.deliver_by_hand(cwd, place("runs"), place("epics"), words[0], named["--by"],
                                                  "--force" in named),
        f"chore(backlog): {words[0]} delivered by hand\n\nStory: {words[0]}\nBy: {named['--by']}\n")
    if code == 0:
        committed_line(committed)
    return code


def free_id(args: typing.Sequence[str]) -> int:
    words, _named = split("free-id", args, ())
    if len(words) != 1:
        raise VerbUsage("free-id")
    print(root.wiring.next_free_story_id(os.getcwd(), place("epics"), place("runs")).execute(
        NextFreeStoryIdQuery(words[0])))
    return 0


def prove(args: typing.Sequence[str]) -> int:
    words, _named = split("prove", args, ())
    if len(words) != 1:
        raise VerbUsage("prove")
    cwd = os.getcwd()
    code, committed = commit_written(
        root.wiring.verb_changes(cwd, place("runs")),
        lambda: delivery_commands.prove(cwd, place("runs"), place("epics"), words[0]),
        f"chore(backlog): prove {words[0]}")
    if code == 0:
        committed_line(committed)
    return code
