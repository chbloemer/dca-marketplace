# dca-audit — rule index

Generated from the skill's rule ids (SKILL.md, reference/anti-patterns.md, reference/checklist.md, reference/use-case-pattern.md) — never edit it: change the skill and generate it again.

applies_to: every part of a change (the skill names none)

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

dca-audit/finding-names-its-rule | Every must-fix or should-fix names the rule beside its check — `DCA-…` or `rule:<skill>/<slug>`; a check with nothing beside it yields a nit at most.

## reference/anti-patterns.md

dca-audit/cohesive-use-case | A use case is one cohesive operation. Many output ports, a long method or nested branching are prompts to ask whether a domain service is missing or the context is mis-bounded — never a numeric threshold.
dca-audit/use-case-named-for-intent | A use case is named for the user's intent as a verb phrase, not for its mechanism or its output.

## reference/checklist.md

dca-audit/result-parts | Part records are named by content and nested in the result; `*Result` is the top level only; a part shared by several use cases lives in `application/shared`
dca-audit/command-result-small | Command results are small — ids, status/outcome, what the caller needs next; the view comes from a query or read model. A command returning a whole read model is the documented round-trip exception and then returns the read-model `Value`, never a parade of primitives
dca-audit/snapshot-is-the-result-field | Large aggregates hand out a snapshot that *is* the result field — no second flattening in the use case
dca-audit/result-assembled-in-application | Assembled in the application layer, in order of effort: static `from(...)` on the result → use-case body when several ports feed the projection → `*Assembler` in the use-case folder or `application/shared` when it grows or is shared. Never `*Mapper`/`*Converter`/`*Helper` in `application/` — `DCA-NAM-008`
dca-audit/one-direction-per-port | Anti-pattern flag — Bidirectional port confusion: one port serves both input (called by an adapter) and output (called by a use case).
dca-audit/identity-port-placement | The identity port is an `OutputPort` in `application/shared/` (shared kernel or one context), implemented in the authenticating context's `adapter/outgoing/security/`. Never a domain type, never a marker.
dca-audit/caller-in-the-command | A use case acting on a caller's resource takes the caller as a command/query field, filled by the incoming adapter from the port; the use case does not call the identity port to learn on whose behalf it runs.
dca-audit/claims-gate-on-the-route | A claims-only gate (role on the token) may sit in the incoming adapter; anything that needs the loaded resource must not. — `DCA-HEX-020`
dca-audit/domain-without-caller | The domain never sees the caller: no `User`/identity parameter on aggregate methods, no role check in domain code, no security-framework type in `domain/`.
dca-audit/filter-enriches | The authentication filter enriches, never gates — no blanket `authenticated()` rule guards a use case.
dca-audit/callerless-use-case-says-so | A use case with no caller (event consumer, scheduled job) checks no caller and says so in a comment — but still loads an owned aggregate through the owner the event names. Only a path that holds no owner to name uses `findById`. — `rule:dca-modelling/owned-event-carries-owner`
dca-audit/csrf-token-or-bearer | Every state-changing browser form carries the CSRF token; an API exempt from CSRF authenticates by `Authorization: Bearer` only and never reads or sets cookies
dca-audit/one-cookie-policy | Cookies of one exchange carry one policy: the CSRF/antiforgery cookie takes its `SameSite` and `Secure` from the same configuration as the identity cookie it protects, not the framework's default. A request needing both arrives incomplete when only one cookie may travel, and fails as a *missing* token rather than a refused one — read the `Set-Cookie` headers of a real response, not the configuration
dca-audit/framing-on-its-own-switch | Framing is decided on its own switch, not derived from the cookie policy: framing is an *origin* question (the port counts), cookies are a *site* question (it does not). A page on another port of the same host needs framing allowed and no cookie relaxed. Where two stacks must behave alike, the frame header is set in one place of the project — ASP.NET Core emits its own only for responses that render a token, Spring on every response
dca-audit/no-internal-detail | No stack trace and no internal detail in the answer
dca-audit/partner-behind-own-port | The consuming use case depends on its own output port; the outgoing adapter in `adapter/outgoing/{partner}/` calls the `api/` contract and translates
dca-audit/feature-named-in-the-language | Feature names are lowercase terms of the ubiquitous language
dca-audit/no-slice-as-feature | Anti-pattern flag — vertical slice disguised as feature: `{context}/{feature}/{domain,application,adapter}` — a layer below the feature makes it a module; either it is a bounded context or the slice must go
dca-audit/domain-not-split-by-feature | The domain is not mirrored by feature; a feature owns no aggregate
dca-audit/protocol-before-feature | Incoming adapters that mirror features keep the protocol first: `adapter/incoming/web/{feature}/`, never `adapter/incoming/{feature}/web/`
dca-audit/declarations-match-the-map | Every declared relationship is on the designed map, and every relationship on the designed map is declared — a difference is a finding: designed and not built, or built without being designed
dca-audit/declared-translation-matches | The declared `translation` matches the map's translation and the declared `via` its channel — `API` for an Open Host Service or Customer/Supplier over the upstream's `api/`, `EVENTS` for a Published Language over its `events/`
dca-audit/rendered-map-generated | The rendered map is regenerated by its test, never hand-edited; a hand edit is a finding
dca-audit/twin-reviewed-together | Twin implementation (if the project has one): the counterpart change is reviewed alongside — same use case, same `events/` contracts and wire JSON; an intentional difference carries a recorded compatibility note.

## reference/use-case-pattern.md

dca-audit/use-case-folder-lowercase | Always lowercase without a separator (Java): `placeorder`, `getorderbyid`, `cancelorder` — not `placeOrder`, `place-order`, `PlaceOrder`. Why: the folders are Java packages — lowercase by convention, no `-`. The readability loss is accepted: consistency weighs more, and the PascalCase classes inside carry readability.
