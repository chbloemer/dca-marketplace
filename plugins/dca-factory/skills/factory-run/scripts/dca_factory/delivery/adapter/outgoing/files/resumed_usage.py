"""The usage a runner of 0.222–0.246 journaled for a resumed stage, corrected once by `factory.sh update`.

Such a runner resumed the builder's session for tidy (`resumed=<session>` on tidy's stage-start), and a tool that
reports usage for the whole session (`Tool.reports_session`) reported the builder's figures again under tidy. The update
writes the stage's own share as a usage line of its own that corrects the one written then (`corrects=<seq>`, at its
time, `share=stage`) — the journal is only ever appended to —, so no reader re-derives a figure from the streams. The
runner starts every stage in a session of its own now; this module is read by the migration alone."""

from __future__ import annotations

import glob
import os
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir, journals_under
from ..tools.agents import TOOL
from ..tools.streams import session_reader, session_usage_allowed, stream_session
from ....application.status.texts import parse_time
from ....domain.model.usage import USAGE_FIELDS
from .journal_files import append_event
from .usage_files import CORRECTS

#: The mark of a usage line whose figures are its stage's own share of a resumed session — written by a runner of
#: 0.247–0.253, and by the migration on the line that corrects one written before.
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

    A usage window is the stage's, not the session's: a stage that resumed a session (`resumed=<id>` on its
    stage-start) began where the earlier stages of that session ended. Where its tool reports the whole session
    (`reports_session`), its share is the session-log entries after its start where the log is on this machine, else
    the reported figures minus the shares counted for that session before; the cost is always the difference. A line
    already marked `share=stage` is the stage's own and only counted towards its session. A journal without `resumed=`
    is returned as it is."""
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


def correct_resumed_usage(journal: str) -> int:
    """Append to <journal> a correcting line (`corrects=<seq>`) for every usage line of a resumed stage that has none
    yet; the number written. The shares are taken over the lines as the runner wrote them — a correcting line is
    never read as one of them —, so a second run writes nothing."""
    lines = read_text(journal).splitlines()
    written = [line for line in lines if not (len(line.split("\t")) >= 3 and _fields(line.split("\t")).get(CORRECTS))]
    corrected = {(parts[0], parts[2], _fields(parts)[CORRECTS]) for parts in (line.split("\t") for line in lines)
                 if len(parts) >= 3 and parts[1] == "usage" and _fields(parts).get(CORRECTS)}
    count = 0
    for was, now in zip(written, stage_usage_lines(os.path.dirname(journal), written)):
        if was == now:
            continue
        parts = was.split("\t")
        seq = _fields(parts).get("seq", "")
        if not seq or (parts[0], parts[2], seq) in corrected:
            continue
        cells = [cell for cell in now.split("\t")[3:] if not cell.startswith("seq=")]
        append_event(journal, "usage", parts[2], *cells, f"{CORRECTS}={seq}", at=parts[0])
        count += 1
    return count


def migrate_resumed_usage(runs: str, say: typing.Callable[[str], None]) -> None:
    """Every story's journal with the usage of its resumed stages corrected in the journal itself, once."""
    stories = []
    for journal in journals_under(evidence_dir(runs)):
        if "\tresumed=" in read_text(journal) and correct_resumed_usage(journal):
            stories.append(os.path.basename(os.path.dirname(journal)))
    if stories:
        say(f"the usage of a resumed tidy is its own share in {len(stories)} "
            f"journal{'' if len(stories) == 1 else 's'} — a correcting line each, the builder no longer counted twice "
            f"({', '.join(stories)})")
