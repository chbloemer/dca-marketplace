# dca-marketplace

Claude Code plugins for **Domain-Centric Architecture (DCA)**: the architecture method (`dca-core`),
the craftsmanship practices around it (`dca-craft`), a delivery pipeline that puts one story through
gates instead of through good intentions (`dca-factory`), and an optional cockpit for that pipeline
(`dca-factory-cockpit`).

They also work outside Claude Code — Codex and OpenCode read the same skill folders (see
[Other tools](#other-tools)).

## Install

Add the marketplace once, then install what you need. No clone, no build step:

```
/plugin marketplace add domain-centric-development/dca-marketplace

/plugin install dca-core@dca-marketplace       # the architecture method
/plugin install dca-craft@dca-marketplace      # testing (TDD, BDD), Clean Code, ADRs, end-user tests, frontend, discovery, glossary, context map, reviews
/plugin install dca-factory@dca-marketplace    # the delivery pipeline
/plugin install dca-factory-cockpit@dca-marketplace   # optional, Claude Code only: the pipeline as a cockpit
```

Check it worked: `/plugin` lists each one as *installed*, and its skills appear under the plugin's
name — `dca-core:dca-init`, `dca-factory:factory-setup`, and so on. A plugin that stays absent
after `/plugin marketplace add` was added to the marketplace but never installed; install it by
name as above.

To pick up new versions later:

```
/plugin marketplace update dca-marketplace
```

Only for working *on* these plugins — a clone, so edits take effect without a release:

```
/plugin marketplace add <path-to-your-clone>
```

## Which plugin do I need?

| You want to | Install |
|---|---|
| write DDD/hexagonal code with the conventions enforced, ask what DCA says about something | `dca-core` |
| start a DCA project from nothing, or add DCA to an existing one | `dca-core` (`/dca-new`, `/dca-init`) |
| The testing craft with TDD and BDD, Clean Code, ADRs, end-user tests, a maintainable frontend, product discovery, a glossary, a context map and an outside review — with or without DCA | `dca-craft` |
| deliver stories through plan → test → build → tidy → judge → document with a gate between | `dca-factory` (+ `dca-core` for the method) |
| see and steer that cycle in a Claude Code pane and a band above the prompt — discover feeding backlog, run, decide, delivered | `dca-factory-cockpit` (optional, Claude Code only) |

`dca-core` and `dca-craft` are what a developer invokes directly. `dca-craft` knows no DCA
artifact: it reads what any project has — code, glossary, context map, `AGENTS.md` — which makes its
reviewers an outside view. `dca-factory` owns the *process* and uses the other two where they are
installed; it carries no architecture knowledge of its own, so there is never a second truth about
how the code should look.

## Using it

| Where you start | Commands |
|---|---|
| **from zero** | `/dca-describe` (what is to be built) → `/dca-new` (a running skeleton: generator, git, the DCA part, a formatter, a browser runner where there are pages) |
| **an existing project** | `/dca-init` (the DCA part: packages, one architecture test, the method's section in `AGENTS.md`) |
| **one capability later** | `/dca-add rules <set>` · `freeze` · `formatter` · `browser` · `integration-tests` · `http-stub` · `coverage` · `event-delivery` |
| **delivering stories** | `/factory-setup` → `/factory-backlog` → `/factory-run` |

### Start a project, or adopt DCA in one

```
/dca-describe     # product/overview.md, tech.md, domain.md — with you, one question per heading
/dca-new          # from an empty directory: the skeleton from the stack's generator, then the rest
/dca-init         # in an existing project: the DCA part only
```

`/dca-init` adds the published packages — Java `dev.domaincentric:dca-building-blocks` +
`dca-archunit` (Maven Central), .NET `DomainCentric.BuildingBlocks` + `DomainCentric.ArchRules.Xunit`
(NuGet.org) — and generates **one** architecture test that runs the whole rule catalog against
your project's layout. It writes the method's section into `AGENTS.md`: the conventions file and the
skills by role, so a person working by hand in a session has what a pipeline stage has. From then on
`/dca-discipline` applies the invariants while you edit, `/dca-modelling` builds the domain types,
`/dca-audit` audits a project, a context or a diff for what static rules cannot, and `/dca-knowledge` answers "what does DCA say
about X" from a catalog it cites rather than from memory. `/dca-new context|usecase|aggregate|store|domainservice`
lays out one more element.

Details, skill by skill: **[dca-core/README.md](plugins/dca-core/README.md)**.

### Deliver a story through the pipeline

```
# the foundation — once, and when something moves
/dca-describe             # the project description — product, technical decisions, designed domain
/dca-describe <change>    # change one statement of the description, in your words
/factory-setup            # git, the runner, the stack profile — only what is missing

# the inflow — new work for the backlog, when there is some to find
/factory-discover <topic> # which problem is worth solving: a report with sources, proposed epics

# the cycle — backlog → run → decide → delivered, with every story
/factory-backlog          # write the epic and the story, in the contract the gate reads
                          # (epic <id> --from <report> · stories <epic> · release <story> …
                          #  · journey <epic>)
/factory-run              # plan → test → build → tidy → judge → document, gated
/factory-run <your words> # a wish: written as a story (which epic, the criteria), then run
/factory-status           # what runs, what waits for a human, what each story cost
/factory-decisions        # answer what a run may not decide — and accept a story you looked at
/factory-verify           # check what that run actually did, and the pipeline itself
/factory-update           # bring the project's copy of the pipeline up to the newest one
/factory-help             # the flow, every command for agent and shell, the marks, the files
```

With `acceptance: pages` in the profile, a story with something to see waits for a human's look
before it is delivered; a correction goes into the same story, which runs again.

The commands above run in an agent session. The same factory runs without one, and all four ways read and
write the same files — start a story in one, answer its question in another:

| From | Start with |
|---|---|
| an agent session | `/factory-run` — the stages in your session, with the conversation |
| a terminal or CI | `bash .agents/factory/factory.sh run --tool claude` — one process per stage, unattended |
| a browser | `bash .agents/factory/factory.sh up --serve` — the factory in the background, steered from a page on 127.0.0.1: wish, release, answer, accept, stop |
| the cockpit | `/factory-cockpit` — the cycle in a Claude Code pane, what waits in a band above the prompt |

`factory.sh down` ends a factory started with `up`, after its running stage.

The pipeline needs three things from your project: a **project description** under `product/`, a
**stack profile** (`dca-factory.profile.yaml` — your build and test commands, detected
from presets) and the gate script next to it. `/factory-setup` sees to all three; underneath it runs

```
bash <plugin>/skills/factory-run/scripts/factory.sh setup --tool claude
```

Details, including the backlog contract and every gate check:
**[dca-factory/README.md](plugins/dca-factory/README.md)**.

### Craft on its own

```
/testing              # test levels, fixtures, names; test first (TDD) or scenario first (BDD)
/clean-code           # names, function size, smells, while you edit
/adr                  # record a decision so the next reader finds the reasoning
/e2e-testing          # Page Objects, stable selectors, one flow per test — and setting up a runner
/frontend             # pages, components, stylesheets that stay maintainable
/ubiquitous-language  # the glossary per context
/context-map          # the designed context map
/product-discovery    # a problem, its evidence and an observable outcome, every claim with its source
/review               # a change against rule sets (clean-code, review-ddd, review-hexagonal, …), anchored findings only
```

No DCA assumptions; usable on any project.
Details: **[dca-craft/README.md](plugins/dca-craft/README.md)**.

## How they fit together

Three layers with three owners, which is why they are separate plugins; the cockpit only draws the
pipeline and owns nothing:

| Layer | Owner | Where it lives |
|---|---|---|
| **method** — markers, rules, conventions, the project description, the knowledge catalog | the architecture | `dca-core` |
| **craft** — how a test, a name, a decision record, a glossary, a map, a review is done | the profession | `dca-craft` |
| **pipeline** — stages, gates, backlog contract, hand-over files | the delivery process | `dca-factory` |
| **project knowledge** — the description, the backlog, build commands, glossary, maps | *your project* | files in your repository |

They change at different times and for different reasons. A new rule is a method change; a new
build command is a project change; a new stage is a process change. Nothing in the pipeline knows
your domain, and nothing in the method knows your build.

## Other tools

The pipeline's carriers are deliberately portable: `SKILL.md` folders and one dependency-free
script — no stage needs a plugin manifest, a tool's hooks or agent frontmatter. Codex and OpenCode discover skills
from a project-local directory, so the setup writes them there:

```
bash <plugin>/skills/factory-run/scripts/factory.sh setup --tool codex      # or opencode, or all
```

For those tools it installs the craft skills as well, because they have no plugin mechanism to find
them by — copied from a plugin cache, linked from a checkout (`--copy`, `--link` name the other). Verified: Codex 0.153.0 and OpenCode 1.18.15 list the same skills and run the same
stages against the same gate.

## Troubleshooting

**A plugin does not appear after adding the marketplace.** Adding a marketplace makes its plugins
*available*; each still has to be installed by name (`/plugin install <name>@dca-marketplace`).

**A skill I edited in a clone does not change anything.** Installed plugins are copies taken from a
git commit, not from your working tree. Commit, then `/plugin marketplace update` — or, while
developing, add the clone as the marketplace and let the project link the skill folder directly.

**The pipeline says a command is "skipped and named".** Your stack profile does not declare it. That
is deliberate: a gate that fails on something nobody configured gets switched off, so it reports the
gap instead. Add the command to `dca-factory.profile.yaml`.

**A gate refuses a story I consider fine.** Read the check name in its output — each one states what
it refused and why. `factory-verify` shows the same checks against fixtures if you suspect the gate
rather than the story.

## Background

DCA is described in:

- [dca-guide](https://github.com/domain-centric-development/dca-guide) — compact reference
- [dca-java](https://github.com/domain-centric-development/dca-java) — `dca-building-blocks` (markers), `dca-spring` (runtime adapters), `dca-archunit` (rules) and `dca-archunit-spring-modulith` (Modulith verification) for Java
- [dca-dotnet](https://github.com/domain-centric-development/dca-dotnet) — `DomainCentric.BuildingBlocks` and `DomainCentric.ArchRules` for .NET
- [dca-ecommerce-sample-java](https://github.com/domain-centric-development/dca-ecommerce-sample-java) — reference Java/Spring implementation
- [dca-ecommerce-sample-dotnet](https://github.com/domain-centric-development/dca-ecommerce-sample-dotnet) — reference .NET implementation

This marketplace turns those principles into Claude Code tooling.

## Author

**Christoph Bloemer** — [@chbloemer](https://github.com/chbloemer)

*Written with AI assistance — drafted mainly by Claude, reviewed and directed by the author
since 2025.*

## Licence

Two licences, one per kind of plugin:

| Plugins | Licence |
|---|---|
| `dca-core`, `dca-craft` — the method and the craft | MIT — see [LICENSE](LICENSE) |
| `dca-factory`, `dca-factory-cockpit` — the delivery pipeline | PolyForm Shield 1.0.0 — see [LICENSE.md](plugins/dca-factory/LICENSE.md) |

The factory may be used for any purpose, commercially too, except to provide a product that competes
with it. What it produces in a project — code, tests, specifications, stories — belongs to the
project, and the pipeline copy it installs may be committed with it; [NOTICE.md](plugins/dca-factory/NOTICE.md)
says what is whose. dca-factory up to 0.171.4 and dca-factory-cockpit up to 0.43.1 were published
under MIT and stay under it.

Contributions are accepted under the licence of the plugin they change and under the
[Contributor Licence Agreement](CLA.md), which lets the copyright holder additionally publish them
under other terms; [CONTRIBUTING.md](CONTRIBUTING.md) says how.
