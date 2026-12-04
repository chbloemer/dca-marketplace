# review-hexagonal — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: [domain, application, adapter]

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

review-hexagonal/dependencies-inward | `domain/`, `application/` import no `adapter/`, `infrastructure/`, framework type or port implementation. Use case injecting `JdbcTemplate` / `RestTemplate` → extract a port.
review-hexagonal/plain-adapter-type | No application-side caller and not the identity port (cookie/token handling, logout, headers) → plain adapter type.
review-hexagonal/inbound-question-not-output-port | Inbound question as an output port (a filter asks its own context "does this account exist?") → query use case or published API.
review-hexagonal/no-transaction-port | Transaction / unit of work as a port → finding (execution semantics, not a capability).
review-hexagonal/no-domain-lookup | Domain-owned lookup interface without a recorded reason, where the use case could fetch and hand in an immutable snapshot → finding. The exception is narrow, read-only, in domain language; one that writes or is held as an aggregate field → finding. A pure strategy passed as a parameter is not a lookup.
review-hexagonal/god-port | One purpose per port — an output port: one aggregate's persistence or one external capability; an input port: one use case. God port: an output port's methods fall into groups whose signatures share no domain type (unrelated concepts), or it mirrors an implementation's public methods (header interface) → split along the concept groups. Not along the callers: one use case per task gives every finder its own caller. More than about 10 methods: look at the concepts — a prompt, never a verdict.
review-hexagonal/port-in-domain-terms | Anemic port → domain name. Leaky signature → domain terms.
review-hexagonal/port-owned-by-application | Port declared by an adapter → application owns it.
review-hexagonal/adapter-direction | Primary (controllers, CLI, jobs, consumers, tool providers) in `adapter/incoming/` call in; secondary (persistence, clients, publishers) in `adapter/outgoing/` are called.
review-hexagonal/no-bypass | Controller calling a persistence repository; outgoing adapter changing application state directly; aggregate holding a repository/port field (pass as method parameter) → findings.
review-hexagonal/port-interface-separate | Interface the incoming adapter depends on; implementation separate in the application layer.
review-hexagonal/immutable-command-result | Input: immutable command or query record. Output: result of values, never an aggregate/entity. Mutable `*Command`, aggregate as `*Result`, primitives instead of a command → findings.
review-hexagonal/one-use-case-one-method | One use case, one method: `executeA/B/C` → three use cases.
review-hexagonal/no-framework-in-domain | `@Entity`/`@Table`/`@Column`, `@JsonProperty`/`@JsonIgnore` in domain; `@RestController`/`@RequestMapping` outside `adapter/incoming`; `@Repository`/`@Component`/`@Service` in `domain/`; `@Autowired` field injection anywhere.
review-hexagonal/transaction-placement | `@Transactional` on incoming adapters or in `domain/` (only use cases, or an outgoing persistence adapter). `@Service`/`@Transactional` on a use-case impl is fine; the input-port interface stays framework-free.
review-hexagonal/remote-outside-transaction | A transactional use case calling a remote-capable port (another context, payment, mail) holds the connection: fetch remote first, draw the transaction programmatically around load/mutate/save/publish.
review-hexagonal/no-domain-service-in-adapter | Incoming adapter injecting a domain service → the use case owns it and puts the outcome in the result.
review-hexagonal/translate-at-edge | Request DTO → command in the incoming adapter; domain → persistence/external DTO in the outgoing adapter. Inner layers import no `*Dto`, `*Request`, `*Response`, JPA `*Entity`.
review-hexagonal/open-host-contract | Open Host Service: contract is URL + payload; versioning visible; responds with a published-language DTO, never internal types.
review-hexagonal/one-refusal-style | One style per context; mixing → finding. Contexts may differ; the configuration says which.
review-hexagonal/foreign-failure-translated | Own database/broker failing → platform exception, nobody answers it. Foreign system (listed as external in the context map — read it, do not judge per failure) refusing, timing out, unreachable → declared in the port's contract, translated by the outgoing adapter, answered by the use case as a refusal. Foreign timeout escaping as platform exception, or own DB failure dressed as refusal → finding.
review-hexagonal/empty-not-refusal | Empty answer is not a refusal; "not found" only when the caller names a specific thing.
review-hexagonal/one-handler-per-context | Thrown: one handler per context in its `adapter/incoming/`. A global handler naming a context's failure → finding.
review-hexagonal/every-case-answered | Returned: each call site switches naming every case, no `default` (C# library union: one function per case, in the type's order); each case answered once in one adapter class per context; the handler stays for malformed input and the unexpected. A dropped result (test helper included) swallows a refusal; a caller with nobody to answer (event consumer) throws on purpose for retry. Each refusal case carries the project's refusal marker so the transaction rolls back.
review-hexagonal/problem-document | Answer is a problem document, not a home-grown error DTO.
review-hexagonal/adapter-words | Words are the adapter's: showing `getMessage()` / `.Message` → finding; word from the failure's type and values.
review-hexagonal/status-follows-failure | Status follows the failure, not the base type.
review-hexagonal/no-broad-catch | No `catch (Exception)`/`catch (RuntimeException)` around a use-case call, no `try`/`catch` the context handler already covers, no catch of the port-failure base types as such.
review-hexagonal/no-transport-on-failure | No `@ResponseStatus` or framework metadata on an inner-layer failure.
review-hexagonal/silent-adapter-says-why | An incoming adapter translating nothing names its reason (e.g. an event consumer relying on delivery retry).
