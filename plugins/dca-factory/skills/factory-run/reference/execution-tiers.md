# Execution tiers

Part of the `factory-run` skill: what its *Execution tier* section points to — the three tiers and what each one
carries, the shared builder and verifier, the reviews beside each other, and the stage marks a session sets.

Who runs the stages is the human's choice, not yours, and it decides what the run costs and where:

| Asked for | Stages run | Tool processes |
|---|---|---|
| `/factory-run [story]`, "deliver STORY-1", `/loop /factory-run` | **in this session** — a subagent per stage where the tool can start one and it comes back, otherwise in-session | none beyond this session |
| the person runs `factory.sh run [--story X]` in a shell | **the runner**, one process per stage | one per stage |

The runner — `factory.sh run` — is the person's, never yours: it starts a tool process
per stage on top of this session, and refuses to inside one. Asked for "one process per stage", "unattended" or "in the
background", say that this is the runner and that they start it in a shell. Say in the report which
tier ran.

- **subagent per stage**: the stage gets the story and its predecessor file as its whole input and a
  fresh context of its own — the isolation the runner gives, without a process per stage.
- **in-session** where the tool has no subagents: you carry out the stage assignment yourself, in
  order, reading only the story and the predecessor file for that stage — not what you remember
  from earlier stages. The file contract plus the gate is what keeps this honest.
- **the runner**: it calls the tool once per stage, and each stage process sees only the project —
  its skills, the carriers the profile names, its settings — not the person's plugins or MCP
  servers, with one prefix shared by every stage. So every stage begins with an empty context by
  construction; it applies the gates, the judge's verdict, the round counter and the file checks
  itself, and records each stage's cost with its price. Per-tool flags (a model, an effort level, a
  sandbox) come from the environment — `FACTORY_CLAUDE_ARGS`, `FACTORY_CODEX_ARGS`,
  `FACTORY_OPENCODE_ARGS` — because they are the tool's configuration and never the process's.
  The person's hooks a Claude Code stage keeps — a token dashboard that measures every session, say — come
  from a hook file, `~/.claude/factory-hooks.json` or the one `FACTORY_CLAUDE_HOOKS` names: its `hooks`
  object alone is merged into the stage's `--settings`, the rest of the person's settings stays out.

**Shared stages — the default.** Plan to build run in one context (the "shared builder", window
`builder`) — tidy, after the reviews, in a process of its own —, judge and document in another (the
"shared verifier", window `verifier`) — never in one: the judge's independence from the builder is the point of the split. The profile's `stages: separate`,
`factory.sh run --separate-stages` or `FACTORY_SHARED_BUILDER=0` / `FACTORY_SHARED_VERIFIER=0` separate
them. `reference/shared-stages.md` says what each process carries, how a session marks its window and
what to check after the end mark — read it before running either in a session. Say in the report which
variant ran.

**One review runs before tidy and the judge.** In every tier tidy and the judge work from the findings the
gate kept of the story's one review report — `.dca-factory/runs/<story>/reviews/review.md`, written by the `review`
skill with the project's rule sets loaded beside it — the carriers with rule ids of plan, test, build and tidy
(`## The skills you load` in their briefs), so what is checked is what they loaded —, each as its rule index (one line
per rule id, `applies_to:` at its top, a rule a check this project runs holds left out; the runner writes it into the
story's brief folder from the skill as installed),
in that skill's report format (`--contract review`) —
instead of reviewing in their own context. The runner starts one tool process and waits for it
before tidy (an adoption gets none: nothing was built); it is the `review` window in the journal with its cost. In a
session, start one subagent where the tool has them — the craft plugin's reviewer agent is this one —, else run the
review skill in-session; either writes the file. Then `story-gate.py --reviews --story <id>` keeps the findings that
hold in `.dca-factory/runs/<story>/reviews.md` — the file tidy and the judge read — and refuses a report not in the
form: write it again in the form. Without a report the passes are the judge's own, named so under `## Perspectives
covered`; the document gate notes it (`reviews`). `factory-cli.py --perspectives` lists the judge's passes with the
rule set each carries; `--contract review` the file's shape.

In the subagent and in-session tiers, mark every stage so its cost is known: run
`python3 .agents/factory/factory-cli.py --stage-start <stage> --story <id>` right before it and
`--stage-end <stage> --story <id>` right after its file is written. The gate records the window in
the story's journal and reads the tool's own session log for it later — Claude Code's log of this
session, subagents included, or Codex's — so `--usage`, the schedule and a budget see in-session
stages the way they see the runner's. A mark without a log it can read records the stage as
unknown. Do not work on anything else between the two marks: the window counts everything the
session did in it. The marks also record what the stage changed — the start its tree, the end the
changed-files record — so call the stage's gate **after** `--stage-end`: a gate inside the window
(a stage checking its own work) skips the files check and says the stage is still open. `--stage-end`
exits 7 where the story file or a `## Answer` changed inside the window: stop the story and tell the human —
`factory.sh confirm-owned <id>` is theirs to run once they looked.
