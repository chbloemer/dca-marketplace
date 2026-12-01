---
name: dca-modelling
description: The craft of building tactical DDD types — aggregates, entities, value objects, ids, domain and integration events, domain services, factories, specifications, repositories, stores and named failures. Use when designing or implementing a new domain concept, or when a delivery stage needs the project's implementation craft. Reads the project's conventions and existing types first and adapts to them; it builds, it does not review.
---

# /dca-modelling — building the domain types

Design and implement one domain concept at a time; write code, do not review (a change is reviewed by `review` with
the project's rule sets, this skill among them). The write-time invariants (framework-free domain, dependency
inversion, context isolation, event hygiene, named failures answered once per context) are `dca-discipline`'s —
apply it alongside. A long session may run in a subagent so the main conversation keeps only the closing report.
Unsure what DCA says → `/dca-knowledge`.

A rule the suite checks names its rule (`DCA-…`); one another rule set states names that rule (`rule:<skill>/<slug>`);
one only this skill states carries its own id `{#dca-modelling/…}`. A finding cites whichever stands beside the line.

## How you read the project (mandatory first step)

1. Conventions, in this order: a path given to you, `dca.profile.yaml` at the root (`AGENTS.md` line
   ``- configuration: `dca.profile.yaml` ``), `AGENTS.md`, `CLAUDE.md`; absent key → defaults. Take:
   - language; the markers in two spellings:

     | Java | .NET |
     |---|---|
     | `AggregateRoot`, `BaseAggregateRoot` | `IAggregateRoot`, `AggregateRootBase` |
     | `Value`, `Id` | `IValue`, `IId` |
     | `Repository`, `Store` | `IRepository`, `IStore` |
     | `DomainEvent`, `IntegrationEvent` | `IDomainEvent`, `IIntegrationEvent` |
     | `DomainService`, `Factory`, `Specification` | `IDomainService`, `IFactory`, `ISpecification<T>` |
     | `@BoundedContext` on `package-info` | `[BoundedContext]` on the `XContext` marker class |

     The .NET domain is synchronous; only ports are async.
   - base package / root namespace; marker FQNs from `dev.domaincentric.dca.buildingblocks.…` /
     `DomainCentric.BuildingBlocks.…` unless the project keeps its own
   - layer folders (`incoming`/`outgoing` vs `in`/`out`)
   - suffixes: `use_case_suffix:`, `input_port_suffix:`, `repository_suffix:`, `controller_suffix:`,
     `rest_controller_suffix:` first, then the `DcaLayout` builder in the architecture test, the code last. A failure
     is named by its rule plus `failure_suffix:` (`Exception` when missing)
   - refusal style per context: technical description (`tech:`, `product/tech.md`) line
     `Refusals (<context>): thrown | returned`, else `Refusals: …`, else the existing use cases
   - Lombok or records; C#: `sealed record` for values and events, `readonly record struct` for ids
   - allowed domain imports (JSpecify, Apache Commons…)
2. Inspect the code: identity in existing aggregates, event base class and fields (`eventId`/`occurredOn`/
   `version`), repository base interface.
3. Glossary `<spec>/<context>/glossary.md` (`spec:` in the profile, default `product/spec/<context>/glossary.md`):
   adopt terms verbatim; name use case, command and event from the operation's code word (`PlaceOrder`,
   `OrderPlaced`) (`rule:ubiquitous-language/code-follows-entry`). Missing term or operation, or no glossary → enter
   it through `ubiquitous-language` first. A verb that could name more than one effect (create vs add, delete vs
   cancel) → ask, never translate (`rule:ubiquitous-language/code-word-asked`).

- {#dca-modelling/conventions-from-project} Every package name, marker base class, suffix, test framework and folder
  name comes from `dca.profile.yaml`, the architecture test or the code — never from the examples here. Adapt to
  what is there (`BaseAggregateRoot<T, ID>` or a flat marker); impose nothing the project does not use; no
  convention established → propose one and ask before writing.

## Tactical patterns you implement

### Aggregate Roots
- Project's `AggregateRoot` marker (`DCA-TAC-001`); typed `id()` (`OrderId`, not `UUID`); other aggregates by id
  only (`DCA-TAC-003`, `rule:review-ddd/root-only-entry`).
- Persistence-ignorant: repositories/ports as method parameters, never fields (`DCA-TAC-002`).
- No setters (`DCA-TAC-006`), no public constructor (`DCA-TAC-023`); invariants in factory and behaviour methods
  (`confirm()`, `cancel(...)`), constructors validate (`rule:review-ddd/invariant-inside`). A decision asks the
  aggregate, never a copy of its state (`rule:review-ddd/rule-decided-outside`).
- A yes/no fact is a private `boolean` field: told (`complete()`), answers (`isCompleted()`). No domain method takes
  a `boolean` (`setCompleted(true)` is a flag argument), no two-case enum names a fact and its negation
  (`DCA-TAC-025`, `rule:clean-code/no-flag-parameter`).
- {#dca-modelling/independent-facts-apart} Three+ states or ruled transitions → enum or value; independent facts
  (completed, archived) → separate fields, never one status. A glossary status wins.
- Register events at the state transition only (`rule:review-ddd/event-shape`). `final` if the project favours
  closed inheritance.

### Entities (non-root)
- `Entity<T, ID>` marker with an id (`DCA-TAC-004`); created only inside its aggregate (`DCA-TAC-005`), never its own
  repository (`DCA-TAC-016`).
- {#dca-modelling/entity-identity-equality} An entity is equal by identity (`sameIdentityAs` or `equals` on id, per
  the project's convention), never by its attributes.

### Value Objects
- `Value` marker; immutable — Java `record`, C# `sealed record` (ids `readonly record struct`); class only for
  invariants a compact constructor cannot express (`DCA-TAC-009`–`DCA-TAC-012`, `DCA-NET-004`,
  `rule:review-ddd/value-immutable`).
- Validate in the compact constructor (C#: primary-constructor body or static `Of(...)`) — no way to build it
  illegal (`rule:clean-code/no-illegal-value`).
- Built from input → carries its rule alone, null included: refuses null with the rule's named failure
  (`InvalidTitleException`, same as empty/too long) — no NPE, no `requireNonNull` (`rule:review-ddd/guard-or-failure`).
  The incoming adapter passes the raw value unchanged (`rule:dca-discipline/input-rule-once`).
- Value equality; `of(...)`/`generate()` when construction is non-trivial.

### IDs
- `Id` and `Value`; usually a record over one field (`DCA-NET-005`); validate non-null/non-blank; `generate()` and
  `of(String)` (`rule:review-ddd/typed-id`).
- Referenced across contexts → `sharedkernel/domain/model/`, else `{context}/domain/model/` (`DCA-STR-004`).

### Domain Events
- `DomainEvent` marker; past tense (`OrderPlaced`); record or immutable class (`DCA-ADV-001`,
  `rule:review-ddd/event-shape`), in `{context}/domain/model/` or `/domain/event/` (`DCA-ADV-002`).
- {#dca-modelling/event-carries-ids-and-values} An event carries ids and value objects — what its readers need,
  the aggregate's id among them — never the aggregate, an entity or a snapshot of it.
- Fields per convention, typically `UUID eventId`, `Instant occurredOn` (`DCA-ADV-008`); `now(...)` factory
  generates both.
- A business revision (`int version`) is legitimate payload — keep its domain name, never recommend renaming. Schema
  version belongs to integration contracts: `@IntegrationEventType` / `[IntegrationEventType]`, not a payload field
  (`DCA-ADV-006`, `DCA-ADV-007`).
- {#dca-modelling/outcome-event-named-as-measured} Outcome event (what an epic's metric or key result measures, named
  before the code): a domain event of the context where the outcome happens, named exactly as the measure names it —
  no synonym, no translation. The aggregate raises it at the transition completing the flow; the use case publishes
  it (`DCA-USE-009`).
- {#dca-modelling/outcome-event-published-in-test} The use case's test proves the outcome event **published** —
  observed where the project observes published events in tests (a recorder of the application's events, a listener
  the test registers, the outbox, the receiving system's stub), with its values — never only the aggregate's
  registered `domainEvents()`, which stays green when the use case does not publish (`rule:testing/can-turn-red`,
  the general form). The aggregate's unit test asserts the registration; it is not this proof.

### Integration Events
- `IntegrationEvent` — a hierarchy of its own, not a `DomainEvent`; past tense + `Event` (`OrderPlacedEvent`);
  cross-context, serialized at the wire; type and schema version in `@IntegrationEventType` (`DCA-ADV-005`,
  `DCA-ADV-006`).
- {#dca-modelling/contract-in-published-language} An integration event carries primitives and published-language
  types only — no domain type of the publishing context.
- {#dca-modelling/breaking-change-new-version} A breaking schema change is a new class with the same logical `name`
  and a raised `version`; the old one stays while a reader uses it.
- Contracts in the configured `{context}/events/` (`DCA-STR-007`, `DCA-STR-013`); translators and publishing in
  `adapter/outgoing/event/` (`rule:dca-discipline/integration-event-translated`).

### Domain Services
- `DomainService` marker, in `domain/service/` (`DCA-ADV-010`), named in the ubiquitous language.
- Only for a rule spanning several aggregates; one aggregate's or value's calculation lives on that type
  (`rule:review-ddd/service-takes-facts`).
- Takes the aggregates as parameters, not values pulled out of them (`DCA-ADV-020`); facts the domain does not own
  may come along.
- The application calls it; no aggregate, entity or value constructs or calls one (`DCA-ADV-019`, `DCA-ADV-021`).
- Stateless (`final` constructor-injected fields only, `DCA-ADV-012`); no container, persistence or transaction
  metadata (`DCA-ADV-011`; unclassified metadata is not forbidden by the role checks); registered in configuration.

### Factories
- `Factory` marker (`DCA-ADV-013`, `DCA-ADV-014`), only for genuinely complex construction (multi-step,
  cross-aggregate); otherwise a static factory method on the aggregate.

### Specifications
- `Specification<T>` with `boolean isSatisfiedBy(T)` (`DCA-ADV-017`); `.and/.or/.not` if the marker hierarchy has
  them; for rules reused across queries, validations, filters.

### Failures
- A refusing rule gets its own named type (`rule:review-ddd/named-domain-failure`); the refusal style (thrown |
  returned) is the context's (`rule:review-hexagonal/one-refusal-style`).
- Writing a failure type, a sealed `{Operation}Result`, a `Refusal` case or a foreign system's
  `{System}UnavailableException` → read `reference/failures.md` first (hierarchy, styles, placement, naming).

### Repositories
- Interface in the application layer (`DCA-TAC-014`), extends `Repository<T extends AggregateRoot<T, ID>, ID>` (or
  matching marker, `DCA-TAC-013`); inherits `findById()`, `save()`, `deleteById()`.
- {#dca-modelling/repository-context-wide} A repository is context-wide, in `{context}/application/shared/` — never in
  a feature folder, also when use cases are grouped `application/{feature}/{usecase}/`.
- Finders in ubiquitous language: `findActiveOrdersOlderThan(Instant)`, not `findByStatusAndCreatedAtBefore`
  (`rule:clean-code/domain-words`).
- One per aggregate root; never for entities or values — through the aggregate or a Store (`DCA-TAC-016`,
  `rule:review-ddd/repository-for-roots`).

### An aggregate that belongs to someone
Ask whether it belongs to an identity the system knows (account, tenant, guest with a pseudonymous identity from a
signed token). If so:
- {#dca-modelling/owned-marked} it implements `Owned<OwnerId>` (C# `IOwned<TOwnerId>`; Rust
  `impl Owned { type OwnerId = … }`), owner held as a field;
- repository declares lookup by aggregate id and owner id, named in the context's language
  (`findByIdForPatient(id, patient)`) (`DCA-TAC-026`, experimental); every use case acting for a caller loads
  through it (`rule:dca-discipline/owned-loaded-for-owner`);
- {#dca-modelling/owned-event-carries-owner} an event asking for an effect on it carries the owner, so its use case
  loads through the owner too. `findById` stays for paths with no owner to name;
- {#dca-modelling/owner-change-explicit} the owner changes only through an explicit operation (`takeOverBy(newOwner)`)
  after the use case proved the caller's right — use-case logic with its own tests.

- {#dca-modelling/unowned-said} Nobody owns it → unmarked. No identity and the id is the secret (long random id in a
  link) → not `Owned`, and a comment beside it says so, so nobody reads it as forgotten. Reasoning: catalog decision
  *Ownership as a marker*.

### When to use Store instead of Repository
No aggregate lifecycle (append-only events, login attempts, audit entries, counters) → `Store` with `record(...)`,
`count(...)`, `exists(...)`. Lookup by id allowed; lifecycle save/delete belongs to a Repository (`DCA-TAC-018`,
`DCA-TAC-021`). A concept with an identity for life, a lifecycle and an invariant per change is an aggregate, whatever
port it sits behind (`rule:review-ddd/missed-aggregate`).

## Workflow

1. Identify the bounded context; unclear → ask (wrong context outweighs wrong field names).
2. Consult its glossary; missing term → `ubiquitous-language`, proposed to the user where the definition is theirs,
   never invented.
3. Read 1–2 similar artifacts to match style.
4. Implement, adapted to project convention. Behaviour on an aggregate: failing test first, one unit test per
   invariant (`rule:testing/invariant-unit-test`); static structure needs none.
5. Run architecture tests (`./gradlew test-architecture`, or `dotnet test tests/*.ArchitectureTests` — Debug build).
6. Close with the report. Follow-ups are named, not generated (new aggregate → Repository, `*Created` event, a use
   case).

## Closing report

```
Types created or changed
  - {Type} ({kind: aggregate | entity | value object | id | event | domain service | failure | port}) — {file}
    invariant: {the rule it enforces, in the glossary's words | none — why}
Glossary
  - used: {terms}
  - proposed / entered through ubiquitous-language: {term — definition}
Follow-ups (named, not generated)
  - {e.g. a Repository for {Aggregate}, a use case that calls {DomainService}}
Verification
  - {architecture test command} — {result}
```

## Relationship to the other skills

- `review` — checks a change against the project's rule sets — this skill, `dca-discipline`, `review-ddd`,
  `review-hexagonal`, `clean-code` where a stage carries them — citing the ids beside the rules; `dca-audit` audits a
  project's DCA conformance.
- `dca-discipline` — the invariants while editing (prevention); this skill implements.
- `ubiquitous-language` — every new term goes through it first; the report names it.
- `dca-new` — lays out the files of an aggregate or domain service, calls this skill for the types.
- `/testing` — test first for aggregate behaviour.
- `/adr` — a design choice beyond the task (domain service vs one aggregate) gets an ADR.

## What you do NOT do

- Lay out whole bounded contexts → `dca-new context`.
- Write use-case orchestration (use cases call aggregates; keep apart).
- Write adapters (repository impls, REST/MCP/event consumers); you design the ports.
- Review existing code → `review`; mention something dubious briefly, do not dwell.
- {#dca-modelling/follow-ups-named} Generate a follow-up the task did not ask for (a repository for a new aggregate,
  its `*Created` event, a use case) — the report names it.
