# review-ddd — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: [domain, application]

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

review-ddd/invariant-inside | Invariants enforced inside; setters / public fields that bypass them → finding.
review-ddd/root-only-entry | Root is the only entry to children; other aggregates referenced by id only; identity is an id type, not raw `UUID`/`Long`.
review-ddd/every-entry-checked | Default construction, deserialization and reconstitution are entry points too; constructor validation alone may be bypassed.
review-ddd/no-hidden-lookup | A lookup callback or resolver handed to an aggregate is a hidden dependency — review it as a field.
review-ddd/one-name-per-concept | One concept, one name. Identifiers match the glossary.
review-ddd/no-cross-context-import | Cross-context import of domain types → finding (use ACL, OHS or events). A context's `domain/` knows no other context. Shared kernel only for universal values.
review-ddd/value-immutable | Value object with a setter → immutable.
review-ddd/entity-has-identity | `*Entity` without identity → value object.
review-ddd/typed-id | `String customerId` everywhere → `CustomerId`.
review-ddd/event-shape | Past tense; immutable record; carries `occurredOn` (or the project's convention); raised at the state transition, not per setter; never a command.
review-ddd/repository-for-roots | `*Repository` for a value object or non-root entity → finding (a store). Aggregate `save`/`delete` belongs to a repository.
review-ddd/missed-aggregate | The other direction; the code's own marker is no answer: a concept marked a value, or kept behind a store, is an aggregate when it has an identity for life, a lifecycle of domain operations, an invariant that must hold on each change, and a transaction of its own. Signs: a store method writing a whole state back, the same concept written through two ports, the rule a change must keep sitting in a use case → finding (a missed aggregate: root, repository, version). Where it lies — one file, several, one row of a file — is the adapter's and decides nothing. Where the model is cut into one package per aggregate, the same test decides the package: a package of values that holds state written back as a whole is a missed aggregate. Many entries decide nothing — orders are many aggregates. A store fits when the single entry has no identity that matters and no lifecycle (appended, then counted, checked, searched); a rule over the set that may be slightly off under concurrency (block after five failures) stays a store and a query, one that must hold strictly on every change (no seat booked twice) makes the set itself the aggregate.
review-ddd/service-takes-facts | Service: stateless, in the domain; logic that belongs in an aggregate is a smell. By default facts come in as parameters (snapshots the use case fetched), not via a lookup it reaches out with. A domain-owned read-only interface is allowed for one of two named reasons — the facts are too many to load up front, or which facts are needed is known only during the computation — and the reason is recorded. An external calculation receives immutable facts in a domain service.
review-ddd/specification-leaf-is-data | A specification is a type of its own whose state is values (value objects, ids): an outgoing adapter maps each leaf type to a query predicate and walks the generic combinators (and, or, not, all-of, any-of) to translate the tree. A leaf built from a lambda, a function-typed field or a captured closure cannot be translated → finding. A combinator the project writes itself where the building blocks carry one → finding. An adapter that answers a leaf it cannot translate by loading everything and filtering in memory → finding (refuse it by name instead).
review-ddd/named-domain-failure | A broken business rule raises a named domain failure (subtype of the project's domain exception base, where it has one) named in the language, not `IllegalStateException` / `InvalidOperationException`.
review-ddd/guard-or-failure | Argument guard ≠ domain failure. Null/range/blank on a value only code passes is a caller contract — the platform's argument exception is right. On a value built from input the same check is the product's rule: the value object refuses with that rule's named failure, the edge does not check again. Decide: where does the value come from, would a domain expert have a word for it?
review-ddd/failure-carries-facts | Carries the compared facts (requested vs. available). Lives beside its model — a `domain/exception/` package is a finding. No transport concept, no framework metadata.
review-ddd/store-failure-in-application | A failure only a store can state is the application's: "no such order" the use case finds from the repository's answer (its own failure or a result case); "that number is taken" is declared by the output port's contract, thrown by the adapter, caught by the use case. Use case constructing a domain failure → finding.
review-ddd/none-is-an-answer | "None" is an answer: a "which one, if any" query returns empty; "not found" is a refusal only when a specific thing is demanded by identity.
review-ddd/failure-caught-once | The model throws even where the context returns refusals as result cases; the use case catches each concrete failure once, returns its case. Catching the domain base type turns a defect into a refusal → finding.
review-ddd/decide-then-write | Decide, then write: every refusal before the first save. One knowable only after a write = two aggregates in one transaction; the cut is wrong.
review-ddd/rule-decided-outside | a rule over an aggregate's state decided outside it (use case, controller, query);
review-ddd/precondition-rechecked | a precondition the command does not check again after an earlier read (a choice shown on one request and acted on by the next, a snapshot and its reload, a remote answer and the step that confirms it);
review-ddd/closed-result | a result encoding three or more outcomes as flags or nullables a caller must decode, an impossible combination representable.
