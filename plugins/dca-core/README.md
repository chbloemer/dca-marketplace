# dca-core

The **Domain-Centric Architecture** method as skills, for Java/Spring and .NET/C#. For the craft
around it that holds in any architecture style — testing (TDD, BDD), Clean Code, ADRs, end-user tests, the glossary,
the context map and the review with its general rule sets — see the companion plugin
[dca-craft](../dca-craft/).

## Start here

The verbs follow one another — describe → new → init → add:

| Where you start | Skill |
|---|---|
| nothing written yet | `/dca-describe` — the project description under `product/`, with you |
| an empty directory | `/dca-new` — a running skeleton from the stack's generator, then git, the DCA part, a formatter, and a browser runner where there are pages |
| an existing project | `/dca-init` — the DCA part only |
| one capability later | `/dca-add rules <set>` · `freeze` · `formatter` · `browser` · `integration-tests` · `http-stub` · `coverage` · `event-delivery` |

`/dca-init` adds the published packages and generates **one** architecture test that runs the whole
rule catalog against your layout — nothing else to wire — and writes the method's section into
`AGENTS.md`: the pointer to `dca.profile.yaml` and the installed skills by role, so a person developing by hand
has what a pipeline stage has. After that the daily work: `/dca-modelling` builds the domain types,
`/dca-discipline` applies the invariants while you edit, `/dca-audit` audits what a static rule
cannot (aggregate design, use-case granularity, port semantics, naming drift), and `/dca-knowledge`
answers a question about DCA from the vendored catalog and cites the node it read.

The same start gives the same questions and the same report. `/dca-describe`, `/dca-new project` and
`/dca-init` each ask from a question catalogue (`reference/questions.md`): every answer is looked up first,
and only the open ones are asked — all at once, in the catalogue's order, word for word. `/dca-new project`
asks the description's, its own and `/dca-init`'s open questions in one pass before the generator runs.
Both end with a report read from the disk (`dca-init/scripts/dca-report.py`) — Stack, Generator, DCA part,
Formatter, Browser runner, Proof, Git, Open — with every field present and `—` where there is nothing.

## What's inside

### Skills (8)

| Skill | Purpose | When it triggers |
|---|---|---|
| `/dca-describe` | Writes the project description with the person — `product/overview.md`, `product/tech.md`, `product/domain.md` (through `/context-map`) — and the `AGENTS.md` line that makes every implementation read them first; drafts from the code where there is code, never invents an answer; `/dca-describe <change>` changes one statement in your words | Before the first code or story, when the description is missing, or when one decision changes |
| `/dca-new` | `project` from an empty directory (generator, git, `/dca-init`, `/dca-add formatter`, `/dca-add browser`); `context`, `usecase`, `aggregate`, `store`, `domainservice` lay out one more element, Java or C#. Invoked by a person only | Starting a project; adding DCA structure |
| `/dca-init` | Adds the published packages (Java: `dca-building-blocks` + `dca-archunit`; .NET: `DomainCentric.BuildingBlocks` + `DomainCentric.ArchRules.Xunit`), one architecture test with the project's `DcaLayout`, a `dca-archunit.properties`, and the method's section in `AGENTS.md` | Introducing DCA into an existing Java or .NET codebase |
| `/dca-add` | One capability into an existing setup: another rule set, freezing existing violations, a formatter (formatted once, whole), a browser runner, an integration level, an HTTP stub, test coverage over every suite, an outbox for transactional event listeners | A capability the project gains later |
| `/dca-modelling` | The tactical-modelling craft: aggregates, entities, values, ids, domain and integration events, domain services, factories, specifications, repositories and stores, in both language spellings; a new term goes through `/ubiquitous-language`; ends with a report | Designing or implementing a domain concept |
| `/dca-discipline` | The invariants, in one place: framework-free domain, dependency inversion, bounded-context isolation, event hygiene, named failures | Editing `domain/`, `application/`, `adapter/` |
| `/dca-audit [project \| <context> \| <path> \| diff]` | The method's audit: the standing per bounded context in two blocks — the rule suite set by set, opened to the failing rule, and the review checklist section by section — then the findings the rules cannot catch (aggregate design, use-case granularity, port semantics, result shape, event hygiene, declarations against the map), and the rules of the suite to switch on next — the brownfield entry beside `/dca-init`; a delivery pipeline's review checks it only where a stage that writes the change carries it | Auditing a project, a context or a diff for DCA compliance |
| `/dca-knowledge` | Grounded Q&A + recipe-driven **build loop** over the OKF knowledge catalog — traverses marker↔rule↔ADR↔section links, cites the node path it read, and `save` proposes a new node to the catalog's owner — the shipped copy stays read-only | Asking what DCA says about X, or constructing DCA code from recipes + rule checklists |

dca-core has no agents. A long modelling session may run in a subagent where the tool has them; the
reviewer agent lives in dca-craft beside the `review` skill it applies.

## Rule ids

Every rule of `dca-modelling`, `dca-discipline`, `dca-audit`'s checklist, `dca-describe`, `dca-new`, `dca-init` and
`dca-add` whose breach is a defect is citable: a rule only that skill states carries `{#<skill>/<slug>}` first on
its line; a rule the architecture suite checks names its rule (`DCA-TAC-006`); a rule a craft rule set already states
names that id (`rule:review-hexagonal/one-refusal-style`) — one rule, one id. A finding cites `rule:<id>`. So
`dca-modelling` and `dca-discipline` are rule sets: the `review` skill checks a change against them wherever a
delivery stage that writes the change carries them (`carrier.build`, `carrier.guard`), or a person loads them beside
it.

## Recommended companion

Install [dca-craft](../dca-craft/) alongside: `/ubiquitous-language` and `/context-map` keep the
glossary and the designed map the method's skills write through, `/e2e-testing` carries the browser
runner `/dca-add browser` sets up, and `/review` with the rule sets (`/review-ddd`, `/review-hexagonal`,
`/clean-code`, and `dca-modelling` / `dca-discipline` from here) checks a change beside `/dca-audit`.

## Configuration: `dca.profile.yaml`

The project's layout lives in its architecture test: the `DcaLayout` passed
to `DcaArchitectureTest` (base package or root namespace, layer folder names
such as `incoming` vs `in`, suffixes such as `*UseCase` vs `*ApplicationService`
and `*Resource` vs `*Controller`) and the rule selection in
`dca-archunit.properties`. Skills read those first. Everything else the method
configures stands in one file at the project root, `dca.profile.yaml` — flat
`key: value` lines, every key optional; a project without it runs on the
defaults. `/dca-init` writes it and points at it from `AGENTS.md`
(``- configuration: `dca.profile.yaml` ``); `/dca-add` and `/dca-describe` add
their keys to it.

| Keys | What they hold | Written by |
|---|---|---|
| `root` (default `product/`), `overview`, `tech`, `domain`, `spec`, `epics`, `discovery` (default `<root>/overview.md`, `<root>/tech.md`, `<root>/domain.md`, `<root>/spec`, `<root>/epics`, `<root>/discovery`) | where the project description, the living spec and the backlog are; each place overridable on its own | `/dca-describe`, where the person wants them elsewhere |
| `language`, `base_package_or_namespace`, `framework_preset`, `framework_origin`, `injectable_annotation`, `transactional_annotation`, `transaction_mode`, `operation_containers`, `verify_command` | the resolved framework configuration | `/dca-init` |
| `use_case_suffix`, `input_port_suffix`, `repository_suffix`, `controller_suffix`, `rest_controller_suffix`, `failure_suffix` | the naming the suite holds the project to, and the failure suffix | `/dca-init` |
| `catalog_path`, `building_blocks_api` | a live catalog for `/dca-knowledge`; the catalog node of the markers | by hand; `/dca-init` |
| `format`, `formatFix`, `browser`, `selector`, `appStart`, `integration`, `integrationTest`, `reset`, `http.stub`, `coverage`, `coverageReport` | the capabilities added later and their commands | `/dca-add` |

`spec` is the living spec: per bounded context `<spec>/<context>/scenarios.md` (what holds — written
only by a delivery, through a pipeline's gate or by hand, never by a skill) and
`<spec>/<context>/glossary.md` (the context's language, from the moment the context is designed — the one
file there that skills write, through `/ubiquitous-language`; the designed domain holds none), and `<spec>/journeys.md` for the flows across contexts. `<context>` is the
context's name in lowercase, words joined by `-` (`Product Catalog` → `product-catalog`).

A project with the earlier conventions file (`.agents/dca/conventions.md`)
has its lines moved into `dca.profile.yaml` by the next `/dca-init`. Glossaries
still beside the domain code are moved into the spec by a migration —
`factory.sh update` in a project with a delivery pipeline, `git mv` otherwise;
`/dca-init`'s report names them.

## The vendored knowledge catalog

`/dca-knowledge` ships a **vendored copy of the OKF knowledge catalog**
(`skills/dca-knowledge/catalog/`, markdown nodes): the full DCA
implementation guide anchored to the building-block marker contracts and the
rule catalog of both libraries, plus the authored extensible zone (recipes,
design-fork decisions, pitfalls, code templates, notes). It is regenerated from
the sources on every catalog build, so it never drifts — and it makes grounded
answers and the build loop work in any project with no setup. An in-repo or `catalog_path`-configured catalog takes precedence
over the vendored snapshot.

## What this plugin deliberately does NOT include

- **Craft independent of the architecture style** (testing with TDD and BDD, Clean Code, ADRs, end-user tests, glossary,
  context map, the review and its general rule sets) — see dca-craft.
- **Event Storming / Discovery workshops** — those are facilitated activities,
  not tooling. The skills use Event Storming's grammar (event, command, aggregate,
  read model, policy, hot spot) to ask for the domain's words; the workshop itself
  stays outside.

## Installation

```
/plugin marketplace add domain-centric-development/dca-marketplace
/plugin install dca-core@dca-marketplace
/plugin install dca-craft@dca-marketplace   # recommended companion
```

## Author

**Christoph Bloemer** — [@chbloemer](https://github.com/chbloemer)
