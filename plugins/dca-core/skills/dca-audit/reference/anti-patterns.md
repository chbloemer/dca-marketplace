# Anti-patterns this review catches

Phase 3, beside `reference/checklist.md`: the name a finding goes by, its symptom, and the rule it breaks. The rule
carries the reason and the fix; an entry adds only what the rule does not say.

| Anti-pattern | Symptom | Rule |
|---|---|---|
| Anemic aggregate | mostly getters/setters; business logic in the use case | `rule:review-ddd/invariant-inside`, `rule:review-ddd/rule-decided-outside` |
| God use case | more than five output ports, a long method, nested if-blocks — prompts, not thresholds | `rule:dca-audit/cohesive-use-case`; for one port `rule:review-hexagonal/god-port` |
| Leaky output port | `*JdbcRepository`, `*RestClient`, `*KafkaPublisher` | `rule:review-hexagonal/port-in-domain-terms` |
| Port without an application-side caller | cookie/token handling or logout behind an `OutputPort`; a filter asking its own context through one | `rule:review-hexagonal/plain-adapter-type`, `rule:review-hexagonal/inbound-question-not-output-port` |
| Cookies of one exchange with different policies | identity cookie configured, CSRF/antiforgery cookie on the framework default; refused as a *missing* token | `rule:dca-audit/one-cookie-policy`, `rule:dca-audit/framing-on-its-own-switch` |
| Domain event without identity or timestamp | no `eventId()`/`occurredOn()` (C#: `EventId`/`OccurredOn`) — the marker's spelling, never `occurredAt`/`timestamp` | `rule:review-ddd/event-shape` |
| Domain event with mutable field | — | `rule:review-ddd/event-shape` |
| Setter on value object | — | `rule:review-ddd/value-immutable` |
| Public setter on entity or aggregate | `setX(...)`, even validating; `setAvailableQuantity` where `adjustStockTo` is meant | `rule:review-ddd/invariant-inside` |
| Injected dependency in aggregate | a `*Repository`, output port or service as a field | `DCA-TAC-002`; callback/resolver parameters `rule:review-ddd/no-hidden-lookup` |
| Business rule as an argument exception | `IllegalStateException`/`IllegalArgumentException` (C#: `InvalidOperationException`/`ArgumentException`) for a rule — `DCA-ERR-001` sees only declared types | `rule:review-ddd/named-domain-failure`, `rule:review-ddd/guard-or-failure` |
| A rule checked at the edge and again in the value object | `@NotBlank`/`@Size` (`[Required]`/`[MaxLength]`) on a request for a value object's rule; `defaultValue = ""` hiding null | `rule:dca-discipline/input-rule-once` |
| Blanket catch around a use-case call | `catch (Exception)`/`catch (RuntimeException)` — `DCA-ERR-006` lists where to look, cannot decide | `rule:review-hexagonal/no-broad-catch` |
| Failure translated in more than one place | a `try`/`catch` in a resource the handler already maps; one context's failure in global infrastructure; the same catch in every page handler | `rule:review-hexagonal/one-handler-per-context`, `rule:review-ddd/failure-caught-once` |
| Refusals thrown and returned in one context | one use case returns refusal cases, the next throws; a `default` branch | `rule:review-hexagonal/one-refusal-style`, `rule:review-hexagonal/every-case-answered` |
| Foreign failure thrown as the unexpected, own infrastructure's returned as a refusal | an `@ExternalUpstream` client's timeout escaping; an `OutputPortException` for the own database | `rule:review-hexagonal/foreign-failure-translated` |
| "None" refused on a "which one, if any" query | `…NotFound` for "no active session" | `rule:review-ddd/none-is-an-answer`, `rule:review-hexagonal/empty-not-refusal` |
| Status derived from the base type | every `DomainException` one status, every `UseCaseException` another | `rule:review-hexagonal/status-follows-failure` |
| Domain gateway without a rationale | a `DomainGateway` where a snapshot would do, or one that writes — legitimate only for a recorded one of two reasons: the facts are too many to load up front, or which are needed is known only during the computation | `rule:review-hexagonal/no-domain-lookup`, `rule:review-ddd/service-takes-facts` |
| Transaction outside the application layer | `@Transactional` on a domain class or incoming adapter | `rule:review-hexagonal/transaction-placement` |
| Controller reaching past the use case | a `*Controller`/`*Resource` injects a `*Repository` | `rule:review-hexagonal/no-bypass` |
| Technical names in the domain | `*Helper`/`*Util`/`*Impl` in `domain/`; bucket packages `entities/`, `util/` | `DCA-NAM-010`, `DCA-NAM-009`, `rule:ubiquitous-language/no-technical-suffix-in-domain` |
| Framework annotation on a domain class | Spring/JPA/Jackson; C#: ASP.NET, EF Core, `System.Text.Json`, `async` on an aggregate | `rule:review-hexagonal/no-framework-in-domain`, `DCA-NET-00x` |
| Cross-context import not via the published packages | `contextA` imports `contextB/domain/…` or `…/application/…` instead of `api/`/`events/` | `rule:review-ddd/no-cross-context-import` |
| Use-case naming mismatch | `OrderHandler` for `PlaceOrderUseCase`; named for the output | `rule:dca-audit/use-case-named-for-intent` |
| DTO in domain or application | — | `rule:review-hexagonal/translate-at-edge` |
| Mutable Result/Command/Query | — | `rule:review-hexagonal/immutable-command-result` |
| Repository for non-aggregate | a `*Repository` for a non-root entity or value | `rule:review-ddd/repository-for-roots`; the Store half `DCA-TAC-021`; `reference/checklist.md` § *Repository vs. Store correctness* |

### Rules only this catalogue carries

- {#dca-audit/cohesive-use-case} A use case is one cohesive operation. Many output ports, a long method or nested
  branching are prompts to ask whether a domain service is missing or the context is mis-bounded — never a numeric
  threshold.
- {#dca-audit/use-case-named-for-intent} A use case is named for the user's intent as a verb phrase
  (`PlaceOrderUseCase`), not for its mechanism (`OrderHandler`) or its output.
