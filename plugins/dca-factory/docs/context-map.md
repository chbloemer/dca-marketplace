# Context map — the factory

The factory's package (`skills/factory-run/scripts/dca_factory/`) is built the way it teaches: five bounded contexts,
each in DCA layers, a shared kernel, the building blocks outside them and a composition root; the page that shows every
context is delivery's incoming adapter (`delivery/adapter/incoming/web/`), given its use cases by the root.

```mermaid
flowchart LR
    discovery["discovery<br/>(supporting)"] -- "release: proposal → epic" --> delivery["delivery<br/>(core)"]
    delivery -- "delta: the story's criteria and the plan's delta" --> spec["spec<br/>(core)"]
    spec -. "query: is journey X there and proven?" .-> delivery
    spec -. "future: delivered, unguarded → a new discovery" .-> discovery
    delivery -- "published: the registered rules and the workflow's stages" --> rulebook["rulebook<br/>(supporting)"]
    delivery -- "published: findings with their class, records, refusals, assumptions" --> learning["learning<br/>(supporting)"]
    learning -. "files a lesson in the decision inbox, a cleanup task in the backlog" .-> delivery
```

| Context | Subdomain | Language | Glossary |
|---|---|---|---|
| **discovery** | supporting | problem, option, outcome, evidence, proposal, report | [glossary/discovery.md](glossary/discovery.md) |
| **delivery** | core | epic, story, decision record, stage, brief, gate, journal, usage — features: backlog, decisions, delivery, description, cost | [glossary/delivery.md](glossary/delivery.md) |
| **spec** | core | criterion, rule, scenario, feature, test line, journey, delta | [glossary/spec.md](glossary/spec.md) |
| **rulebook** | supporting | rule, rule id, enforcement, part, outcome, flow, marker, citation | [glossary/rulebook.md](glossary/rulebook.md) |
| **learning** | supporting | signal, signal key, threshold, candidate, lesson, place, owner, decided, back after, contrast | [glossary/learning.md](glossary/learning.md) |

## Relationships

**discovery → delivery — Customer/Supplier, at the release of a proposal.** Discovery writes a report and proposes
epics (and description changes); it never edits the backlog or the description itself. A person releases a proposal;
it is translated one to one into an epic — intent, goal, metric, domain contact — that links its report, and from
then on the epic is delivery's. Which proposals became epics, discovery asks delivery, not its files.

**delivery → spec — Customer/Supplier, at the delta.** Delivery hands over a story's criteria and the plan's delta
(added, changed, removed, moved, renamed); spec merges them into what holds. Spec publishes it as an open host service,
`spec/api/`: a criterion as an entry, the delta as the plan writes it, problems as sentences. Spec knows no story, no epic and no way
of delivery: two implementations of the same backlog end in the same spec. Delivery asks spec in spec's terms
whether a journey is there and proven; "delivered, unguarded" is delivery's state.

**delivery → rulebook — Published Language, the rulebook Conformist, through delivery's `api/rules.py`.** Delivery registers each rule where it decides
— a gate check with `@check(..., rule=…)`, a pass action with `@on_pass(..., rule=…)`, a runner's step with
`@decides(…)` — and publishes them with the workflow's stages as plain data; the rulebook takes them as delivery says them
and adds the rules the skills mark in their text. Delivery knows no rulebook. A *rule* there is the factory's; a *rule*
in spec is a `### Rule:` that groups criteria — two words, two contexts.

**delivery → learning — Open Host Service and Published Language, learning Conformist, through delivery's
`api/learning.py`.** Delivery publishes, as plain data, each story's findings with their class (target, type,
qualifier — delivery's: the judge writes it, the gate checks it), its answered assumptions without the factory's own
process marks, its gate refusals from the journal, the decision records' tags and the acceptances' correction codes,
and the lesson records with their answers. Learning counts what repeats in them and remembers what was decided. The
one write runs the same way: learning hands delivery a lesson record's text (`ask_lesson`), delivery files it in its
decision inbox and keeps the answer and `LessonAnswered`; that a lesson's `not-now` or `never` settles without a skill
is the one word delivery reads of it. A cleanup task is filed the same way: learning counts the open findings per
class and context, reads the backlog's items (`backlog_items`) and hands delivery a draft task's text (`file_item`,
`file_epic` for the `cleanup` epic), which delivery runs like any task once a person released it. Delivery knows no lesson: the backlog run calls a function the composition root
hands it when nothing more can run, and the root hands learning's.

**In the code**, each context declares the contexts whose `api` it uses as `__dca__ = BoundedContext(upstreams=…)` in
its package, the shared kernel `__dca__ = SharedKernel()`; the rule suite of DCA-Python holds the imports to them.
Besides the crossings above, two run back: discovery asks delivery's `api` which proposals became epics, and spec
asks it for the open stories and their proofs.

**Open host services and external systems, in the code.** The `api` packages of delivery, spec and discovery are
functions, so each declares its package `__dca__ = OpenHostService()`. Delivery is the one context that reaches outside
the code base; it declares what it runs as `ExternalUpstream`: git, the git remote (a claim held across factories), and
the agent tools claude, codex and opencode — each behind an outgoing adapter (`adapter/outgoing/git/`,
`adapter/outgoing/tools/`) that translates their output into delivery's terms.

**spec → discovery — not built.** An epic delivered and unguarded, or an outcome that does not happen, would start a
new discovery: a future crossing, shown so it is not forgotten.

## Outside the contexts

| Part | What it is |
|---|---|
| `building_blocks.py` | the markers of `dca-building-blocks`, in Python — a dependency of every context, depending on none |
| `sharedkernel/` | what several contexts read alike: a project's markdown (front matter, sections, the text), the profile, and the one boundary to the platform and the environment (`adapter/outgoing/platform/`: files, paths, processes) |
| `infrastructure/` | the composition root: wires each port to its adapter |

`contract.py` at the package's top is the version stamp alone — `CONTRACT` and `VERSION`, read by
name by `factory.sh` and by an installed copy of any other release; no other module sits at the top. `factory-verify`
holds every module to its place and the layers (`architecture.py`), `mypy --strict` the types (`mypy.ini`).
