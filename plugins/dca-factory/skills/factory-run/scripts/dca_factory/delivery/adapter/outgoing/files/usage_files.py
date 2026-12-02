"""What a story's journal says it used: the usage per window, its session logs, the tool's denials."""

from __future__ import annotations

import os
import typing
from .....sharedkernel.adapter.outgoing.profile.profile_files import journal_in, evidence_dir
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from ..tools.streams import session_reader, session_usage, session_usage_allowed
from ....application.status.texts import parse_time
from ....domain.model.usage import USAGE_FIELDS
from .journal_files import Event
from .stream_records import stream_lines


def journal_denials(events: typing.List[Event], process: str) -> typing.List[typing.Dict[str, str]]:
    """[{stage, tool, command}] — the calls the tool denied one process, from the `denied` lines in their order."""
    return [dict(stage="" if e["name"] == "-" else e["name"], tool=e["fields"].get("tool", ""),
                 command=e["fields"].get("call", ""))
            for e in stream_lines(events, "denied") if e["fields"].get("process") == process]


def window_logs(fields: typing.Dict[str, str]) -> typing.List[str]:
    """The session logs a recorded window points at that are on this machine — [] where session usage is switched off."""
    if not session_usage_allowed(os.getcwd()):
        return []
    paths = [p for p in fields.get("log", "").split(",") if p]
    tool, _, session_id = fields.get("session", "").partition(":")
    reader = session_reader(f"{tool}-session") if session_id else None
    if reader:
        paths = reader.session_logs(session_id)
    return [p for p in paths if os.path.isfile(p)]


def resolve_window(fields: typing.Dict[str, str]) -> typing.Optional[typing.Dict[str, typing.Any]]:
    """A recorded session window, read now: {usage fields} or None."""
    paths = window_logs(fields)
    start, _, end = fields.get("window", "").partition("/")
    return session_usage(fields.get("tool", ""), paths, parse_time(start), parse_time(end)) if paths else None


#: The version of how a session window is read from its log. A window frozen into the journal carries the version
#: it was read with (`reader=`, 1 where a line names none); `freeze_windows` reads a window again whose frozen line is
#: older while its log is here, and the newest reading is the one counted.
USAGE_READER = 1


def usage_reader(line_or_fields: typing.Union[str, typing.Mapping[str, str]]) -> int:
    """The reading version a frozen usage line carries — 1 for one written before versions."""
    if isinstance(line_or_fields, str):
        line_or_fields = dict(p.split("=", 1) for p in line_or_fields.split("\t")[3:] if "=" in p)
    word = str(line_or_fields.get("reader", "1"))
    return int(word) if word.isdigit() else 1


#: The field of a usage line that stands for an earlier line of its stage: `corrects=<seq>` — the figures that line
#: should have carried, written at its time. The journal is only ever appended to, so a figure a runner journaled wrong
#: is corrected by such a line (`factory.sh update`, `resumed_usage.migrate_resumed_usage`), and every reader counts
#: the correcting line in place of the one it names (`current_usage_lines`).
CORRECTS = "corrects"


def _fields(parts: typing.List[str]) -> typing.Dict[str, str]:
    return dict(p.split("=", 1) for p in parts[3:] if "=" in p)


def current_usage_lines(lines: typing.List[str]) -> typing.List[str]:
    """The journal's lines without the usage lines a later line corrects: one naming `corrects=<seq>` for its stage, at
    its time. The figures a reader counts are the journal's own lines — never re-derived from a stage's streams."""
    corrected = set()
    for line in lines:
        parts = line.split("\t")
        if len(parts) >= 3 and parts[1] == "usage":
            fields = _fields(parts)
            if fields.get(CORRECTS):
                corrected.add((parts[0], parts[2], fields[CORRECTS]))
    if not corrected:
        return lines
    kept = []
    for line in lines:
        parts = line.split("\t")
        if len(parts) >= 3 and parts[1] == "usage":
            fields = _fields(parts)
            if not fields.get(CORRECTS) and (parts[0], parts[2], fields.get("seq", "")) in corrected:
                continue
        kept.append(line)
    return kept


def journal_usage(runs: str, story_id: str, resolve: bool = True) -> typing.Dict[str, typing.Dict[str, typing.Any]]:
    """{stage: {invocations, measured, input, cache_read, cache_write, output, cost}} from the journal.

    `resolve=False` counts only what the journal carries itself, without opening a session log."""
    journal = journal_in(evidence_dir(runs, story_id))
    stages: typing.Dict[str, typing.Dict[str, typing.Any]] = {}
    if not os.path.isfile(journal):
        return stages
    # A journal merged with `merge=union` can hold one session window twice — read on one branch,
    # still pending on the other. A window is one stage run, so it is counted once: the read one first, the newest
    # reading of it first (`USAGE_READER`).
    counted_windows = set()
    lines = sorted(current_usage_lines(read_text(journal).splitlines()),
                   key=lambda l: ("log=" in l or "session=" in l, -usage_reader(l), l))
    for line in lines:
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        window = next((p for p in parts if p.startswith("window=")), None)
        if parts[1] == "usage" and window:
            if (parts[2], window) in counted_windows:
                continue
            counted_windows.add((parts[2], window))
        entry = stages.setdefault(parts[2], {"invocations": 0, "measured": 0, "cost": 0.0, "priced": 0,
                                             "seconds": 0, **{k: 0 for k in USAGE_FIELDS}})
        if parts[1] == "usage":
            # wall-clock time of the invocation, recorded by the runner — known even when its tokens
            # are not, and the only cost a local model has
            entry["seconds"] += sum(int(p[8:]) for p in parts[3:] if p.startswith("seconds=") and p[8:].isdigit())
        if parts[1] == "stage-start":
            entry["invocations"] += 1
            for p in parts[3:]:
                if p.startswith("model_requested="):
                    entry.setdefault("requested", set()).add(p.split("=", 1)[1])
                if p.startswith("model_applied=no"):
                    entry["not_applied"] = entry.get("not_applied", 0) + 1
        elif parts[1] == "usage" and "unknown" not in parts[3:]:
            fields = dict(p.split("=", 1) for p in parts[3:] if "=" in p)
            if "window" in fields and ("log" in fields or "session" in fields):
                read = resolve_window(fields) if resolve else None
                if read is None:
                    continue
                fields.update({k: str(v) for k, v in read.items()})
            entry["measured"] += 1
            if fields.get("model") and fields["model"] != "unknown":
                entry.setdefault("models", set()).update(fields["model"].split(","))
            for k in USAGE_FIELDS:
                entry[k] += int(fields.get(k, 0) or 0)
            if fields.get("cost"):
                entry["cost"] += float(fields["cost"])
                entry["priced"] += 1
    return {s: e for s, e in stages.items() if e["invocations"] or e["measured"]}
