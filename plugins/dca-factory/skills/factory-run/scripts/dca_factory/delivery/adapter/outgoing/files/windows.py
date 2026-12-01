"""A window's marks in the story's journal — a stage's or a session's start and end — and the streams frozen into it."""

from __future__ import annotations

from ....domain.model.stage import Role
from ..pipeline.stage_rows import stage_of


import glob
import os
import typing
from datetime import datetime, timezone
from .....sharedkernel.adapter.outgoing.profile.profile_files import journal_in, evidence_dir, read_profile, resolve_profile
from .journal_files import append_event, journal_writer, read_events
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from ..tools.streams import (current_session, log_kind, READER_MARK, session_usage, session_usage_allowed,
                             usage_fields, WINDOWS)
from ....application.status.texts import parse_time
from ....domain.model.usage import USAGE_FIELDS
from .snapshots import Edge, observe_edge
from .change_sets import record_changes
from .usage_files import resolve_window, usage_reader, USAGE_READER, window_logs
from ..claims.checkout_claim import claim, session_owner
from ....application.profile.profile_rules import model_for


def mark_window(cwd: str, runs: str, story_id: str, name: str, edge: str,
                session_log: typing.Optional[str] = None) -> int:
    """`--window-start`/`--window-end`: the session's tokens and time spent on a story outside a stage."""
    if name not in WINDOWS:
        print(f"window: {name!r} is none of {', '.join(WINDOWS)}")
        return 2
    journal = journal_in(evidence_dir(runs, story_id))
    os.makedirs(os.path.dirname(journal), exist_ok=True)
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"
    kind, session_id = current_session()
    if session_log:
        kind = log_kind(session_log)
    request = os.environ.get("FACTORY_REQUEST", "")
    ended = ""
    with journal_writer(runs, story_id) as handle:
        if edge == "start":
            handle.write(f"{stamp}\twindow-start\t{name}\ttool={kind}" + (f"\trequest={request}" if request else "") + "\n")
            print(f"window: {name} of {story_id} started ({kind})")
            return 0
        started = None
        for line in read_text(journal).splitlines():
            parts = line.split("\t")
            if len(parts) >= 3 and parts[1] == "window-start" and parts[2] == name:
                started = parse_time(parts[0])
        source = f"log={session_log}" if session_log else \
            f"session={kind.split('-')[0]}:{session_id}" if session_id and kind != "in-session" else ""
        handle.write(f"{stamp}\twindow-end\t{name}\n")
        if request:
            # the request's process measures it, priced: the runner books its share here once the process ended
            print(f"window: {name} of {story_id} ended — its usage is request {request}'s")
        elif not session_usage_allowed(cwd) or not started or not source:
            handle.write(f"{stamp}\tusage\t{name}\ttool={kind}\tunknown\n")
            print(f"window: {name} of {story_id} ended — its usage is unknown")
        else:
            begun = started.strftime("%Y-%m-%dT%H:%M:%S.") + f"{started.microsecond // 1000:03d}Z"
            handle.write(f"{stamp}\tusage\t{name}\ttool={kind}\twindow={begun}/{stamp}\t{source}\n")
            ended = f"{begun}/{stamp}"
    if ended:
        freeze_windows(journal_in(evidence_dir(runs, story_id)), (name, ended))
        print(f"window: {name} of {story_id} ended — its usage read from the session log and recorded")
    return 0


def mark_stage(cwd: str, runs: str, story_id: str, stage: str, edge: str,
               session_log: typing.Optional[str] = None) -> int:
    """`--stage-start`/`--stage-end` for a stage run inside a session: the same journal the runner writes."""
    journal = journal_in(evidence_dir(runs, story_id))
    os.makedirs(os.path.dirname(journal), exist_ok=True)
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"
    kind, session_id = current_session()
    owner = session_owner()
    if owner and claim(cwd, owner) == 3:
        return 3                               # another worker holds the checkout: this stage does not start
    if session_log:
        kind = log_kind(session_log)
    allowed = session_usage_allowed(cwd)
    ended = ""
    with journal_writer(runs, story_id) as handle:
        if edge == "start":
            # The model the profile asks this tool to run the stage on. A session cannot switch its own
            # model; a subagent may run on it. Which model the window actually used is read from the
            # session log later, and the status shows a request that did not reach the stage.
            profile = read_profile(resolve_profile(None, cwd))
            tool = kind.split("-")[0]
            requested = model_for(profile, tool, stage)
            extra = f"\tmodel_requested={requested}" if requested else ""
            handle.write(f"{stamp}\tstage-start\t{stage}\ttool={kind}{extra}\n")
            if requested:
                print(f"model: the profile asks for {requested} — run this stage as a subagent on it where the "
                      f"tool allows; in this session's own context it cannot take effect")
            observe_edge(cwd, evidence_dir(runs, story_id), Edge.START, stage)
            # A repeat judge round reads the verdict before it — the runner moves it aside the same way.
            verdict = os.path.join(runs, story_id, "judge.md")
            if stage == stage_of(Role.JUDGES) and os.path.isfile(verdict):
                os.replace(verdict, os.path.join(runs, story_id, ".judge-previous.md"))
                print(f"judge: the previous verdict is {runs}/{story_id}/.judge-previous.md — account for it")
            print(f"usage: stage {stage} of {story_id} started ({kind})")
            return 0
        started = None
        for line in read_text(journal).splitlines():
            parts = line.split("\t")
            if len(parts) >= 3 and parts[1] == "stage-start" and parts[2] == stage:
                started = parse_time(parts[0])
        # Whoever ends the window records its usage now, as the log holds it at this moment — nothing settles it
        # later. A tool may write the response running this very command after the call returns (outside the
        # factory): that one response is counted as far as the log holds it now.
        # Only the session's id goes into the journal, never a path: the journal is committed with the
        # project, and a path names the machine and the person. The log is found again when it is read.
        source = f"log={session_log}" if session_log else \
            f"session={kind.split('-')[0]}:{session_id}" if session_id and kind != "in-session" else ""
        handle.write(f"{stamp}\tstage-end\t{stage}\texit=0\n")
        observe_edge(cwd, evidence_dir(runs, story_id), Edge.END, stage)
        record_changes(cwd, runs, story_id, stage)
        if not allowed:
            handle.write(f"{stamp}\tusage\t{stage}\ttool={kind}\tunknown\n")
            print(f"usage: stage {stage} of {story_id} — unknown (session usage is switched off)")
        elif started and source:
            begun = started.strftime("%Y-%m-%dT%H:%M:%S.") + f"{started.microsecond // 1000:03d}Z"
            handle.write(f"{stamp}\tusage\t{stage}\ttool={kind}\twindow={begun}/{stamp}\t{source}\n")
            ended = f"{begun}/{stamp}"
        else:
            handle.write(f"{stamp}\tusage\t{stage}\ttool={kind}\tunknown\n")
            print(f"usage: stage {stage} of {story_id} — unknown (no stage start, or no session log this tool writes)")
    if ended:
        freeze_windows(journal_in(evidence_dir(runs, story_id)), (stage, ended))
        print(f"usage: stage {stage} of {story_id} ended — its usage read from the session log and recorded")
    return 0


def freeze_windows(journal: str, only: typing.Optional[typing.Tuple[str, str]] = None) -> None:
    """Write the numbers of session windows into the journal itself: <only> — (name, window) — the one window its
    ender just ended, at that moment; without it every window still pointing at a log, by the story's own ender
    (its record at delivery) — never by the next command that happens to write.

    The window points at a session log on this machine, which a clone does not have and the tool
    deletes after a while. Once read, the numbers are appended as a usage line of their own with the same window and
    no path — the line that pointed at the log stays, and the reader counts a window once, the read line first. The
    journal is only ever appended to, so nothing another writer appends meanwhile is lost.

    A window whose log is here but holds no model answer inside it — a decision written in a second, between two
    answers — is frozen with zero tokens: it was read and nothing was spent. Only a window whose log is not on this
    machine stays pending, for a machine that has it."""
    if not os.path.isfile(journal):
        return
    events = read_events(journal)
    # a window is frozen with the reading it was read with: an older reading is read again while the log is here
    frozen: typing.Dict[typing.Tuple[str, str], int] = {}
    for e in events:
        if e["kind"] == "usage" and "window" in e["fields"] and "log" not in e["fields"] \
                and "session" not in e["fields"]:
            key = (e["name"], e["fields"]["window"])
            frozen[key] = max(frozen.get(key, 0), usage_reader(e["fields"]))
    for event in events:
        fields = event["fields"]
        if event["kind"] != "usage" or "window" not in fields or ("log" not in fields and "session" not in fields):
            continue
        if only is not None and (event["name"], fields["window"]) != only:
            continue
        if frozen.get((event["name"], fields["window"]), 0) >= USAGE_READER:
            continue
        read = resolve_window(fields)
        if read is None and (event["name"], fields["window"]) in frozen:
            continue                            # frozen with an older reading, the log no longer read: it stands
        if read is None:
            if not window_logs(fields):
                continue                        # the log is not here: another machine may read it
            read = {"model": "", **{k: 0 for k in USAGE_FIELDS}}
        # a line without `reader=` is version 1: the first reading writes none, so a journal stays as it was
        version = [f"reader={USAGE_READER}"] if USAGE_READER > 1 else []
        if event["name"] == "backlog":
            review = reader_usage(fields)
            if review is not None:
                append_event(journal, "usage", "backlog-review", f"tool={fields.get('tool', '')}",
                             *usage_fields(review).split("\t"), f"window={fields['window']}", *version,
                             at=event["at"])
                read = subtracted(read, review)
        append_event(journal, "usage", event["name"], f"tool={fields.get('tool', '')}", *usage_fields(read).split("\t"),
                     f"window={fields['window']}", *version, at=event["at"])
        frozen[(event["name"], fields["window"])] = USAGE_READER


def reader_usage(fields: typing.Dict[str, str]) -> typing.Optional[typing.Dict[str, typing.Any]]:
    """The share of a `backlog` window the fresh readers spent: the subagent logs whose text carries the readers'
    mark, read over the window — None where no such log is here."""
    logs = window_logs(fields)[1:]
    readers = [p for p in logs if READER_MARK in read_text(p)[:20000]]
    if not readers:
        return None
    start, _, end = fields.get("window", "").partition("/")
    return session_usage(fields.get("tool", ""), readers, parse_time(start), parse_time(end))


def subtracted(whole: typing.Dict[str, typing.Any], part: typing.Dict[str, typing.Any]) -> typing.Dict[str, typing.Any]:
    """<whole> without <part>, field by field, never below zero — the window's own share once the readers' is booked."""
    left = dict(whole)
    for key in USAGE_FIELDS + ("cost",):
        if key in whole and key in part:
            left[key] = max(0, whole[key] - part[key])
    return left
