# File contracts between the stages

Every stage is a closed assignment: it reads the story and its predecessor's file, and it
writes exactly one file of its own. No stage relies on chat history, so a stage can run in a
fresh context, in a subagent or in a separate process without changing the result.

| Stage | Reads | Writes |
|---|---|---|
The run folder is `.dca-factory/runs/` unless the stack profile's `runs:` names another place; the
stories are under `product/epics/` unless `epics:` does.

| plan | the story, the project description (`overview.md`, `tech.md`, `domain.md`), the story's context's spec (`product/spec/<context>/scenarios.md`), the stack profile, the context's glossary (`product/spec/<context>/glossary.md` — its terms, operations and events; `domain.md` holds none) and the generated context map if present, and its existing tests (for `## Changed tests`) | `.dca-factory/runs/<story>/plan.md` — one line per criterion with its level: `- <key>: … → level: e2e \| integration (port) \| integration (adapter: <Adapter>, test: <Class>#<method>) \| browser-only (<why>)` — the adapter shape names its test, which the test gate finds among the criterion's rows of `gate:tests` (`tests-planned`, contract 34), and stands only where the scenario's `Then` names something the adapter produces (`adapter-shape` at the plan gate, contract 35) —, and `## Invariants`, one line per domain type it changes (an adoption: per domain type its scenarios exercise, or `- none — <why>`; contract 24); the test gate reads `browser-only` and the invariants. `## Adopt` (`\| <key> \| <Class>#<method> \|`): scenarios that hold on today's code alone, each with the test that shows it — the plan gate makes the whole story `status: adopted`, or moves them into the adopted story `<story>-holds`, and cites it under the story's `## Assumptions` (`plan-adopt`). `## Guarded changes` (`- \`<path>\` — <reason>`, contract 29): the guarded paths — the stack profile, the globs of the profile's `guarded:` — the story will change; the plan gate holds each to the guarded set and a reason (`guarded`), the runner lets the stages edit exactly those, every later gate refuses a guarded change not listed there (`pipeline`), and the acceptance shows their diff first — such a story waits for a person's acceptance whatever `acceptance:` says |
| test | the story, `plan.md`, the product description's qualities where the plan names them | `.dca-factory/runs/<story>/tests.md` (with the `gate:tests` table, the `gate:invariants` table: one row per rule of the plan's `## Invariants`, each with its own unit test, and — contract 15 — the `gate:clauses` table: one row per `Then` and each `And` after it, with the line that asserts it and its level; a clause about what is stored never at `adapter`; a text a `Then` quotes as shown — not a control's name — in the file of a test of its criterion) |
| build | the story, `plan.md`, `tests.md`, the product description's look and qualities | `.dca-factory/runs/<story>/build.md` |
| tidy | the story, `plan.md`, `build.md`, and the code as the build stage left it | `.dca-factory/runs/<story>/tidy.md` |
| judge | the story and its epic, `plan.md`, `tests.md`, `build.md`, the story diff, the product and the technical description, the profile's carrier lines (the rule sets), and in a repeat round `.judge-previous.md` | `.dca-factory/runs/<story>/judge.md` |
| document | the story, `plan.md`, `build.md`, `judge.md`, the story diff, the project's documents and glossaries, and its own file as the pipeline's skeleton | `.dca-factory/runs/<story>/document.md` — started by `factory-cli.py --document-skeleton <story>`: the headings, and under `## Paths` every changed path and run file as it resolves from the project root; the stage fills the tables and cites from that section |

The tidy stage's moves reach the judge and the document stage through the story diff, not through
`tidy.md`: what a stage reads is what it needs, not everything that exists.

What the gate holds each file to is printed, in a page, by `factory-cli.py --contract <stage>` — from the
gate's own constants (the table pattern, the selector pattern, the section names), so the text and the
check cannot drift apart. A stage reads that, never the gate's source.

Two processes may carry several stages under one window name in the journal and the changed-files
record: the shared builder (`builder`: plan, test, build, tidy) and the shared verifier (`verifier`: judge,
document). Every stage still writes its own file; the gate reads a window as the stages it carries.

## What changed — `.dca-factory/evidence/<story>/changed-<stage>.txt`, `changed.txt`, `story.diff`

The pipeline records what a story changes; no stage reconstructs it. Around every stage the
runner — or `--stage-start`/`--stage-end` in a session — observes the working tree once at the stage's
start and once at its end, one file per edge (`tree-before-<stage>.txt`, `tree-after-<stage>.txt`):
HEAD, every file git reports as differing from HEAD with its sha256 (a tracked file that is gone as
`deleted`, the untracked ones after a line `# untracked`), and the tree object of everything as it is.
What the stage changed is one answer: its tree after minus its tree before, a move one rename — committed
or not, and while the window is still open its tree before against the tree as it is. Every check that
asks reads that answer; the records are views of it, written at the stage's end: `changed-<stage>.txt`
(`added` / `modified` / `removed` and a path, `renamed`, the path and where it came from, one per line),
and the story's cumulative `changed.txt` and `story.diff` against the tree observed at the story's first
stage — written once, without committing, so a
repository without a commit gets a diff as well and a stage run again does not move the story's
starting point. Paths are the project's, also where the project is a directory inside a larger
repository. The run folder, the installed pipeline (`.agents/factory/`), a story's `decisions/` records and gitignored files are left out. Without
git the tree cannot be compared: the observations and the records then carry one line, `# not observed:`
and the reason, `story.diff` says there is no diff, and the gate skips the files check and names the
reason — never "0 files changed".

Each hand-over names files: the plan's `## Files` (what changes, and what a later stage should
read), the tests' `## Files` (the test files written), the build's `## Changed` and the tidy's
`## Moves` tables. The build and tidy gates check those tables against what the stage changed: a
changed file the table does not list fails the gate (a moved file by the place it went to), a listed
file that did not change is a note.
In a table only the first cell names a file; the other cells say why, and a backticked route or `/`
there is prose. A stage that changed no file (a tidy with nothing to tidy) needs no such section.
The next stages open these files first and search the tree only for what they do not answer.

`.dca-factory/evidence/<story>/.tests-red` records which tests the test stage actually saw fail — one line per proof,
`<selector>\t<digest of the test's file>\t<red|break|reproved|carried>`, appended by the gate and never rewritten: a
later run that proves a subset, or none, takes no earlier proof back, and a test is proved for every version of its
file a line names. A ledger from before the kinds (`<selector>\t<digest>`) reads as it did. The build gate
requires each green test to appear in it, for the version of its file that is there, because a runner that matched **no** test exits 0 exactly
like a passing one: without the record, a criterion with a mistyped or misplaced test would be
certified green. When the file is absent altogether — the run artefacts need not be committed — the
green run is skipped and named rather than trusted or refused.

Each line is `<selector><TAB><sha256 of the test file>`: a red proof is a proof about one version of
a test. The build and tidy gates compare the digest with the file as it is
(`red-proof`); a test changed after it was seen failing no longer carries its proof, unless an
answered decision of stage `test` changed what it expects. A line without a digest proves the red run
but not the version, so the comparison is skipped and named.

Tidy may move the story's tests — a copy lifted into the shared support, a page object called instead of a raw
locator — and keep what each asserts. At every pass of the test gate in which every mapped test was red, the gate
records the tree as it is in `.dca-factory/evidence/<story>/red-tree` (a git tree id, like `base-tree`): the
production code as the test stage left it and the tests seen red. Where a mapped test's digest moved at the tidy
gate and no answered decision of stage `test` covers it, the gate builds a scratch copy of that tree, lays every test
file and every file below a test folder of the working tree over it, compiles it and runs the moved tests there
(`red-reproof`). Each must be red — an assertion's red, not a timeout —; the red record then takes its new digest and
the journal a `red-reproved <selector> by=tidy` line. A test green there changed what it asserts, one that does not
compile calls production code tidy renamed: both are refused, naming the test. Without a red tree — an older story,
outside git — the tidy gate refuses `red-proof` as the build gate does.

Every rule the plan's `## Invariants` names is shown to be guarded by its unit test (contract 25,
`invariant-breaks`): the test gate runs the `gate:invariants` table's tests once — a test red there proves its
rule as a criterion's red run does; one green already, its rule existing, needs its break under
`.dca-factory/runs/<story>/breaks/`, and every break runs on one scratch copy of the project, one test each, so the
second compiles on the first. A test that stays green under its break, or a green one without a break that applies,
is refused. The verdicts — `red`, `killed`, `survived`, `no-break`, `unchecked` per rule, each with its test file's
digest — are kept in `.dca-factory/evidence/<story>/invariant-breaks.tsv`; the factory computes no rate from them. A
test that file holds `red` for the version of its test file there now keeps that proof when the gate runs again after
the build has made its rule.

A test changed after its build met it — a round the judge sent back with `back: weak-test` because
the test asserted too little — is green and cannot be seen red again. The test gate asks for its break
instead: `.dca-factory/runs/<story>/breaks/<Class>--<method>.patch`, applied to a scratch copy of the
project, must turn it red (`break-proof`, the same proof an adoption gives for a test it wrote); the red
record then holds the test's new version, so the build gate's `red-proof` accepts it.

A merge of the main line into the story's branch can change a test this way too — the resumed story's merge,
the integrate stage's resolution of a test both sides changed, the round after an integrate gate refused. The
runner does not hand such a story to build or tidy, whose gates would refuse `red-proof`: before a run starts at
either — a tidy that runs again with a red tree aside, whose gate re-proves its own moves —, it compares the record's digests with the mapped test files, and where one moved (and no answered decision
of stage `test` covers it) the story starts at its test stage instead — a `red-stale` line in the journal, no
round counted. The test stage records each named test as it now is, red where the code before the story fails
it, else with its break, and changes nothing it asserts; build and tidy then run on that record. An answered
decision of a later stage waits for that stage: the test gate notes it, the later gate checks it was applied.
No stage asks about a stale red proof.

`.dca-factory/evidence/<story>/.rounds` counts the build/judge repeat rounds. It is a file rather than something
the orchestrator remembers, because an in-session run has no other honest way to count and a
resumed run must see the same number. At three the run stops. A refusal on `gate:fail environment` (a
profile command's program missing on the gate's PATH) counts no round. A person's `factory.sh run
--story <id> --from <stage>` starts a new count: the runner moves the file to
`.dca-factory/evidence/<story>/rounds.<UTC time>` and writes a `rounds-reset` line into the journal.

A refusal that repeats the one before — the same stage, the same failed checks (`fail=`), the same failing tests
(`tests=`), read from the journal's `by=runner` gate lines since the last `rounds-reset` — starts its round fresh
(`RUN-ROUNDS-3`): the runner journals `fresh`, sets the stage's earlier hand-over aside under
`.dca-factory/evidence/<story>/attempts/`, and the stage's prompt names the story, the plan, the gate's report and the
round record instead of the earlier attempt. Refused the same way again, the run stops for a person (`RUN-ROUNDS-4`,
a `stop` line). The round record `.dca-factory/evidence/<story>/rounds.md` is the runner's: one line per refused
round — the stage, the failed checks and tests, the files the stage changed, the first line of prose of its hand-over.

A mapped test is run with the profile command that **covers the file it was found in** — the
end-user tests and the unit tests usually live in different projects or source sets, and a selector
run against the wrong one matches nothing. When no declared command covers that path, the gate says
so instead of guessing.

## The journal — `.dca-factory/evidence/<story>/journal.tsv`

One line per event, tab-separated: `<UTC time>\t<kind>\t<name>\t<field>=<value>…\tseq=<n>`. The sequence
number orders the events, never the clock (after a union merge repeated a number, the time decides between the two): two events in one second are told apart by it, and which hand-over
belongs to the story's current pass is read from it alone — no file time is compared. Every line is appended
through one function of the gate, under the journal's lock (the folder `journal.tsv.lock`); the runner composes
its lines and pipes them through `factory-cli.py --journal-line <story>`. Nothing else writes the file, and
nothing rewrites it. A line without `seq=` takes its position in the file.

| Kind | Name | Fields | Written by |
|---|---|---|---|
| `stage-start` | the stage, `builder`, `verifier`, `review` or `integrate` | `tool=`; `holder=runner:<host>:<pid>` the runner process that holds it — the stage runs while that process does (a session's own start names none, and is judged by its age); `model_requested=` and `model_applied=no (<why>)` where the profile names a model; `stages=` for a shared window | the runner, `--stage-start` |
| `stage-end` | as at its start | `exit=0`, `nonzero` or `owned` | the runner, `--stage-end` |
| `step-start` · `step-end` | the runner's own step: `integrate` (merge, gate, fast-forward), `merge` (a resumed story brought onto the main line), `format` (`formatFix:` over a resolution) | `by=runner` at the start, `exit=0` or `stopped` at the end | the runner — read as running where no stage runs; no stage's figures count it. A delivery ends the integrate step itself, with its `gate` line, before its commit: the delivery commit holds the story's whole record |
| `window-start` · `window-end` | the work outside a stage (`backlog`, `decisions`) | `tool=` at the start; `request=<id>` where a request's process opened it | `--window-start`, `--window-end` |
| `usage` | the stage or the window | `tool=`, then `model=`, `input=`, `cache_read=`, `cache_write=`, `output=`, `cost=` where the tool reports a price and `seconds=` for a runner invocation — or `unknown`; in a session `window=<start>/<end>` with `session=<tool>:<id>` until the log is read, then a second line with the numbers and the same `window=`; a window a request opened carries `request=<id>` and its even share of the request process's priced usage; a line with `corrects=<seq>` stands for the earlier usage line of its stage with that number, at that line's time, and every reader counts it instead — `factory.sh update` writes one where a runner of 0.222–0.246 journaled a resumed tidy with the builder's usage (`share=stage`) | the runner, the stage and window marks, `update` |
| `gate` | the stage the gate ran for | `exit=<n>`; `formatted=<file>,…` the files the profile's `formatFix:` changed before the checks of a gate after a stage that lists its files (the factory's change, not the stage's); `fail=<check>,…` on a refusal, `stop=question` or `stop=refusal` — what it stops the story for: a person's answer (every failed finding is a question waiting, an open or unsigned decision record) or a repair of the work — with `asked=<check>,…` the checks that only wait for an answer (learning counts refusals by this kind, never by a check's name), and `tests=<selector>,…` (at most twenty) where a refused test check names its failing tests; `by=runner`, `by=<stage>` (a stage's own run under the runner) or `by=session`; the plan gate's refusal adds `backlog=<digest>` of the story, its epic and its `review.md` — the refusal holds until one of them changes; `flaky=<test>,…` names the tests outside the story that a whole suite ran red and a run of their own green (WP-113); `contract=<n>` the contract it held the story to; `before=1` for the gate before a stage (the plan's), which reads none of the stage's own hand-over and of the tree only what the project describes (the description, the spec, the profiles, the context map, the instruction files); `inputs=<digest>` of what it judged — the gate's version, the stage, the story's folder, its epic, the hand-overs it read, the project's tree without the run's protocol (left out outside a repository) — and `read=<hand-over>@<digest>,…` of each hand-over it read (`gone` for none): a gate after a stage reads the stages' up to its own and, after the plan, `amendments.md`; a builder stage's pass that stands on the same inputs is journaled by the runner with `reused=<seq>` of the line it stands on instead of being judged again (`RUN-WINDOW-4`) | the gate, on every run over a story |
| `wrote` | a hand-over: `plan.md`, `tests.md`, `build.md`, `tidy.md`, `judge.md`, `document.md` | `sha=<digest>` of its content, `sha=gone` once it is removed; `same=1` for a file of the window's stages that a window run to its end left as it was | the gate, at a window's start and end and at every gate run, for each file whose content differs from its last `wrote` |
| `outdated` | `document.md` | `by=integrate` | the runner, when the integrate gate refuses |
| `questioned` | `backlog` | `digest=<story digest>`, `request=<id>` | the runner, for each draft a wish or a next-stories request wrote: its question pass ran on the story as it stands — a release of it then needs no skill |
| `reread` | `plan` | `digest=<the digest its review must name>`, `request=<id>` | the runner, when the plan gate refused a released story for a stale review alone (`RUN-REREAD-1`): the `reread` request it asked — once per text of the story; refused stale again on the same digest once that request ended, the run stops for a person |
| `rounds-reset` | `-` | `by=--from` | the runner, on `run --from` |
| `fresh` | the stage a round restarts fresh at | `rule=RUN-ROUNDS-3` | the runner, on a refusal that repeats the one before |
| `stop` | the stage whose fresh restart was refused as before | `rule=RUN-ROUNDS-4` | the runner |
| `mutation` | `-` | `exit=<n>` and `score=<percent>` where the tool's output states one; `skipped=no-key` (the profile names no `mutation:`) or `skipped=no-files` (the story changed no production file) | the runner, after the judge passed the story — a measure, never a refusal |
| `suite` | the test command's key (`test`, `test.integration`, `e2eTest`, …) | `executed=<n>` — the cases its reports show ran | a gate, for each whole run of a test command it judges for the story; once the story is delivered, a level with a run that executed a test is tested — before the first such story, a required level that runs no test is `gate:skip … no test of this level yet` |
| `contradiction` | the stage that stopped because the story, the plan and the tests cannot all hold | `decision=<id>,…` | the runner, when the stage's block carries `contradiction:` |
| `pipeline-changed` | the stage before whose gate the installed pipeline differed | — | the runner |
| `owned-confirmed` | the parts a person confirmed, comma-separated | — | `confirm-owned` |
| `part` | a stage a shared process carried | `process=<window>`, `stream=<file>`, `seconds=`, `input=`, `cache_read=`, `cache_write=`, `output=`; `cost=` — the process's cost split by the parts' weight, an estimate — where the stream reports one | the runner after the process's `usage` line; `keep_streams` for a stream a stopped runner left |
| `denied` | the stage the call fell in, `-` outside one | `process=`, `stream=`, `tool=`, `call=` (the call cut to a line) | as `part` |
| `stream` | the stream's file name | `process=`, `parts=<n>`, `denied=<n>` — the stream is frozen and never read for the record again | as `part` |
| `signal` | `plan`, `rules` or `judge` | `run=<id>` shared with its items; `open=<n>` (what the plan's `## Open assumptions` leaves open) for `plan`; `named=<n>` for `rules`; `sha=` of judge.md and `findings=<n>` for `judge` | the plan gate's pass; the test gate's rule check; the document gate when it reads a judge's `pass` (once per judge.md) |
| `rule` | the rule's test selector | `run=`, `element=`, `rules=<numbers>`, `verdict=red\|killed\|survived\|no-break\|unchecked` | the test gate, with its `signal rules` |
| `signal` `reviews` · `review` | `reviews`; a `review` line's name is the finding's rule set (`project` for the project's own rules) | the group's head: `run=`, `kept=<n>`, `dropped=<n>`, `refused=` and `missing=` (`review` or `-`); a `review` line per finding: `run=`, `place=`, `anchor=`, `severity=`, and `kept=1` or `dropped=severity\|no-defect\|no-anchor\|unresolved-anchor\|not-a-stage-carrier\|no-place\|no-change\|off-change` | the sift of the review report (`story-gate.py --reviews`), after the reviewers — the figures count kept and dropped findings per story from the last group |
| `finding` | the perspective of a confirmed defect | `run=`, `severity=`, `file=`, `code=domain-concept\|domain-boundary\|domain-invariant\|domain-term` or empty | the document gate, with its `signal judge` |
| `record` | the record's version (`1`) | `unknown=plan,judge,streams` for the facts whose material was gone | the delivery, before its commit; `factory.sh update` once for a story from before (`migrate_record`), the prune before it deletes |
| `pruned` | `-` | `files=<n>`, `days=<n>` | the prune, on every writing command |

**The journal is the story's record** (WP-150). Every fact the views and the signals read about a story is a line
here, written once when it is decided: a shared window's parts and the denied calls from the process's stream, what
the plan left open, each named rule's verdict and the judge's confirmed findings from their gates. The last `signal`
group of a kind is its record; a later gate run writes a new group. A fact no gate recorded reads as "not recorded"
(`None` in `status --story --format json`'s `signals`), never as 0. `factory.sh update` reads every story from before
once with today's parsers and writes its `record` line; after that the readers know the journal alone. A delivered
story's raw streams (`*.out`), tree snapshots (`tree-*.txt`) and the runner's suite record (`suites.tsv`) are deleted `evidence.keepDays` days (default 7) after
its delivery, once its `record` line is there; the journal, the gate reports, `story.diff` and the hand-overs stay.
The journals are committed: the install's `.gitignore` keeps the pipeline's folder out and lets
`<evidence>/<story>/journal.tsv` in, `merge=union` merges them, and the delivery's commit on the main line carries
them.

**The current pass.** A stage file holds while a gate that read it let the story on (exit 0, or exit 3: every check
passed, a person is asked) with every stage file up to it as it stands now — its `read=`; a gate from before `read=`
read what the journal had seen of each file when it ran. A later change of an earlier stage's file undoes it, a change
of a later one or of `amendments.md` does not; an `outdated` after the gate makes it an earlier pass's. A file no gate
reads before the running one (`judge.md`) holds where its content was written after the content of the file ahead of
it. In the stages' order, the first file that does not hold and every file after it belong to an earlier pass. The
order of the writes decides nothing else. A plan refusal holds while the story and its epic still match its
`backlog=` digest; an integrate refusal holds until a `wrote build.md` follows it. A skeleton (`plan.md`,
`document.md`) is the pipeline's only where the pipeline wrote it in that run: a file an earlier pass left is the
stage's to bring up to date or leave as it is, and its gate decides.

**The plan and its amendments.** A plan pass begins with the gate before the plan stage (`before=1`); the first
passing gate of the pass that read `plan.md` fixes it (`plan-kept`): a stage after the plan never changes it. What a
later stage adds or takes back is an amendment, in `.dca-factory/runs/<story>/amendments.md` — one file, one reader
for `plan-files`, `invariants-cover` and `tests-planned`:

```markdown
## Invariants
- <Element>: <rule>; <rule>              (a domain type the plan did not weigh, or `none — <why>`)
## Files
- `<path>` — <why>                       (a planned file taken back)
## Tests
- `<old Class#method>` → `<new Class#method>`[, `<new>`] — <why>   (a planned test renamed or split; `→ none` dropped)
```

A plan that came about under a contract before 44 also has its amendments where its contract kept them: build.md's
`## Invariants` and `## Plan changes`, tests.md's `## Plan changes`.

**Refusals.** `factory-cli.py --refusals [--story <id>] [--format json]` (`factory.sh status --refusals`) counts
each story's `gate` lines with `exit=1`: the runner's (`by=runner`, or no `by`) apart from the stages' own
self-checks, and each refusal as *form* when every check it names is one about how a hand-over is written
(`files-listed`, `story-pass`, `tests-mapped`, `test-titles`, `plan-levels`, `levels`, `documented`, `decisions`,
`reviews`, `layout`), as *substance* otherwise.

## One owner per place — the story carries its state, the run folder is protocol

`.dca-factory/runs/<story>/` holds what the stages hand over: the hand-overs, their skeletons, a gate's
refusal. What proves a stage's work lies beside it, in `.dca-factory/evidence/<story>/`: the marks
(`.story-digest`, `.tests-red`, `.tests-baseline`, `.rounds`), the journal, the snapshots, the changed-files
records, the base tree and the tools' output. The gate and the runner write the evidence folder; a stage reads
it and never writes there — the runner names it to no tool as a folder to write. `.owned-digest` holds, while a
stage window is open, the digest of what is the person's — the story file and every decision's `## Answer`; the
window's end compares, and a change leaves `.owned-changed`: the story is stopped and the gate refuses (`owned`)
until `factory.sh confirm-owned <story>`. The gate's own writes (delivered, reopened, `## Applied`) are
not a change. Nothing the factory needs
*after* a run lives in either, but the journal: the install keeps `.dca-factory/` out of git but for
`<evidence>/<story>/journal.tsv` (`/.dca-factory/*` and the lines that let the journals in; a project whose
`.gitignore` names the folder in a line of its own other than `/.dca-factory` keeps its lines), and the commit
hook's snapshot leaves both folders out. Whether a story is delivered stands
in the story itself: the gate that delivers — the document gate, the adopt gate, or in a story's worktree the
integrate gate, all through one function — writes `status: delivered`, `delivered: <UTC time>` and
`delivered_by: gate` into its front matter when it passes; built or adopted, the three lines are the same (one
end state). No stage and no skill writes them; `draft → approved` is the person's, `→ delivered` the gate's — or
a person's who delivered the story by hand (`delivered_by: hand:<who>`, `backlog deliver-by-hand`), a claim the views
show as such until `backlog prove` has the adopt path check it. The plan gate's story digest leaves the three lines
out — the front matter read by lines, a `---` inside a line is text — so a delivery never reads as "the story
changed after it was planned". When the gate stamps an answer `## Applied`, it writes the answer into the story
as an `answered:` line under `## Assumptions` and takes the planned digest anew in the same write; any other
change after plan still re-plans. A reopen (`factory.sh reopen`, on an answered
correction the story cites) takes the lines out again and moves the delivered pass's hand-overs to
`.dca-factory/evidence/<story>/pass-<n>/`, so the first pass stays readable beside the next.

`.dca-factory/evidence/<story>/suites.tsv` is the runner's record of the suite runs its own gates made: one row per passing
invocation — the tree it ran on (a digest of the sources, the run folder and the tools' folders left
out), the invocation, its exit code, what the reports said ran, and a signature under a key the runner
hands to its gate processes alone. A later runner gate on the same tree reads its own rows instead of
starting the command again and says so in the report (`recorded at <time> for this tree`). A stage's
own gate run has no key: it writes no row the runner reads, and a row from any other hand carries no
valid signature. A tree that differs by one byte runs everything.

So the run folder is disposable: delete `.dca-factory/` at any time and the schedule, the
dependencies and the status read the same — what is lost is history (hand-overs, journal, tokens),
never what is delivered or decided. Whether the project commits it is its choice (the README says
what that buys). Absent files are skipped and named: a red ledger that is gone makes the green
check a skip, not a pass. One edge the schedule watches: code changed in the checkout that no story's
run folder claims — a folder removed while a story was past its plan, a person's work in progress — is
named and nothing starts on top of it, unless a story was delivered since the last commit (its code
waits for its commit, the normal state).

A story's **id is unique in the whole project**: the run folder and the decision records are named
after it, and the schedule keys stories by it. A second story under the same id is refused by the
backlog check, the plan gate and the schedule, naming both files.

## The `gate:tests` table

`.dca-factory/runs/<story>/tests.md` carries one machine-readable table. The gate reads nothing else from
the file:

```markdown
<!-- gate:tests -->
| criterion | test |
| --- | --- |
| shows-empty-state | com.example.reporting.MonthlyReportPageTest#showsEmptyState |
| lists-entries | com.example.reporting.MonthlyReportPageTest#listsEntries |
```

- `criterion` is the key from the story's acceptance criteria.
- `test` is `<fully qualified class>#<method>`. The class part is a dotted name: a class in a
  file named after it (`com.example.WidgetTest`), or a module path with an optional class in it
  (`tests.test_widgets`, `tests.test_widgets.TestWidgets`). The stack profile decides how that
  becomes a filter argument for the runner (`filterFormat`, with `{class}`, `{method}` and the
  located `{file}`).
- Every hand-over says what the next stage needs and nothing a reader has elsewhere: the plan lists the
  criteria by key and level, not by the story's text (`factory-cli.py --plan-skeleton <story>` writes the
  headings and the keys); a change row cites one node; no hand-over records the gate's outcome — the gate's
  report in `.dca-factory/evidence/<story>/` is the evidence, and a stage edits no hand-over after the gate ran. `--contract <stage>`
  names each file's measure — a base plus a share per criterion — and the gate notes a larger file
  (`gate:note size`), never refuses it.
- The `## Files` list (the build's `## Changed` and the tidy's `## Moves` table's first column) is written
  by the pipeline: the gate after the stage adds every changed file the hand-over does not name, from the
  same record its `files-listed` reads, before it checks (`factory-cli.py --files-skeleton <story> <stage>`
  does the same earlier, or creates the hand-over). The stage fills in the why; `files-listed` refuses only
  a stage that changed files and left no hand-over.
- The gate starts one process per test command, not per row: every selector a command covers goes
  into one filtered run (`filterJoin` where the runner takes one expression), and each row's verdict
  is read from that run's report by name. Where the build or tidy gate runs a command whole for the
  policy (`required:`), that whole run is the rows' evidence as well. A row the shared run's report
  does not show runs alone once before it fails.
- Every criterion needs at least one row, and the gate looks the test up in the sources: a row
  without a test would look exactly like a red test at the runner, so the run would certify
  nothing. A criterion with no test at all is a criterion the build gate can never fail on.
- Never write a criterion key into a test name, a display name or a comment. The test names the
  behaviour; the table holds the link.

## A story's worktree — `.dca-factory/worktrees/<story>/`

The runner gives every story a git worktree of its own, on a branch `story/<id>` made from the main
checkout's branch, which `.dca-factory/evidence/<story>/target` records. Every stage runs there and
changes code there alone. What is state stays in the main checkout, and the worktree sees it through links
(on Windows junctions): the epics with the stories and their records, the run folder, the discovery
reports, the installed pipeline and the tools' skill folders; the product, technical and domain description
and the profile are copies, read alone. `FACTORY_HOME` names the main checkout to every process in the
worktree, so the gate and the cli read each place from there and leave those paths out of the story's
changes. `.dca-factory/worktrees/` is kept out of the main checkout's status in `.git/info/exclude`.

**The integrate step.** When every gate passed — the document gate, or the adopt gate — the story is not
delivered yet: the gate says `integrate` and the runner integrates it, one story at a time under
`.dca-factory/integrate.lock` — the main line's one lock, held from the merge to the landing. Every other commit the
factory makes on the main line holds it too (the verbs, a question asked, an applied answer, an acceptance asked,
lessons and cleanup drafts, requests, the delivery commit). A person's commit takes it in its pre-commit hook once
the checks passed — after a bounded wait (`FACTORY_MAIN_LINE_WAIT`, 300 s), else refused, naming the holder from the
lock's `holder` file — and holds it through the commit; `.githooks/reference-transaction` gives it back when the ref
update ends, committed or aborted. A lock whose process is gone, or older than `FACTORY_STALE_AFTER`, is taken over. It commits the story's code on its branch — every tracked file it changed and the
untracked ones a stage window made (`.dca-factory/evidence/<story>/stages-made.txt`, kept across rounds, recorded
however the window ended — a tool that exits non-zero after writing a file has still made it) or a hand-over lists
(`tests.md`'s, `build.md`'s, `tidy.md`'s files); an untracked file neither names, such as a gate command's report
nobody ignored, stays out and is named — merges the
target in and squashes
the whole to one commit, `feat(<context>): <title>` (`test(…)` for an adoption or a journey) with `Story:
<id>` in its body; factory commits carry `--no-verify`, because the integrate gate holds the tree to more than
the hook does. Where the merge stops, the conflicted files are listed in `.dca-factory/evidence/<story>/conflicts` and the
the integrate stage agent resolves them in the worktree, writing `.dca-factory/runs/<story>/integrate.md` (`| File |
The story changed | The main line changed | How both hold |`); the runner commits the resolution. With the
conflicts the runner records the main line's side of the tests in `.dca-factory/evidence/<story>/main-tests`
(`<base blob | ->\t<main blob>\t<file>` for every test file the main line changed since the story began); a
resolution that leaves out a line the main line added to one of them — a case another story wrote — goes back to
the integrate stage with the file and the lines named, at most twice, before any other stage runs: it is the
resolution's change, never the story's, so neither `tests-kept` nor a person sees it. A missing line that calls a
name the story's production change no longer declares as the main line does — re-signed or removed — and that the
file still holds in a like form (60 % alike) is taken as adapted and noted, not asked back. The
integrate gate (`--stage integrate`) then checks the tree as it now is — no unmerged path, no conflict marker
in a file the story's commit changes, every test the story maps and every one a `Test:` line of its spec names
in a file the story's commit holds as the worktree has it (`tests-committed` — an untracked, ignored or changed
file would pass in the worktree and be gone with it), the main line's side of every test the merge met (`main-tests`, refused by
name and sent back to the integrate stage the same way, no round counted), the commit on the target's tip (`moved` otherwise, and the step merges
again), the story's tests green, the required suites, `architecture` and `format` — and fast-forwards the main
checkout's branch to the commit; where the main line gained a commit while the gate ran, that too is `moved`, and
the step merges again, at most three times. Only then does the step write `status: delivered`, and the files that delivery
wrote — the story's folder (state, decisions, findings) and the spec it merged — are committed on the main line by
path, `chore(<context>): deliver <id>`, nothing else of the main checkout with them, so the next story's worktree
starts from them. A main checkout on another branch,
or with a change of its own in a file the commit touches, is refused (`checkout`) and the story stops until
`factory.sh run --story <id> --from integrate`. The whole step is journaled as the runner's own
(`step-start integrate` … `step-end integrate`), so the status shows it running with its clock. A refusal of the checks goes back to the build stage as a round, and
the journal marks `document.md` an earlier pass's (`outdated document.md by=integrate`): the document stage writes it
for the story as it now is, or its gate passes it as it stands.
Delivered, the worktree and the branch go. A story set `superseded` with a worktree, or a worktree whose id no story
has any more, loses both when the runner next starts; nothing of it reaches the main line.

## Review file — `.dca-factory/runs/<story>/reviews/review.md` and `reviews.md`

One file per story, written by the one review process: the `review` skill with the project's rule sets loaded beside
it — the skills plan, test, build and tidy carry (`carrier.<stage>:`, the guard, the frontend craft, the knowledge)
whose rules carry ids `{#<skill>/<slug>}`, a published craft skill or the project's own in its skill folder, read
alike; no list names them, so what is checked is what the stages loaded, and `setup --check` proposes every installed
skill with rule ids no carrier line names —, each loaded as its rule index (`brief/rules/<rule set>.md` in the
story's evidence folder, written by the runner from the skill as installed before the review: one line per rule id,
`<id> | <the rule>`, the skill's `applies_to:` at its top — the skill itself is opened only to understand one rule;
the same text a published skill ships as `rules.md`, except that a rule a check this project runs holds is left out and
counted at the top — the holder tables say which, and keep how a check could hold the rest, looked up by rule id:
`workflow/holders.md` for the gate's checks, a skill's `holders.md` beside the rule suite it carries, whose rules hold
where the profile's `ruleSets:`, `rulesOff:` and `experimentalRules:` show the project's selection running them), in the review skill's report format, the one the gate reads:
`## Findings`, then one block per finding (`- place: <path>:<line>`, `anchor:`, `severity: must-fix | should-fix`,
`defect:`), or `none`. No nits, no other section read. The anchor is where the project writes the rule down: a line
of a project document (`<file>:<line>` — the agent instructions, a conventions document, a decision record, a glossary,
a node of the knowledge catalog — never a line of a skill), a rule a rule suite of the project names (`rule:<id>` — the
catalog's rule nodes, a `rules.json`) or a rule set names beside its rule as `{#<id>}`
(`rule:clean-code/decision-once`, the skill found in every tool's skill folder of the project — one installed but
carried by no stage that writes the change anchors nothing), or a glossary term (`term:<word>`). The runner's prompt names the catalog where the project has one.
The review skill describes the format and how to find each anchor; `--contract review` prints what the gate reads.

The runner starts the review once the build gate passed, before tidy (before the judge where the kind runs no tidy),
one process — a `review` window in the journal with its cost; a session starts one subagent where the tool has them.
Then the gate sifts the report (`story-gate.py --reviews --story <id>`, `GATE-REVIEW-ANCHORS`): a finding whose
severity is no must-fix or should-fix, which names no defect, whose anchor is missing or does not resolve in the
project, which cites a rule of an installed skill no stage that writes the change carries (`not-a-stage-carrier`), which
cites a rule a check this project runs holds (`held-by-check` — the check is its judge), or whose place is no line the story's diff adds or changes is dropped; what holds is written to
`.dca-factory/runs/<story>/reviews.md` — each row with its rule set, the skill a `rule:<skill>/<slug>` anchor names,
`project` for the project's own rules —, and every finding, kept or dropped with its reason, is journaled as a
`signal reviews` group. A report not in the form is refused and goes back to the reviewer once (`RUN-REVIEWS-1`);
refused again, it counts as no report. Tidy takes the kept findings, the judge converges from them — confirms each in
the code or drops it with the reason — and names under `## Perspectives covered` what came of each pass; neither reads
the report itself. Without a report the passes are the judge's own. The document gate reads what the sift made of the
report (`reviews`): no report is a note; a report the sift never read and that is no report is refused. A repeat round
writes a new file; the old one is not kept.

## Findings — `<story>/findings.md`, in the story's folder

The judge's confirmed defects that did not block the story — its minors — written by the document gate when it
delivers the story, from `judge.md`'s `## Confirmed defects` table (`| Perspective | File:line | Severity | Target |
Type | Qualifier | In plain words | Defect | Fix |`): one row per finding, `| # | Perspective | File:line | Severity |
Origin | Outcome | In plain words | Defect | Fix | Status | Target | Type | Qualifier |`, `Status` `open`; the class
(contract 39) is the judge's, from three closed lists — target `story`, `plan`, `code`, `test`, `docs`, `glossary`,
`profile`; type `assignment`, `checking`, `algorithm`, `interface`, `relationship`, `timing`, `documentation`,
`duplication`, `naming`, `dead-code`, `symptom-fix`, `comment`, `traceability`, `domain-concept`, `domain-boundary`, `domain-invariant`,
`domain-term`; qualifier `missing`, `incorrect`, `extraneous` (`finding_class.py`, `GATE-JUDGE-CLASS`, experimental);
a file from before it reads with the three cells empty and gains them when the next row is added — or once, by the
request `classify-findings` (`factory.sh update` names it while rows wait), which fills only those cells, from the lists
or `—` in all three where none fits, and marks the file `classes: backfilled <date> by request <id> (<n> rows, <m>
without a fitting value)` in its front matter; `Origin` (contract 37) is the pipeline's — `introduced` where the story's diff
adds or changes the row's line, `pre-existing` where it does not (such a row, a blocker or a major included, cost no
round), empty where the row names no line; `Outcome` is the pipeline's too, `Status` stays the person's; a row already there (same file:line and defect) is not written twice. `In plain
words` is the one sentence a person reads first — the status JSON's `plain`, which the inbox leads with; a judge
row without it is a note at delivery. A judge table or a findings file from before contract 23 has no such column:
it is read with the sentence empty, and a findings file gains the empty column when the next row is added to it. The file lives in the story's folder beside its `decisions/`, is committed with the project
and is no story to the backlog. A person sets `done` or `wont-fix`; a later story may take the open rows as its
brief. `factory-cli.py --findings` lists the open rows, and the status brief counts them.

## Project findings — `product/findings/<name>.md`, beside the epics

A finding that belongs to no one story, in the same table and with the same `Status`, in a file of the project's own
beside the epics (`findings/` next to the epics' folder). One kind today: `flaky.md` — a test the build, tidy or
integrate gate ran again alone and saw green (`flaky=` on the journal's gate line, WP-113) in two stories becomes one
open row there, written by the delivering gate and committed with its delivery; one open row per test. A row is named
`<name>#<n>` — `flaky#3` — which is what a task's `closes:` names; the status lists the rows beside the stories'
(`findings`, with `row` and `project`), and the inbox hands a row to the backlog skill by that name. A story's own
id wins where a story is named like such a file. The folder is linked into a story's worktree like the epics.

## A hand-over's block

Every hand-over begins with its block — front matter between two `---` lines — and the block is all the gate and the
runner read of it. Which fields a stage's block carries is the stage table's (`carries:` in the stage file); the skeleton
the runner writes holds them empty, and the brief says each one (`## Your hand-over's block`). One parser reads them
(`hand_over_files.read_hand_over`): an absent field is empty, a field the stage does not carry and an entry no field
takes (a word where a record id belongs, an unknown refusal class) are refused at the gate (`GATE-HAND-OVER`).

| Field | Holds | Read by |
|---|---|---|
| `brief:` | the digest of the brief the stage worked from | `GATE-BRIEF` |
| `needs_human:` | the ids of the decision records the stage stops for, `- <story>-<nn>` each | the runner's stop, `GATE-DECISIONS`, status |
| `contradiction:` | what in the specification cannot all hold, where that is why the stage asks | the journal's `contradiction` |
| `applied:` | the ids of the answered records the stage applied | `GATE-DECISIONS`, status |
| `back:` | the refusal class of a finding the stage table sends elsewhere | the runner's route |
| `verdict:` | the judge's `pass`, `changes-requested` or `story-conflict` | the runner, `GATE-STORY-PASS` |
| `causes:` | why each fix of a round could happen, and where it is fixed | `GATE-FIX-CAUSE` |
| `documents:` | each document updated, `<path>: <how verified>`; `none: <what was read>` where nothing needed it | `GATE-DOCUMENTED` |
| `undocumented:` | each proposed term left open, `<term>: <what it waits for>` | `GATE-GLOSSARY` |

The prose below the block is the stage's account to a person; nothing the factory decides is read from it. A story
whose plan came about under a contract before 49 has its hand-overs read by their block where they have one, else as
they were written then (`## needs-human` with `decision:` lines, the `verdict:`, `back:`, `brief:` and `cause:` lines,
the `## Documents updated` table, `## Not documented`).

## Escalation

A stage that cannot finish writes its file anyway, its block's `needs_human:` naming the record, and the
orchestrator stops the run at that point. Two situations always escalate rather than being solved:

- the plan would need a new bounded context or a new relationship between contexts;
- three build/judge rounds in a row did not converge.

The field names the question as a **decision record** (below) by its id; an entry that is no record id of the story
asks nobody, and the next gate refuses it.

## Decision records — `<story>/decisions/<nn>.md`, in the story's folder

The question a stage may not answer, kept as a file of its own so the answer has a place to land
and a second session — or the same one tomorrow, or another tool — finds it without any
transcript. It lives in the folder of the story it belongs to, `product/epics/<epic>/<story>/decisions/<nn>.md`
(an acceptance as `accept-<n>.md`), because a human's answer is human-written state and belongs in
the people's place; committed with the story. The record's `id:` is `<story>-<nn>` (`<story>-accept-<n>`),
which is how stages, the gate and the inbox cite it, and the file is found by that name: a record
whose `id:` or `story:` does not match its place is refused. Markdown with front matter, from
`templates/decision.md.tmpl`:

```markdown
---
id: US-3-01
story: US-3
stage: plan
asked: 2026-09-22T20:40:00Z
tag: scope
---

# Does an archived entry count?

## Question
<what is asked, why this stage may not decide it, the evidence read>

## Options
- a: <one way>
- b: <another>

## Recommendation
<the stage's view, opening with the label it recommends — never an answer>

## Answer
option: b
by: the-expert
at: 2026-09-22T21:00:00Z
rationale: <optional>
```

- `## Options` holds one list item per option in the one canonical form `- a: <text>` — a lowercase
  letter, a colon, plain text, continuation lines indented. The reader (`decision_options` in the package) also
  takes the forms older records carry (`a.`, `a)`, `**a — …**`), and it is the only one: the inbox's JSON lists
  each record's `options` and `recommended` from it, and an answer naming a label becomes that option's first
  line in the story's `answered:` line.
- `tag` is the kind of question in one word from the list the factory keeps (`QuestionTag` in the package, named
  in every stage's brief); the gate refuses a stage's open question without one, or with a word outside the list.
  It is counted across stories — the same kind asked again and again becomes a lesson in the inbox — and never
  used to answer a question.
- `id` is `<story>-<nn>`, `nn` the next two-digit number among the story's records, and it is
  the file name — the gate finds a record by its name and refuses one whose `id:` disagrees.
- `stage` is the stage that re-runs once the answer is there and applies it — the stage that asked,
  except for a judge's story conflict, where it is the stage the answer lands in (`plan` or `test`).
  A test whose expectation changes on such a decision may be green at the test gate when it was
  recorded red before; without the decision, green before the build is refused.
- `applies: <stage>` in the `## Answer` — optional — names the stage that applies this answer when it is not
  the one that asked: an answer that changes a test is `applies: test`, whichever stage asked, so the changed
  test gets its red proof at the test stage. The story resumes at the **earlier** of `stage:` and `applies:` —
  a plan's question answered `applies: test` re-plans first and lists the tests that change — and the test
  stage's "expectation changed on a decision" reads `applies:` before `stage:`.
- The state is **read off the file, never stored in it**: no `## Answer` is *open*; an
  `## Answer` with `option:` (an option chosen) or `answer:` (the person's words), `by:` and `at:` is *answered* —
  an older record's `answer: <key>` reads as `option:`; a gate-written `## Applied` is
  *applied*. An `## Answer` missing the name or the time is a draft, and a draft unblocks nothing.
- **An acceptance record** — `id` `<story>-accept-<n>`, front matter `kind: acceptance`,
  `stage: document` and `digest:` (the story's SHA-256 when it was asked) — is written by the
  document gate where the profile's `acceptance:` applies, in place of delivering. It lists the
  criteria with their tests and the profile's `run:` command. `answer: accepted` given for the story
  as it still is delivers it at the next document gate; any other answer is a correction, written
  into the same story (criteria, an `answered:` line citing the id), which then runs again from
  plan and is asked again in a record of its own. The gate exits 3 while one is open — a question,
  not a refusal; the runner stops and counts no round. `factory.sh reopen <story>` takes a
  delivered story back for a correction the story cites — not while another story holds the checkout
  with unfinished code; after an accepted record it refuses a correction that changes a criterion
  (a new wish is a new story).
- Only a human answers — through the verbs `factory.sh answer <record> <option>` and `factory.sh accept <story>`,
  which a skill runs on their explicit confirmation; the verb writes `## Answer`, commits the record alone and lands
  the event. A recommendation, a timeout, a preselected option or an unconfirmed draft is not
  an answer.
- The stage the story resumes at (the earlier of `stage:` and `applies:`) **applies** the answer when it runs again: its new file's block no longer
  names it under `needs_human:` and lists it under `applied:`, the prose saying where the answer landed.
  The gate then stamps `## Applied` into the record. Applied means the plan carries the answer,
  not that the story is delivered.
- The gate checks the store on **every** stage: an open record blocks the story wherever it
  stands, and the runner does not start a stage while one is open.
- `python3 .agents/factory/factory-cli.py --list-decisions [--story <id>]` prints the inbox — one
  line per record, open first — which is what the `factory-decisions` skill shows and works from.

What this does not do, on purpose: no leases, no revision numbers, no stale-answer detection when
the story changes underneath, no authorisation beyond `by:`. Files writable by the same user give
process guarantees, not security ones.

## Project decision records — `product/decisions/<name>.md`, beside the epics

A question that belongs to no story yet — the description, a discovery, an epic not written — asked by a skill the
factory runs for a request (`reference/requests.md`). The shape of a story's record without `story:`: `id:` is the
file's name (`<stamp>-<topic>`), `stage: request`, and `request: <request id>` names the request that waits on it.
The state is read off the file as for every record; the inbox (`--list-decisions`), the status's *waiting* and the
page list it beside the stories' records, and an answer is written as for any other. Answered, the request runs
again; when it has, the factory stamps `## Applied`. A record here that names a story is unreadable — a story's
record lives in its story's folder. Committed with the backlog: a commit of these records alone runs no suite.

A record beside a story may carry `request:` as well — a skill run for a request asked about that story; it blocks
the story like any open record and is stamped applied by the request's next run.

### A lesson — `product/decisions/lesson-<kind>-<key>.md`

What repeats across the stories, counted and never guessed: a stage's question of the same `tag:` in the same context
in three stories; a judge's finding in three, on a hierarchy of keys — `<perspective>/<rule id>` within
`<perspective>/<target>/<type>/<qualifier>` within `<target>/<type>` (a row without a class: its rule id, else domain
code) —, drawn at the finest level that repeats; a gate's refusal of the same check in three (the stories' journals);
the same coded correction at acceptance, the same answered assumption (its trailing citation `(…)` aside) or the same
flagged term in two (`lesson.py`, `THRESHOLDS`). A finding's recommended place follows its target (`TARGET_PLACES`); its
evidence names each row's outcome and one contrast — the last story with a finding of the same target and none under
this key.
`factory.sh lessons` shows the candidates; the backlog run writes each one nobody was asked yet when nothing more can
run or the schedule changes while it waits (`factory.sh lessons --write` by hand). Front matter `kind: lesson`,
`lesson:` (question, finding, correction, assumption, term, refusal), `key:`, `stories:` (counted when asked) and `asked:`;
`## Evidence` names the stories and the records, finding rows or lines (an assumption: `answered in <source>`, one
count per source); `## Draft` (assumption) the sentence as answered; `## Options` the places, the recommended one
first, each with the skill that writes it — the description with its file where the questions' tag names one —, then
`not-now` and `never`. A question lesson keyed `<context>/pipeline` offers `factory` alone. It is answered like any record and holds no
story back. `never` stops the same candidate for good; `not now` lets it back under the next free id
(`<id>-2`) once its evidence holds more stories than `stories:`; a place lets it back once its signal came back in
`lessons.backAfter` stories more (profile, default 3) — the record says where it was placed and that it came back; a
place is written by the skill that owns it, never by the factory. At most `lessons.open` lesson records (profile,
default 5) stand open at a time, the most stories first; `factory.sh lessons` names how many `wait`.

### An issue text for the maintainers — `.dca-factory/issues/<target>-<signal>-<digest>.md`

A lesson answered `factory` (the pipeline got it wrong), `rule-library` (the method's rule suite could catch it) or
`knowledge-catalog` (the method's knowledge should have said it) is the maintainers' correction, not the project's.
`factory.sh lessons --issue <lesson>` writes its text (`MaintainerIssue` in the package) and prints it; a person sends
it — nothing leaves the machine by itself. A receiving repository's agent can work it off without the project:

```markdown
# <the pipeline | the rule suite | the knowledge catalog>: the same <signal> in <n> stories

target: factory | rule-library | knowledge-catalog
signal: question | finding | correction | assumption | term
stories: <n>
pipeline: dca-factory <version>, contract <n>

## What happened
<the kind of signal and how often, in general words>

## Shape
- <only the pipeline's own words: a question tag from its list, a default review perspective, a rule id of the
  method or the pipeline (`DCA-…`, `GATE-…`, `STAGE-…`, `RUN-…`), a domain or reason code>

## Proposed
<a stage rule or gate check | a rule with its cases | a catalog node — or the reason it cannot be one>

## About this text
<how it was made and that the sender decides what example to share>
```

It names no project, no story, no file path outside the pipeline and no word of the project's language: a context, a
term, an assumption, a perspective or a rule id of the project's own is left out, never paraphrased. The file name
carries a digest of the lesson's id, not its key.

## Requests — `.dca-factory/requests/<stamp>-<kind>.md`

What a person asks the factory to do from a page, a terminal or a view: front matter (`kind`, what it is about,
`option`, `from`, `by`, `asked`, `state`) and the person's words as its body; protocol, deleted once done, with a
journal (`journal.tsv`) and each process's output (`out/<id>.out`) beside it. The kinds, the states, when the
factory works a request, what it commits and what a skill does when it runs headless: `reference/requests.md`.

## What the factory is asked to be — `.dca-factory/backlog`, `.dca-factory/stop`, `.dca-factory/factory.json`

One desired-state record, written by the verbs and read by the runner between stages, between stories and within
two seconds of a wait — the same channel on every OS; a signal carries no meaning (only `down --now` interrupts).

| File | Written by | Means |
|---|---|---|
| `backlog` | `up` (lays it: `on by <who> at <time>`), `drain`, `down` (take it away) | the worker takes the backlog's stories while it is there; without it the worker waits and works only what is asked |
| `stop` | `down` (`down by <who> at <time> for <worker>`), `drain --down` (`drain … for <worker>`), a person's `touch` (empty) | `down`: the worker ends after its running stage; `drain` or empty: after its running stories, the last of them in a parallel run. A record `for` another worker asks nothing of this one; `up` takes a verb's record back, never a hand `touch` |
| `factory.json` | the process owner (`up`, the page's `up --requests`) | the worker it started: `pid`, `started`, `log`, `by`, `args`, `role` — `up`, or `requests` for the page's worker alone, which ends once the page is gone; `up` makes a running `requests` worker its own |

## Tests that existed before the story — `.dca-factory/evidence/<story>/.tests-baseline`

The plan gate runs before any stage of a story touches a test. In a git repository it records every
test file — found by name: `test_*.py`, `*Test.java`, `*Tests.cs`, `*IT.java`, `*.spec.ts`,
`*_spec.rb` and the like — as a git blob, once per story. The test, build and tidy gates compare
against it: a file that still holds every line it had, in order and outside a comment, has only
gained cases and passes. A file whose lines changed only around its assertions passes with a note: every
assertion statement it had — an `assert…`, `expect…`, `verify…` or `should…` call with its chain — is still
there, its words and literals in the same order, at most with more arguments (a type the test builds
gained a field) — or naming a type or a method the story renamed, under its new name. A rename is read from
the tree, never claimed: the old name was declared in the story's base tree and is declared in no source now,
the new one is declared now (without a base tree only a type counts); an old name that is still declared — an
alias — is no rename. The note names each pair and whether a context's glossary names the new one. A changed
expected value, a weaker matcher or a removed assertion is no such change, renamed or not. Any
other changed or removed line — or an added line that switches a test off, such
as `@Disabled`, `[Fact(Skip = …)]`, `@pytest.mark.skip`, `it.skip(` or `.only(` — fails `tests-kept`
unless it is **authorised**:

- the plan lists the file under `## Changed tests` and the story says `## Changed expectations`, in
  at least one list item a person wrote (a `{{…}}` placeholder or the template's prose is none) —
  the human released a story that changes that behaviour, and the plan found the tests (A); or
- the plan lists the file and its row cites an answered decision of this story — the plan stage found
  contradicting tests the story did not mention and asked once, with the list (B); or
- the story has an answered decision of stage `test` — a judge's conflict landed there.

When the runner brings the main line into a story's worktree (a resumed story, the integrate step), "existed
before this story" moves with the base tree: every test in the main line's tree is recorded as the main line has it,
and one the main line removed leaves the baseline. The main line's tree never holds the story's change, so a test
the story changed before the merge — committed by the runner's merge or not — is still compared against what it
was; in a worktree the gate never takes a test's version from `HEAD`, whose commits are the story's.

A listed file without either backing fails, and so does a changed file the plan does not list. Outside git the check is skipped and named, and so is a file whose recorded blob `git gc` has pruned. What it does not see: a test this story itself
wrote and later rewrote, and a test file named against the conventions.

## The change policy — `required:` in the stack profile

`story-gate.py --change` checks a change outside a story; `--staged` checks the Git index and refuses
when the working tree differs from it. The profile's `required:` line lists the checks that must
hold: `compile`, `architecture`, `format`, and each test command by its own profile key (`test`,
`test.<name>`, `e2eTest`), so an end-user suite that needs a running system can be declared without
every commit waiting for one. A required check fails when its command is not declared (at the build and tidy gates too) or — for
a test command — when no report written by the run shows an executed case. A required check outside
this run's scope (`--checks`) is reported as not run here, for a later scope such as CI to run; this
run does not fail on it. Once `required:` is declared, the policy decides: a check outside it that
ran red or ran nothing is reported, and does not fail the verdict.

A staged commit of the backlog alone — every path under the epics (stories, epics, decisions, findings), the
project's findings or what the pipeline writes itself (`.dca-factory/`) — changes no code, and its scope is the
profile's `checks.backlog:` line: checks and test commands by their own keys (`test` is the `test:` command
alone), nothing when the line is absent. A required check it leaves out is named as not run here, as above. One
path outside them, the profile included, and every check runs; an explicit `--checks` wins over the line. A name
the line carries that is no check and no declared test command fails the policy. The key needs file contract 26.
A staged commit of the installed pipeline alone — `.agents/factory/`, its commit hook and the tools' skill copies, its protocol
beside them at most — is an update of the pipeline: it runs no project check, since nothing the project builds,
runs or tests changed and the pipeline is verified where it is built. Beside the backlog it is a backlog commit,
beside code every check runs.

Without `required:` nothing is mandatory, and what runs still counts: a declared command that runs
red fails, a command that is not declared is skipped and named. So "skipped and named, never failed"
holds for what the project did not declare, not for what `required:` names. A gate that does not know
the key would pass what the project declared mandatory, which is why the key needs file contract 3.

## Scenario contract — for `--parity`

Markdown, one scenario per `## <id>` heading, with two lines under it:

```markdown
## scenario.thing.shown
Title: The reader sees the thing
Runs: always
```

`Title:` is the binding: a test report names the scenario by carrying the title verbatim as the
test's name (JUnit XML `testcase/@name`, TRX `UnitTestResult/@testName` — a display name in both).
`Runs: always` is mandatory in every implementation; any other value names the configuration the
scenario is bound to, and a run that skips it is reported as *not proven here*, not as passed. The
parity config is flat `key: value`, paths relative to the config file:

```
scenarios: spec/scenarios.md
implementation.first: first/build/test-results/e2e/*.xml
implementation.second: second/tests/E2e/TestResults/*.trx
```

The check reads whatever reports match: delete stale ones, or point the glob at one run's output,
before trusting the verdict.
