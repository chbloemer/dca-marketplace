---
name: review-ddd
applies_to: [domain, application]
description: The DDD rule set, from outside any one method: aggregate design and real invariants versus anemic records, entity versus value object, aggregate boundaries a transaction can hold, ubiquitous language without synonym drift, domain-event hygiene, repository versus store, named failures versus argument guards — each rule citable by its id. Load it beside the `review` skill to review a change from the model's point of view; `review` holds the procedure and the report.
---

# /review-ddd

Evans, Vernon. Procedure, anchors and report are `review`'s; a finding cites a rule here as `rule:review-ddd/<slug>`.

## Read first

1. Conventions: an explicit path given, else the configuration file `AGENTS.md` names (``- configuration: `<file>` ``),
   `AGENTS.md`, `CLAUDE.md` — suffixes, aggregate/entity/value markers, glossary paths, adapter folders.
2. Glossary of each touched context: `<spec>/<context>/glossary.md` (`<spec>` = configuration's `spec:`, default
   `product/spec`). Cite entries. None → flag once at the top: "consider /ubiquitous-language to start a glossary".
3. Context map: the configuration's `domain:`, else ``- domain: `<path>` `` in `AGENTS.md` (typically
   `product/domain.md`), else `docs/context-map.md`; plus a map generated from code where kept. Decides whether a
   cross-context import is designed or smuggled.

## Rules

**Aggregates**
- {#review-ddd/invariant-inside} Invariants enforced inside; setters / public fields that bypass them → finding.
- {#review-ddd/root-only-entry} Root is the only entry to children; other aggregates referenced by id only; identity
  is an id type, not raw `UUID`/`Long`.
- Size: too wide → contention; too small → invariants leak across aggregates.
- {#review-ddd/every-entry-checked} Default construction, deserialization and reconstitution are entry points too;
  constructor validation alone may be bypassed.
- {#review-ddd/no-hidden-lookup} A lookup callback or resolver handed to an aggregate is a hidden dependency — review
  it as a field.

**Ubiquitous language**
- Business words; judge vague names in context (`Manager` is not forbidden).
- {#review-ddd/one-name-per-concept} One concept, one name (`OrderLine` here, `OrderItem` there → finding).
  Identifiers match the glossary.

**Context boundaries**
- {#review-ddd/no-cross-context-import} Cross-context import of domain types → finding (use ACL, OHS or events). A
  context's `domain/` knows no other context. Shared kernel only for universal values (`Money`, `EmailAddress`).

**Entity vs. value object**
- {#review-ddd/value-immutable} Value object with a setter → immutable.
- {#review-ddd/entity-has-identity} `*Entity` without identity → value object.
- {#review-ddd/typed-id} `String customerId` everywhere → `CustomerId`.

**Domain events**
- {#review-ddd/event-shape} Past tense (`OrderPlaced`); immutable record; carries `occurredOn` (or the project's
  convention); raised at the state transition, not per setter; never a command (`OrderShouldShip`).

**Repository vs. store**
- Repository: aggregate roots, collection-like, identity-based (`findById`, `save`).
- Store: operational / append-only data (`record`, `count`, `exists`); may look up records by id.
- {#review-ddd/repository-for-roots} `*Repository` for a value object or non-root entity → finding (a store).
  Aggregate `save`/`delete` belongs to a repository.
- {#review-ddd/missed-aggregate} The other direction; the code's own marker is no answer: a concept marked a value,
  or kept behind a store, is an aggregate when it has an identity for life, a lifecycle of domain operations, an
  invariant that must hold on each change, and a transaction of its own. Signs: a store method writing a whole state
  back (`replace(x)`, `write(text)` after a read), the same concept written through two ports, the rule a change must
  keep sitting in a use case → finding (a missed aggregate: root, repository, version). Where it lies — one file,
  several, one row of a file — is the adapter's and decides nothing. Where the model is cut into one package per
  aggregate, the same test decides the package: a package of values that holds state written back as a whole is a
  missed aggregate. Many entries decide nothing — orders are many aggregates. A store fits when the single entry has
  no identity that matters and no lifecycle (appended, then counted, checked, searched); a rule over the set that may
  be slightly off under concurrency (block after five failures) stays a store and a query, one that must hold strictly
  on every change (no seat booked twice) makes the set itself the aggregate.

**Domain services, factories, specifications**
- {#review-ddd/service-takes-facts} Service: stateless, in the domain; logic that belongs in an aggregate is a smell.
  By default facts come in as parameters (snapshots the use case fetched), not via a lookup it reaches out with. A
  domain-owned read-only interface is allowed for one of two named reasons — the facts are too many to load up front,
  or which facts are needed is known only during the computation — and the reason is recorded. An external calculation receives immutable facts in a
  domain service.
- Factory: prefer `Order.create(...)` unless construction crosses aggregates. Scattered `if (order.status == ...)` →
  suggest a specification. Both advice, never a finding.
- {#review-ddd/specification-leaf-is-data} A specification is a type of its own whose state is values (value
  objects, ids): an outgoing adapter maps each leaf type to a query predicate and walks the generic combinators
  (and, or, not, all-of, any-of) to translate the tree. A leaf built from a lambda, a function-typed field or a
  captured closure cannot be translated → finding. A combinator the project writes itself where the building blocks
  carry one → finding. An adapter that answers a leaf it cannot translate by loading everything and filtering in
  memory → finding (refuse it by name instead).

**Named failures**
- {#review-ddd/named-domain-failure} A broken business rule raises a named domain failure (subtype of the project's
  domain exception base, where it has one) named in the language (`InsufficientStockException`), not
  `IllegalStateException` / `InvalidOperationException`.
- {#review-ddd/guard-or-failure} Argument guard ≠ domain failure. Null/range/blank on a value only code passes is a
  caller contract — the platform's argument exception is right. On a value built from input the same check is the
  product's rule: the value object refuses with that rule's named failure, the edge does not check again. Decide:
  where does the value come from, would a domain expert have a word for it?
- {#review-ddd/failure-carries-facts} Carries the compared facts (requested vs. available). Lives beside its model — a
  `domain/exception/` package is a finding. No transport concept, no framework metadata.
- {#review-ddd/store-failure-in-application} A failure only a store can state is the application's: "no such order"
  the use case finds from the repository's answer (its own failure or a result case); "that number is taken" is
  declared by the output port's contract, thrown by the adapter, caught by the use case. Use case constructing a
  domain failure → finding.
- {#review-ddd/none-is-an-answer} "None" is an answer: a "which one, if any" query returns empty; "not found" is a
  refusal only when a specific thing is demanded by identity.
- {#review-ddd/failure-caught-once} The model throws even where the context returns refusals as result cases; the use
  case catches each concrete failure once, returns its case. Catching the domain base type turns a defect into a
  refusal → finding.
- {#review-ddd/decide-then-write} Decide, then write: every refusal before the first save. One knowable only after a
  write = two aggregates in one transaction; the cut is wrong.

## Must-fix

Code dishonest about what it represents — an anemic aggregate with its rules outside, a repository for a non-aggregate,
an aggregate hidden as a value behind a store, a cross-context import past the boundary. Always must-fix, whatever a
plan says:
  - {#review-ddd/rule-decided-outside} a rule over an aggregate's state decided outside it (use case, controller,
    query);
  - {#review-ddd/precondition-rechecked} a precondition the command does not check again after an earlier read (a
    choice shown on one request and acted on by the next, a snapshot and its reload, a remote answer and the step that
    confirms it);
  - {#review-ddd/closed-result} a result encoding three or more outcomes as flags or nullables a caller must decode,
    an impossible combination representable.

A name, shape or placement that will confuse while the code works: should-fix.

## Not these rules

- A context declared transaction-script / active-record (pattern-selection decision record, or the map's subdomain
  type): anemic models are by design — review structural boundaries only.
- Port granularity, adapter direction → `review-hexagonal`; function size, comments → `clean-code`. Noticed
  anyway → left to those rules.
