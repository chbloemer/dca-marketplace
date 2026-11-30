# Several stories

Part of the `factory-run` skill: what its *Several stories* section points to — the schedule, one story with
unfinished code per checkout, the runner's worktrees and loop, where a story starts, what a running stage does,
and what a story cost.

One story per run; several stories are a loop over it, never two builders working in parallel on one
code base. What comes next is read off the files, like everything else:

```
python3 .agents/factory/factory-cli.py --schedule
```

prints each story with its state — `delivered` (its document gate passed), `waiting` (an open decision record), `resumable`
(answered, with the stage that applies the answer), `in-progress` (with the stage it continues from: a refused
gate's stage, else the first missing file), `ready`, `stopped` (three rounds, a story conflict, a
refused plan gate, a `## needs-human` without a record), `blocked` (a dependency not delivered,
unknown or on a cycle, or an epic its epic depends on not delivered), `unreleased`/`superseded` — and ends with
`next: <story> <stage>` or `next: none — <why>`. Order: `depends_on`, ties by the epic's place (its own
`depends_on:`, then its id), then by id.

**One story with unfinished code in this checkout at a time.** In a session the stages run here: a story
that got past its plan stage (it has `tests.md`) and is not delivered holds the checkout — it is next if it
can run, and while it waits or is stopped no other story starts, because the next one would build on its
tests and code. A story that stopped with a question at its plan stage wrote no code, so independent
stories run past it.

**The runner gives every story a worktree of its own** (`.dca-factory/worktrees/<story>/`, branch
`story/<id>`): its code waits there, so a story waiting for an answer or an acceptance holds nothing and the
next one starts. The worktree links what is state to this checkout — the stories with their decisions, the
run folder, the pipeline, the skills — and `FACTORY_HOME` names this checkout to the gate and the cli, so
both read every place from here. A story is delivered when it is integrated: the integrate step merges the
main line into its branch (the integrate stage where git stops on a conflict, the profile's
`formatFix:` over its resolution), squashes it to one commit, runs the integrate gate on that tree — the tidy gate's checks once more, no conflict marker left —
and fast-forwards this checkout's branch — merging again where the main line moved meanwhile — and commits what
the delivery wrote (the story's folder, the merged spec) on it; then its worktree and branch go. While the runner
works such a step itself it journals it (`step-start`), so the status shows the story running, not waiting for one. `--parallel <n>` runs up to `<n>`
stories at once. A story the runner started in its worktree is not taken up in a session: run it with
`factory.sh run --story <id>`.

The runner — the person's, in a shell — does the same loop: `factory.sh run [--tool <t>]` without `--story` runs the next story from the stage the
schedule names, asks again, and ends when nothing can run. A story that stops for a decision does
not end it (`run` exits 3 there); any other stop does, because retrying a failure spends a run on
the same refusal — unless `--keep-going` is given: then the stopped story is set aside for the rest of the
run (the schedule reads it as `stopped`, so what depends on it is `blocked`), the run goes on with what can
start, and it ends when nothing more can, with the first stop's exit code and the skipped stories named. A
stop that concerns the whole run still ends it — the checkout taken over, `--max-stages` reached, the stop
file. `--watch` keeps it waiting while a story waits on a human: it re-reads the
schedule every `--interval` seconds (default 60, 1–3600), invokes no agent while nothing changed,
and resumes the answered story at the stage that applies the answer. `--max-stages <n>` caps the agent
invocations of the run (exit 4, the work so far stays); `.dca-factory/stop` ends it before the
next story.

`factory.sh run --story <id>` without `--from` starts where that story's files say, as the schedule
would: `python3 .agents/factory/factory-cli.py --story <id> --start` prints its `state:`, `start:` and
`detail:`. A delivered story runs nothing; one that waits, is blocked by a dependency or another
story's unfinished code, or stopped, runs nothing and says why — `--from <stage>` is the person's way
to run it anyway, and starts a new count of rounds. An accepted story starts at the document gate
and is delivered without a stage invocation. Resumed at a gated stage whose file exists, the runner
lets the gate decide first on today's tree: a file that holds costs no invocation, and a stage that
does run reads a report of now.

**Stopping and starting again.** A run stopped by a signal — TERM to the runner, Ctrl-C — closes the stage
window it is in before it ends: its end is journaled, the story and the answers are compared once more, and
`.owned-digest` goes, so the person may change the story before the next run (the plan gate then reads it as
changed after its plan, and the story runs again from plan). `--from <stage>` closes a window a killed run
left open the same way. A story the runner resumes in its worktree — after an answer, after a restart — is
moved onto the main line as it is now before its next stage: fast-forwarded where nothing of its own is in
the way, else merged the way the integrate step merges (one commit on top of the main line), with the
the integrate stage agent where git stops on a conflict. A story that gained a `depends_on` while it waited
is `blocked` until that dependency is delivered. A stage file a shared process left as it was still holds
for this pass when that stage ran in the process; one the process did not run is never marked after it.

**What a running stage does.** The runner keeps each stage's tool output as the tool writes it, one event
per line, in `.dca-factory/evidence/<story>/<stage>.<time>.out`. When the person asks what a stage is
doing, run `bash .agents/factory/factory.sh follow --once` (or `--story <id>`) and show its lines — what
the stage reads, edits and runs, its answers, its turns and cost at the end; `follow` without `--once`
keeps printing for a person at a terminal; `--process builder` (or `verifier`, `review-ddd`, …) one process,
`--all` every process of a story — also of a delivered one. It starts nothing.

**Inside a shared process.** `factory.sh status --story <id>` shows a shared builder's or verifier's
stages beneath it, split where it loaded each stage's skill: time and tokens from its stream, output and
cost marked `≈` because the process reports them once; `status` names the stage a running builder is in.

**What a story cost.** The runner asks Claude Code and Codex for their machine-readable output and
records each invocation's tokens — input, cache read, cache write, output, and Claude's cost — as a
`usage` line in the story's journal. `python3 .agents/factory/factory-cli.py --usage [--story <id>]`
sums them per story and stage, repeat rounds included; the schedule shows each story's total.
`--story-budget <tokens>` (on `run`, with or without `--story`) stops dispatch once a story has used that many,
counted from the journal, so a restart or a second session continues the same count; the stage
that crosses the line still finishes, because usage is known only after it ran. A tool that reports
nothing — OpenCode today, a custom `FACTORY_TOOL_CMD` without `FACTORY_USAGE_FORMAT` — is shown as
invocations without a report, never as zero. An in-session run is measured through the stage marks
(the skill's *Execution tier*); a session log carries tokens but no price, so its cost reads `—`, not 0.
Its numbers are copied into the journal by the mark that ends the window, at that moment — the response
running the mark itself as far as the tool has logged it —, and a window still pointing at a log when the
story is recorded at its delivery is copied then; no other command settles a window.
An old session log can be read whole: `factory-cli.py --usage-from claude-session|codex-session <log>`. The watch lives as long as its process: a closed session or terminal ends it, and a
file wakes nobody. In-session, do the same loop yourself — ask the schedule, run the story it
names, ask again — and stop instead of waiting.

## Without a story — work the backlog, in a session

`/factory-run` with no story named works the backlog instead of one story:

1. Run `python3 .agents/factory/factory-cli.py --listening` — the sign of life a second session sees
   in `/factory-status` while this one waits — then `python3 .agents/factory/story-gate.py
   --schedule`. Its last line is `next: <story> <stage>` or `next: none — <why>`.
2. For `next: <story> <stage>`: deliver that story from that stage, exactly as a named story —
   the gates, the stage marks, the escalations. When it is delivered or stops for a decision, go
   back to 1. Never pick a story yourself; the schedule orders by dependencies and keeps one story
   with unfinished code at a time.
3. For `next: none`: say why in one or two lines — which decision waits (and that it is answered
   through `/factory-decisions`), which story is stopped or running elsewhere, or that the backlog is
   done — give the checkout back (`python3 .agents/factory/factory-cli.py --release`) and end the
   turn. Do not wait inside the turn and do not poll: files do not change while you wait.

**One worker per checkout.** `--stage-start` takes the checkout for this session and exits 3 when
another worker holds it — a second session, or a runner. Then stop, say who holds it (the gate prints
it; `/factory-status` too), and end the turn; never work around it. A runner's claim
(`runner:<host>:<pid>`) holds while that process runs on this host, however long ago its last sign of life — and is
taken over at once when it no longer runs. Only a holder this host cannot observe (a session, another host) that
shows no sign of life for two hours (`FACTORY_STALE_AFTER`) is taken as stopped by its age, and that is said.

**Listening on the backlog.** A session that should pick up new stories and answered decisions
by itself in its own context runs this under a scheduler: in Claude Code `/loop /factory-run` (it
wakes, works what is ready, and sleeps again). A second session — or a person — manages meanwhile: writes stories with
`/factory-backlog`, answers questions with `/factory-decisions`, watches with `/factory-status`. It
changes backlog and decision files only, never code; the working session is the one writer. The
same loop outside any session is the runner's `factory.sh run --watch`, which the person starts in a shell.
