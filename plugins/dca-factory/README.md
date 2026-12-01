# dca-factory

The **delivery pipeline** for a Domain-Centric Architecture project, in three parts: a **project
description** (what is to be built), a **backlog** of epics and stories, and a **runner** that works
through them — six stages with file hand-overs, each working from the brief the factory writes for it, a deterministic story gate between them and
one orchestrator. How it grew, version by version: [`CHANGELOG.md`](CHANGELOG.md).

```
dca-factory.profile.yaml   the stack profile — the person's, committed; the one fixed path
dca.profile.yaml           the method's configuration — places and conventions, every key optional
product/                   what is to be built and what holds (people write it, the gate keeps the spec)
  overview.md              what, for whom, surfaces, qualities, what it is not
  tech.md                  stack, frontend approach, persistence, runtime, integrations, version policy
  domain.md                the designed cut: contexts, subdomain types, relationship patterns and why
  spec/                    what holds: journeys.md · <context>/scenarios.md · <context>/glossary.md
  epics/<epic>/epic.md · <story>/story.md · <story>/decisions/<nn>.md · <story>/findings.md
  discovery/<topic>/       research and proposed epics
.agents/factory/           the installed pipeline (gate, cli, runner, hook) — factory-update owns it whole
.dca-factory/runs/<story>/ the run's protocol: hand-overs, marks, journal — disposable
.dca-factory/worktrees/<story>/  the runner's checkout for one story, on its branch story/<id> — gone once integrated
docs/                      what exists and why — written after the code; generated maps live here
```

One owner per place. `product/` is the people's: the description, the epics with their stories and,
in each story's folder, its decisions (questions a stage asked, a human's answers, acceptances). A story
carries its own state — `status: draft | approved | adopted | superseded` is the person's line;
`status: delivered`, `delivered:` and `delivered_by: gate` are the gate's, built or adopted alike. A story a
person built is delivered by hand — `factory-cli.py --deliver-by-hand <story> --by <who>` writes
`delivered_by: hand:<who>`, a claim the views show as such — and `factory-cli.py --prove <story>` has the adopt
path check it. `.dca-factory/` is
protocol: delete it at any time and the factory still knows what is delivered and what was decided;
what is lost is history — hand-overs, the journal, the tokens. Every place has its default and is moved
in the method's `dca.profile.yaml` (`root:`, `overview:`, `tech:`, `domain:`, `spec:`, `epics:`, `discovery:`);
the factory's profile names a place only where the factory deliberately differs (`runs:` is its own).

**Stories are changes; the spec is what holds.** `product/spec/<context>/scenarios.md` holds every
criterion that holds today in the story's own shape — a scenario under its rule, or a line — with one
`Test: <selector>` line each, and no state. The plan stage derives a story's delta against it
(`## Spec delta`: added, changed, removed, a renamed rule); the test gate checks it, and every change or
removal of what holds needs a person's sentence — the story's `## Changed expectations` or an answered
decision. The gate that delivers merges the delta, after the acceptance where there is one. Nothing
else writes a spec's scenarios; the delivered story is history from then on. `factory-cli.py
--spec-check` holds every delivered story's criteria to the spec.

`product/` holds intent, written before the code and read as a story's input; `docs/` holds what
exists, written after the code by people and by the document stage. Where the two meet — the designed
`product/domain.md` against a map generated from the code — a difference is a finding, not a
duplicate.

## A foundation, an inflow, the cycle

```
foundation   describe · set up                              once, and when something moves
inflow       discover — beside it a wish, a finding, a journey     when there is new work
cycle        backlog → run → decide → delivered             with every story
                      └ plan → test → build → tidy → judge → document
```

| Part | Step | Agent | What it does |
|---|---|---|---|
| foundation | describe | `/dca-describe`, `/dca-describe <change>` | the project description; a change in your words later |
| foundation | set up | `/factory-setup`, `/factory-update` | runner, gate, hook and stack profile — only what is missing |
| inflow | discover | `/factory-discover <topic>` | the problem worth solving, proposed epics with their outcome events — one way into the backlog beside a wish (`/factory-run <your words>`), a finding and a journey |
| cycle | backlog | `/factory-backlog epic <id> --from <report>` · `stories <epic>` · `release <story> …` · `journey <epic>` | an epic from a released proposal, its stories as drafts, their release, the journey that guards a delivered epic |
| cycle | run | `/factory-run [<story>]` | the six stages with a gate between them |
| cycle | decide | `/factory-decisions [<story>]` | questions a stage may not decide, acceptances |
| cycle | delivered | `/factory-status` | what is delivered — stories, epics, outcome events; delivered is not shipped |

Above the cycle, slower: an epic names its outcome event, delivered shows whether it happens, and that can start
the next discovery. The rulebook (`factory.sh rules`) stands beside the three parts, to look up.

The description is not part of the cycle: it is amended in parts by the step that found the reason — a
structural answer (`/factory-decisions`), the document stage (glossary, map), a released description change
from a discovery, a new capability (`/dca-add` writes its `## Stack` line).

## Four ways to drive it

One factory, four places to drive it from. They read and write the same files, so you can start a story in one
and answer its question in another:

| From | Start with | Fits when |
|---|---|---|
| **an agent session** — Claude Code, Codex, OpenCode | `/factory-run`, `/factory-status`, `/factory-decisions` | you work beside it and want the conversation: a wish in your words, a question explained |
| **a terminal or CI** | `bash .agents/factory/factory.sh run --tool claude` | it should run unattended, one process per stage, in the story's worktree |
| **a browser** | `bash .agents/factory/factory.sh up --serve` | the factory runs in the background and you steer it from a page — release, answer, accept, stop — without a session |
| **the cockpit** — Claude Code only | `/factory-cockpit` (the `dca-factory-cockpit` plugin) | you want the cycle in a pane beside the session and what waits in a band above the prompt |

The session runs the stages in your session, the other three through the runner. `factory.sh status` and
`factory.sh follow` show where any of them stands, whoever started it. The browser is
[the factory without a session](#the-factory-without-a-session); the cockpit has its own README in
`dca-factory-cockpit`.

## Install

```
/plugin marketplace add domain-centric-development/dca-marketplace
/plugin install dca-factory@dca-marketplace
/plugin install dca-core@dca-marketplace          # the method: the description skill, the skills the stages take their craft from
```

Then, once per project:

```
/factory-setup
```

It checks each part and does only what is missing, in any order relative to the code: the project
description (through `dca-core`'s `dca-describe`, where installed — the factory writes no template of
its own), a git repository (`git init` on your confirmation), the runner, and the stack-profile
lines for what the code has gained since. A second run says what is there and writes nothing; an
installed pipeline is `/factory-update`'s to replace.

```
/factory-setup → /dca-new → /factory-setup → /factory-backlog → /factory-run    description first
/dca-new → /factory-setup → /factory-backlog → /factory-run                     code first
/factory-setup                                                                  an existing project
```

Underneath it runs the same command a terminal or CI uses:

```
bash <plugin>/skills/factory-run/scripts/factory.sh setup --tool claude
```

`--tool codex`, `--tool opencode` or `--tool all` instead, for a project used with those. Setup
needs a git repository and stops without one. It detects the build from the **presets**
(`skills/factory-run/templates/presets/`: one flat file per build tool, browser runner, formatter
or rule package it recognises — the files that give it away and the profile lines it writes) and
leaves a command no preset detects *out* rather than writing a placeholder the gate would try to
run. A new stack is one more preset file, no change to the script. It names a **carrier** — the skill a
stage takes its craft from, `carrier.<stage>:` in the profile — only where that skill is installed beside
the pipeline (`dca-modelling` where the project has the DCA rule packages — no guard: the rule suite holds the
invariants at the gate, and a project that wants one names `carrier.guard:` itself; `frontend` as `carrier.frontend:` where it has a browser surface — build and tidy apply it to
every page, template, stylesheet and client script, in the styling method and for the browsers `tech.md` names; `ubiquitous-language`, `context-map`, `testing` (the test stage's craft, which points to `e2e-testing` for the browser)
wherever they are installed) and installs it in the same run. The skills go into the tool's skill
folder as **copies** when the source is a plugin cache (the marketplace install: a cache folder is
versioned and removed some time after an update, so a link into it would go stale) and as **links**
when it is a checkout (a clone of the marketplace, or `FACTORY_PLUGIN_DIR`: an edit is live);
`--copy` and `--link` name the other one. Check the files it wrote before the first run:

```
dca-factory.profile.yaml     your build and test commands, one per test source set
.agents/factory/story-gate.py            the gate, callable from a terminal and from CI
.agents/factory/factory-cli.py           what shows and coordinates — status, help, usage, the checkout — beside it
.agents/factory/dca_factory/             the package both are entry points of (stdlib only, no bytecode written)
.githooks/pre-commit                     the change check on what every commit contains (core.hooksPath)
.githooks/reference-transaction          gives back the main line's lock a commit held, as its ref update ends
```

## The project description, before the first story

The description skill writes `product/overview.md` and `product/tech.md` with you, one question per
heading: what is built and for whom, through which surfaces, how it works (where state lives, what
is persisted), how it looks, the qualities it needs, what it will not do — and the stack, the
frontend approach, the persistence, where it runs, what it talks to, how versions are chosen. The
designed domain, `product/domain.md`, is optional; it holds the contexts and how they relate, and each designed
context's terms, operations and events go into its own glossary, `product/spec/<context>/glossary.md`, from the
moment it is designed. Decisions only, no code design. It also writes a
line into `AGENTS.md` that makes every implementation — a stage or a person in a session — read the
three files first. `/factory-backlog` writes nothing while product or tech is missing, and reads
all three before it writes a story; the plan stage plans within them and the judge stage reports a
change that contradicts them.

## Your first story

Where the problem itself is not clear yet, `/factory-discover <topic>` comes first: it writes a report with
sources and proposes epics, each with its outcome event, and the backlog takes the one you release.

```
/factory-backlog
```

(Installed as a plugin, the skills are namespaced: `/dca-factory:factory-backlog`. The bare
`factory.sh` and gate commands below are the same in every tool.)

Say what the behaviour is. It writes `product/epics/<epic>/epic.md` and one story, asks for the four
epic fields rather than inventing them (`intent`, `goal`, `metric`, `domain_contact`), and leaves
the story `status: draft` until you release it — the one check no script can replace.

```
/factory-run
```

Six stages, a gate between them, one hand-over file each under `.dca-factory/runs/<story>/`. It stops and says
so when a stage escalates, when the judge finds the *story* wrong, or when three rounds did not
converge. The stages run in your session — a subagent each, where the tool has them. One process per
stage, outside the session, is the runner, and it runs only when you start it:

```
bash .agents/factory/factory.sh run --story STORY-1 --tool claude
```

**Every story in a worktree of its own.** The runner gives each story a git worktree under
`.dca-factory/worktrees/<story>/`, on a branch `story/<id>` made from the checkout's branch. The stages
change code there and nowhere else; what is state stays in the main checkout and the worktree sees it
through links — the stories with their decisions, the run folder, the pipeline, the skills — so a
question a stage writes, an answer you give and the status all read one place. When every gate passed
(and a person accepted the story, where one is asked), the **integrate step** merges the main line into
the story's branch, squashes the story to one commit (`feat(<context>): <title>`, the story's id in the
body), runs the gate once more on that tree, and fast-forwards the checkout's branch to it — where the main line
moved meanwhile (your commit, another story), it merges again; only then is the story delivered, what the delivery
wrote (the story's folder, the merged spec) is committed beside it, and its worktree and branch go. While the
runner integrates, `factory.sh status` shows the story running at `integrate` with its clock. Where git stops on a conflict — two stories changed
the same lines — the integrate stage makes both changes hold, and the runner commits. Where the
checkout cannot take the commit (you changed the same file there, or switched branches), the story stops
and says so; `factory.sh run --story <id> --from integrate` takes it up again. A repository without a
commit, a detached HEAD, or a story begun in the checkout before it had a worktree run in the checkout as
before. An IDE opens a story's worktree as a project of its own. A story you set `superseded` loses its
worktree and branch when the runner next starts.

**A human looks before it counts.** With `acceptance: pages` in the profile (`factory-setup`
proposes it where the product has web pages; `all` for every story, `none` for none), a story with
something to see stops after the last gate instead of being delivered: an acceptance record
`<story>-accept-<n>` lists the criteria with their tests and the profile's `run:` command, the gate
exits 3 and the story waits in its worktree, holding no slot — the next story runs meanwhile; its code
reaches the main line only once you accepted it. Answer it through `/factory-decisions`: *accepted*
delivers it; a correction goes into **the same story**, which runs again from plan and is asked
again. A story delivered earlier is taken back for a correction the same way, through
`/factory-decisions` — not while another story holds the checkout, and after an acceptance only to add what the
story left unsaid (changing a criterion is a new wish, a new story). Stories name page sizes by the
table in the product description (`s`, `m`, `l`, `xl`), never in pixels.

Several stories are one command. It runs them in dependency order — and an epic's `depends_on:` before
its stories — runs past a story that waits for a decision or an acceptance, and with `--watch` picks that
story up again at the stage that asked, once the answer is written (`--max-stages` caps the agent
invocations, `.dca-factory/stop` ends it). Any other stop ends the run, unless `--keep-going` is given: then the
stopped story and what depends on it are skipped, the run goes on with what can start and ends when nothing more
can — unattended, nothing needs to start it again. `--parallel <n>` (or `parallel: <n>` in the profile,
`FACTORY_PARALLEL`) runs up to `<n>` stories at once, each in its worktree, every line of the run named by
its story; a slot counts a story with a running stage, so one that waits holds none. Among the stories
that may start, one with a worktree goes first, then the order, and between stories of one epic the one
whose context no running story changes. With `--parallel`, `--max-stages` and `--story-budget` count per
story process:

```
bash .agents/factory/factory.sh run --tool claude --watch
bash .agents/factory/factory.sh run --tool claude --parallel 2
bash .agents/factory/factory.sh run --tool claude --keep-going
```

What each story and stage cost — tokens per invocation from the tool's own report, summed across
rounds and restarts, for runner stages and for in-session stages alike (those through
`--stage-start`/`--stage-end` marks, read from the session's own log); `--story-budget <tokens>` on
`run` stops dispatch at a limit:

```
bash .agents/factory/factory.sh status --usage
```

```
/factory-verify
```

Two modes: **observe** the run that just happened — the stages' claims against the repository, the
gate reports and the run journal — or — for whoever changes the pipeline — **check the machinery** itself against throwaway fixtures
(every gate check, the runner's loop and the install shapes). Either way it reports three things: what
did not hold, what held, and what it could not observe. The last one is not decoration: a check
that was not observed is not a check that passed.

## The factory without a session

The factory can run as a process of its own and be driven from a browser — with any tool the profile names,
because it needs nothing but its files and the runner:

```
bash .agents/factory/factory.sh up --serve      # the factory in the background, and its page
bash .agents/factory/factory.sh request wish "show the newest books first"
bash .agents/factory/factory.sh requests        # what was asked and where each stands
bash .agents/factory/factory.sh drain           # no new story; the running ones finish, it stays up
bash .agents/factory/factory.sh down            # ends after the running stage, on every OS
```

A first session in the browser, from a project with the factory set up:

1. `factory.sh up --serve` turns the backlog on, starts the factory and prints the page's URL, token included —
   open it.
2. Write a wish: the factory writes it as a draft story. Release it, or any other draft, and the backlog runs it.
3. When a story waits — a question, an acceptance, a lesson — the decide tab shows it; answer it there.
4. `factory.sh drain` — the page's stop button — turns the backlog off: running stories finish, no new one starts,
   the factory stays up until `up` takes stories again; `drain --down` brings it down after the last of them.
   `factory.sh down` ends it after the running stage; `down --now` interrupts that stage too.

`serve` alone opens the page with the backlog off: your presses are worked — a wish written, an answer recorded,
a story run now on request — but the backlog starts no story by itself until `up`. `--port <n>` names the port,
`--open` opens the browser, `serve --stop` ends a page in the background.

`up` starts `run --watch --stay` outside any session and names a factory that is up already instead of starting
a second. `serve` prints a URL on 127.0.0.1 — each checkout on a port of its own, a token per start — with the
cockpit's tabs; every press there writes a **request**, the same file `factory.sh request` writes: a wish, a
release, an answer, an acceptance or a correction, a description change, a discovery, a story to run now, a stop.
The factory works the requests before its next story and between the stages of a running one, each with the skill
a session would run, headless, and commits what it wrote. A skill that has to ask a person writes a decision record
— beside the story, or under `product/decisions/` — and the request waits until it is answered on the page or in
any session. `reference/requests.md` in the `factory-run` skill has the details.

### Your own theme

The page comes in the factory's look; a project gives it its own by overriding a few variables. Copy
`templates/theme/theme.example.css` from the `factory-run` skill to `.dca-factory/theme/theme.css` and change what
you need — `--brand` alone recolours the page, the states keep their own colours in two tiers — a palette of meanings
(`--success`, `--warning`, `--danger`, `--info`) and the uses that default to it (`--ok`, `--pass`, `--wait`, `--stop`,
`--fail`, `--run`), so one place changes alone where it should — `--bar` and `--bar-ink` make the top bar light or dark per scheme,
`--logo: url(/theme/logo.svg)` puts your logo in the bar (a second one under `:root[data-scheme="dark"]`), a
`favicon.svg` beside it becomes the tab's icon, and `--display`, `--body`, `--mono` take a system face or one of your
own (`@font-face` with `url(/theme/<face>.woff2)` beside it). The page links the file after its own style, so a plain
`:root { … }` wins; each light/dark colour is one `light-dark()` declaration. `--density` makes the page denser
(`.85`) or airier (`1.15`): every space is a step of a 4 px scale times it. The folder is committed — setup lets it
into git beside the story journals — and survives `factory.sh update`.

`factory.sh serve --fixture all-states` serves the real page against canned views that hold every state — draft,
running, waiting, stopped, delivered, superseded, a wish in each of its states — and writes nothing; `#components`
on any page is its pattern library: every component in its variants, by level, in your theme. The page is built from
those components alone (`delivery/adapter/incoming/web/page_ui.py`, one BEM block each, a factory state as `data-state`), and
`unit/test_page_components.py` holds it so.

## One entry point

`factory.sh setup` puts the runner next to the gate, so everything a person does with the pipeline
in a project goes through one script. Its verbs mirror the skills — `/factory-x` in an agent and
`factory.sh x` in a terminal or CI do the same thing; the skill adds the conversation:

| Command | Skill | Does |
|---|---|---|
| `factory.sh setup [--tool <t>] [--copy\|--link]` | `factory-setup` | installs the pipeline where it is not — copies from a plugin cache, links from a checkout, unless named; on an installed project it only reports |
| `factory.sh setup --check` · `--write [--replace <key>]` | `factory-setup` | what detection finds against the profile · add the keys it lacks, never overwriting a value a person wrote |
| `factory.sh backlog [--check]` | `factory-backlog` | every story's state and the next one · the plan gate's backlog checks over every story; it never works the backlog off |
| `factory.sh run [--story <id> [--from <stage>]] [--watch] [--keep-going] [--parallel <n>]` | `factory-run` | one story through the six stages in its worktree, from where its files say, then integrated · `--from` names the stage (or `integrate`) and starts a new count of rounds · without `--story` every story in dependency order, waiting for answers with `--watch`, past a stopped story with `--keep-going`, up to `<n>` at once with `--parallel` |
| `factory.sh status [--all] [--story <id>] [--epic <id>] [--live] [--format md\|json] [--usage] [--refusals] [--brief]` | `factory-status` | what runs, what waits for you, what comes next and the totals · `--all` the backlog by epic with times and tokens · one story's words, criteria, passes, stages and decisions · one epic with its stories · every token class per stage · the gate refusals, form against substance |
| `factory.sh decisions [--story <id>]` | `factory-decisions` | the decision inbox |
| `factory.sh lessons [--write] [--issue <lesson>]` | `factory-decisions` | what keeps coming back across the stories · write it as records · an issue text for the maintainers |
| `factory.sh follow [--story <id>] [--once]` | *(the page, the cockpit)* | what the running stage reads, edits and runs, as it happens — whoever started it |
| `factory.sh rules [--stage <s>] [--kind <k>] [--story <id>] [--format md\|json] [--check]` | *(the page, the cockpit)* | every rule the gate checks, the runner decides and a stage is told, by id, in each kind's flow and track — where an outcome sends the story, how often each rule refused in the project's journals, and with `--story` which rules its last gate runs reported and how the story ran along its track; generated from where each rule is written, `--check` holds the rulebook itself. The page's rules tab reads it three ways — a stage, the checks against the stages, a story's run — and opens every rule in a drawer |
| `factory.sh up [--serve] [--port <n>]` · `drain [--down]` · `down [--now]` | *(the page, the cockpit)* | the factory as a process of its own, until `down` · `--serve` the page too · `drain`: no new story, the running ones finish, it stays up |
| `factory.sh serve [--port <n>] [--open] [--fixture <name>]` | *(the page)* | the factory in a browser on this machine alone, every press a request · `--fixture all-states\|empty` against canned views, writing nothing |
| `factory.sh request <kind> …` · `requests [--retry\|--drop <id>]` | every skill a request runs | one request the factory works before its next story · what was asked and where it stands |
| `factory.sh help [--format md\|json]` | `factory-help` | the flow and where this project stands in it, every command in its agent and its shell form, the marks, the files — before the pipeline is installed too |
| `factory.sh update [--from <dir>] [--copy\|--link] [--adopt <skill>,…\|all]` | `factory-update` | the newest pipeline found, same tools; the mode the project has, or the one named; `--adopt` takes over a method skill's copy the install did not make, which every later update then refreshes |
| `factory.sh verify --story <id>` · `--fixtures` | `factory-verify` | observe a delivered story · check the machinery |
| `factory.sh check [--staged] [--checks "<c> …"]` · `--parity <config>` | *(hook, CI)* | the profile's checks outside a story, as the commit hook runs them · several implementations against one scenario contract |

All of them run as `bash .agents/factory/factory.sh …` from the project root. The gate stays a
Python script underneath; what shows and coordinates is `factory-cli.py` beside it, and the stage
skills, the session-start hook and the runner call the one that answers — the gate for a check, the
cli for a view, a mark or a claim.

## How to update a project

The plugin holds the skills; the project holds copies of the gate, the runner and the hook, pinned
in git, so the commit hook and CI run without the plugin and a reviewer sees which pipeline governs
the project. A newer plugin reaches a project when it is updated:

```
/factory-update
bash .agents/factory/factory.sh update [--from <plugin>/skills]     # the same, without a skill
```

It finds the newest pipeline on the machine (`--from`, `FACTORY_PLUGIN_DIR`, the project's skill links,
Claude Code's plugin cache), hands over to *that* pipeline's runner — so a release that adds a file
the project needs puts it there — for the tools the project already uses, and reports the versions
and whether the profile's `contract:` line has to be raised. A story or an epic without `created:` gets one,
once, from the commit that added its file (`factory-cli.py --backfill-created`; never over a value there), so the
backlog reads newest first. It commits nothing and leaves the profile; at its end it names `factory.sh setup --check`, which lists what the project gained since
(a browser runner, a formatter) as profile lines to confirm.

Skills are held one of two ways. The install picks by the source, the update keeps what the project
has unless `--copy` or `--link` names the other:

- **Copies** — the default from a plugin cache (`/plugin install`): the project's own, committed with it,
  so every clone delivers stories without the marketplace, with exactly this pipeline; the update
  refreshes them. A cache folder is versioned and removed some time after an update, which is why a
  link into it is not the default; `setup --link` makes one anyway and says so.
- **Links** — the default from a checkout (a clone of the marketplace, `FACTORY_PLUGIN_DIR`): always
  current, machine-local, kept out of git by the install itself — one `.gitignore` line per link, never
  the folder. A clone gets them back with `factory.sh update`; a link that points nowhere is named by
  `status --brief` (the session's start) with the update that relinks it.

The install manifest `.agents/factory/gate.installed` records, per tool folder, the mode, the kind of
source and every entry the install made (a `skills:` line), and is committed in both modes; `update`
reads its folders and modes from it alone and says the difference it made. Only those entries are the install's to replace or
remove: a skill of the project's own — even with a pipeline skill's name — is never adopted or
overwritten, and a copy from before the list is taken over only when it is byte for byte the
pipeline's. For Claude Code the install also says that, with the plugin enabled, the same skills are
listed a second time as `dca-factory:<skill>`; the project's entry is the one a session and a runner
stage use.

`factory.sh status --live` says when the project is behind the pipeline it found.

## A session that starts knowing where things stand

`setup` writes a section into `AGENTS.md` (between `<!-- dca-factory: start -->` and `end`; only
that block is replaced on an update) telling any tool to begin a session with the gate's
`--status --brief` and to ask what to do. For Claude Code it also adds a `SessionStart` hook to
`.claude/settings.json` that puts those lines into the session's context, and allows the reading
commands (`status`, `decisions`, `backlog`, `setup --check`, `verify`) without a prompt, removing
what an older install allowed under verbs that are gone. Skills use `factory.sh` for everything that
starts no tool; `run` starts a tool process per stage, so no skill runs it and the runner refuses it
inside an agent session (`FACTORY_ALLOW_NESTED=1` to force).
The first message — even "hi" — then gets the state and the choices.

The runner's own processes get a fixed allow-list instead: the gate, the cli, the commands the profile
declares, and the ordinary reading tools (`grep`, `cat`, `head`, `tail`, `ls`, `diff`,
`git diff`, `git ls-files`, `git apply --check`, …), and `git rm` for a file the plan removes — `factory.sh run
--dry-run` prints it as `shell allowed`. No other head that writes or runs is on it (`rm`, `sed -i`, `xargs`, `find -exec`, `echo >`, `printf >`, `mkdir`, a script on
stdin): a stage lists with Glob, searches with Grep and changes files with the editor tools.

## How to see where it stands

From any session in the project — beside a running `run --watch` too, since it only reads:

```
/factory-status
bash .agents/factory/factory.sh status          # the same, without a skill
```

Short: what runs — story, stage, round, since when; what waits for you — a story to accept, a question to
answer (with its record), the drafts to release in one line, a story that stopped — each with what to do; the
next stories in the schedule's order, the first five, then `… n more ready · m blocked`; one line of totals; then
what comes next and the options for more. `--all` shows the whole backlog grouped by epic — the newest epic first,
its newest story first (`created:`), one row per story with its state, stage, passes, when it started and was
delivered, how long its stages worked and its tokens. The same files give the same text: times are UTC stamps and
durations from the journal. `--live` adds what the clock says (how long ago, the running stage's last activity,
the worker, a listening session, a newer pipeline on this machine). `--story <id>` shows one story: its own words
and its criteria as scenarios, its passes — a correction after acceptance is a pass of its own — its stages and
its decisions. `--epic <id>` shows one epic: intent, goal, outcome event, domain contact, its own text and its
stories with their state, newest first.

In a terminal the marks are `!` look at it · `?` answer · `✗` stopped · `▶` running · `✓` delivered ·
`·` nothing to do, in colour where the output is a terminal (`--color always|never`, `NO_COLOR`).
`--format md` renders the same rows as Markdown tables with 👀 ❓ ⛔ ⏳ ✅ ➖ — what a session shows —
and `--format json` for tools. Every epic with an `epic.md` is listed, also before its first story (its next
step is `/factory-backlog stories <epic>`), with its title, goal, outcome event and discovery link; the JSON also
carries the project description as it stands — each part present or missing, its missing and empty headings — and,
whatever the text shows, the whole model: every row, the epics newest first, the queue in the schedule's order
(`queue`), the delivered stories newest delivery first (`delivered_order`); the views show these orders as given.
`factory.sh discover --list [--format json]` lists every discovery topic with its proposed epics, which of them
are epics already, and its proposed description changes. In Claude Code, the optional `dca-factory-cockpit` plugin
draws all of it as a cockpit; the files and these commands stay the source.

## A model per stage

```yaml
model.claude.tidy: <model>        # in dca-factory.profile.yaml
model.claude: <model>             # the default for every other stage of that tool
```

Keys are bound to a tool, because a model name means nothing to another one: a profile written for
Claude does not break a colleague's Codex run, and the gate refuses an unqualified `model.tidy`. The
runner passes the value as the tool's model flag (`--model`, `-m`); a `--model` in
`FACTORY_<TOOL>_ARGS` overrides it for one person, and the run says so. A custom `FACTORY_TOOL_CMD`
gets it as `FACTORY_MODEL`. In a session, a subagent can run on it; the session's own context cannot.
`factory.sh status --story <story>` names the model the stages ran on — per stage where they differ — and marks a
request that did not reach a stage. Without a key, Claude stages run on `opus`, never on whatever model the
person last chose in a session; Codex and OpenCode take their own default. Which stages can run cheaper is the
project's to measure.

## Two contexts per story: one builds, one checks

By default `factory.sh run` starts a story in two processes. The **builder** carries plan, test, build and
tidy and runs each stage's gate itself; the runner then checks that the red proof exists and runs the
build and tidy gates again, so a process that skipped a gate is stopped, not trusted. The **verifier**
carries the judge and — only on `verdict: pass` — the document stage, which starts on what the judge has
just read; it runs the document gate itself and the runner runs it again. The builder and the verifier
are never one process: the judge's independence from the builder is the point of the split. An
adoption's verifier is the judge alone. Per-stage model keys do not apply to a shared process;
`model.<tool>` does.

```
stages: separate                                                        # in dca-factory.profile.yaml: one process per stage
bash .agents/factory/factory.sh run --story STORY-3 --separate-stages   # the same, for one run
```

One process per stage is the profile's `stages: separate` or `--separate-stages` for a run;
`FACTORY_SHARED_BUILDER=0` or `FACTORY_SHARED_VERIFIER=0` separates one half, and `run --shared-builder` or
`--shared-verifier` shares that half again for one run (without either, they change nothing). Measured: the shared builder
cost 31 % less on one story at the same verdict, and on a smaller model it was the variant that delivered
every story where the separate stages stopped one on its third round.

## Following a running stage

```
bash .agents/factory/factory.sh follow                   # the stage in flight, one line per tool call, as it happens
bash .agents/factory/factory.sh follow --story STORY-3   # that story's stages
bash .agents/factory/factory.sh follow --once --format json   # the last lines, for a view such as the cockpit
bash .agents/factory/factory.sh follow --story STORY-3 --process builder --once   # one process, also long after
bash .agents/factory/factory.sh follow --story STORY-3 --all  # every process of the story, in the order they began
```

Every stage writes its tool's output as it happens — Claude's `stream-json`, Codex's `exec --json`,
OpenCode's `run --format json` — to `.dca-factory/evidence/<story>/<stage>.<time>.out`. `follow` reads
the newest of them and prints what the stage reads, edits and runs, its answers and, at the end, its turns
and cost. It works for any run, whoever started it — a session, a shell, a worker, a scheduled job — and
starts nothing. The cost per stage is read from the same file's last event. The outputs stay beside the story,
so a delivered story's processes can be read afterwards; in a shared builder or verifier each stage it begins is a
heading (`── test`). A call that failed is `✗ <reason>`; one the tool denied because nobody could grant it is
`✗ denied: …` once the process ended, and the result line counts them (`3 denied`).

## What a stage is told

Every stage prompt names the stage, the story, its brief and where things are — the stack profile, the story's run
folder, the knowledge skill's catalog, the reports of an earlier round — and `factory-cli.py --contract
<stage>`: the exact shape the gate holds that stage's file to, in a page, from the gate's own constants,
so a stage reads that and never the gate's source. Nothing else: what a session does with those paths
is in its brief — `brief/every-stage.md` and `brief/<stage>.md` in the story's evidence folder, built from the
workflow's frames and rule files (`factory.sh brief <story> <stage>` prints it); the hand-over's block names
it (`brief: <digest>`) and the gate after the stage compares (`GATE-BRIEF`).
A stage that runs its own gate runs it with `--brief` (what passed is one line, what did not stays
verbatim). Before the document stage the runner writes the stage's file as a skeleton
(`factory-cli.py --document-skeleton <story>`) with every changed path and run file root-relative under
`## Paths`, so a cited path is copied, never retyped package-relative — the one refusal that cost the
document stage its rounds on Sonnet.

## What a stage may not write

A stage reads the pipeline and writes code, its hand-over and its question. It never writes what proves its work
or what judges it:

- **The evidence** — the journal, the red ledger, the snapshots and changed-files records, the base tree, the
  story's digest, the round count, the tools' output — lies in `.dca-factory/evidence/<story>/`, beside the run
  folder. The gate and the runner write it; the run folder keeps the hand-overs.
- **The pipeline and the skills.** Claude Code gets `.agents/factory/`, the evidence folder and the skill folders
  as folders to read, under a deny rule for every editing tool (`Edit(//<path>/**)`), in the checkout and in a
  worktree alike; Codex, which reads everywhere, is given only the folders it writes. A change a stage makes
  under `.agents/factory/` anyway is not hidden as the pipeline's own: the next gate refuses it (`pipeline`).
- **What judges it.** The stack profile always, and whatever the profile's `guarded:` globs name — the commit
  hook's folder, the architecture suite's rule selection, its test classes. A stage changes one of them only where
  the plan announces it under `## Guarded changes`, with a reason (`GATE-GUARDED`); every other guarded path is
  denied to the tool's edits, and a change nobody announced is refused (`GATE-PIPELINE`).
- **The hash.** `gate.installed` records a SHA-256 over the installed files. The runner reads it when a run and
  every story start — a pipeline that is not the installed one starts nothing, a newer one an `update` installed
  while the runner waited is the one the next story runs on — and compares it again before every gate it runs; a
  stage that rewrote the gate stops the run there (exit 7, `pipeline-changed` in the journal, the stop file
  set). `factory.sh update` installs the pipeline again.
- **The story and the answers.** The story file and every decision's `## Answer` are the person's. A stage window
  records their digest at its start and compares at its end (the runner, or `--stage-end` in a session); a stage
  that answered its own question or set its story's `status:` stops the run (exit 7), and the story stays
  stopped — the gate refuses it (`owned`) — until a person looked and runs `factory-cli.py --owned-confirm
  <story>`. `by:` stays free text: the digest is the proof, not the name.

**Story text from outside.** A story names where its text came from: `source: person` (the default), `tracker` or
`import` — `/factory-backlog` writes the last two for a story pasted from a tracker or imported. A story whose text
did not come from a person runs every stage untrusted: offline, without web tools, and without any environment
variable whose name holds `TOKEN`, `SECRET`, `KEY` or `PASSWORD`. Only the tool's own sign-in stays, or it could
not start.

**A contradiction is a stop, not a fix.** Where the story, the plan and the tests cannot all hold, a stage ends
with a question and a `contradiction:` line, and never edits a test or the plan to make them fit. The runner
counts such stops apart from failures. A refusal that repeats the one before — same stage, same failed checks,
same failing tests — gets one fresh start from the story and the gate's report; refused the same way again, the
run stops for a person.

## How to see what a story cost

The runner records every stage's tokens; nothing else is needed.

```
bash .agents/factory/factory.sh run --story STORY-1 --tool claude       # or without --story, --watch
bash .agents/factory/factory.sh status --usage --story STORY-1
```

```
story/stage              runs measured     input  cache read cache write   output   cost $
STORY-1/plan                1        1        18      419063       32121     2596     0.24
STORY-1/test                1        1        18      411307       24978     2386     0.21
STORY-1/build               1        1        16      359248       23996     1977     0.19
STORY-1/tidy                1        1        14      306109       23342     1796     0.17
STORY-1/judge               1        1        16      367718       28256     2806     0.21
STORY-1/document            1        1        20      471299       27528     3275     0.24
STORY-1 total               6        6       102     2334744      160221    14836     1.26
```

A small story on a small library, one round, Sonnet. Almost everything is cache read: every stage
starts fresh and reads the skill, the story and its predecessor's file again.

- A shared builder or verifier is one process with one report. `status --story` shows its stages
  beneath it — `· plan`, `· test`, … — split where the process loads each stage's skill: time and
  input and cache tokens as the stream recorded them, output and cost shared out (`≈`) by what each
  stage wrote and by the tokens' relative prices. The parts add up to the process's line;
  `status` names the stage a running builder is in (`builder · test`).
- A Claude stage runs headless: a call its allow-list does not cover — a loop, a variable, `$(…)`, a path
  outside the project — is denied, and the stage spends a turn on another way. `status --story` counts
  them per stage and per part (`notes`) and lists each call under *Denied*; the stage prompt names what stays refused.
- `runs` counts invocations, repeat rounds included; `measured` those the tool reported on. The
  difference is shown as "without a usage report" — unknown, not zero.
- Leave out `--story` for every story. `factory.sh backlog` shows each story's total in one line.
- `factory.sh status --refusals [--story <id>] [--format json]` counts the gate refusals per story from the
  journal — the runner's (`by=runner`, or no `by`) apart from the stages' own self-checks — and each as *form*
  when every failed check is about how a hand-over is written (`FORM_CHECKS` in the gate: `files-listed`,
  `story-pass`, `tests-mapped`, `test-titles`, `plan-levels`, `levels`, `documented`, `decisions`, `reviews`,
  `layout`), as *substance* otherwise: a form refusal costs a round without the code being wrong.
- `--story-budget <tokens>` on `run` or `backlog` stops before the next stage once the story has
  used that many. The count comes from the journal, so a restart does not reset it.
- A stage's time limit — `FACTORY_STAGE_TIMEOUT`, else the profile's `stageTimeout:` (`90`, `90s`, `30m`, `2h`;
  none by default) — stops a tool that runs past it, with every process it started, and the journal records
  `exit=timeout`. Ctrl-C stops the running stage's tool too and gives the checkout back (exit 130); a TERM or a
  hang-up lets the running stage finish and starts nothing more (143, 129). The runner is the package's, its command
  line `dca_factory/delivery/adapter/incoming/runner/run_command.py`; `factory.sh run` checks the tool, the carriers
  and the contract and then hands over to it.
- A stage whose tool runs into its usage limit is not a failure: the runner keeps that process's output beside the
  stage's (`<stage>.<time>-limit<n>.out`), journals `limit` with the time it waits until, and waits for the reset
  the tool named plus a minute — `FACTORY_LIMIT_WAIT` (default `30m`) where it named none —, renewing its claim;
  then the same stage runs again, told to go on from the files. No round is counted and no story set aside. The
  stop file ends the wait. Read from Claude Code's output; Codex's and OpenCode's at the limit are not recorded yet,
  so their limit still ends the stage as a failure.
- In a session (`/factory-run` without the runner) the orchestrator marks each stage with
  `--stage-start`/`--stage-end`; the numbers come from the session's own log, without a price, so
  `cost` reads `—`.
- An old session log is read whole: `python3 .agents/factory/factory-cli.py --usage-from claude-session
  <log>` or `codex-session <log>`
  (`~/.claude/projects/<project>/<session>.jsonl`, `~/.codex/sessions/<date>/rollout-*.jsonl`).

**History.** Every number lives in the project: `.dca-factory/evidence/<story>/journal.tsv`, next to the gate
reports and each invocation's raw output (`*.out`). The journal is the story's record: every fact the views and
the signals read — a shared window's parts, the denied calls, what the plan left open, each rule's verdict, the
judge's findings by domain code — is a line there, written once when it was decided. The journals are committed;
the rest of `.dca-factory/` stays out of git (`/.dca-factory/*` and the lines that let
`.dca-factory/evidence/<story>/journal.tsv` in), and the delivery's commit carries them — so the history travels
with the repository: `factory.sh status --usage` without `--story` shows every story ever run, `status --story` its
passes and costs. A delivered story's raw output, tree snapshots and suite record go `evidence.keepDays` days after its delivery
(7 by default); `factory.sh update` reads a story from before once and writes its record first. A `.gitignore` that
names the folder in a line of its own other than `/.dca-factory` is left as it is. The journal is append-only, so
the install marks it `merge=union` in `.gitattributes`: two branches that ran the same story merge
without a conflict, a window read on one side and pending on the other counts once, and "running" is
judged by time, not by line order. An in-session stage first
records its window and the session log it read from; once that log has caught up (five minutes after
the window), the next stage mark appends the numbers as a `usage` line of their own, without the session's id,
so the history survives a clone and the tool's cleanup of old session logs. `--usage` and the status
only read.

Claude Code and Codex report their usage; OpenCode's is unknown until its output format is
checked against a real run. The numbers are the tool's, read from its machine-readable output or
its session log — neither is a documented interface, and what cannot be read stays unknown.

## How strong the tests are, how the acceptances went

Three measures, read from files the factory writes anyway; none of them is a gate:

- **Test strength.** With `mutation:` in the profile, a mutation run follows the judge over the production files
  the story changed — `{classes}` their JVM class names, `{files}` their paths. Setup proposes PIT
  (`./gradlew pitest -PtargetClasses={classes}`) or Stryker (`dotnet stryker --mutate {files}`) where the project
  has them. The score goes to the journal and the story view; without the key it is skipped and named.
- **Acceptances.** How long each waited for a person, how the last one came out, how many were corrections —
  `status --usage` per epic, the story view per story.
- **Rework.** How many of a story's production files another story changed again within fourteen days.

The page shows all of them: summed in the Quality card of the delivered tab, beside the questions, findings and
lessons; per story in its Measures card. The terminal states them in `status --usage` and `status --story <id>`, the
cockpit in a story's signals.

## What keeps coming back: lessons

The same question in three stories, the same judge finding, the same correction at acceptance — the factory
counts what repeats across the stories and, at a threshold, turns it into a **lesson**: a record under
`product/decisions/` with its evidence and the places its correction could go — the description, the glossary, a
rule, a profile check, a criterion, or the maintainers — the recommended one first, `not-now` and `never` last.

```
bash .agents/factory/factory.sh lessons            # the candidates and their evidence
bash .agents/factory/factory.sh lessons --write    # write them as records now, instead of when the backlog idles
bash .agents/factory/factory.sh lessons --issue <lesson>   # an anonymised issue text for the maintainers
```

A lesson waits in decide beside questions and acceptances — in `/factory-decisions`, on the page, in the cockpit.
Whoever the profile names in `lessons:` answers it, the **loop keeper**; unnamed, whoever answers the decisions.
The skill that owns the chosen place writes the correction; the factory writes none of it. A lesson that is the
factory's own becomes an issue text under `.dca-factory/issues/` that a person sends — nothing leaves the machine
by itself. Questions are counted by the `tag:` every decision record carries (`scope`, `behaviour`, `domain-term`,
`failure`, `test-level`, …).

## What it reads outside the project, and what it keeps

Only for stages run inside a session, marked with `--stage-start`/`--stage-end`, and for an explicit
`--usage-from`:

- **Claude Code:** the log of the running session and its subagents, found by
  `CLAUDE_CODE_SESSION_ID` under `~/.claude/projects/`. No other session is opened.
- **Codex:** the log of the running session, found by `CODEX_SESSION_ID` in its file name under
  `~/.codex/sessions/`. No other session is opened; without the id nothing is searched.
- **Taken from them:** token counts, the model's name, timestamps — no content. Nothing leaves the
  machine.
- **Kept in the project:** the journal records the session's id and the window, never a path; once
  read, a line with the numbers and without the id follows it. The runner keeps each stage's final message (`*.out`).

It reads with the rights of whoever runs it, so only their own logs. `FACTORY_SESSION_USAGE=off`
switches it off for one person, `sessionUsage: off` in the stack profile for the project; in-session
stages are then unknown. A committed `.dca-factory/evidence/` carries token counts, models, times and the stages'
final messages — leave `.dca-factory/evidence/` out of the repository where that is internal.

## What it carries, and what it does not

It carries no architecture method of its own. Markers, rules, the knowledge catalog and the
project description belong to `dca-core`, the glossary, the context map, the review and its rule
sets to `dca-craft`; build commands belong to the project's stack profile. The dependency
runs one way: the factory uses those skills where they are installed — as carriers named in the
profile, the description skill in `/factory-setup` — calls none that writes code, and none of them
knows about the factory. This plugin owns only the process: which stage runs when, which file it hands over, and
what must be true before the next one starts.

## Skills

| Skill | Does |
|---|---|
| `factory-run` | runs one story (an adopted story — `status: adopted`, behaviour the project already has — runs plan, test, judge and the adopt gate, which maps every scenario to a green test and applies a break to every test the adoption wrote, on a scratch copy; contract 9: the happy path end to end, every other scenario integrated, the test gate holding the levels; a `kind: journey` item runs plan, test, judge, document and is green at its test gate; a `kind: task` — a change no actor sees, no criterion — runs plan, build, tidy, judge, document on the whole existing suite, changes no test that existed before and closes the finding rows its `closes:` names): gate → plan → test → gate → build → gate → tidy → gate → review (one process, the rule sets the writing stages carry) → judge → document → gate; owns the file contracts, the escalation and the tier it runs the stages in. Several stories: `factory.sh backlog` reads every story's state off the files, and `factory.sh run` without `--story` runs them in that order. `/factory-run <your words>` takes a wish: the gate tells an id from a wish (`--resolve`), `factory-backlog` writes the story with fixed questions (`reference/questions.md`: which epic, the criteria, run now), and the run follows once it is released |
| plan | story → `.dca-factory/runs/<story>/plan.md`: elements that change, criteria, test shape per criterion (e2e for the happy path, the use case through its port, an adapter for its translation), the invariants of every domain type it changes |
| test | plan → tests plus `.dca-factory/runs/<story>/tests.md` with the criterion-to-test table, and a unit test of its own per invariant rule the plan names, in the `gate:invariants` table `--files-skeleton` writes (the test gate's `invariants`); from contract 15 one row per `Then`/`And` of every scenario with the line that asserts it and its level (`clauses`) — a clause about what is stored is asserted through the input port, never against a stub; a text a `Then` quotes as shown stands in a test of its criterion (`tests-assert-then`; a control's name is left out) |
| build | red tests → production code plus `.dca-factory/runs/<story>/build.md` |
| tidy | a green build → the refactor half of red–green–refactor inside the story's footprint, plus `.dca-factory/runs/<story>/tidy.md`; changes no test and no behaviour |
| judge | the change → `.dca-factory/runs/<story>/judge.md`: ddd, hexagonal and clean-code in one verdict, plus a pass for each further rule set — a skill with rule ids a stage that writes the change carries (the method's audit, `dca-audit`, is no rule set — a person runs it by hand) |
| document | the change → `.dca-factory/runs/<story>/document.md`: glossary, context map and reader documentation follow the code |
| integrate | a merge conflict between a story's worktree and the main line → the conflicted files, both changes holding, and `.dca-factory/runs/<story>/integrate.md`; the runner commits, squashes and gates the result |
| `factory-setup` | sets the factory up and does only what is missing: the project description (through the description skill), git, the runner, the profile lines detection finds (`factory.sh setup [--check \| --write]`). Idempotent; never touches an installed runner |
| `factory-discover` | before the backlog: a problem or a wished deliverable becomes `product/discovery/<topic>/discovery.md` — problem, users and evidence, options, outcome, risks, proposed epics each with its outcome event — from a fixed question catalogue, with every claim citing a source (web with the date read, a project file, an anonymised excerpt under `sources/`; the originals stay in a git-ignored `originals/`). Applies the `product-discovery` craft (`carrier.discover:`); `factory.sh discover --check <topic>` checks the report; writes an epic only once the person releases a proposal, through `factory-backlog`, linked by `discovery:` |
| `factory-backlog` | writes and checks the backlog a run reads — also a story from a wish `/factory-run` hands it, asked from its question catalogue: an epic with its outcome event, or one story small enough for a run. Asks for the four epic fields rather than inventing them, stops while the project description is missing, and checks every story against it at creation |
| — `<story>/findings.md` | the judge's confirmed minors, kept in the story's folder when it is delivered (the run folder is disposable, these are not): one row per finding with file, line, the finding in plain words, the reviewer's defect, the fix and `Status`; `factory-cli.py --findings` lists the open ones, the status brief counts them |
| — `decisions/` | the questions a run may not answer, one file each under `<story>/decisions/<nn>.md` in the story's folder, committed with the project: the stage that asks writes it, a human answers it under `## Answer`, the gate blocks the story while it is open and stamps it applied once the asking stage ran with the answer (`skills/factory-run/reference/file-contracts.md`) |
| `factory-update` | brings the project's gate, runner, hook and skill copies up to the newest pipeline on the machine, for the tools it uses, links as links and copies as copies; migrates an older layout once (profile to the root, `product/backlog/` → `product/epics/`, each story into a folder of its own, records into their stories' folders, run artefacts out of `tasks/`, the delivery mark into the story) and prints every move. Reports the versions and the profile's contract line; commits nothing |
| `factory-status` | one look at the pipeline from any session in the project, short: which stage runs (and since when, in which round), which decisions wait for a human, what comes next and the totals; on request every story's state and the tokens per story (`--all`), one story (`--story <id>`) or one epic (`--epic <id>`). Reads files; changes and starts nothing |
| `factory-decisions` | the inbox for those records: lists what waits on a human (`factory.sh decisions`), explains one from its files and the story it blocks, and writes the human's `## Answer` — exact wording, their name, the time — only on their explicit confirmation. Answers nothing itself; the stage that asked applies the answer. A structural answer — a new bounded context, a new relationship, a surface an actor lacks — also brings `product/domain.md` and the product description in line |
| `factory-help` | the factory explained in one fixed view (`factory.sh help`): the flow from describing the project to accepting a story with this project's place in it, every command for agent and shell, the marks, the files, what to do next. Reads files; changes and starts nothing |
| `factory-verify` | checks the pipeline itself: every gate check against throwaway fixtures, the runner's stage order, verdict handling and install shapes, and — when asked — one tiny story delivered end to end. Reports; it repairs nothing |

## The gate

`skills/factory-run/scripts/story-gate.py` — the entry point of a dependency-free Python package
(`dca_factory/`), copied into the project as `.agents/factory/` so every tool and every CI run execute the same
check. The package is built the way it teaches (`docs/context-map.md`): the building blocks, the bounded contexts
`delivery` and `spec` in DCA layers, a shared kernel, the web host and the composition root — and the modules not
yet moved into a context (contract, state, gate, runner, cli). It
*decides*: the readers, the backlog, the checks per stage, the decision records, `--change`, `--parity`
and the file contract. Everything that *shows or coordinates* — status, help, usage and cost, the
session logs, the checkout claim, the schedule, `--resolve` — is `factory-cli.py` beside it, the
package's other entry point, which reads every project file through the same readers. The runner calls those
readers in its own process for a profile value, a hand-over's block or an open record, and
`factory.sh` asks the cli for them; neither parses the file itself, so one file has one reader. A flag that moved is handed over by the gate, so an older hook or
instruction file still gets its answer:

```
python3 .agents/factory/story-gate.py --story <id> --stage <plan|test|build|tidy|document>
```

| Stage | Checks |
|---|---|
| `plan` | the story names a context that is **on the context map**, has keyed criteria and is not left in `draft`; its epic has `intent`, `goal`, `metric`, `domain_contact`; the repeat counter is below three; a note when the instruction file exceeds what a tool loads |
| `test` | every criterion mapped to a test; that test exists in the sources; test sources compile; every mapped test **red** |
| `build` | every mapped test **green**, and the same version of it the test stage saw fail (`red-proof`); the required suites whole; the profile's `architecture:` and `format:` commands succeed |
| `tidy` | the build gate's checks again — the tidy stage's whole claim is that it changed no behaviour; a mapped test tidy moved (a copy lifted into the support, a page object instead of a raw locator) is run on the tree the test stage left, with the working tree's tests laid over it, and must be red there (`red-reproof`): its new version then carries the proof |
| build, tidy, integrate | a required suite red in a test the story did not write, change or name in its table runs that test again on its own, once, by the profile's `filterFlag:`/`filterFormat:` — green there, the gate passes with `flaky <test>` in the report and the journal (`flaky=`) and no round is counted; red again, the suite fails and the report names the test as outside the story. A story's own test is never run again, nor anything when more than three tests are red or the profile names no filter. `status` shows the notes per story; a test noted flaky in two stories becomes an open finding of the project's own, a row of `product/findings/flaky.md` (`flaky#<n>`), for a task |
| `document` | every file, path and identifier the document stage claims **exists**; every claim names how it was checked; every term the plan proposed has landed in a glossary or is named as open |
| test, build, tidy | a test that existed before the story still expects what it did — added cases pass, and so does a change around its assertions that keeps every assertion with its words and literals in order (a type the test builds gained a field; a note), and so does a test that follows a type or a method the story renamed (the old declaration gone, the new one present; a note); any other changed or removed line passes only when the plan lists it under `## Changed tests`, backed by the story's `## Changed expectations` or by an answered decision (`tests-kept`, from the plan gate's git baseline) |
| every stage | the story's **decision records** (`<story>/decisions/` in each story's folder): a hand-over's `needs_human:` names one; an open one blocks the story and says where to answer; an answered one is applied by the stage that asked and stamped `## Applied` |

A command the stack profile does not declare is skipped and named in the report — never failed,
unless the profile's `required:` names it (below).
The gate is a build-level check, not a hook and not a stage's self-assessment: a stage cannot
declare its own work done.

**Outside a story** the same script checks any change — a direct edit, a commit, a CI run — with
one command and one verdict for one tree:

```
python3 .agents/factory/story-gate.py --change            # the working tree, e.g. in CI
python3 .agents/factory/story-gate.py --change --staged   # what the commit contains
```

It runs the profile's `compile`, test, `architecture` and `format` commands. A test command passes
only when its reports show executed cases — a runner that matched nothing exits 0 too. The profile's
`required:` line (`required: compile test architecture`) makes checks mandatory — each test command
by its own key (`test`, `test.integration`, `e2eTest`), so an end-user suite that needs a running
system stays optional: a required check that is not declared, not run in this scope or ran nothing
fails, and a red check outside the policy is reported without deciding the verdict. Without it nothing
is mandatory: a declared command that runs red fails, one that is not declared is skipped and named. `--staged` checks the Git index, including the temporary one `git commit -a` uses, and
**refuses** when the working tree differs from it — modified-not-staged or untracked files — because
tests passing against an unstaged fix say nothing about the commit.

`templates/githooks/pre-commit` is exactly that command (`git config core.hooksPath .githooks`; where
another hook manager already set `core.hooksPath`, the install leaves it and says to call
`.githooks/pre-commit` from there). The agent tools' own folders (`.claude/`, `.codex/`, `.opencode/`)
are no input to the check, so skill links and settings the install left untracked do not refuse a commit;
nor is what the pipeline writes itself — `.dca-factory/`, the run folder and the evidence, tracked or not — so a
running factory's files never refuse a person's commit beside it.
`FACTORY_PRECOMMIT_CHECKS="compile architecture"` narrows the hook on a slow stack, and a required check
left out is reported as not run here, never as passed. A commit that stages only the backlog — stories, epics,
decisions, findings — and the pipeline's own files changes no code: it runs what the profile's `checks.backlog:`
names (`test`, where a test reads the backlog), nothing when the line is absent. That is the enforcement boundary — a tool's
own hooks are a fast feedback loop, but only git is common to every tool, and a hook can be skipped
with `--no-verify`, so CI runs `--change` as well.

**Several implementations of one behaviour** — a port, a second language, a rewrite — prove the
same scenarios from their own reports:

```
python3 .agents/factory/story-gate.py --parity parity.conf
```

`parity.conf` names the scenario contract (`scenarios: <file>`) and one `implementation.<name>:
<report glob>` per implementation. Every `Runs: always` scenario must appear in each
implementation's reports, by its title as the test's name, and pass; missing, failed or skipped
fails. Each implementation is held to the contract, not to the other one.

## Portability

Skills are plain `SKILL.md` folders and the gate is a script, so the same folder works in any
agent tool that reads the Agent Skills format. No stage depends on a plugin manifest, agent
frontmatter or a tool's hooks. The runner (`factory.sh`) is optional — a session runs the stages
without it; the git pre-commit hook is the one hook the pipeline relies on, because every tool
commits through git; Claude Code's SessionStart hook only tells a session where the pipeline stands.
Where a tool can start a subagent per stage, `factory-run` uses it; where it cannot, the file
contracts plus the gate keep an in-session run honest.

## What is actually supported

Portable *in form* is not the same as verified *in fact*, and the difference is worth stating
rather than leaving a reader to find it in a failing run.

**Agent tools.** Claude Code, Codex and OpenCode each have a record in `dca_factory/delivery/adapter/outgoing/tools/agents.py` — the command, how its
flags are probed, the isolation, the usage format, the skill folder, the model flag, how linked and protected
folders are named — and the runner starts a stage with the command line the tool's record builds (`tool_invocation`). Every
flag is checked against the binary's help once per binary, before the first stage (`factory-cli.py --tool-probe
<tool>`): a flag a stage needs that the binary lacks stops the run, an isolation flag it lacks is left out and named.
Any other tool plugs in through `FACTORY_TOOL_CMD`. Run the stages in-session from their briefs and no adapter is needed at
all — the file contracts and the gate are what make a run honest, not the runner.

**What a runner stage sees.** Only the project. Each tool gets the isolation it offers:

| Tool | Isolation the runner applies | Not isolated |
|---|---|---|
| Claude Code | `--setting-sources project` (no user skills, user plugins or user settings), `--strict-mcp-config` (no MCP server), `--tools` with the stage tools only, `--exclude-dynamic-system-prompt-sections` (no per-machine text in the system prompt, so every stage shares one cached prefix); flags an older CLI does not know are left out | Claude Code's own built-in skills |
| OpenCode | `--standalone` (a server of its own — attached to the background service, a stage would run with that process's configuration and permissions), an empty `OPENCODE_CONFIG_DIR` of the pipeline's (no user `opencode.json`, plugins or MCP servers; the login stays; a folder the person sets wins), and a permission block in `OPENCODE_CONFIG_CONTENT`: the pipeline's shell list, edits refused under the protected folders (named relative to the project — an absolute edit rule matches nothing), the linked folders as external ones it may write, the main checkout's protected folders refused by their path; `FACTORY_OPENCODE_PERMISSIONS=off` leaves the block out. Probed live on 2.0.20 | providers configured only in the user's `opencode.json` (a built-in one, or the project's own `opencode.json`, works); its usage: the last step's figures are often missing from `--format json`, so the cost read is a lower bound |
| Codex | `--ignore-user-config` (no `~/.codex/config.toml`: its MCP servers, profiles and model stay out; the login stays) — a model then comes from `FACTORY_CODEX_ARGS`; its sandbox keeps `.agents/` read-only in every writable root, so the installed pipeline is out of reach | user skills under `~/.codex/skills`; the evidence and skill folders stay writable (the hash and the gate stand behind them) |

Carriers the profile names (each skill of a `carrier.<stage>` line, the `review` skill beside the writing stages' carriers, `knowledge`) are therefore installed into
the project: `setup --tool claude` puts them into `.claude/skills/` (one entry per skill, linked or copied like
the pipeline's own, beside them), and the runner stops before the first stage when one is missing. The reviewer
agent of `dca-craft` is not installed: a skill works in every tool, an agent only where its plugin is enabled, so
the runner's review — and a Codex or OpenCode session — runs the `review` skill with the project's rule sets;
the agent is a comfort for a Claude Code session with the plugin. `FACTORY_ISOLATION=off` runs the stages
with the tool's full setup instead, and says so. Measured in a small project (claude 2.1.281): the first turn of a
stage starts at 16.2k tokens instead of 25.9k. For a local model through OpenCode and LM Studio, the runner reads
the loaded context window and warns below `FACTORY_LOCAL_CONTEXT_MIN` (default 65536 tokens). The journal records
each invocation's wall-clock time, and `status <story>` shows it.

**Operating systems.** The gate is standard-library Python, 3.12 or newer, and runs wherever that Python does. The
runner and the commit hook are bash, so both want a POSIX shell. Linux, macOS and **Windows under
Git Bash** are what the pipeline's own suite runs on in CI. On Windows the install copies the skills
where `ln -s` cannot link (a symlink needs developer mode and `MSYS=winsymlinks:nativestrict`;
without them `ln -s` makes a silent copy anyway, so the installer probes and says which it did), the runner picks the first of `python3`, `python`, `py`, `python3.14` … `python3.12` that is 3.12 or newer, and refuses in one line where none is (`FACTORY_PYTHON`
overrides), and the gate runs the profile's commands through Git's bash — found beside `git`, never the
WSL launcher in `System32`; `FACTORY_BASH` names another — so a profile is written for a POSIX
shell on every platform. WSL is the same route with a Linux userland and needs
none of that. A project on Windows can still use the gate on its own: it is one file and one
command line.

**Test stacks.** The criterion-to-test mapping is a selector of the form `<class>#<method>`, and
the gate needs three things to line up behind it: a filter the runner accepts (`filterFlag`,
`filterFormat`), a source file it can find, and a report this run wrote that names the case (JUnit XML
or TRX). The test's identity is its qualified name and, for a scenario's test, the scenario's title —
neither read from the test's source; a case is the test when its qualified name ends with the test's,
or its name is that title (a runner that reports a display name) — nothing else, no class membership. Two shapes resolve the class
part to a file:

- **a file named after the class** — `com.example.WidgetTest` in `WidgetTest.java`, wherever it
  is. **JUnit on Gradle and Maven**, **xUnit, NUnit and MSTest on `dotnet test`**, Kotlin and any
  JVM language that keeps one class per file.
- **a file named by the module path** — `tests.test_widgets` in `tests/test_widgets.py`, and
  `tests.test_widgets.TestWidgets` in the same file. The class part is read as a dotted path and
  the longest prefix that is a file (by path, never by a stray basename) is the module; the
  remaining segments must be declared in it. **pytest** is the stack the suite drives, with real
  pytest: located, selected by `filterFormat: "{file}::{method}"` — `{file}` is the located
  source, the handle a runner that selects by path needs — and read back from the JUnit XML that
  `--junitxml` writes. A parametrised test is one test in that reading, and one failing case
  fails it.

What still does not hold: selecting a pytest method that sits in a class (it is *found*, but
`{file}::{method}` names the function level, so pytest runs nothing and the gate says so), and
stacks whose tests carry no dotted identity at all — Jest's `describe`/`it` strings, Go's
package-level functions. Each of those is one more shape, to be added for a concrete stack when
one asks for it, never in the abstract.

## Several factories on one backlog

Two colleagues with a clone each and one backlog: `claim_remote: origin` in the stack profile keeps them off one
story, with git alone. Before a story runs, the runner claims it on that remote — an empty commit on the remote
main line whose trailers say who and which story (`Factory-Claim:`, `Factory-Story:`), pushed create-only as
`story/<id>` (`claim_branch_prefix:` names another prefix). git applies the first such push and rejects the second:
the factory that loses skips the story and journals who has it; the schedule shows it as *claimed elsewhere*, and
a session's start gets a line per kind — who holds which story and how long (*stale?* past three days), an
orphan claim, an id collision — read from the last fetch, so a hand session knows what not to build. A
remote that refuses the push for another reason — a branch rule — or a claim under this id for another story (an id
collision) stops for a person. `/factory-backlog` takes a new story's id from `factory-cli.py --free-id <PREFIX>`.

The factory never pushes `main`. A story integrates against the remote main line, is delivered on its branch —
the three state lines and the spec merge in its one commit, the claim's trailers kept — and the branch is pushed
with a lease on this factory's last push; the story shows as *published* until a person merges it (a merge
request, or a push). Any factory's next look sees it delivered on the remote main line and deletes the branch.
`factory.sh release <story>` gives a claim up (`--force` another's); `factory.sh integrate <story>` takes a
published branch whose merge request lost the race back to before its delivery and delivers it again against the
new main line — the spec is merged again, never resolved by text. A stale claim stays until a person releases it.
Cooperation, not security: anyone with push rights can delete a branch.

## Versions, and what a version answers

The gate is **copied** into a project, so two questions come apart that a single version number
would run together. Both are stated in `dca_factory/contract.py` (the gate and the cli are
entry points of that one package, so they carry the same) and readable with `python3 .agents/factory/story-gate.py --version`:

| | What it answers | Who checks it, and how it ends |
|---|---|---|
| **file contract** (`CONTRACT`, and `contract:` in the stack profile) | can this gate read this project's files at all | the **gate**, on every run. A profile written for a higher contract is **refused**: this script would ignore whatever the newer contract added, and a key ignored in silence is a check that has quietly gone |
| **script version** (`VERSION`) | which release governs this project | the **runner**, comparing `.agents/factory/gate.installed` — the install manifest: machine-neutral lines (plugin, version, contract, the files of the release and their SHA-256, one `skills:` line per tool folder) written by setup and update, the version read from `dca_factory/contract.py` alone, and **committed with the project** — against the pipeline it finds beside it. A project on an older release of the same contract is valid and says so: an update to run, never a reason to refuse a story |

The current file contract is 17: a story's evidence beside its run folder, in `.dca-factory/evidence/<story>/`. `factory.sh update` says when a profile's `contract:` line is to
be raised.

The gate cannot answer the second one alone: a copied script has nothing to compare itself
against. The record holds the *identity* of the pipeline — plugin, version, contract — and never a
path or a timestamp, because those describe the machine that happened to run the install and would
be wrong in every other checkout. Where the plugin lives is resolved when the comparison is made:
`FACTORY_PLUGIN_DIR`, the checkout the runner is started from, or the skill links an install left.
When none of them resolves there is nothing to compare, and the runner says nothing rather than
guessing.

## Project knowledge

None is baked in. Everything project-specific comes from two places the project owns: the
**stack profile** (`dca-factory.profile.yaml` — build and test commands, `format:` and
`formatFix:`, `browser:`, `acceptance:` and `run:`, the carriers) and `product/` with the
**description, backlog**, beside the glossaries and the context map. A skill that would break in a project without a
particular domain concept would be wrong.

A stage may treat a knowledge skill as an authority only when the profile names it —
`knowledge: <skill>` — and then it cites the node it read. A catalog that merely happens to be
installed is never adopted: a vendored copy of an older release names rules and markers that no
longer exist, and a citation would make that wrongness look verified. Unnamed, the stages work from
the project's own rules, markers, glossary and documents, which is what the gate checks anyway.
`knowledge.read: <path>, …` names nodes inside that catalog a stage reads once before it writes code — the node
that lists the API the code implements, a design system's component list; the prompt gives them as paths.
`factory.sh setup` takes it from the method's conventions file where the method names one.

A stage's *craft* — how this project writes end-user tests, how it implements, which rule sets
it writes and is checked by — is bound in the profile too: `carrier.<stage>:`, a comma list per stage
(`carrier.build: dca-modelling, clean-code`). Each stage loads only its own. The rule sets are derived, never listed:
a skill whose rules carry ids that plan, test, build or tidy carries (their own lines, the guard, the frontend craft)
is one — that stage writes by it, the review checks the change against exactly those, and a finding's
`rule:<skill>/<slug>` resolves in them alone; a skill installed but carried by no such stage anchors nothing
(`not-a-stage-carrier`), and a skill of a stage that writes no code (product discovery) is none. A project's own skill
with rule ids is a rule set like a published one once it is named as the carrier of the stage it applies to. A first
setup writes testing in test, the modelling craft, the DDD and hexagonal rule sets, clean-code and frontend in build,
clean-code in tidy, the same for every tool; any other skill with rule ids installed in the project, published or its
own, joins a carrier line on the person's word: `setup --check` proposes the line — `dca-discipline` as
`carrier.guard:`, `dca-audit` as none —, it never writes it. A
skill named there works in every tool; an agent only where a tool has agents, and a carrier this tool cannot offer falls back to the stage's own description
with that fact in the report.

See `skills/factory-run/reference/backlog-contract.md` and `.../file-contracts.md`; the rules every stage holds
to (the knowledge source, the carrier, the decision record, the gate as the test run, the formatter) are said
once, in `skills/factory-run/scripts/workflow/every-stage.md` and the rule files it places, and every brief
carries them.

## Troubleshooting

**"no test report from this run names it."** The gate reads what a runner *executed* from its
report, because an exit code says how a process ended and a message says what it printed — neither
says a test ran. A runner that answers "no tests found for <selector>" produces a different exit
code and a different line for every selector while executing nothing. Let the runner write a report
(JUnit XML is the default on the JVM and an option in every other ecosystem — pytest, jest,
gotestsum, nextest, PHPUnit, RSpec; the .NET platform needs `--logger trx`), point `testReport:` at
it if it lands somewhere unusual. A runner without a report gives no evidence the gate can read.

**"the report holds N cases for that class and none is named …"** The runner reported display names
rather than method names — so no case can be attributed to the mapped test without guessing. A
display name the gate can match is the scenario's title; any other display name needs a report that
carries the test's own name beside it (a TRX names the method; JUnit's Open Test Reporting does, Gradle's
JUnit XML does not), or no display name on the test. The gate reads no title from a test's source.

**"no declared test command covers this test."** A mapped test lives in a source set the profile
does not mention. Add it as `test.<name>: <command>`. The gate refuses rather than guessing,
because a run that matched no test exits successfully on one runner and unsuccessfully on another —
neither is evidence.

**"<command> did not run the test."** The command could not start (a missing runner, a typo, an
unbuildable project). That is not a red test, and the gate will not record it as one.

**"never recorded red by the test stage."** A green test is only evidence if the same test failed
before the code existed. Run `--stage test` first, or say why this criterion's test cannot fail.

**A skill I added to the source does not show up.** The entries are made one per skill, so a *new*
skill needs `factory.sh update`; an edited one is live where the project holds links, and needs the
update where it holds copies. The `skills:` lines of `.agents/factory/gate.installed` say which.

**A skill link points nowhere.** The version it pointed into was removed from the plugin cache after
an update, or the checkout moved. `factory.sh update` relinks into the newest pipeline it finds;
`update --copy` makes the project independent of the cache. `status --brief` names such a link.

**The gate says a command was "skipped and named".** The profile does not declare it. Deliberate: a
gate that fails on something nobody configured gets switched off, and then nothing is checked at
all.

## Licence

PolyForm Shield 1.0.0 — see [LICENSE.md](LICENSE.md). Use the factory for any purpose, commercially too, except to
provide a product that competes with it. What it produces in your project is yours, and the pipeline copy it
installs may be committed and shared with it; [NOTICE.md](NOTICE.md) says what is whose. Versions up to 0.171.4
were published under MIT and stay under it.

## Author

**Christoph Bloemer** — [@chbloemer](https://github.com/chbloemer)
