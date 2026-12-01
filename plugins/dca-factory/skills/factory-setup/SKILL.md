---
name: factory-setup
description: Sets up the delivery pipeline in a project and does only what is missing — the project description (through the project's description skill), a git repository, the runner, gate and commit hook, and the stack-profile lines for what the project's code has gained. Idempotent, in any order relative to the code — before the first line of code, after it, or in an existing project. Use when a project has no factory yet, when the backlog skill says the project description is missing, after a browser runner or a formatter was added, or on "/factory-setup". Writes no story and no code, and never updates an installed pipeline (that is /factory-update).
license: PolyForm-Shield-1.0.0 — complete terms in LICENSE.md, what is yours in NOTICE.md
---

# Set up the factory

The factory has three parts, and this skill sees to each one: a **project description** (what is to
be built), a **backlog** of epics and stories, and a **runner** that works through them. Input: the
project. Output: what was missing, and one line for everything that was already there.

```
dca-factory.profile.yaml   the stack profile — the person's, committed
dca.profile.yaml           the method's configuration (optional; the defaults otherwise)
product/                   what is to be built and what holds (a person writes it, the gate keeps the spec)
  overview.md · tech.md · domain.md · spec/<context>/scenarios.md · spec/<context>/glossary.md
  epics/<epic>/epic.md · <story>/story.md · <story>/decisions/<nn>.md
.agents/factory/           the installed pipeline (gate, cli, runner, hook)
.dca-factory/runs/<story>/ the run's protocol: hand-overs, marks, journal — disposable
docs/                      what exists and why — written after the code, some of it generated
```

## Do — check each, do only what is missing

1. **The project description.** Run `python3 .agents/factory/story-gate.py --project` where the
   gate is installed; otherwise look for the files the `AGENTS.md` section
   `<!-- dca-describe: start -->` names, `product/overview.md` and `product/tech.md` by default.
   Missing or incomplete → use the project's description skill where it is installed — the skill
   whose description says it writes the project description (in a DCA project `dca-describe`) —
   and let it write the files with the person. Where no such skill is installed, say so, name
   the skill and the headings the guide gives the description (product: what and for whom,
   surfaces, how it works, look and feel, qualities, not part of the product; tech: stack, frontend
   approach, persistence, runtime, integrations, version policy), and write no template yourself.
   The designed domain (`product/domain.md`) is optional here.
2. **Git.** `git rev-parse --is-inside-work-tree`. Not a repository → offer `git init` and run it on
   the person's confirmation. The pipeline's commit hook and its worker lock live in `.git`; the
   setup script stops without one, so a repository is never created behind anyone's back.
3. **The runner.** No `.agents/factory/factory.sh` → run the pipeline's setup from this skill's
   pipeline, for the tool you are:
   `bash <this skill's folder>/../factory-run/scripts/factory.sh setup --tool <claude|codex|opencode>`,
   and report what it printed. It works without code: what it cannot detect it leaves out of the
   stack profile. It writes the profile first — the build commands the presets detect, and a
   carrier line only for a method skill that is installed beside the pipeline (`carrier.frontend:
   frontend` where the project has a browser surface; the skill follows the styling method and the
   browsers `tech.md` names) — then places the
   skills (copies from a plugin cache, links from a checkout; the install manifest
   `.agents/factory/gate.installed` records which, and the install keeps links out of git itself), copies the gate, the runner and the observer,
   installs the commit hook and the pipeline's section in `AGENTS.md`. Say which mode it chose and
   why, in its words. Say once, for Claude Code: the permissions it wrote into `.claude/settings.json`
   count only after the workspace is trusted (the trust dialog of the first interactive session); until
   then the session-start hook and the gate ask.
4. **What the profile does not know yet.** The runner is there → run
   `bash .agents/factory/factory.sh setup --check`. It lists the detected keys the profile lacks
   (a browser runner, a formatter, a carrier skill installed since) and the values that differ from
   detection. Show its output as it is — each key as a block with the profile's value, the detected one
   and the command that takes it; do not retell it. On the person's confirmation run `setup --write`; it adds the missing keys
   and never overwrites a value a person wrote. A differing value is theirs to keep or to replace
   (`setup --write --replace <key>`, on their word). It refuses a pipeline older than the installed one as its
   source (a plugin-cache entry left from before) and names `FACTORY_PLUGIN_DIR` for the one the project came from.
4a. **The end-user suite brings its application.** Where the profile has an `e2eTest:` command, run
   it once with nothing started beforehand. Green, and it ran tests (not zero, not all skipped) → the
   gate can trust it. Red because nothing answered, or skipped for a missing base URL → the suite
   drives an application someone has to start first; say so and hand it to the method's browser
   capability (in a DCA project `dca-add browser`), which makes the suite start the application itself
   on a free port. Until then every end-user check of every story depends on what happens to run on
   that address.
4a'. **The integration level.** Every scenario but a story's happy path runs at the integration level, so
   a profile with no `test.<name>:` line and no `integration: none` stops the first story's plan — `setup
   --check` names it as *no integration level*. Ask once: set one up through the method's capability (in a
   DCA project `dca-add integration-tests`), then `setup --write` takes the detected `test.integration:`
   line; or `integration: none`, written on the person's word, and the scenarios take the next level the
   project has.
4a''. **The browser suite in `required:`.** Where the profile declares `e2eTest:` and a `required:` line without
   it, `setup --check` names *e2eTest in required*: no gate runs the suite whole, so a test that depends on
   another's data or on the order passes every story and fails the first full run. Propose adding `e2eTest`
   to `required:` where the suite starts the application itself; write it on the person's word — `required:`
   is theirs. A suite that needs a system started by hand stays out and runs in CI.
4a'''. **The rule sets.** No list names them: a skill whose rules carry ids that plan, test, build or tidy carries
   (`carrier.<stage>:`, a comma list; the guard, the frontend craft) is a rule set — that stage loads it, the review
   checks against it, and a finding's `rule:<skill>/<slug>` resolves in it. A first setup writes the carrier lines:
   testing in test (e2e-testing too where there is a browser runner), the modelling craft, the DDD and hexagonal rule
   sets, clean-code and the frontend craft in build (frontend even before the project has a page; skill-writing
   where the project writes skills), clean-code in tidy — the same for every tool —, and installs them. From then on
   the lines are the person's. Where a skill with rule ids is installed in any of the project's skill folders —
   published or the project's own (team-conventions) — and no carrier line names it, `setup --check` names them all
   in one proposal (*`<skill>`, `<skill>` (not selected for this project) declare rule ids and no stage carries
   them — add?*) with the carrier line to paste, for the stage each belongs to (the guard skill `dca-discipline` as
   `carrier.guard:`, build where nothing says otherwise; the method's audit `dca-audit` never — a person runs it). Ask the person; on their word write that line — `setup --write` and `factory.sh update` never add a
   skill to an existing carrier line. A skill of a stage that writes no code (product discovery, the glossary, the
   context map) is no rule set.
4b. **Acceptance.** Where the product description's `## Surfaces` names web pages and the profile
   has no `acceptance:`, propose `acceptance: pages` — a story with something to see then waits for a
   human's look before it is delivered — and a `run:` line with how a person starts the application.
   Write both on the person's confirmation; `none` is their answer too.
5. **Everything present** → say so in one line per part, and name the next step: `/factory-backlog`
   for the first epic, or `/dca-new` where the project has a description and no code yet.

The three ways in all end at the same files:

```
/factory-setup → /dca-new → /factory-setup → /factory-backlog → /factory-run      description first
/dca-new → /factory-setup → /factory-backlog → /factory-run                       code first
/factory-setup                                                                    an existing project
```

## When the stack moved

Detection that finds what the profile lacks — a browser runner, a formatter, an integration level added since
setup — also means the technical description is behind. Name the `## Stack` line of the technical description
that does not say it yet, and leave the change to the description skill (`/dca-describe <change>` in a DCA
project); where the capability came in through `dca-add`, the line is already there. This skill writes the
profile, never the description.

## Structural questions

A plan that needs a new bounded context, a new relationship between contexts or a surface an actor
lacks writes a decision record like any other question; `/factory-decisions` takes the answer and
brings the project description in line. This skill does not answer them.

**Speak in skills.** You run the commands; the person gets the result and, for a next step, the
skill that does it (`/factory-backlog`, `/factory-status`, `/factory-run`) — never a shell command
to type, unless the person asks how to do something without a session. You may run `factory.sh` for
everything that starts no tool — `setup`, `backlog`, `status`, `decisions`, `update`, `verify`,
`check` — but never `run`: it starts a tool process per stage on top of this session.

## Do not

- Do not write a story, an epic or code, and no description text of your own — the description is
  the person's, written through the description skill.
- Do not touch an installed runner, gate or hook: replacing them is `/factory-update`, kept apart on
  purpose so a setup never changes what governs a project.
- Do not run `git init`, `setup --write` or a move without the person's confirmation.
- Do not call a skill that writes code (`/dca-new`, `/dca-init`) yourself; name it as the next step.
