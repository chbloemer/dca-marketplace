"""What a story's run left in its journal and its evidence folder: the marks of its stages and gates, the current pass's stage files, the stages running."""

from __future__ import annotations

import hashlib
import os
import re
import socket
import subprocess
import typing
from datetime import datetime, timezone
from .hand_over_patterns import CRITERION
from .....sharedkernel.adapter.outgoing.markdown.front_matter import GateError
from ..pipeline.stage_rows import stage_windows, stage_files
from .story_layout import EPIC_FILE, epic_folder
from ....domain.model.stage import StoryKind
from ....domain.model.story_state import Judged, AcceptanceVerdict, HandOverText
from .....sharedkernel.adapter.outgoing.profile.profile_files import journal_in, evidence_dir
from .decision_record_files import acceptance_records, latest_verdict
from .journal_files import journal_events
from ..git.repository import git
from .....sharedkernel.adapter.outgoing.markdown.sections import section_of
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from ....application.status.texts import parse_time
from ....domain.model.journal_marks import (
    Digest, GateVerdict, HandOverNow, HandOverRead, JournalMarks, MarkKind, MarkName, Seq)
from .verdicts import digest_of, GONE, read_hand_overs, recorded_reads
from .story_layout import file_digest
from ....domain.model.stage import StageName
from ....application.shared.pipeline_workflow import workflow


OWNED_CHANGED = ".owned-changed"


def last_ended(runs: str, story_id: str, names: typing.Container[str]) -> typing.Optional[str]:
    """Which of the named windows ended last in the story's journal, or None."""
    journal = journal_in(evidence_dir(runs, story_id))
    last = None
    if os.path.isfile(journal):
        for line in read_text(journal).splitlines():
            parts = line.split("\t")
            if len(parts) >= 3 and parts[1] == "stage-end" and parts[2] in names:
                last = parts[2]
    return last


def window_open(runs: str, story_id: str, window: str) -> bool:
    """True while the journal's last mark for that exact window name is its start."""
    journal = journal_in(evidence_dir(runs, story_id))
    if not os.path.isfile(journal):
        return False
    last = None
    for line in read_text(journal).splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[1] in ("stage-start", "stage-end") and parts[2] == window:
            last = parts[1]
    return last == "stage-start"


def stage_open(runs: str, story_id: str, stage: str) -> bool:
    """True while the journal's last mark for the stage is its start: the stage is running (plan to tidy
    also while a shared builder, which marks itself `builder`, runs them; judge and document also while a
    shared verifier, `verifier`, runs them)."""
    journal = journal_in(evidence_dir(runs, story_id))
    if not os.path.isfile(journal):
        return False
    last = None
    for line in read_text(journal).splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[1] in ("stage-start", "stage-end") and (
                parts[2] == stage or parts[2] in stage_windows() and stage in stage_windows()[parts[2]]):
            last = parts[1]
    return last == "stage-start"


def verdict_in(text: str) -> str:
    for line in text.splitlines():
        if line.strip().lower().startswith("verdict:"):
            return line.split(":", 1)[1].strip().strip("`\"' ").lower()
    return ""


def judged_of(word: str) -> Judged:
    """What a judge's `verdict:` word means — none written is missing, a word that is none of the three unknown."""
    if not word:
        return Judged.MISSING
    return next((judged for judged in Judged if judged.value == word and judged not in (Judged.MISSING, Judged.UNKNOWN)),
                Judged.UNKNOWN)


def back_in(text: str) -> str:
    """Where a `changes-requested` verdict in <text> sends a story: the domain's rule (`Workflow.judged_back`)."""
    return workflow().judged_back(StoryKind.STORY, HandOverText(text)).value


#: What the plan gate leaves for the schedule: the digest of the story it let through, so a story edited
#: afterwards is planned again rather than built on a plan that describes something else. Protocol, not
#: state — a run folder without it is a story to plan. Delivered is written into the story itself
#: (`status: delivered`, `delivered:`), by the document or adopt gate alone.
STORY_DIGEST = ".story-digest"


def write_mark(runs: str, story_id: str, name: str, content: str) -> None:
    folder = evidence_dir(runs, story_id)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
        handle.write(content + "\n")


#: The reports of a gate that delivers.
DELIVERING_REPORT = re.compile(r"^gate-(document|adopt|integrate)\.\d+\.txt$")


def gate_passed_on_record(cwd: str, runs: str, story_id: str, story_path: typing.Optional[str] = None) -> str:
    """Whether a delivering gate's pass is on record for this story — the one rule the views and the migration read:
    the newest document, adopt or integrate report in the evidence folder ends `gate:pass story`, or the story's
    newest acceptance record is accepted (the document gate delivered on it). Returns the reason, or "" where none.
    It is a view of the run, not a truth: without `.dca-factory/` nothing is on record, and nothing that holds is
    lost (the proof that holds is the spec's test line per scenario)."""
    evidence = evidence_dir(runs, story_id)
    reports = sorted((name for name in (os.listdir(evidence) if os.path.isdir(evidence) else [])
                      if DELIVERING_REPORT.match(name)), key=lambda name: os.path.getmtime(os.path.join(evidence, name)))
    if reports:
        lines = read_text(os.path.join(evidence, reports[-1])).strip().splitlines()
        if lines and lines[-1].startswith("gate:pass story"):
            return f"{reports[-1]} passed"
    try:
        records = acceptance_records(cwd, story_id, story_path)
    except GateError:
        records = []
    if records and latest_verdict(records) is AcceptanceVerdict.ACCEPTED:
        return f"{records[-1][0]} accepted"
    return ""



ACCEPTED_TESTS = re.compile(r"\s+—\s+`[^`]*`$")


def accepted_criteria(body: str) -> typing.List[typing.Tuple[str, str]]:
    """The criteria an acceptance record listed, as (key, text) — the story as it was accepted."""
    found: typing.List[typing.Tuple[str, str]] = []
    for line in section_of(body, "question") or []:
        match = CRITERION.match(line.strip())
        if match:
            found.append((match.group(1), ACCEPTED_TESTS.sub("", match.group(2)).strip()))
    return found


def pass_marks(runs: str, story_id: str) -> typing.Dict[str, int]:
    """{name: seq} of what the journal says about the hand-overs: `wrote:<file>` (the last write), `pass:<gate>` (the
    last pass of that gate), `fail:<gate>` (the last refusal), `outdated:<file>` (marked an earlier pass's)."""
    marks: typing.Dict[str, int] = {}
    for event in journal_events(runs, story_id):
        kind, name, fields = event["kind"], event["name"], event["fields"]
        if kind == "wrote" and fields.get("sha") != "gone":
            marks[f"wrote:{name}"] = event["seq"]
        elif kind == "wrote":
            marks.pop(f"wrote:{name}", None)
        elif kind == "gate":
            # 3: every check passed and a person is asked — the file holds, though the gate has not passed yet
            marks[f"{'pass' if fields.get('exit') == '0' else 'held' if fields.get('exit') == '3' else 'fail'}:{name}"] \
                = event["seq"]
        elif kind == "outdated":
            marks[f"outdated:{name}"] = event["seq"]
    return marks


def round_ran(runs: str, story_id: str, sender: str, receiver: str) -> bool:
    """Whether the round <sender>'s hand-over asks for already ran: <receiver>'s gate passed after that hand-over, as it
    says so now, was written — the journal's entries alone, never where a window began or which file is older."""
    marks = pass_marks(runs, story_id)
    written = marks.get(f"wrote:{stage_files()[sender]}", 0)
    return written > 0 and marks.get(f"pass:{receiver}", 0) > written


def journal_marks(marks: typing.Mapping[str, int]) -> JournalMarks:
    """The `<kind>:<name>` marks as the domain reads them."""
    seqs = {}
    for key, seq in marks.items():
        kind, _, name = key.partition(":")
        seqs[(MarkKind(kind), MarkName(name))] = Seq(seq)
    return JournalMarks(seqs)


def written_at(marks: typing.Mapping[str, int], stage: str) -> typing.Optional[int]:
    """When the stage's file last held for the pass (`Workflow.written_at`)."""
    at = workflow().written_at(journal_marks(marks), StageName(stage))
    return None if at is None else at.value


def gate_passed_since(runs: str, story_id: str, gate: str, stage: str) -> bool:
    """Whether the gate passed after the stage's file was last written — the runner's or a stage's own run."""
    marks = pass_marks(runs, story_id)
    return os.path.isfile(os.path.join(runs, story_id, stage_files()[stage])) \
        and marks.get(f"pass:{gate}", 0) >= marks.get(f"wrote:{stage_files()[stage]}", 0) > 0


def current_stage_files(runs: str, story_id: str, order: typing.Iterable[str],
                        judging: typing.Optional[str] = None) -> typing.Dict[str, str]:
    """{stage: text} for the stage files of the story's current pass. A stage holds while a gate that read its file let
    the story on with every file up to it as it stands now (`Workflow.holding_by_verdicts`): a stage that ran again —
    a re-plan, a build after `changes-requested`, a test stage applying an answer — changed a file the later stages'
    gates read, and their files stay on disk as history, but they no longer say where the story stands. <judging> is
    the stage whose gate runs now."""
    folder = os.path.join(runs, story_id)
    order = list(order)
    present = {StageName(stage) for stage in order if os.path.isfile(os.path.join(folder, stage_files()[stage]))}
    events = journal_events(runs, story_id)
    holding = workflow().holding_by_verdicts([StageName(s) for s in order], hand_overs_now(folder, present, events),
                                             gate_verdicts(events), StageName(judging) if judging else None)
    return {stage.value: read_text(os.path.join(folder, stage_files()[stage.value])) for stage in holding}


def gate_verdicts(events: typing.Sequence[typing.Any]) -> typing.List[GateVerdict]:
    """The verdicts that let the story on — a pass, or every check passed and a person asked (exit 3) —, each with
    the hand-overs it recorded it read. A gate from before `read=` recorded at most its own hand-over: what else it
    read is the content the journal had seen of each when it ran. A hand-over marked an earlier pass's (`outdated`)
    is no longer judged by a verdict before the mark."""
    found: typing.List[typing.Tuple[str, int, typing.Dict[str, str]]] = []
    seen: typing.Dict[str, str] = {}
    outdated: typing.Dict[str, int] = {}
    for event in events:
        if event["kind"] == "wrote":
            seen[event["name"]] = str(event["fields"].get("sha", GONE))[:16]
        elif event["kind"] == "outdated":
            outdated[event["name"]] = event["seq"]
        elif event["kind"] == "gate" and event["fields"].get("exit") in ("0", "3"):
            reads = recorded_reads(event)
            if "read" not in event["fields"]:
                reads = {**{name: seen.get(name, GONE) for name in read_hand_overs(event["name"])}, **reads}
            found.append((event["name"], event["seq"], reads))
    return [GateVerdict(MarkName(stage), Seq(seq), tuple(HandOverRead(MarkName(name), Digest(digest))
                                                        for name, digest in reads.items() if seq > outdated.get(name, 0)))
            for stage, seq, reads in found]


def hand_overs_now(folder: str, present: typing.AbstractSet[StageName],
                   events: typing.Sequence[typing.Any]) -> typing.Dict[StageName, HandOverNow]:
    """{stage: its hand-over as it stands} — its digest, and the newest event that saw this content written; none
    where it was marked an earlier pass's (`outdated`) since."""
    found: typing.Dict[StageName, HandOverNow] = {}
    for stage in present:
        name = stage_files()[stage.value]
        path = os.path.join(folder, name)
        full = file_digest(path)
        seen = 0
        for event in events:
            if event["kind"] == "wrote" and event["name"] == name:
                seen = event["seq"] if event["fields"].get("sha") == full else 0
            elif event["kind"] == "outdated" and event["name"] == name:
                seen = 0
        found[stage] = HandOverNow(MarkName(name), Digest(digest_of(path)), Seq(seen))
    return found


def backlog_digest(story_path: typing.Optional[str]) -> str:
    """The story and its epic as the plan gate read them: a refusal holds until one of the two changes."""
    digest = hashlib.sha256()
    for path in (story_path, story_path and os.path.join(epic_folder(story_path), EPIC_FILE)):
        if path and os.path.isfile(path):
            with open(path, "rb") as handle:
                digest.update(handle.read())
    return digest.hexdigest()


def checkout_digest(story_path: typing.Optional[str], home: str) -> str:
    """The inputs a refusal of the main checkout was taken on: the story and its epic, the main line's commit and
    what the checkout holds uncommitted. A refusal holds until one of them changes (WP-243 #4)."""
    digest = hashlib.sha256(backlog_digest(story_path).encode())
    for args in (("rev-parse", "HEAD"), ("status", "--porcelain", "--untracked-files=all")):
        digest.update(git(home, *args)[1].encode("utf-8", "surrogateescape"))
    return digest.hexdigest()


def story_title(front: typing.Mapping[str, typing.Any], body: str) -> str:
    """The story's own name: `title:` in its front matter, else its first heading."""
    if str(front.get("title", "")).strip():
        return str(front["title"]).strip()
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""




#: What a stage name may look like for the runner: the cli prints the table as shell lines the runner evaluates,
#: so a name is checked to be a plain word before it is printed.
STAGE_WORD = re.compile(r"[a-z][a-z0-9_-]*")


def run_stories(runs: str) -> typing.List[str]:
    """Every story with a run folder or an evidence folder — a story's journal outlives its deleted run folder."""
    folders = (runs, evidence_dir(runs))
    return sorted({d for root in folders if os.path.isdir(root) for d in os.listdir(root)
                   if os.path.isdir(os.path.join(root, d))})


# Two workers on one checkout build on each other's unfinished code. The claim is a file created
# exclusively — of two workers asking at the same moment, one gets it — in the git directory, so it is
# per checkout (a worktree has its own), never committed and never an untracked file the commit check
# would call drift. A holder renews it before every stage; one that stops renewing is stale after
# FACTORY_STALE_AFTER seconds (default two hours) and may be taken over, which is said out loud.
def stale_after() -> int:
    try:
        return max(0, int(os.environ.get("FACTORY_STALE_AFTER", "7200")))
    except ValueError:
        return 7200


def step_open(runs: str, story_id: str, name: str) -> bool:
    """True while the journal's last mark for the runner's step <name> (integrate, merge, format) is its start. A
    delivery ends the integrate step with its own record, before its commit; the runner ends a step nothing ended."""
    marks = [e["kind"] for e in journal_events(runs, story_id)
             if e["kind"] in ("step-start", "step-end") and e["name"] == name]
    return bool(marks) and marks[-1] == "step-start"


def holder_alive(holder: typing.Optional[str]) -> typing.Optional[bool]:
    """Whether the process that holds a stage — a runner, `runner:<host>:<pid>` — still runs: True or False where it
    can be observed, on this host; None where it cannot (another host, a holder that is no process, none recorded) —
    only then may the age of a mark stand in for it, and whoever does says so."""
    parts = str(holder or "").split(":")
    if len(parts) != 3 or parts[0] != "runner" or not parts[2].isdigit():
        return None
    if parts[1] != (socket.gethostname() or "host"):
        return None
    pid = int(parts[2])
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":                          # a signal 0 would end the process there
        found = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)
        return str(pid) in found.stdout
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True                              # it runs, as another user's
    return True


class OpenMark(typing.NamedTuple):
    """A stage — or the runner's own step — the journal shows begun and not ended: the story, the stage, since when,
    and the process that holds it (`holder=` of its start, "" where none was recorded)."""

    story: str
    stage: str
    since: str
    holder: str


def running_stages(runs: str) -> typing.List[OpenMark]:
    """Every stage whose journal shows a start and no end yet — or, where no stage runs, the runner's own step
    (`step-start`/`step-end`: integrate, merge, format), which no stage's reader counts.

    The journal knows that a stage began and which process holds it (`holder=`): whether it is still alive is that
    process's fact (`holder_alive`), never the start's age. A stage that waits for the tool's usage limit (`limit`
    line, #161) reads as started at the reset it waits for."""
    found: typing.List[OpenMark] = []
    for story in run_stories(runs):
        journal = journal_in(evidence_dir(runs, story))
        if not os.path.isfile(journal):
            continue
        open_stage: typing.Optional[typing.Tuple[str, str, str]] = None
        steps: typing.List[typing.Tuple[str, str, str]] = []
        # By time, not by position: a union merge interleaves two branches' lines.
        for line in sorted(read_text(journal).splitlines(), key=lambda l: parse_time(l.split("\t")[0])
                           or datetime.min.replace(tzinfo=timezone.utc)):
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            holder = next((f[len("holder="):] for f in parts[3:] if f.startswith("holder=")), "")
            if parts[1] == "stage-start":
                open_stage = (parts[2], parts[0], holder)
            elif parts[1] == "stage-end" and open_stage and parts[2] == open_stage[0]:
                open_stage = None
            elif parts[1] == "limit" and open_stage and parts[2] == open_stage[0]:
                until = next((f[len("until="):] for f in parts[3:] if f.startswith("until=")), "")
                until_at = parse_time(until)
                if until_at and until_at > (parse_time(open_stage[1]) or until_at):
                    open_stage = (open_stage[0], until, open_stage[2])
            elif parts[1] == "step-start":
                steps.append((parts[2], parts[0], holder))
            elif parts[1] == "step-end":
                steps = [step for step in steps if step[0] != parts[2]]
        running = open_stage or (steps[-1] if steps else None)
        if running:
            found.append(OpenMark(story, *running))
    return found
