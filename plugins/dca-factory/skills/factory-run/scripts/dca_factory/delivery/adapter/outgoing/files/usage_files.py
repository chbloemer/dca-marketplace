"""What a story's journal says it used: the usage per window, its session logs, the tool's denials."""

from __future__ import annotations

import glob
import os
import typing
from .....sharedkernel.adapter.outgoing.profile.profile_files import journal_in, evidence_dir
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from ..tools.agents import TOOL
from ..tools.streams import session_reader, session_usage, session_usage_allowed, stream_session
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


#: The mark of a usage line whose figures are its stage's own share of a resumed session (`stage_usage_lines`) —
#: written by a runner that resumed the builder's session for tidy; the runner starts every stage in a session of its
#: own now.
STAGE_SHARE = "share=stage"


def _fields(parts: typing.List[str]) -> typing.Dict[str, str]:
    return dict(p.split("=", 1) for p in parts[3:] if "=" in p)


def _process_session(evidence: str, stage: str, ordinal: int) -> str:
    """The session the <ordinal>-th process of <stage> names in its raw output (one raw output per process, named by its
    start) — for a usage line written before lines carried `session_id=`; "" where that output is gone."""
    raws = sorted(glob.glob(os.path.join(evidence, f"{stage.replace(':', '-')}.*.out")),
                  key=lambda raw: os.path.basename(raw).split(".")[-2])
    return stream_session(raws[ordinal], [record.session_key for record in TOOL.values()]) if ordinal < len(raws) else ""


def stage_usage_lines(evidence: str, lines: typing.List[str]) -> typing.List[str]:
    """The journal's lines with every usage line of a resumed stage turned into the stage's own share (WP-243 #43).

    Only a journal a runner wrote while it resumed the builder's session for tidy has such a line; the runner starts
    every stage in a session of its own now (WP-243 #48), and a journal without `resumed=` is returned as it is.
    A usage window is the stage's, not the session's: a stage that resumed a session (`resumed=<id>` on its
    stage-start) began where the earlier stages of that session ended. Where its tool reports the whole session
    (`reports_session`), its share is the session-log entries after its start where the log is on this machine, else
    the reported figures minus the shares counted for that session before; the cost is always the difference. A line
    already marked `share=stage` is the stage's own and only counted towards its session."""
    resumed = {p[8:] for line in lines for p in line.split("\t")[3:] if p.startswith("resumed=")}
    if not resumed:
        return lines
    starts: typing.Dict[str, typing.Tuple[str, str]] = {}
    before: typing.Dict[str, typing.Dict[str, float]] = {}
    processes: typing.Dict[str, int] = {}
    out: typing.List[str] = []
    for line in lines:
        parts = line.split("\t")
        if len(parts) < 3:
            out.append(line)
            continue
        fields = _fields(parts)
        if parts[1] == "stage-start":
            starts[parts[2]] = (parts[0], fields.get("resumed", ""))
        if parts[1] == "usage" and "window" not in fields:     # a process's line: one raw output each
            processes[parts[2]] = processes.get(parts[2], -1) + 1
        if parts[1] != "usage" or "unknown" in parts[3:] or "input" not in fields:
            out.append(line)
            continue
        start, resumes = starts.get(parts[2], ("", ""))
        ordinal = processes.get(parts[2], 0)
        session = fields.get("session_id") or resumes or _process_session(evidence, parts[2], ordinal)
        if session not in resumed:
            out.append(line)
            continue
        counted = before.setdefault(session, {k: 0.0 for k in USAGE_FIELDS + ("cost",)})
        tool = TOOL.get(fields.get("tool", ""))
        if resumes and STAGE_SHARE not in parts and tool is not None and tool.reports_session:
            share = {k: int(fields.get(k, 0) or 0) - int(counted[k]) for k in USAGE_FIELDS}
            reader = session_reader(f"{tool.name}-session") if session_usage_allowed(os.getcwd()) else None
            logs = [p for p in reader.session_logs(session) if os.path.isfile(p)] if reader else []
            read = reader.session_usage(logs, parse_time(start), parse_time(parts[0])) if reader and logs else None
            if read:
                share = {k: int(read[k]) for k in USAGE_FIELDS}
            fields.update({k: str(v) for k, v in share.items()})
            if fields.get("cost"):
                fields["cost"] = f"{float(fields['cost']) - counted['cost']:.4f}"
            kept = [p for p in parts[3:] if "=" not in p or p.split("=", 1)[0] not in fields]
            line = "\t".join(parts[:3] + kept + [f"{k}={v}" for k, v in fields.items() if k != "share"] + [STAGE_SHARE])
            # the reported figures are the session's so far — what the next resumed stage began from
            counted.update({k: float(v) for k, v in _fields(parts).items() if k in counted})
            out.append(line)
            continue
        for k in USAGE_FIELDS:
            counted[k] += int(fields.get(k, 0) or 0)
        counted["cost"] += float(fields.get("cost") or 0)
        out.append(line)
    return out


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
    lines = sorted(stage_usage_lines(evidence_dir(runs, story_id), read_text(journal).splitlines()),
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
