# dca-craft

Craft skills and agents that are **independent of the architecture style**: how a test, a name, a
decision record, a frontend, a problem worth solving, a glossary, a context map and a review are done. Usable on any project; nothing in
the skills or agents names an artifact of Domain-Centric Architecture. That is what makes its
reviewers an **outside view** — they read what any project has: the code, the glossary, the context
map, `AGENTS.md`.

It pairs with [dca-core](../dca-core/), which adds the DCA method, and with
[dca-factory](../dca-factory/), whose stages use these skills as carriers where they are installed.

## Start here

Pick the skill for what you are about to do — `/testing` before writing or planning a test (test first or scenario first), `/clean-code`
while editing, `/adr` when a decision needs to outlive the conversation, `/e2e-testing` when a
user-visible flow needs a test (or a project has no browser runner yet), `/frontend` when a page,
a component or a stylesheet changes, `/product-discovery` when a problem needs framing before
anyone builds, `/ubiquitous-language` when
a term enters the model, `/context-map` when a context or a relationship changes, `/review` with the rule sets that
fit before a change is merged, `/skill-writing` when a skill or a rule a model reads is written or grows. Nothing has to be set up first.

## What's inside

### Skills — applied while writing and reviewing

| Skill | Purpose | When it triggers |
|---|---|---|
| `/testing` | The testing craft: the level a criterion is tested at (unit, port, adapter, end to end), a fresh and visible fixture, one behaviour named after what it proves, a test seen red first, no logic in a test, state over interaction, injected time, no sleeps, no flaky test left standing, locators by stable marker — and the two ways of writing a test, test first (TDD: red, green, refactor) and scenario first (BDD: Given/When/Then to the test); answers in rows a script can read | Writing, planning or reviewing tests; adding new behaviour |
| `/clean-code` | Naming, function size, SLAP, SOLID, smells with their refactorings, Boy-Scout-Rule — the clean-code rule set of a review as well | Any code edit |
| `/adr` | Architecture Decision Records (Michael Nygard format, immutable after Accepted) | Non-trivial architectural choice |
| `/e2e-testing` | The end-user-testing craft: Page Objects, stable selectors, one flow per test, explicit waits, diagnosis-first when a test breaks — and setting up a browser runner where there is none, ending in a smoke test shown to fail | Adding or fixing an end-user test; a project without a runner |
| `/frontend` | The maintainable-frontend craft, the default where a project names no rules of its own (a delivery pipeline names it `carrier.frontend`): design principles, cascade layers and one owner per style, state in attributes, tokens in three tiers with a theme file, spacing and type scales with floors, intrinsic layouts with container queries and named widths, components with a contract, templates with landmarks, WCAG 2.2 AA, a living gallery with fixtures, and the checks that keep it true — stack-neutral, for server templates as for React, Vue or Svelte | Building or changing a page, a component, a layout or a stylesheet |
| `/product-discovery` | The discovery craft: a problem framed apart from its solution, users and the evidence about them, options with their risks, an outcome that can be observed, research where every statement cites its source | A problem or a wished deliverable whose work is not yet clear, before anything is planned |
| `/ubiquitous-language` | One glossary per bounded context, naming consistency, polysemy | Adding or renaming a domain concept |
| `/context-map` | The designed strategic map: relationship patterns, subdomain types, the map's structure; draft from the code, update, validate against the code, explain a pattern | Introducing a context, changing an integration |
| `/review` | The one review: a change checked against the rule sets loaded beside it and the project's written rules; per finding its place, the rule it breaks as an anchor (`<file>:<line>`, `rule:<id>`, `term:<word>`), must-fix or should-fix and the defect — or `none`; no nits, no praise, only the change's lines | Before a change is merged |
| `/review-ddd` | The **DDD rule set**: real invariants, entity vs. value, aggregate boundaries, ubiquitous language, event hygiene, repository vs. store, named failures | Loaded beside `/review` for the model's point of view |
| `/review-hexagonal` | The **hexagonal rule set**: dependency direction, port granularity, adapter direction, framework leaks, input-port shape, translation at the edge, failure translation | Loaded beside `/review` for the ports-and-adapters point of view |
| `/skill-writing` | Writing a skill, rule or brief for a model: only what it lacks, imperative and tabular, one job, each rule citable by a stable id `{#<skill>/<slug>}`, `SKILL.md` under 500 lines and ~5,000 tokens with detail in `reference/`, the effect measured | Creating, shortening or reviewing a skill |

### Rule sets

A skill whose rules carry ids (`{#<skill>/<slug>}`) is a rule set: `/review` loads it and a finding cites its rule as
`rule:<skill>/<slug>`. Every craft skill here is one — `clean-code`, `testing`, `e2e-testing`, `frontend`,
`ubiquitous-language`, `review-ddd`, `review-hexagonal`, … —, and so is a project's own skill written the same way
(team conventions in the project's skill folder). Which rule sets a review loads is the caller's choice.

### Agents (2) — the same craft in an isolated context

| Agent | Applies | Adds |
|---|---|---|
| `e2e-tester` | `/e2e-testing` | own context, write tools — for a long test-writing session |
| `reviewer` | `/review` with the rule sets the caller names | own context, read-only tools — no "fix" slips into a review |

**Knowledge lives in the skill, isolation in the agent.** Each agent is a thin wrapper that applies
its skill and adds nothing to it: an agent exists only in a tool that has agents, so craft held in
an agent alone would be unavailable everywhere else.

## Where a project's conventions are

The skills read the configuration file the project instructions (`AGENTS.md`) name in a
``- configuration: `<file>` `` line — flat `key: value` lines — and the designed context map and the
glossary where that file or those instructions place them. Without such a line they fall
back to sensible defaults — `docs/context-map.md` for the designed map, one glossary per context at
`product/spec/<context>/glossary.md` (the `spec:` key moves the folder) — and to what the code itself shows.

## Pairing with dca-core

With [dca-core](../dca-core/) installed, the method's skills use these as their craft: the modelling
skill enters a new term through `/ubiquitous-language`, the description skill writes the designed map
through `/context-map`, and `dca-audit` adds the method's audit beside the general review here. dca-core's configuration file is `dca.profile.yaml`; its `AGENTS.md` section names
it in the ``- configuration:`` line these skills read. The pointers run that way only: nothing here depends on dca-core, and a check in
the marketplace keeps DCA artifacts out of this plugin's skills and agents.

## What this plugin deliberately does NOT include

- **Anything specific to one architecture style** — see dca-core for DCA.
- **Code generators / scaffolds.**
- **Formatter / static-analysis replacement.**
- **A Gherkin runner** — `/testing` turns scenarios into plain tests; adding Cucumber or Reqnroll is the project's stack decision.

## Installation

```
/plugin marketplace add domain-centric-development/dca-marketplace
/plugin install dca-craft@dca-marketplace
/plugin install dca-core@dca-marketplace       # optional: the DCA method on top
```

## Author

**Christoph Bloemer** — [@chbloemer](https://github.com/chbloemer)
