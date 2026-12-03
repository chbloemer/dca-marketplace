# dca-discipline — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: [domain, application, adapter]

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

dca-discipline/no-blocking-bridge | C#: nothing bridges an async port into synchronous code by blocking; the use case awaits the port and hands the domain the value.
dca-discipline/no-framework-on-use-case-api | No framework or transport type on a use case's API — its input port's parameters and return type.
dca-discipline/incoming-adapter-derives-nothing | An incoming adapter reads and formats the `*Result` — a delivered read model's own parameterless queries included — and constructs no domain object, triggers no behaviour and combines nothing into a new business fact; a fact it lacks belongs in the result. No domain service.
dca-discipline/outgoing-adapter-no-decision | An outgoing adapter implements a port and decides nothing: it stores and loads what the aggregate holds (reconstitution included), calls no state-changing method of the root and writes no lifecycle field (status, delivered, applied) itself.
dca-discipline/integration-event-translated | An integration event leaves the context only as a contract: the own context's `adapter/outgoing/event` subscribes to the domain fact, translates it to a contract in `{context}/events/` and captures it in the transaction — a domain event never crosses to another context.
dca-discipline/idempotent-consumer | A consumer of an integration event is idempotent: the same event delivered twice has one effect — acknowledged per consumer and effect, under a stable event/consumer/effect key.
dca-discipline/owned-loaded-for-owner | Owned aggregate: a use case acting for a caller, or for an event naming the owner, loads through that lookup — never `findById` + `if`.
dca-discipline/searcher-owns-not-found | Whoever searches owns "not found": aggregate by id via repository → the use case's refusal, never a `DomainException`; a part by local id inside the aggregate → the model's `DomainException`, caught and answered by the use case.
dca-discipline/input-rule-once | A rule on input is checked once, in the value object: the incoming adapter checks shape and passes the raw value (absent as absent) — no Bean Validation / DataAnnotations repeating it, no `defaultValue = ""`.
dca-discipline/experimental-informs | An experimental rule the project has not switched on is information at most: never change code or stop an edit for one.
dca-discipline/no-silent-bypass | A violation is never written silently. User insists → refuse with the alternative (port + adapter, ACL…) or record the exception via `/adr new` — an ADR exception (legacy, framework-mandated annotation) is a successful outcome.
