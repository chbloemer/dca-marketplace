# AGENTS.md

Guidance for AI coding agents working in `dca-marketplace`. This file may hold cross-project
pointers; skill, agent and reference content must not link into sibling repositories.

## Principles that apply in every DCA repository

These hold for anyone working in any of the DCA repositories — human or agent — regardless of local tooling or memory.

1. **The samples exist to make the AI harness deterministic, not to ship features.** They are the experiment field
   for the harness: knowledge catalog, architecture rules, markers, plugins. Every architectural change in a sample
   answers three questions before it is done — does the catalog need a node (pitfall / decision / recipe /
   template)? could an ArchUnit / ArchUnitNET rule check it (same rule id in `dca-java` and `dca-dotnet`)? would one
   more *generic* marker in the building blocks make it checkable? Record the answer, "none" included, in the WP or
   ADR. Two agents building the same thing differently in the two samples is a determinism gap to close at the
   source (catalog, rule, marker), not with a code fix.
2. **Rules, markers and the catalog are general.** They are the foundation other production systems — any industry —
   build on with AI. Nothing in them may exist only because the e-commerce sample needs it: no shop vocabulary in
   rule or marker names or texts, no selection that only matches the sample's layout, no catalog node that presupposes
   a cart. The sample proves the general artifact; it is never its source of names or shapes.
3. **The core libraries are framework-neutral.** `dca-building-blocks` / `DomainCentric.BuildingBlocks` have zero
   dependencies; `dca-archunit` / `DomainCentric.ArchRules` reference frameworks only as configurable presets
   (`FrameworkAnnotations`, `FrameworkTypes`) and never on their class path. Framework-specific code goes into
   satellite artifacts (`dca-spring`, `dca-archunit-spring-modulith`) or into the sample. Spring is the default
   preset and the reference implementation's framework, not the vocabulary of the rules.
4. **Each reader artifact stands alone.** Guide, book and catalog bundle are independently readable; links never
   cross repository boundaries (the sample may cite the guide). `AGENTS.md` files are exempt — they carry the
   cross-project pointers and the sync duties.

## Repository Overview

`dca-marketplace` is a Claude Code plugin marketplace that turns Domain-Centric Architecture (DCA)
into tooling. It is the *tooling* expression of the patterns in `dca-guide/` and `dca-book/`,
demonstrated by both reference implementations and enforced by the rule libraries `dca-java` and
`dca-dotnet`. It contains no doctrine of its own: when a pattern, rule or naming convention changes
elsewhere, this repository follows.

```
dca-marketplace/
├── .claude-plugin/marketplace.json        # manifest — owner: the domain-centric-development org
├── plugins/dca-core/                      # the DCA method as skills (Java/Spring and .NET/C#), no agents
│   ├── .claude-plugin/plugin.json
│   ├── skills/{dca-describe,dca-new,dca-add}/   # describe → new → init → add
│   ├── skills/dca-init/                   # installs the published packages, one architecture test, the AGENTS.md section
│   │   ├── reference/archunit-rule-catalog.md   # GENERATED — see below
│   │   ├── holders.md                     # which rule of the suite holds which review rule in full (`held by`, `## Holders`: set + maturity), and how a check could hold the rest — the factory leaves a held rule out of a project's review where its selection runs every holder
│   │   └── templates/
│   ├── skills/dca-knowledge/catalog/      # GENERATED mirror of dca-knowledge-catalog/bundle — never hand-edit
│   └── skills/{dca-modelling,dca-discipline,dca-audit}/
├── plugins/dca-factory/                   # delivery pipeline: backlog contract, stages and their briefs, story gate
│   ├── skills/factory-run/                # orchestrator + scripts/{workflow/stages/ (one Markdown file per stage) and workflow/rules/ (one per gate and runner rule), workflow/holders.md (which review rule a gate check holds — left out of every review), installed beside the package, dca_factory/ (the package, built in DCA layers — `docs/context-map.md`: building_blocks.py, the contexts delivery/, spec/, discovery/, rulebook/ and learning/ with domain/application/adapter, sharedkernel/, web/, infrastructure/, contract.py as the version stamp, the only module at its top), story-gate.py (decides) and factory-cli.py (shows, coordinates) as its entry points, factory.sh} + templates (profile, backlog, decision record, hook) + reference
│   ├── skills/{factory-setup,factory-backlog,factory-decisions,factory-status,factory-help,factory-update}/   # set the factory up; write the backlog; the decision inbox; where the pipeline stands; the factory explained; update a project
│   └── skills/factory-verify/                    # scripts/verify.py — the gate, the runner and the installer against fixtures
├── plugins/dca-factory-cockpit/           # Claude Code only, optional: the factory cycle as a cockpit (function hooks)
├── plugins/dca-craft/                     # craft independent of the architecture style; names no DCA artifact
│   ├── skills/{testing,clean-code,adr,e2e-testing,frontend,ubiquitous-language,context-map,product-discovery,skill-writing}/
│   ├── skills/review/                     # the one review: procedure, anchors, report — against the rule sets loaded beside it
│   ├── skills/{review-ddd,review-hexagonal}/   # the DDD and the hexagonal rule set (every craft skill with rule ids is one)
│   └── agents/{e2e-tester,reviewer}.md
├── scripts/render-rule-catalog.py         # renders the rule catalog reference from the sibling rules.json files
├── scripts/render-rule-index.py           # writes `rules.md`, the rule index, beside every skill that declares rule ids
├── .github/workflows/check.yml            # syntax, manifests, skill front matter, factory-verify (Linux, macOS, Windows/Git Bash)
├── scripts/check-skills.py                # every skill folder has a SKILL.md with name and description, under 500 lines and ~5,000 tokens (warns past 300 / ~3,000) and 32 KiB; dca-craft names no DCA artifact; every rule id `{#<skill>/<slug>}` is well-formed, named after its skill and declared once; every skill with ids carries its rule index as generated; every holder table names declared rules once and holders that exist — gate checks, and suite rules with their set and maturity as `../dca-java`/`../dca-dotnet` `rules.json` say where checked out beside (--self-test)
└── MULTI-HARNESS-PORTABILITY-2026-09-03.md  # superseded plan, kept as history — see its header
```

## The plugins

- **dca-core** — `/dca-describe`, `/dca-new`, `/dca-init`, `/dca-add`, `/dca-modelling`, `/dca-discipline`,
  `/dca-audit`, `/dca-knowledge`; no agents. Every skill speaks both languages: Java/Spring (`UseCase<I,O>`,
  packages, `package-info.java`) and .NET/C# (`IUseCase<TIn,TOut>`, namespaces, a `[BoundedContext]` marker
  class). The verbs follow one another: describe (the project description under `product/`) → new (a skeleton
  from a generator, or one more element) → init (the DCA part of an existing project) → add (one capability).
  `dca-core` may use a `dca-craft` skill; the other direction is what `scripts/check-skills.py` forbids.
- **dca-factory** — the *delivery* layer, kept apart from the method on purpose (three layers, three owners:
  methodology → `dca-core`, stack profile → the project, pipeline → here). `factory-run` runs one backlog story
  through plan, test, build, tidy, judge and document — each stage working from the brief the factory writes for it (`factory.sh brief <story> <stage>`), in a worktree of its own when the runner runs it, integrated into the checkout's branch afterwards (the integrate stage where two stories met);
  `factory-setup` sets the factory up — project description (through `dca-core`'s `dca-describe`), git,
  runner, profile — `factory-backlog` writes the backlog it reads, and `factory-decisions` takes the
  answers a run may not give itself — a new bounded context, a new relationship between contexts, a
  surface an actor lacks; `skills/factory-run/scripts/story-gate.py`
  is the deterministic check between the stages, copied into a consuming project as
  `.agents/factory/story-gate.py`, with `factory-cli.py` beside it for everything that shows or coordinates
  (status, help, usage, the checkout, the schedule) — both are entry points of the package `dca_factory/`
  beside them (stdlib only, each module imports by name from the ones above it), and the runner reads every
  project file with the package's readers, in its own process, never with `sed`. Carriers are portable by rule: `SKILL.md` folders and the gate script, no agent
  frontmatter, no `disable-model-invocation`, and no stage that needs a tool's hooks or the runner — Codex
  discovers the same folder from a project's `.codex/skills/`. The runner (`factory.sh`, which finds a Python 3.12 or newer and hands over at once to the package's command line `delivery/adapter/incoming/shell/shell_command.py`, wired by `infrastructure/shell.py` — the checks before a run, the setup and the update are there, the cli's and the gate's command lines run in its process, and `run` becomes the package's runner, `delivery/adapter/incoming/runner/run_command.py`) is optional, the git
  pre-commit hook is the one hook the pipeline relies on, and Claude's SessionStart hook only primes a session. Project knowledge lives in two places the project owns: the stack profile
  (`dca-factory.profile.yaml` at the project root) and `product/` — the description (product, tech, designed
  domain) and the epics with their stories, each story carrying its state and its decisions beside it —
  beside the glossaries and the generated context map. Run artefacts go to `.dca-factory/runs/`, which is
  protocol and disposable; `.agents/factory/` is the installed pipeline alone. `factory.sh up` runs the factory as a
  process of its own and `serve` shows it in a browser (127.0.0.1, a token per start); a press there, like
  `factory.sh request`, writes a request under `.dca-factory/requests/` that the factory works headless with the
  skill a session would run — `factory-run/reference/requests.md`.
- **dca-craft** — `/testing`, `/clean-code`, `/adr`, `/e2e-testing`, `/frontend`, `/ubiquitous-language`, `/context-map`, `/product-discovery`, `/skill-writing`,
  `/review` with the rule sets `/review-ddd`, `/review-hexagonal` (and every craft skill whose rules carry ids); agents
  `e2e-tester`, `reviewer`. Independent of the architecture style and usable alone: the
  skills and agents name no DCA artifact (rule ids, `dca-*` names, the building blocks' namespaces and
  DCA-only types, the conventions overlay path) — `scripts/check-skills.py` fails otherwise; the README may
  say what it pairs with. The review is the outside view; `dca-audit` in dca-core is the method's
  audit — a person runs it on a project, a context or a diff; the factory's judge does not load it by default.
  Knowledge lives in the skills; the agents are thin wrappers for an isolated context and a tool restriction.
- **dca-factory-cockpit** — Claude Code only and optional: `/factory-cockpit` draws the factory's foundation and cycle
  as a cockpit in a pane, and what waits and runs in a band above the prompt (function hooks, an early-access Claude Code surface). It reads `factory.sh` JSON views
  and the journals, settles a press through `factory.sh request … --settle` where the factory can and otherwise sends
  the slash command through `$.command.run`, tells Claude the factory's state beside a prompt, offers a
  read-only `factory_status` tool and may start `factory.sh run` as a child; it
  holds no logic the factory lacks and is never a dependency of `dca-factory`, which stays portable. A view the
  cockpit needs is added to `factory.sh` first (a JSON format every tool can read), then drawn here. Tests:
  `claude plugin test plugins/dca-factory-cockpit`.

## Generated content — never hand-edit

| Path | Source | Regenerate |
|---|---|---|
| `plugins/dca-core/skills/dca-knowledge/catalog/` | `../dca-knowledge-catalog/bundle/` | `cd ../dca-knowledge-catalog && PYTHONPATH=src python3 -m dca_catalog.generate` (mirrors here by default; the mirror drops the `resource:` frontmatter) |
| `plugins/dca-core/skills/{dca-init,dca-audit}/reference/archunit-rule-catalog.md` (one text, two copies — either skill may be installed alone) | `../dca-java/rules.json`, `../dca-dotnet/rules.json` | `python3 scripts/render-rule-catalog.py` |
| `plugins/*/skills/*/rules.md` — a rule set's index, one line per rule id, `applies_to:` at its top; what a review loads instead of the skill | the `{#<skill>/<slug>}` declarations in that skill's `SKILL.md` and `reference/*.md` | `python3 scripts/render-rule-index.py` (the function is the factory's `dca_factory/delivery/adapter/outgoing/files/rule_index.py`, which also writes a project's rule sets' indexes into a story's brief folder before the review); `check-skills.py` refuses a stale or missing one |

The rendered files carry no link into a sibling repository — content travels, links do not. Check
the sources, not the copies, when a rule text looks wrong.

## How the bootstrap works

`/dca-init` installs DCA **via the published packages** and generates one thin architecture test:

- Java: `dev.domaincentric:dca-building-blocks` (markers) + `dca-spring` (Spring implementations of
  `DomainEventPublisher`/`TransactionBoundary`, auto-configured) in production, `dca-archunit` (rules) + with Modulith
  `dca-archunit-spring-modulith` (`DcaSpringModulithTest`) in the `test-architecture` source set, `ArchitectureTest extends
  DcaArchitectureTest` with the project's `DcaLayout`, and `dca-archunit.properties` for the rule selection. No
  templates for adapters or the Modulith test remain; the four artifacts are versioned independently.
- .NET: `DomainCentric.BuildingBlocks` + `DomainCentric.ArchRules.Xunit`, a `*.ArchitectureTests` project with
  `DcaArchitectureTests : DcaArchitectureTest` (Debug builds), from NuGet.org (`DomainCentric.BuildingBlocks` 0.1.1,
  `DomainCentric.ArchRules.Xunit` 0.4.0 since 2026-09-10). A
  conditional project reference to a sibling `dca-dotnet` checkout is offered only on request, for unreleased rules.

It ships no marker or rule templates. The single remaining template is the Spring Modulith verification test,
installed only when Modulith is present. Retrofit follows "adapt, don't overwrite": existing marker-like
interfaces are aliased to the library ones or kept and declared through `DcaLayout`.

## Sync duties

| Change elsewhere | Update here |
|---|---|
| Rule added/changed in `dca-java` / `dca-dotnet` (`rules.json`) | `python3 scripts/render-rule-catalog.py`; `dca-audit/reference/checklist.md` if the rule has a semantic counterpart; `dca-discipline/SKILL.md` layer table if it names rules; a dca-core skill line stating the same rule names the `DCA-…` id beside it — one rule, one id: a `{#<skill>/<slug>}` stays only for what the rule cannot check (an id is never renamed or reused) |
| A rule's maturity or set changes in `dca-java` / `dca-dotnet`, or a released rule now checks a review rule in full | `dca-init/holders.md` — the holder's row under `## Holders`, the review rule's `held by` (a checkable row moves to held by naming its holders); `check-skills.py` refuses a holder whose set or maturity differs from a `rules.json` beside |
| A gate check of the factory now holds a review rule in full | `dca-factory/skills/factory-run/scripts/workflow/holders.md` — the rule's `held by` names the `GATE-*` id |
| Consumer API of the libraries (`DcaLayout` options, `DcaArchitectureTest`, `dca-archunit.properties` keys, package coordinates) | `dca-init/SKILL.md`, its templates and `reference/*`; `dca-add` for the rule modules and freezing |
| Building-block marker added/renamed | `dca-new` templates, `dca-modelling`, `dca-discipline`, `dca-audit` (both language examples) — never the dca-craft skills |
| Naming convention or package/namespace structure in the guide | `dca-audit/reference/naming-conventions.md`, `dca-new/SKILL.md` + templates, `dca-discipline/SKILL.md` |
| Use-case / result pattern in the guide or samples | `dca-audit/reference/use-case-pattern.md`, `dca-new/templates/use-case/` |
| Guide text (`dca-guide/*.md`) or authored catalog nodes | regenerate the catalog; the mirror follows |
| Context-map relationship declarations or renderer options | `dca-init` (the renderer test) and `dca-audit` (declarations against the map); `context-map` in dca-craft only for a change to DDD's relationship patterns themselves |
| Craft that a delivery stage or a review perspective needs (test writing, implementation, a review angle) | the **skill** carries it (portable — every tool reads skills); an agent stays a thin wrapper around that skill for isolated context and a restricted tool set. Knowledge in an agent alone is Claude-only |
| A stage or a gate check added or changed | a stage is one Markdown file in `factory-run/scripts/workflow/stages/<name>.md` (its `role` — what the factory's own steps ask the workflow for, `Workflow.role(…)`, never a stage's name —, its `order`, hand-over, window, kinds, traits, profile commands, the hand-overs its gate weighs), read through the `WorkflowRepository` (`delivery/adapter/outgoing/workflow/stage_files.py`) into the `Workflow` aggregate (`delivery/domain/model/workflow.py`) by every composition root at start (`infrastructure/workflow.py`: the stages, then the rules) — the domain services take the workflow, the application and the adapters ask `workflow()` (`pipeline_workflow.py`) when they run, never at import, the adapters' flat rows come from functions in `dca_factory/delivery/adapter/outgoing/pipeline/stage_rows.py` (`all_stages()`, `stage_files()`, `stage_order(kind)`) — the cli (`--stages`), the runner and the rulebook read it (`factory.sh rules` names each stage's file), and a list of stage names beside it fails verify; a new stage is its file (its frame among it) plus the checks registered for it; a check registers against the workflow's stages with `@check(name, stages=…, needs_process=…, rule="GATE-…")` and a pass action with `@on_pass(stage, rule=…)` — `rule=` binds its rules by id (`GATE-<CHECK>`, one per name it reports under), a runner's decision binds its `RUN-<AREA>-<n>` rules with `@decides("RUN-…")` where it is taken; the rule itself — when, why, its outcomes and where each `goes` — is one Markdown file in `factory-run/scripts/workflow/rules/{gate,run}/<ID>.md`, read through the `WorkflowRuleRepository` (`delivery/adapter/outgoing/workflow/rule_files.py`) by every composition root at start, which refuses a bound id without its file (`pipeline_rules.py`: `load`, `unbound`); a new rule is its file plus its binding, where a story goes next is the `goes=` of the rule that decided it — the runner looks it up (`jump(…)`, `refusing(…)` for a refused gate's failed checks) and the workflow decides (`Workflow.jump`, `after_refusal`), never a stage name returned by the runner, and `factory.sh rules` shows the rulebook generated from them (the registry: `dca_factory/delivery/application/delivery/check_stage.py`; a module of checks is imported by the gate's composition root `dca_factory/infrastructure/gate.py`, or none of its checks runs), what a check decides is a domain service under `dca_factory/delivery/domain/service/` over the story and its evidence (`StageEvidence`), what it reads or runs an adapter; what a stage is told is a rule file too (`workflow/rules/stage/STAGE-<STAGE>-<n>.md`, `part: told`, `why:` the failure it answers in general words — never a WP, a story or a project — or `why: unknown`, which `rules --check` lists as information while a rule without it is a problem; `origin:` the commit id or `WP-<n>` that wrote it — `git log -S` on its first line, never a paraphrase — or `origin: unknown`, information too, a rule without it a problem; `held_by:` what refuses a breach of it — the gate checks and runner rules in force, comma-separated (the sentence then says only what they do not; one whose whole content they refuse goes), `lesson`, or `none: <why only the stage can do it>` —, a rule without it or naming an id not in force a problem; a rule written against a judge's finding class names it (`finding: <target>/<type>`), is held by a gate check or `lesson` and says `since: YYYY-MM-DD`, and the class confirmed again in a story begun after that day is a `rules --check` problem — a repeated finding becomes a check or a lesson, never one more told sentence (`unit/test_rule_origin.py`); its words the body), placed by a frame under `<!-- rule: STAGE-… -->` — `workflow/every-stage.md` for what every stage is told, the stage file's body for its own, and a rule that names only `processes:` (the reviewers) is told to them alone, never in a stage's brief; there are no stage skills, and a skill that still carries such a marker is a `rules --check` problem — `factory.sh brief <story> <stage>` assembles a stage's brief from them (`StageBrief`, `unit/test_stage_brief.py`); the runner writes it into the story's evidence folder (`brief/every-stage.md`, `brief/<stage>.md`, `brief/<stage>.digest`) and its prompt names the files and the paths; a hand-over begins with `brief: <digest>` and the gate after its stage compares (`GATE-BRIEF`, `Workflow.briefed_at`) |
| A stage, a gate's place, or a rule's `stages:` or `goes.*` changed | the drawn flow follows on its own (`factory.sh rules --format svg` / `mermaid`, the json's `flow.<kind>.graph`, `track` and `svg`, the `serve` rules tab, the cockpit's Rules tab); the guide's copy does not: write `factory.sh rules --format mermaid --kind story` over the Mermaid block under "Where a refusal sends the story" in `dca-guide/process/factory.md`, then regenerate the catalog. A stage with a gate after it needs a rule whose refusal goes `again` there (`RUN-ROUNDS-1`'s `stages:`), or `rules --check` names it |
| An agent tool added or one of its flags changed | one record in `TOOLS` in `dca_factory/delivery/adapter/outgoing/tools/agents.py` (to start it) and one reader in `dca_factory/delivery/adapter/outgoing/tools/streams.py` (`READERS`, the record's `usage` names it: usage, the common events, session logs), plus a recorded stream under `factory-verify/scripts/fixtures/streams/<tool>-recorded.jsonl` and its cases in `unit/test_readers.py`. Before any of it, whether the tool can run a stage at all: a prompt in and an exit code out, unattended; skills from a project folder; writes and the shell restricted; the person's own setup switchable off; machine-readable output with usage; a model flag (an effort flag where it has one: `Tool.effort`). An IDE alone serves hand sessions, not stages — until it is a row, `FACTORY_TOOL_CMD` runs any command as the stage tool. No other module names a tool or its folder; `unit/test_readers.py` holds the lists that must stay beside the records to them |
| The factory's own package (`dca_factory/`) | a module moved into a context follows DCA: the domain imports only the building blocks and the pure standard library, holds no bare primitive or time type in a field or signature (a value object, `value` its one field, where the word may be free text; a word limited to a fixed list — a status, a kind, a verdict — is the enum itself, read as such where it is read; a single yes/no fact may be a `bool` field, never a `bool` parameter, and no method takes two yes/no parameters — it takes the objects it decides over, or one value object that names the facts), the application reaches the outside through output ports — an adapter names the port it implements among its bases —, one module per use case, the composition root in `infrastructure/` wires them and hands each incoming adapter what it uses (`wire(root)`, the adapter's own `Protocol` of the root; an incoming adapter imports no module of `infrastructure/`). A decision asks the aggregate, never a copy of it; a copy is a read model a use case returns. The platform and the environment are reached through one boundary, `sharedkernel/adapter/outgoing/platform/` — text as UTF-8 with `\n`, a path as a name with `/` relative to its root, every child process with an explicit environment (no `GIT_DIR`, `GIT_INDEX_FILE`, … unless passed) and signal disposition, one tool lookup, every OS difference —, and no other module opens a file, starts a process, writes `os.sep` or asks `os.name`. `factory-verify/scripts/architecture.py` holds the layers (the DCA rule ids), the value objects, the absence of import cycles and the one platform boundary (`platform_findings`); the full DCA-Python rule suite holds the rest where a `dca-python` checkout sits beside the marketplace (`unit/test_dca_rules_on_the_factory.py`, every rule, experimental ones included); `python3 -m mypy` at the repository root (`mypy.ini`) the types of everything moved. The contexts' languages and the map: `plugins/dca-factory/docs/` |
| A gate check, a stage order or the runner changed | extend `plugins/dca-factory/skills/factory-verify/scripts/verify.py` with a case for what changed — the gate is the correctness argument for every stage, so it may not rest on a hand check. `.github/workflows/check.yml` runs the suite on every push and pull request, on Linux, macOS and Windows (Git Bash); never state a case count in prose, it drifts |
| Delivery process: backlog fields, stage order, gate checks, file hand-overs | `dca-factory/skills/factory-run/SKILL.md`, its `reference/{backlog-contract,file-contracts}.md`, `scripts/dca_factory/delivery/adapter/incoming/gate/gate_command.py` (the gate's command line, wired by `infrastructure/gate.py`), and the affected `stage-*/SKILL.md`. A gate check is a script change, never a hook or a stage self-assessment |
| A stage needs project knowledge (build command, test runner, source set) | it goes into the project's stack profile, never into a skill; a new profile key goes into `PROFILE_KEYS` (or a family into `PROFILE_FAMILIES`) in `dca_factory/sharedkernel/adapter/outgoing/profile/profile_files.py` and into `templates/factory.profile.yaml.tmpl`, or the contract check names it as a key nobody reads |
| A check of the **plan's form** added (what a plan must say or may not say) | gate it on `plan_held_to(run)` (`stage_checks.py`), never on `run.contract` alone: a plan keeps the rules it came about under — the contract stamped on the passing plan gate that saw it (`plan_stamp.py`, `PlanOrigin`), contract 33 for a plan from before the stamps. A verify case each: an older plan without the new form passes, a new one is refused |
| What the gate **reads or writes** changes incompatibly (profile keys, the `gate:tests` table, the red ledger, a document claim's shape) | raise `CONTRACT` in `dca_factory/contract.py` *and* in `templates/factory.profile.yaml.tmpl`, and refresh the gate copy in every consuming project — an older copy then refuses the newer profile instead of ignoring a key |
| The factory's page (`factory-run/scripts/dca_factory/delivery/adapter/incoming/web/page_*.py`, delivery's incoming adapter, wired by the composition root) | it is built from components in atomic levels: every piece of markup a `ui.<name>` in `page_ui.py` (one BEM block, calling nothing above its level), the views in `page_views.py` composing them and writing no class or style; every colour, space, type size and corner a token in `page_tokens.py` (the public ones are a theme's contract and listed in `templates/theme/theme.example.css`); a factory state as `data-state`; a look that differs is a variant (`block--variant`), never a rule reaching into another block — such a rule may only place it (grid, margin, alignment, width); a new component shows in the pattern library (`#components`). `unit/test_page_components.py` holds all of it |
| Anything else in `dca-factory` ships | keep `VERSION` in `dca_factory/contract.py` in step with `plugin.json` (one package, so the gate and the cli carry the same); that number is provenance, so the runner can tell a project it is behind the pipeline |

Sync targets in the other direction: root `AGENTS.md` § 5 (plugin contents, installation), `planning/porting-status.md`
row "Marketplace bootstrap branch".

## Conventions for skill content

- Skills are written for the model, as short as they hold — `skill-writing` in dca-craft is the style; `branding/voice.md`
  is for prose a person reads, never for skills.
- Prose describes the current state, never history.
- Java and C# examples side by side where behaviour differs; one example where it does not.
- No links into sibling repositories; cite the guide by name, not by path or URL.
- Skills never invent DCA conventions — they point to `/dca-knowledge` (the vendored catalog) when unsure.
- Tool-agnostic knowledge lives in the catalog; anything about Claude Code, slash commands or plugins lives here.
- Names: the skill prefix `dca-` says *this skill carries the method* and is `dca-core`'s alone; `dca-craft` and
  `dca-factory` skills carry none (`factory-*`, `stage-*`, `testing`, …) — `scripts/check-skills.py` fails on a
  `dca-` skill outside `dca-core`. The plugin prefix `dca-` is the marketplace's mark of origin, not a claim
  about the method: `dca-factory` carries no architecture knowledge and says so.

## Versioning

Plugin versions live in `plugins/*/.claude-plugin/plugin.json` (SemVer). Bump the minor version for new skills or
agents, the major (pre-1.0: minor) for a breaking change in what a skill installs or expects — the switch of the
bootstrap from templates to packages was such a change.

## Test-drive

```
/plugin marketplace add <path-to-this-clone>
/plugin install dca-core@dca-marketplace
/plugin install dca-craft@dca-marketplace
```

Try `/dca-new` in an empty directory and `/dca-init` on a fresh Spring Boot project and on a fresh .NET web project; both must end with a green
architecture test that runs the whole rule catalog. For `dca-factory`, run one story through `factory-run` on a
project that is not a sample and check the gate's red→green transition; the skills must contain no sample
vocabulary and no project path. Published installation:
`/plugin marketplace add domain-centric-development/dca-marketplace`.

## Commit message format

Conventional commits, scope = plugin or skill: `feat(dca-core): …`, `docs: …`, `chore(bootstrap): …`.

**Fix the cause, never only the symptom.** A `fix(…)` commit that touches `plugins/` carries a line `Cause: <why the
failure could happen at all, and where it is fixed>`, and a verify case that fails without the fix. A retry, a
tolerance, a special case, a skip, a wider pattern, a fallback, a sleep or a swallowed error is no fix unless the cause
is outside the system, and then the `Cause:` line says so. `scripts/check-commits.py` holds it in CI (`commits` job);
a local `commit-msg` hook may call `python3 scripts/check-commits.py --message-file "$1"`. The factory ships the same rule to every project
(`STAGE-COMMON-38`, `STAGE-JUDGE-5D`, `GATE-FIX-CAUSE`).

2026-09-09 WP-38: shared resolved-preset contract drives bootstrap/scaffold imports and wiring; publisher examples use the published API, event contracts use events/, business version remains valid. Scaffold Spring/none/.NET smoke and canonical/mirror catalog checks passed.
