"""What the status reads, from the project's files and the factory's processes: the schedule, a story's journal,
its records, the running stages and the activity inside them, the epics, the worker, the claims of other factories —
raw, as they are written. What they mean for a person is the status read model's."""

from __future__ import annotations

import datetime
import glob
import json
import os
import re
import typing

from ..pipeline.stage_rows import all_stages, stage_course, stage_windows, stage_order
from .change_sets import read_view
from .findings_files import classed_rows, finding_records, findings_path, FINDINGS_FILE
from .skill_rules import skill_rules
from .story_layout import delivered_on, find_story, story_kind, StoryIndex
from .....sharedkernel.adapter.outgoing.profile.profile_files import journal_in, evidence_dir, read_profile, resolve_profile, shown
from .decision_record_files import decision_files, records_of
from ....application.shared.decision_record_repository import DecisionFile
from ....application.profile.profile_rules import perspectives_of
from ..tools.agents import TOOLS
from ..tools.streams import follow_lines, READERS, session_reader, session_usage_allowed, stream_parts, WINDOWS
from .....sharedkernel.adapter.outgoing.markdown.front_matter import MarkdownError, read_front_matter, read_text
from .....sharedkernel.adapter.outgoing.platform.files import open_raw, read_utf8
from ..claims.remote_claims import cached_claims
from ..claims.checkout_claim import claim_path, listener_line, read_claim
from ..git.checkout import Checkouts
from .usage_files import current_usage_lines, resolve_window
from .run_marks import running_stages, story_title
from .journal_files import flaky_tests
from ....application.status.texts import parse_time
from ....domain.model.usage import USAGE_FIELDS
from ..process.factory_process import ended, worker
from .epic_files import epic_files
from .story_files import names_story
from ....domain.model.correction import REASON_CODES
from ....domain.model.story import Assumption
from .....sharedkernel.adapter.outgoing.markdown.sections import section_of
from .signals import latest_signal
from .journal_files import journal_events
from .delivery_files import CODE_FILE, TEST_DIR, TEST_FILE
from ....application.shared.front import is_acceptance
from ....application.shared.status_facts import StatusFacts
from ....domain.model.decision_record import DecisionState

GateError = MarkdownError

Facts = typing.Dict[str, typing.Any]
#: Records as the contract reads them: one tuple per record.
Records = typing.List[DecisionFile]

def duplicate_pipeline_note(cwd: str) -> typing.Optional[str]:
    """A session sees the person's plugins as well as the project's skills. With the dca-factory plugin
    enabled and a project copy installed, a stage run in the session may pick either copy — the
    runner's stage processes see only the project, a session does not."""
    if not os.path.isfile(os.path.join(cwd, ".claude", "skills", "factory-run", "SKILL.md")):
        return None
    home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    for settings in (os.path.join(home, "settings.json"), os.path.join(cwd, ".claude", "settings.json"),
                     os.path.join(cwd, ".claude", "settings.local.json")):
        try:
            enabled = (json.loads(read_utf8(settings)) or {}).get("enabledPlugins") or {}
        except (OSError, ValueError):
            continue
        if any(str(key).startswith("dca-factory@") and value for key, value in enabled.items()):
            return ("note: the dca-factory plugin is enabled and the project has its own copy — a stage run in a "
                    "session may pick the plugin's skills; the runner's stages see only the project's")
    return None


def activity_logs(cwd: str, owner: str, since: typing.Optional[datetime.datetime]) -> typing.List[str]:
    """The session logs a running stage writes into while it works: the worker's own session and its
    subagents where the claim names a session, else the tool's logs for this project directory that
    changed since the stage started (a runner's stage process has a session of its own)."""
    kind, _, session_id = (owner or "").partition(":")
    reader = session_reader(kind)
    if reader:
        return reader.session_logs(session_id)
    return [path for reader in READERS.values() for path in reader.project_logs(cwd, since)]


def last_tool_call(path: str) -> str:
    """`Name: first words of its input` of the newest tool call in a Claude or Codex session log."""
    try:
        with open_raw(path) as handle:
            handle.seek(max(0, os.path.getsize(path) - 262144))
            lines = handle.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        content = (entry.get("message") or {}).get("content") if isinstance(entry.get("message"), dict) else None
        for block in reversed(content if isinstance(content, list) else []):
            if isinstance(block, dict) and block.get("type") == "tool_use":
                given = block.get("input") or {}
                detail = next((str(given[k]) for k in ("command", "description", "skill", "file_path", "pattern")
                               if isinstance(given, dict) and given.get(k)), "")
                detail = " ".join(detail.split())
                return f"{block.get('name')}" + (f": {detail[:70]}" + ("…" if len(detail) > 70 else "") if detail else "")
        payload = entry.get("payload") if isinstance(entry.get("payload"), dict) else {}
        if payload.get("type") in ("function_call", "local_shell_call"):
            return str(payload.get("name") or payload.get("type"))
    return ""


def activity_line(cwd: str, owner: str, started: str, now: datetime.datetime,
                  output: typing.Optional[str] = None) -> str:
    """The sign of life inside a stage: a stage writes to the journal only at its start and its end,
    while its session log grows with every tool call — and a runner's stage process its output (<output>, what
    `follow` shows), read where no session log is. Session logs only where they may be read."""
    if output and os.path.isfile(output) and os.path.getmtime(output) >= (parse_time(started) or now).timestamp():
        age = int(now.timestamp() - os.path.getmtime(output))
        lines, _ended = follow_lines(read_text(output))
        last = next((line.strip() for line in reversed(lines) if line.strip()), "")
        return f"activity: {age_text(age)}" + (f" — {last}" if last else "")
    if not session_usage_allowed(cwd):
        return "activity: not read — session logs are switched off (sessionUsage)"
    logs = [path for path in activity_logs(cwd, owner, parse_time(started)) if os.path.isfile(path)]
    if not logs:
        return "activity: unknown — no session log of this stage found on this machine"
    newest = max(logs, key=os.path.getmtime)
    call = last_tool_call(newest)
    return f"activity: {age_text(int(now.timestamp() - os.path.getmtime(newest)))}" \
        + (f" — last tool call {call}" if call else "")


def age_text(seconds: int) -> str:
    """`40 s ago`, `3 min ago` — how long since a sign of life."""
    return f"{seconds} s ago" if seconds < 120 else f"{seconds // 60} min ago"


def journal_timeline(runs: str, story_id: str) -> typing.List[typing.Tuple[datetime.datetime, str, str, Facts]]:
    """[(time, kind, stage, fields)] of a story's journal, by time — a union merge interleaves lines."""
    journal = journal_in(evidence_dir(runs, story_id))
    if not os.path.isfile(journal):
        return []
    events: typing.List[typing.Tuple[datetime.datetime, str, str, Facts]] = []
    # A union merge can hold one window twice — read on one branch, still pending on the other: the read
    # one first, so the pending one is the duplicate that is skipped.
    for line in sorted(current_usage_lines(read_text(journal).splitlines()),
                       key=lambda l: ("log=" in l or "session=" in l)):
        parts = line.split("\t")
        moment = parse_time(parts[0]) if len(parts) >= 3 else None
        if moment is None:
            continue
        fields = dict(p.split("=", 1) for p in parts[3:] if "=" in p)
        if "unknown" in parts[3:]:
            fields["unknown"] = "1"
        events.append((moment, parts[1], parts[2], fields))
    return sorted(events, key=lambda e: e[0])


def usage_tokens(fields: Facts, resolve: bool = True) -> typing.Optional[typing.Tuple[int, Facts, str, typing.Optional[float]]]:
    """(tokens, new tokens, model) of one usage line, or None where nothing was measured."""
    if fields.get("unknown"):
        return None
    if "window" in fields and ("log" in fields or "session" in fields) and "input" not in fields:
        read = resolve_window(fields) if resolve else None
        if read is None:
            return None
        fields = dict(fields, **{k: str(v) for k, v in read.items()})
    counts = {k: int(fields.get(k, 0) or 0) for k in USAGE_FIELDS}
    return (sum(counts.values()), counts, fields.get("model", ""),
            float(fields["cost"]) if fields.get("cost") else None)


def story_facts(cwd: str, runs: str, story_id: str, front: typing.Optional[Facts] = None) -> Facts:
    """What a story's journal says: when it started and ended, how long its stages took, its passes
    (a pass begins at every plan start), and its tokens — per stage and per pass. When it was delivered
    is the story's own line, `delivered:`, not the journal's."""
    events = journal_timeline(runs, story_id)
    stages: Facts = {}
    passes: typing.List[Facts] = []
    open_starts: typing.Dict[str, datetime.datetime] = {}
    counted: typing.Set[typing.Tuple[str, str]] = set()
    for moment, kind, stage, fields in events:
        if kind == "usage" and fields.get("window"):
            if (stage, fields["window"]) in counted:
                continue
            counted.add((stage, fields["window"]))
        if kind == "stage-start":
            if stage == stage_order()[0] or not passes:
                passes.append(dict(start=moment, end=None, seconds=0, tokens=0, measured=0, runs=0, stages=set()))
            passes[-1]["stages"].add(stage)
            open_starts[stage] = moment
            entry = stages.setdefault(stage, dict(runs=0, seconds=0, tokens=0, measured=0, models=set(), **{k: 0 for k in USAGE_FIELDS},
                                                  cost=0.0, priced=0, requested=set(), not_applied=0))
            entry["runs"] += 1
            passes[-1]["runs"] += 1
            if fields.get("tool"):
                entry.setdefault("tools", set()).add(fields["tool"])
            if fields.get("effort") and not str(fields["effort"]).startswith("no"):
                entry.setdefault("efforts", set()).add(fields["effort"])
            if fields.get("model_requested"):
                entry["requested"].add(fields["model_requested"])
            if str(fields.get("model_applied", "")).startswith("no"):
                entry["not_applied"] += 1
        elif kind == "window-start":
            open_starts[stage] = moment
            stages.setdefault(stage, dict(runs=0, seconds=0, tokens=0, measured=0, models=set(), **{k: 0 for k in USAGE_FIELDS},
                                          cost=0.0, priced=0, requested=set(), not_applied=0))["runs"] += 1
        elif kind == "window-end" and stage in open_starts:
            stages[stage]["seconds"] += (moment - open_starts.pop(stage)).total_seconds()
        elif kind == "stage-end" and stage in open_starts:
            took = (moment - open_starts.pop(stage)).total_seconds()
            stages.setdefault(stage, dict(runs=0, seconds=0, tokens=0, measured=0, models=set(), **{k: 0 for k in USAGE_FIELDS}, cost=0.0,
                                          priced=0, requested=set(), not_applied=0))["seconds"] += took
            if passes:
                passes[-1]["seconds"] += took
                passes[-1]["end"] = moment
        elif kind == "usage":
            read = usage_tokens(fields)
            entry = stages.setdefault(stage, dict(runs=0, seconds=0, tokens=0, measured=0, models=set(), **{k: 0 for k in USAGE_FIELDS},
                                                  cost=0.0, priced=0, requested=set(), not_applied=0))
            if read is None:
                continue
            tokens, counts, model, cost = read
            entry["tokens"] += tokens
            for k in USAGE_FIELDS:
                entry[k] = entry.get(k, 0) + counts[k]
            entry["measured"] += 1
            if model and model != "unknown":
                entry["models"].update(model.split(","))
            if cost is not None:
                entry["cost"] += cost
                entry["priced"] += 1
            if passes and stage not in WINDOWS:
                passes[-1]["tokens"] += tokens
                passes[-1]["measured"] += 1
    started = events[0][0] if events else None
    tokens = sum(e["tokens"] for e in stages.values())
    invocations = sum(e["runs"] for e in stages.values())
    measured = sum(e["measured"] for e in stages.values())
    return dict(started=started, delivered=parse_time(delivered_on(front or {})), stages=stages,
                passes=passes, tokens=tokens, runs=invocations, measured=measured,
                seconds=sum(e["seconds"] for e in stages.values()),
                cost=sum(e["cost"] for e in stages.values()), priced=sum(e["priced"] for e in stages.values()))


def story_records(cwd: str, story_id: str, story_path: typing.Optional[str] = None) -> Records:
    try:
        return records_of(story_id, story_path)
    except GateError:
        return []


def story_round(runs: str, story_id: str) -> int:
    """The round a story is in: 1, then one more for every gate refusal the runner counted (`.rounds`)."""
    path = os.path.join(evidence_dir(runs, story_id), ".rounds")
    text = read_text(path).strip() if os.path.isfile(path) else ""
    return (int(text) if text.isdigit() else 0) + 1


def window_part_now(runs: str, story_id: str, window: str) -> str:
    """The stage a running shared window is in, from its newest stream — '' when it has not loaded one."""
    outs = sorted(glob.glob(os.path.join(evidence_dir(runs, story_id), f"{window}.*.out")))
    if not outs:
        return ""
    parts, _cost = stream_parts(max(outs, key=os.path.getmtime))
    return parts[-1]["stage"] if parts else ""


def follow_newest(runs: str, story: typing.Optional[str] = None,
                  process: typing.Optional[str] = None) -> typing.Optional[typing.Tuple[str, str, str]]:
    """(story, stage, path) of the newest stage output, of one story or of every story — None if none."""
    pattern = os.path.join(evidence_dir(runs, story or "*"), f"{process}.*.out" if process else "*.out")
    outs = [p for p in glob.glob(pattern) if os.path.isfile(p)]
    if not outs:
        return None
    path = max(outs, key=lambda p: (os.path.getmtime(p), p))
    return (os.path.basename(os.path.dirname(path)),
            os.path.basename(path).split(".")[0], path)


def dangling_skill_links(cwd: str) -> typing.List[str]:
    """The entries of the tools' skill directories that are links to nothing, as relative paths."""
    found: typing.List[str] = []
    for folder in [tool.skills for tool in TOOLS]:
        path = os.path.join(cwd, folder)
        if os.path.islink(path) and not os.path.exists(path):
            found.append(folder)
            continue
        if not os.path.isdir(path):
            continue
        for name in sorted(os.listdir(path)):
            entry = os.path.join(path, name)
            if os.path.islink(entry) and not os.path.exists(entry):
                found.append(f"{folder}/{name}")
    return found


class StatusFactFiles(StatusFacts):
    """The status's facts, read from the project <cwd> with its epics and run folder as the profile places them;
    the schedule is the schedule's read model, which the composition root hands in."""

    def __init__(self, cwd: str, epics: str, runs: str, schedule: typing.Callable[[], Facts],
                 checkouts: Checkouts) -> None:
        self._cwd, self._epics, self._runs, self._schedule = cwd, epics, runs, schedule
        self._checkouts = checkouts
        self._index: typing.Optional[StoryIndex] = None

    def index(self) -> StoryIndex:
        """The stories by id, listed once for this status — every lookup it makes goes through it."""
        if self._index is None:
            self._index = StoryIndex(self._epics)
        return self._index

    def now(self) -> datetime.datetime:
        return datetime.datetime.now(datetime.timezone.utc)

    def project_name(self) -> str:
        return os.path.basename(os.path.abspath(self._cwd))

    def profile(self) -> typing.Dict[str, str]:
        return read_profile(resolve_profile(None, self._cwd))

    def schedule(self) -> Facts:
        return self._schedule()

    def story_facts(self, story_id: str, front: typing.Optional[Facts]) -> Facts:
        return story_facts(self._cwd, self._runs, story_id, front)

    def story_records(self, story_id: str, path: typing.Optional[str]) -> Records:
        return story_records(self._cwd, story_id, path)

    def decision_files(self) -> Records:
        return list(decision_files(self._cwd))

    def has_journal(self, story_id: str) -> bool:
        return os.path.isfile(journal_in(evidence_dir(self._runs, story_id)))

    def flaky_tests(self, story_id: str) -> typing.List[str]:
        return list(flaky_tests(self._runs, story_id))

    def story_signals(self, story_id: str, path: typing.Optional[str], records: Records, body: str) -> Facts:
        return story_signals(self._runs, story_id, path, records, body)

    def running_stages(self) -> typing.List[typing.Tuple[str, str, str]]:
        return [(mark.story, mark.stage, mark.since) for mark in running_stages(self._runs)]

    def shared_windows(self) -> typing.Mapping[str, typing.Tuple[str, ...]]:
        return stage_windows()

    def stage_course(self, kind: str) -> typing.Tuple[str, ...]:
        return stage_course(kind)

    def window_part(self, story_id: str, window: str) -> str:
        return window_part_now(self._runs, story_id, window)

    def story_round(self, story_id: str) -> int:
        return story_round(self._runs, story_id)

    def claim(self) -> typing.Optional[Facts]:
        return read_claim(claim_path(self._cwd, self._checkouts))

    def activity(self, owner: str, started: str, now: datetime.datetime, story_id: str) -> str:
        output = (follow_newest(self._runs, story_id) or (None, None, None))[2]
        return activity_line(self._cwd, owner, started, now, output)

    def epic_files(self) -> typing.List[Facts]:
        return epic_files(self._epics)

    def story_kind(self, path: str) -> str:
        try:
            return story_kind(read_front_matter(path)[0])
        except GateError:
            return "story"

    def epic_text(self, story_path: str) -> str:
        epic_md = os.path.join(os.path.dirname(os.path.dirname(story_path)), "epic.md")
        return read_text(epic_md) if os.path.isfile(epic_md) else ""

    def worker(self) -> typing.Optional[Facts]:
        return worker(self._cwd)

    def ended(self) -> typing.Optional[Facts]:
        return ended(self._cwd)

    def listener(self) -> typing.Optional[str]:
        return listener_line(self._cwd, self._checkouts)

    def dangling_skill_links(self) -> typing.List[str]:
        return dangling_skill_links(self._cwd)

    def duplicate_pipeline_note(self) -> typing.Optional[str]:
        return duplicate_pipeline_note(self._cwd)

    def findings_name(self) -> str:
        return FINDINGS_FILE

    def finding_records(self) -> typing.List[Facts]:
        return finding_records(self._epics)

    def perspectives(self, profile: typing.Dict[str, str]) -> typing.List[typing.Tuple[str, str]]:
        return perspectives_of(profile, set(skill_rules(self._cwd)))

    def foreign_claims(self) -> typing.List[Facts]:
        return foreign_claim_facts(self._epics, self._runs, self.index())

    def shown(self, path: str) -> str:
        return shown(path)

    def names_story(self, word: str) -> bool:
        return names_story(word, self.index())


def foreign_claim_facts(epics: str, runs: str, index: typing.Optional[StoryIndex] = None) -> typing.List[Facts]:
    """The claims other factories hold, as the last fetch saw them (no fetch here — a session's start and the cockpit
    stay quick and offline), each with this checkout's story under its id: `here`, its `own_epic` and `own_title`."""
    found = []
    for story, c in sorted(cached_claims(runs).items()):
        if c["own"]:
            continue
        entry = dict(c, story=story, here=False, own_epic="", own_title="")
        try:
            path = find_story(epics, story, index)
        except GateError:
            found.append(entry)
            continue
        front, body = read_front_matter(path)
        entry.update(here=True, own_epic=str(front.get("epic") or os.path.basename(os.path.dirname(os.path.dirname(path)))).strip(),
                     own_title=story_title(front, body) or story)
        found.append(entry)
    return found


CORRECTION_CODE = re.compile(r"^\s*correction:\s*([a-z-]+)\s*:", re.I)


def correction_code(answer: typing.Any) -> typing.Optional[str]:
    """The reason code of an acceptance correction's answer, `uncoded` for one that names none (or none known), None
    for an answer that is no correction."""
    text = str(answer or "").strip()
    if not text.lower().startswith("correction:"):
        return None
    match = CORRECTION_CODE.match(text)
    return match.group(1).lower() if match and match.group(1).lower() in REASON_CODES else "uncoded"


def story_signals(runs: str, story_id: str, story_path: typing.Optional[str], records: typing.Sequence[typing.Any],
                  body: str) -> Facts:
    """WP-148 B/C: the raw facts of one story the bench aggregates — questions the stages asked and how many a person
    answered, the story's assumptions open and answered, what the plan left open, each named rule's verdict at the
    test gate, the judge's confirmed findings by perspective and domain code, the acceptance corrections by reason
    code. Counted, never rated. What a gate decided is read from the journal alone (WP-150): a fact no gate recorded
    is None — "not recorded", never 0. `tested`: whether a gate of a stage that runs a story's tests red ever ran —
    a story without one (a task, an adopted story) has no rules to measure (WP-176)."""
    questions = [(r.front, r.state) for r in records if not is_acceptance(r.front)]
    lines = [l.strip()[1:].strip().lower() for l in section_of(body, "assumptions") or [] if l.strip().startswith(("-", "*"))]
    events = journal_events(runs, story_id)
    plan = latest_signal(events, "plan")
    rules_group = latest_signal(events, "rules", "rule")
    rules: typing.Dict[str, int] = {}
    for _sel, fields in rules_group[1] if rules_group else []:
        verdict = fields.get("verdict", "unchecked")
        rules[verdict] = rules.get(verdict, 0) + len([n for n in fields.get("rules", "").split(",") if n])
    judge = latest_signal(events, "judge", "finding")
    findings: typing.Dict[str, int] = {}
    domain: typing.Dict[str, int] = {}
    for perspective, fields in judge[1] if judge else []:
        findings[perspective] = findings.get(perspective, 0) + 1
        if fields.get("code"):
            domain[fields["code"]] = domain.get(fields["code"], 0) + 1
    # the classes as the story's findings.md keeps them — the judge's from delivery, a request's once (WP-223):
    # the one place every reader takes them from
    classes = story_classes(story_path) if story_path else {}
    verdicts = [e for e in events if e["kind"] == "signal" and e["name"] == "judge" and e["fields"].get("weighed")]
    outcomes: typing.Dict[str, int] = {}
    outcome_by: typing.Dict[str, typing.Dict[str, int]] = {}
    for event in events:
        if event["kind"] == "outcome" and event["fields"].get("outcome"):
            outcome = event["fields"]["outcome"]
            outcomes[outcome] = outcomes.get(outcome, 0) + 1
            per = outcome_by.setdefault(event["name"], {})
            per[outcome] = per.get(outcome, 0) + 1
    corrections: typing.Dict[str, int] = {}
    for record in records:
        code = correction_code(record.answer.get("answer")) \
            if is_acceptance(record.front) and DecisionState(record.state).answered else None
        if code:
            corrections[code] = corrections.get(code, 0) + 1
    red = {s.name for s in all_stages() if s.red}
    tested = any(e["kind"] == "gate" and e["name"] in red for e in events)
    return dict(tested=tested, asked=len(questions), answered=sum(1 for _f, st in questions if DecisionState(st).answered),
                assumptions_open=sum(1 for l in lines if l.startswith("open:")),
                assumptions_answered=sum(1 for l in lines if l.startswith("answered:")
                                         and not Assumption(l).marks_process),
                plan_open=int(plan[0].get("open", 0)) if plan else None,
                rules=rules if rules_group else None,
                findings=findings if judge else None, domain=domain if judge else None,
                corrections=corrections,
                fresh=sum(1 for e in events if e["kind"] == "fresh"),
                repeated=sum(1 for e in events if e["kind"] == "stop" and e["fields"].get("rule") == "RUN-ROUNDS-4"),
                contradictions=sum(1 for e in events if e["kind"] == "contradiction"),
                acceptance=acceptance_figures(records), production=changed_production(runs, story_id),
                mutation=mutation_of(events),
                judged=len(verdicts) or None,
                first_pass=(verdicts[0]["fields"]["weighed"] == "pass") if verdicts else None,
                judge_rounds=sum(1 for e in verdicts if e["fields"]["weighed"] == "changes-requested") if verdicts else None,
                outcomes=outcomes, outcome_by=outcome_by, classes=classes or None)


def story_classes(story_path: str) -> typing.Dict[str, int]:
    """{target/type: rows} of the findings.md rows with a class of the story at <story_path> — none where it has none."""
    found: typing.Dict[str, int] = {}
    for _row, kind in classed_rows(findings_path(story_path)):
        name = f"{kind.target.value}/{kind.type.value}"
        found[name] = found.get(name, 0) + 1
    return found


def mutation_of(events: typing.Sequence[typing.Any]) -> typing.Optional[str]:
    """WP-190 A: the last mutation measure the runner journaled — the score as written, `skipped` where it was
    skipped, `no score` where the tool stated none; None where none ran."""
    found = [e for e in events if e["kind"] == "mutation"]
    if not found:
        return None
    fields = found[-1]["fields"]
    return fields.get("score") or ("skipped" if fields.get("skipped") else "no score")


def acceptance_figures(records: typing.Sequence[typing.Any]) -> typing.Optional[typing.Dict[str, typing.Any]]:
    """WP-190 D: how a story's acceptances went — the seconds from asking to the answer, summed over its answered
    acceptances (None while none is answered), the last outcome (`accepted`, `correction`, or `open` while one waits)
    and how many were corrections. None for a story nobody was asked to accept."""
    asked = [(r.front, r.state, r.answer) for r in records if is_acceptance(r.front)]
    if not asked:
        return None
    waited, corrections, outcome = None, 0, "open"
    for front, state, answer in asked:
        if not DecisionState(state).answered:
            outcome = "open"
            continue
        start, end = parse_time(front.get("asked")), parse_time(answer.get("at"))
        if start and end and end >= start:
            waited = (waited or 0) + int((end - start).total_seconds())
        if correction_code(answer.get("answer")) is not None:
            corrections += 1
            outcome = "correction"
        else:
            outcome = "accepted"
    return dict(waited=waited, outcome=outcome, corrections=corrections)


def changed_production(runs: str, story_id: str) -> typing.List[str]:
    """The production files the story changed — its story-level record, tests and the pipeline's own files left out:
    what another story's change of the same files within a while counts as rework."""
    change = read_view(os.path.join(evidence_dir(runs, story_id), "changed.txt"))
    found = []
    for rel in (p.value for p in (change.places() if change is not None else ())):
        segments = rel.split("/")
        if rel and CODE_FILE.search(segments[-1]) and not TEST_FILE.search(segments[-1]) \
                and not any(TEST_DIR.search(segment) for segment in segments[:-1]):
            found.append(rel)
    return found
