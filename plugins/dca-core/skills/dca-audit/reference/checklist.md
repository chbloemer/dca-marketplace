# DCA Review Checklist (per layer)

Apply only the checks for each file's layer. The sections are the rows of the report's Block B; a cell counts
the must-fix and should-fix findings of its section, never the nits. A finding names the rule beside its check:

- `DCA-…` — the suite's rule: Block A reports it rule by rule; here the check asks only what that rule cannot see.
- `rule:<skill>/<slug>` — the rule as the method's skills (`dca-modelling`, `dca-discipline`, `dca-init`) or a
  craft rule set (`review-ddd`, `review-hexagonal`, `clean-code`) state it; the finding cites that id.
- `{#dca-audit/<slug>}` first on the check — a rule only this audit states.
- Nothing — a prompt, advice or a threshold left to judgement: at most a nit, never a must-fix.

---

## Domain — Model (`domain/model/`)

### Aggregate Roots

- [ ] Implements `AggregateRoot<T, ID>` (or `extends BaseAggregateRoot`) — `DCA-TAC-001`
- [ ] Has a private constructor + static factory method (`create(...)`, `from(...)`) — `DCA-TAC-023`
- [ ] Factory method emits a `*Created` domain event
- [ ] Mutators are intent-revealing methods, not setters (`markCompleted()`, not `setStatus(COMPLETED)`) — `DCA-TAC-006`, `rule:review-ddd/invariant-inside`
- [ ] Each mutator validates invariants OR delegates to a Specification — `rule:review-ddd/invariant-inside`
- [ ] Aggregate references other aggregates by ID, not direct field — `DCA-TAC-003`
- [ ] No Spring/JPA annotations (`@Entity`, `@Component`, `@Service`, `@Table`); C#: no EF Core/ASP.NET attributes, no `async` member (the domain stays synchronous) — `DCA-ONI-003`, `DCA-NET-001`
- [ ] No setters (C#: no public `set`/`init` on state that carries an invariant) — `DCA-TAC-006`
- [ ] A yes/no fact is a `boolean` field with a predicate; no method takes a yes/no parameter (a transition is a method of its own, `complete()` not `setCompleted(true)`), and no two-case enum names one fact and its negation (`PRESENT`/`ABSENT`, `YES`/`NO`) — `DCA-TAC-025`
- [ ] A decision asks the aggregate, never a copy of its state (a list of status words, a read model's field) — `rule:review-ddd/rule-decided-outside`
- [ ] `domainEvents()` and `clearDomainEvents()` exposed
- [ ] **Anti-pattern flag:** if aggregate has only getters/setters → anemic — `rule:review-ddd/invariant-inside`

### Entities (non-root)

- [ ] Implements `Entity<T, ID>`
- [ ] Has an `id()` accessor — `DCA-TAC-004`
- [ ] Constructor is package-private or protected (only the aggregate creates it) — `DCA-TAC-005`
- [ ] No public mutators except via the aggregate — `rule:review-ddd/root-only-entry`
- [ ] No Spring/JPA annotations on the domain class — `DCA-ONI-003`

### Value Objects

- [ ] Implements `Value` (or is a record — both are valid DCA forms)
- [ ] All fields are `final` — `DCA-TAC-010`
- [ ] No setters — `DCA-TAC-011`
- [ ] No mutating methods (every "change" returns a new instance) — `rule:review-ddd/value-immutable`
- [ ] Correct `equals`/`hashCode` (records do this automatically) — `DCA-TAC-012`
- [ ] Validates input in the constructor (records: in compact canonical constructor) — `rule:clean-code/no-illegal-value`
- [ ] **Anti-pattern flag:** if value object has only data and no behavior → consider whether it should just be a record without the marker

### IDs

- [ ] Records (recommended) or final classes — `DCA-TAC-009`, `DCA-NET-005`
- [ ] Implements `Id`
- [ ] Has `value()` accessor
- [ ] Validates non-null in compact constructor — `rule:clean-code/no-illegal-value`
- [ ] Strongly-typed wrapper — prevents accidentally passing a `CustomerId` where an `OrderId` is expected — `rule:review-ddd/typed-id`

---

## Domain — Failures (`domain/model/`)

- [ ] A broken business rule raises a subtype of `DomainException`, not `IllegalStateException` /
      `InvalidOperationException` (`DCA-ERR-001`)
- [ ] The name is the rule in the ubiquitous language (`InsufficientStockException`), with no `Error`/`Fault`/
      `Failure` suffix and no `Http`/`Status`/`Response` in it (`DCA-ERR-005`)
- [ ] It carries the facts the rule compared (requested vs. available), so a caller can say what happened
      without parsing a message — `rule:review-ddd/failure-carries-facts`
- [ ] It lives beside the model that raises it — no `domain/exception/` package (`DCA-ERR-002`)
- [ ] No framework metadata on the type, `@ResponseStatus` included (`DCA-ERR-004`)
- [ ] **Argument guards stay the platform's own exception.** A null check, a range check, "must not be blank" on
      a value only code passes is a caller contract, not a business rule — this is the judgement no rule can make,
      so make it here: where does the value come from, and would a domain expert have a word for this failure?
      A value object built from input refuses null and its bounds with its rule's named failure — `rule:review-ddd/guard-or-failure`
- [ ] **A rule on input is checked once.** No request/form annotation repeats a value object's rule, no adapter
      default turns a missing field into a value — `rule:dca-discipline/input-rule-once`

---

## Domain — Events (`domain/event/`)

- [ ] Past-tense name (`OrderPlaced`, not `PlaceOrder`) — reviewed as language, `Sent` is valid — `rule:review-ddd/event-shape`
- [ ] Is a `record` (C#: `sealed record`) — `DCA-ADV-001`
- [ ] Implements `DomainEvent` — `DCA-ADV-001`
- [ ] Carries the two members the marker requires: `UUID eventId` and `Instant occurredOn` (C#: `Guid EventId`,
      `DateTimeOffset OccurredOn`) — no other spelling (`occurredAt`, `timestamp`) — `DCA-ADV-008`
- [ ] Names the aggregate it happened to (`OrderId orderId`) — `rule:dca-modelling/event-carries-ids-and-values`
- [ ] Carries domain types (`ProductId`, `Money`), not the aggregate itself — `rule:dca-modelling/event-carries-ids-and-values`
- [ ] No framework annotation (`@Component`, `@EventListener`) — data, not a bean — `DCA-ADV-004`
- [ ] In `domain/event/` (or its sub-package) — `DCA-ADV-002`

## Published — Integration Events (`{context}/events/`)

- [ ] Implements `IntegrationEvent` — a separate hierarchy, it does **not** extend `DomainEvent`
- [ ] Same required members: `eventId`, `occurredOn`
- [ ] Type name and schema version come from `@IntegrationEventType(name = "...", version = n)` (C#:
      `[IntegrationEventType]`) — **no `version` field on the instance**; a business version (`orderVersion`) is allowed — `DCA-ADV-005`, `DCA-ADV-006`
- [ ] Carries primitives and published-language types only — no domain types of the owning context — `rule:dca-modelling/contract-in-published-language`
- [ ] A breaking schema change is a new class with the same logical `name` and a bumped `version` — `rule:dca-modelling/breaking-change-new-version`
- [ ] Lives in the context's published `events/` package, next to `api/` — never in `domain/` or `adapter/` — `DCA-STR-007`

---

## Domain — Services (`domain/service/`)

- [ ] Implements `DomainService` — `DCA-ADV-010`
- [ ] Stateless (only `final` fields) — `DCA-ADV-012`
- [ ] Operates on multiple aggregates that no single aggregate owns — `rule:review-ddd/service-takes-facts`
- [ ] Works on **supplied facts**: the use case fetches through output ports and passes immutable snapshots; the
      service holds no repository, no output port, no remote port. A callback or resolver parameter hiding a lookup
      is the same smell — review manually — `rule:review-ddd/service-takes-facts`, `rule:review-ddd/no-hidden-lookup`
- [ ] The one allowed dependency is a `DomainGateway` (see below), and then with a recorded rationale — `rule:review-hexagonal/no-domain-lookup`
- [ ] No Spring annotations — `DCA-ADV-011`
- [ ] **Anti-pattern flag:** if domain service does CRUD orchestration → likely belongs in application layer instead

## Domain — Gateways (`domain/gateway/`)

The explicit exception to "domain services over supplied facts". Legitimate, not a finding by itself.

- [ ] Interface implements `DomainGateway` (C#: `IDomainGateway`); the implementation lives in `adapter/outgoing/`
- [ ] Narrow and **read-only** — it answers one question in the ubiquitous language (`CategoryPriceLookup`,
      `PasswordHasher`, `ShippingAvailability`); no `save`, no publish, no side effect — `rule:review-hexagonal/no-domain-lookup`
- [ ] Signature uses domain types only — no framework, transport or persistence type — `rule:review-hexagonal/port-in-domain-terms`
- [ ] Called by a domain service (or, rarely, an aggregate method that receives it as a parameter) — never held as an
      aggregate field (`DCA-TAC-002`) — `DCA-TAC-027`
- [ ] Has a recorded effect-and-dependency rationale (ADR, glossary or catalog note) for why supplying the facts up
      front was not enough — `rule:review-hexagonal/no-domain-lookup`
- [ ] **Anti-pattern flag — Output port in disguise:** the gateway is only ever called from a use case → it is an
      `OutputPort` in `application/shared/`, not a domain gateway — `rule:review-hexagonal/no-domain-lookup`
- [ ] **Anti-pattern flag — Strategy mistaken for gateway:** a pure algorithm passed in (tax formula, rounding
      policy) needs no gateway marker and no rationale — `rule:review-hexagonal/no-domain-lookup`

## Domain — Read models (`domain/readmodel/`)

- [ ] `Value` records that project an aggregate (`CartSnapshot.from(cart)`) or an enriched view for a query
- [ ] Immutable, no behaviour beyond parameterless queries over its own data (`lineTotal()`) — `rule:review-ddd/value-immutable`
- [ ] Contains no `AggregateRoot`/`Entity`, also not transitively (`DCA-USE-015` when it becomes a result field)

---

## Application — Use Cases (`application/{usecasename}/`)

### Input port interface

- [ ] Extends `UseCase<INPUT, OUTPUT>`
- [ ] Single method `execute(INPUT)` returning `OUTPUT` — `DCA-USE-017`, `rule:review-hexagonal/one-use-case-one-method`
- [ ] `OUTPUT` is a result type, a value or a closed result — never a bare `String`, `Integer` or `Boolean` (C#: `string`, `int`, `bool`) such as an exit code or a status word (`DCA-USE-022`)
- [ ] Naming matches project convention (e.g. `PlaceOrderInputPort` or `PlaceOrderUseCase`) — `DCA-NAM-001`, `DCA-NAM-003`

### Implementation class

- [ ] Wired per the resolved framework preset: with Spring `@Service` (and `@Transactional` for write use cases), otherwise registered behind its input port in a configuration — stereotype and registration are equally valid, `DCA-NAM-002` is informational; C#: plain class registered in `Add{Context}Context()`, no framework attribute
- [ ] `@Transactional` only in the application layer — never on domain classes or incoming adapters (outgoing persistence adapters are the allowed exception); C#: the boundary is `ITransactionBoundary.InTransactionAsync` or a decorator — EF Core, `System.Data`, `System.Transactions` stay out of `Application/` (`DCA-NET-006`) — `DCA-LAY-004`, `rule:review-hexagonal/transaction-placement`
- [ ] No remote-capable output port (another context's API, payment provider, mail gateway) called inside a `@Transactional` use case — such use cases fetch remote data first and wrap save + publish in `TransactionBoundary.inTransaction(...)` (`DCA-USE-013`); C#: remote reads before `InTransactionAsync`, never inside
- [ ] C#: ports are async (`Task<TOut> ExecuteAsync(TIn, CancellationToken)`), the domain they call is not — no `.Result`/`.Wait()` bridging — `DCA-NET-001`, `rule:dca-discipline/no-blocking-bridge`
- [ ] Constructor injection only (no `@Autowired` field injection) — `rule:review-hexagonal/no-framework-in-domain`
- [ ] Stateless: only `final` fields set by the constructor (C#: `readonly`) — nothing a call writes stays on the instance (`DCA-USE-021`)
- [ ] Implements the input port
- [ ] **Cohesion review prompt:** more than five output ports prompts a responsibility review; it is not a numerical violation threshold
- [ ] **Anti-pattern flag — Leaking infrastructure:** depends on JDBC/JPA/Kafka classes directly (must go through ports) — `DCA-LAY-003`, `rule:review-hexagonal/dependencies-inward`
- [ ] Uses domain methods, not raw field access (e.g. `order.cancel(reason)`, not `order.setStatus(CANCELLED)`) — `DCA-TAC-006`, `rule:review-ddd/invariant-inside`
- [ ] Order inside the use case: `save`, then `publishAndClearEvents` — never publish before the save; the publisher dispatches first and clears afterwards (clear = acknowledgement) — `DCA-USE-009`
- [ ] Integration events go through a transactional outbox registered *inside* the transaction and released after commit; consumers idempotent — `rule:dca-discipline/integration-event-translated`, `rule:dca-discipline/idempotent-consumer`
- [ ] A listener that drives an input port — for a foreign contract or the context's own domain event — is a transactional
      listener: after the commit, in its own transaction, from an outbox (`@ApplicationModuleListener`; .NET the project's
      transactional listener type) — `DCA-HEX-017`; a synchronous listener calls output ports only
- [ ] Publishes domain events after persistence — `DCA-USE-009`
- [ ] Maps domain output to a `*Result` record — `rule:review-hexagonal/immutable-command-result`

### Command / Query

- [ ] Records, not classes — `DCA-USE-004`, `DCA-USE-005`
- [ ] All fields immutable — `DCA-USE-004`, `DCA-USE-005`
- [ ] Validates required fields in compact constructor
- [ ] Command for writes, Query for reads — `DCA-USE-019`
- [ ] Lives in the same package as the use case

### Result

- [ ] Record — `DCA-USE-007`
- [ ] Lives in the same package as the use case
- [ ] Carries values, never identities: primitives, nested part records, value objects (shared kernel included), enriched domain models and read models (`Value`) — no field, part record or generic argument (`List<T>`, `Optional<T>`, `Map<K,V>`) assignable to `AggregateRoot` or `Entity` (`DCA-USE-015`, checked transitively)
- [ ] {#dca-audit/result-parts} Part records are named by content (`CartItemSummary`, `LineItemData`, `ProfileView`) and nested in the result; `*Result` is the top level only; a part shared by several use cases lives in `application/shared`
- [ ] {#dca-audit/command-result-small} Command results are small — ids, status/outcome, what the caller needs next; the view comes from a query or read model. A command returning a whole read model is the documented round-trip exception and then returns the read-model `Value`, never a parade of primitives
- [ ] {#dca-audit/snapshot-is-the-result-field} Large aggregates hand out a snapshot (`Value` in `domain/readmodel`, `Snapshot.from(aggregate)`) that *is* the result field — no second flattening in the use case
- [ ] {#dca-audit/result-assembled-in-application} Assembled in the application layer, in order of effort: static `from(...)` on the result → use-case body when several ports feed the projection → `*Assembler` in the use-case folder or `application/shared` when it grows or is shared. Never `*Mapper`/`*Converter`/`*Helper` in `application/` — `DCA-NAM-008`
- [ ] **Anti-pattern flag:** if Result has same fields as the aggregate → consider whether the use case is doing meaningful transformation

---

## Application — Output Ports (`application/shared/` oder `application/{usecasename}/`)

### Basics

- [ ] Interfaces only (no implementations) — `DCA-HEX-019`
- [ ] Extends `Repository<T, ID>`, `Store`, `DomainEventPublisher`/`IntegrationEventPublisher`, or plain `OutputPort` for a project-specific port (`IdentityProvider`, `Clock`) — these are ports, not markers — `DCA-HEX-009`
- [ ] Lives in the application layer — never in `domain/` — `DCA-HEX-010`
- [ ] **Anti-pattern flag — Execution semantics as a port:** a transaction boundary or unit of work declared as an
      `OutputPort`. It is how the application runs, not a capability it lacks — `TransactionBoundary` (C#:
      `ITransactionBoundary`) is deliberately not a port and is not `OutputPort`'s subtype — `rule:review-hexagonal/no-transaction-port`
- [ ] **Anti-pattern flag — Port without an application-side caller:** a use case depends on it, or it is the identity port an incoming adapter uses. An `OutputPort` that only serves adapter mechanics (cookies, tokens, session logout) or an inbound question (a filter asking its own context) is not a port — drop the marker; mechanics move into the adapter, the question becomes a query use case — `rule:review-hexagonal/plain-adapter-type`, `rule:review-hexagonal/inbound-question-not-output-port`
- [ ] **Anti-pattern flag — Leaky port (technology in name):** name reveals technology (`OrderJpaRepository`, `KafkaOrderEventPublisher` as the *port* — not the impl). The port should be technology-agnostic; the *implementation* in `adapter/outgoing/` carries the tech prefix. — `rule:review-hexagonal/port-in-domain-terms`
- [ ] **Anti-pattern flag — Per-use-case repository:** if every use case has its own bespoke `*Repository` instead of reusing one per aggregate, consolidate into a shared `*Repository` in `application/shared/`. — `rule:dca-modelling/repository-context-wide`

### Output Port Granularity

The shape of the port is as important as its existence. Run these checks on every port:

- [ ] **Cohesion check:** all methods on the port serve the same use case or aggregate concern. A port mixing `findById`, `sendNotification`, and `calculateTax` is three ports masquerading as one. — `rule:review-hexagonal/god-port`

- [ ] **Anti-pattern flag — God port:** more than ~5 methods on a single port, or methods used by disjoint sets of use cases. — `rule:review-hexagonal/god-port`
  - Symptom: `OrderPort` has `findById`, `save`, `delete`, `findByCustomer`, `searchByDateRange`, `exportToCsv`, `archive`, `restore`.
  - Fix: split by responsibility — `OrderRepository` (findById, save), `OrderSearchPort` (findByCustomer, searchByDateRange), `OrderArchivePort` (archive, restore, exportToCsv).
  - Why it matters: forces every adapter impl to implement methods it doesn't need; couples unrelated use cases together.

- [ ] **Anti-pattern flag — Anemic port:** generic, domain-meaningless name like `*DataAccessor`, `*PersistenceHandler`, `*Gateway` (when not a real gateway pattern). — `rule:review-hexagonal/port-in-domain-terms`
  - Symptom: `OrderDataAccessor` instead of `OrderRepository`; `CustomerPersistenceHandler` instead of `CustomerRepository`.
  - Fix: rename using DCA vocabulary — `*Repository` (aggregates), `*Store` (operational data), `*DataPort` (cross-context read), `*EventPublisher` (events).
  - Why it matters: anemic names erase intent — a reader can't tell if it manages an aggregate, records events, or fetches from another context.

- [ ] **Anti-pattern flag — Leaky port (technology in signature):** method signatures expose adapter-side types. — `rule:review-hexagonal/port-in-domain-terms`
  - Symptom: `List<ResultSet> query(String sql)`, `KafkaRecord publish(...)`, `JpaSpecification<Order> buildSpec(...)`, `void save(OrderEntity entity)`.
  - Fix: signatures use domain types only — `List<Order> findActiveOrders(CustomerId id)`, `void publish(OrderPlacedEvent event)`, `void save(Order order)`.
  - Why it matters: a leaky signature couples the application layer to the persistence/messaging technology and defeats the purpose of the port.

- [ ] {#dca-audit/one-direction-per-port} **Anti-pattern flag — Bidirectional port confusion:** a port serving both input (called by adapter) and output (called by use case) roles.
  - Symptom: a single `OrderPort` interface with both `placeOrder(cmd)` (input) and `findById(id)` (output).
  - Fix: split into `PlaceOrderInputPort` (in `application/{usecasename}/`) and `OrderRepository` (in `application/shared/`).
  - Why it matters: input and output ports have opposite dependency directions; mixing them breaks the dependency rule.

### Port Location (shared vs local)

- [ ] **Aggregate repositories** (`*Repository extends Repository<Aggregate, Id>`) live in `application/shared/`. Always. — `rule:dca-modelling/repository-context-wide`
- [ ] **Cross-cutting infrastructure ports** (`Clock`, `IdentityProvider`, `EventPublisher` for a context's events) live in `application/shared/`.
- [ ] **Use-case-specific external calls** with no plausible second caller may live in `application/{usecasename}/` (e.g. `placeorder/PaymentGatewayPort.java`).
- [ ] **Anti-pattern flag — Premature local port:** a port lives in `{usecasename}/` but is imported by another use case → must move to `application/shared/` (cross-use-case imports inside `application/` are a smell). — `DCA-USE-023`
- [ ] **Anti-pattern flag — Over-shared port:** a port lives in `application/shared/` but only one use case imports it AND no plausible second caller exists → consider moving to the use case's folder.
- [ ] **Tie-breaker rule:** when uncertain, default to `application/shared/` — moving shared→local is cheap, moving local→shared is costly.

### Identity and authorization (the identity port)

- [ ] {#dca-audit/identity-port-placement} The identity port (`IdentityProvider`) is an `OutputPort` in `application/shared/` (shared kernel or one context), implemented in the authenticating context's `adapter/outgoing/security/`. Never a domain type, never a marker.
- [ ] {#dca-audit/caller-in-the-command} A use case acting on a caller's resource takes the caller **as a command/query field** (`GetCartByIdQuery(cartId, customerId)`). The incoming adapter fills it from the port; the use case does not call the identity port to learn on whose behalf it runs.
  - Symptom: `identityProvider.getCurrentIdentity()` inside a `*UseCase`; or a command that names a resource id but not whose it is while sibling use cases in the same context carry the caller.
- [ ] The repository is asked a **scoped question** (`findByIdForCustomer`) — not `findById` followed by an ownership `if`. — `rule:dca-discipline/owned-loaded-for-owner`
- [ ] An aggregate that belongs to someone implements **`Owned<OwnerId>`** (`IOwned<TOwnerId>`), so `DCA-TAC-026` holds its repository to the scoped lookup. An unmarked owned aggregate silences the rule; an aggregate whose id is the secret (no identity at all) is deliberately unmarked and says so. — `DCA-TAC-026`, `rule:dca-modelling/owned-marked`, `rule:dca-modelling/unowned-said`
  - Symptom: a repository with `findByIdFor…` whose aggregate carries no `Owned`; or a use case on an owned aggregate that calls `findById`.
- [ ] {#dca-audit/claims-gate-on-the-route} A **claims-only gate** (role on the token) may sit in the incoming adapter. Anything that needs the loaded resource must not. — `DCA-HEX-020`
  - It is declared on the route in the framework's own form (an authorization annotation or attribute, an extractor, a route layer), not a role branch in the handler; `DCA-HEX-020` lists the branch.
- [ ] {#dca-audit/domain-without-caller} The **domain never sees the caller**: no `User`/identity parameter on aggregate methods, no role check in domain code, no security-framework type in `domain/`.
- [ ] {#dca-audit/filter-enriches} The authentication filter **enriches, never gates** — no blanket `authenticated()` rule guards a use case.
- [ ] {#dca-audit/callerless-use-case-says-so} A use case with no caller (event consumer, scheduled job) checks no caller **and says so** in a comment — but it still loads an owned aggregate through the owner the event names. Only a path that holds no owner to name uses `findById`. — `rule:dca-modelling/owned-event-carries-owner`
- [ ] Refusals are rendered in the adapter (`403` vs `404` is a protocol decision); the use case returns "nothing here for you". — `rule:review-hexagonal/status-follows-failure`

See [use-case-pattern.md §3](use-case-pattern.md#3-decision-guide-local-versus-shared-output-port) for the full decision guide.

### Repository vs. Store correctness

DCA distinguishes Repository (for Aggregate Roots) from Store (for operational data). Common mistakes:

- [ ] **Anti-pattern flag — Repository for non-aggregate:** a `*Repository` whose stored type is a Value Object or record. Should be a `*Store` instead. — `DCA-TAC-016`, `rule:review-ddd/repository-for-roots`
  - Symptom: the stored type doesn't implement `AggregateRoot` and has no own identity-based lifecycle.
  - Fix: rename to `*Store`, change marker from `Repository<T,ID>` to `Store`, choose operational methods such as `record/count/exists`; a lookup named `findById` is allowed.

- [ ] **Anti-pattern flag — Store with aggregate persistence methods (`save`/`delete`):** a `*Store` interface using Repository semantics. — `DCA-TAC-021`
  - Symptom: methods named `save`, `delete`, `deleteById`; `findById` alone is valid for a Store.
  - Fix: if the stored type has identity → rename to `*Repository` and ensure stored type extends `AggregateRoot`. Otherwise rewrite methods to `record(...)`, `count(...)`, `exists(...)`, `reset(...)`.

- [ ] **Naming clarity:** the port name should tell the reader without opening the file whether it manages an aggregate (`*Repository`) or records operational data (`*Store`).

---

## Application — Failures (`application/{usecasename}/` or `application/shared/`)

- [ ] **One refusal style per context:** every use case of the context throws its expected refusals, or every one
      returns them as cases of a sealed result — the style the technical description records (`Refusals (<context>):` /
      `Refusals:`), else the one its use cases show. A context that mixes them is a finding; two contexts may differ — `rule:review-hexagonal/one-refusal-style`
- [ ] Thrown: a request the use case cannot serve raises a subtype of `UseCaseException` — not found, not the
      caller's, a precondition on another aggregate (`DCA-ERR-003`); never `InputPortException` directly
- [ ] Returned: the input port returns a sealed `{Operation}Result` — one success case, one nested record per refusal
      implementing `Refusal` (.NET `IRefusal`), ids and figures, no `Exception` suffix; a sealed result of
      successes alone carries no `Refusal`, and each entry `DCA-ERR-008` lists is answered — none of its outcomes
      refuses, or the refusing one gets the marker. The use case catches each concrete domain or output-port exception
      it can raise, once, and returns its case — `rule:dca-modelling/returned-refusal-shape`, `rule:review-ddd/failure-caught-once`
- [ ] The kind matches who can state the failure: a rule the aggregate knows is a `DomainException` and belongs
      to the domain layer, even when the use case is the one that noticed; a refusal the use case finds itself is
      never a domain exception it constructs — `DCA-ERR-009`, `rule:review-ddd/store-failure-in-application`
- [ ] A failure the store detects is an `OutputPortException` subtype declared beside the port whose contract it is
      and documented on the port's method, so every implementation throws the same type; a lost connection or a
      timeout of the system's own database or broker is none — it stays the platform's exception — `rule:review-ddd/store-failure-in-application`, `rule:review-hexagonal/foreign-failure-translated`
- [ ] **Own infrastructure or a foreign system:** a foreign system behind an output port — one the context map
      declares as an external system (`@ExternalUpstream`) — that refuses, times out or cannot be reached is an
      expected failure: its port declares it as an `OutputPortException` subtype, the adapter throws it, the use case
      answers it as a refusal in the context's style. A foreign system's unavailability carried as an unexpected
      exception, or the own database's as a refusal case, is a finding — `rule:review-hexagonal/foreign-failure-translated`
- [ ] **Absence on a "which one, if any" query is an empty value**, not a refusal case and not an exception; "not
      found" is a refusal only where the caller names a specific thing by its id — `rule:review-ddd/none-is-an-answer`
- [ ] **Decide, then write:** every refusal, thrown or returned, comes before the first write. A refusal after a
      save is rolled back by the boundary on a returned `Refusal`, and is still a wrong cut — `rule:review-ddd/decide-then-write`
- [ ] Lives with its use case, or in `application/shared` when several raise it; an output-port failure beside its
      port; a refusal case nested in its result — `rule:dca-modelling/failure-placement`
- [ ] A `catch` that turns a rule into a case names the rule's own type — a generic catch there (`DomainException`,
      `OutputPortException`) swallows a defect and shows it to the user as a business answer — `DCA-ERR-010`, `rule:review-ddd/failure-caught-once`

---

## Adapter — Incoming (`adapter/incoming/` or `adapter/in/`)

### REST resources / controllers

- [ ] Naming matches project convention (`*Resource` for REST, `*Controller` for MVC) — `DCA-NAM-005`, `DCA-NAM-006`
- [ ] Depends on the input port interface, not the implementation — `DCA-HEX-011`
- [ ] Maps `*Result` → `*Response` (separate adapter-layer DTO) — `DCA-USE-008`, `rule:review-hexagonal/translate-at-edge`
- [ ] No domain types in the public method signatures (no `Order` returned by REST) — `rule:review-hexagonal/open-host-contract`
- [ ] Derives no business facts: reads and formats what the `*Result` delivers. Calling the own, parameterless queries of a delivered value or read model (`lineTotal()`, `isValidForCheckout()`) is reading; combining values from several sources into a new fact, or needing a domain service to derive one, means the result is too poor — move the value into the result or read model — `rule:dca-discipline/incoming-adapter-derives-nothing`
- [ ] Obtains no domain collaborator: no `DomainService` injected or invoked (`DCA-HEX-012`); the use case owns that collaboration and puts its outcome into the result
- [ ] Constructs no domain object (aggregate, entity, domain value) and triggers no behaviour with side effects — raw request data goes into the `Command`/`Query`, the use case builds the domain types — `rule:dca-discipline/incoming-adapter-derives-nothing`
- [ ] Per-use-case methods, not "kitchen sink" controllers
- [ ] No state-changing use case behind `@GetMapping` — writes use `POST`/`PUT`/`DELETE`; links never create sessions, carts or orders — `DCA-HEX-014`
- [ ] {#dca-audit/csrf-token-or-bearer} Every state-changing browser form carries the CSRF token; an API exempt from CSRF authenticates by `Authorization: Bearer` only and never reads or sets cookies
- [ ] {#dca-audit/one-cookie-policy} **Cookies of one exchange carry one policy:** the CSRF/antiforgery cookie takes its `SameSite` and `Secure` from
      the same configuration as the identity cookie it protects, rather than the framework's default (Spring writes no
      `SameSite`, ASP.NET Core writes `Strict`). A request needing both arrives incomplete when only one cookie may
      travel, and fails as a *missing* token rather than a refused one — read the `Set-Cookie` headers of a real
      response, not the configuration
- [ ] {#dca-audit/framing-on-its-own-switch} **Framing is decided on its own switch,** not derived from the cookie policy: framing is an *origin* question
      (the port counts), cookies are a *site* question (it does not). A page on another port of the same host needs
      framing allowed and no cookie relaxed. Where two stacks must behave alike, the frame header is set in one place
      of the project — ASP.NET Core emits its own only for responses that render a token, Spring on every response

### Failure translation

- [ ] Each refusal's answer is decided once per context, in its own `adapter/incoming/` package. Thrown: one
      `@RestControllerAdvice` scoped by `basePackages`, or an `IExceptionHandler` scoped to the context's routes.
      Returned: each call site switches over the result **without a `default`** (OneOf: `Match`, functions in the
      type's order), the answers in one adapter class per context that every switch calls; the handler stays for
      malformed input and the unexpected — `rule:review-hexagonal/one-handler-per-context`, `rule:review-hexagonal/every-case-answered`
- [ ] No caller drops a returned result: a test helper that arranges state asserts the success case; a caller with
      nobody to answer (an event consumer, an open host service without such a case) throws the case on purpose — a
      foreign system that did not answer is then retried with the delivery — `rule:review-hexagonal/every-case-answered`
- [ ] The answer is a problem document (`ProblemDetail` / `ProblemDetails`, RFC 9457), not a home-grown error DTO — `rule:review-hexagonal/problem-document`
- [ ] No exception message reaches a person: the adapter words a refusal from the failure's type and values (a
      text per failure, a message key its translations resolve), never `getMessage()` / `.Message` — `rule:review-hexagonal/adapter-words`
- [ ] A server-rendered surface has the same one site: the context's controller advice (or exception handler)
      renders the form again with the failure — no `try`/`catch` per handler method, no failure branch in a template — `rule:review-hexagonal/no-broad-catch`
- [ ] **The status follows the failure, not the base type** — a position missing from a cart is a rule of the
      model and still answers `404`. Mapping every `DomainException` to one status is the common mistake — `rule:review-hexagonal/status-follows-failure`
- [ ] No `catch (Exception)` / `catch (RuntimeException)` around a use-case call, and no handler or catch for
      `PortException` / `InputPortException` as such — it answers an escaped `OutputPortException` like the use
      case's own refusal; a blanket catch answers a defect of this application like a refusal the customer caused
      (`DCA-ERR-006` lists the candidates — an adapter that only switches over a result counts as translating — but
      cannot decide this: a `catch` is not in the import model) — `rule:review-hexagonal/no-broad-catch`
- [ ] {#dca-audit/no-internal-detail} No stack trace and no internal detail in the answer
- [ ] Page controllers of the same context map the same types into form errors rather than catching broadly — `rule:review-hexagonal/no-broad-catch`
- [ ] An incoming adapter that deliberately translates nothing says why — an event consumer whose failed
      reaction belongs to the delivery machinery's retry is a good answer, an omission is not — `rule:review-hexagonal/silent-adapter-says-why`

### Event consumers

- [ ] Live in `adapter/incoming/event/` (DCA convention) — `rule:review-hexagonal/adapter-direction`
- [ ] Listen to integration events from other contexts — `DCA-HEX-007`
- [ ] Translate via Anti-Corruption Layer (`*EventTranslator` or `*ACL`) when needed — `DCA-MAP-008`

---

## Adapter — Outgoing (`adapter/outgoing/` or `adapter/out/`)

### Repository implementations

- [ ] Class name is implementation-revealing (`InMemoryOrderRepository`, `JpaOrderRepository`)
- [ ] In `adapter/outgoing/persistence/` — `DCA-TAC-015`
- [ ] Implements the output port from `application/shared/` — `DCA-HEX-019`
- [ ] No business logic — only persistence — `rule:dca-discipline/outgoing-adapter-no-decision`
- [ ] Stores and loads what the aggregate holds: calls no state-changing method of the root and writes no lifecycle field (status, delivered, applied) on its own (`DCA-HEX-021` sees the call, not the direct write) — `rule:dca-discipline/outgoing-adapter-no-decision`
- [ ] Mapping, construction and reconstitution of domain objects is allowed and expected here (`reconstitute` factories, row → aggregate); it restores state and makes no new business decision

### Integration event publishers

- [ ] In `adapter/outgoing/event/` — `rule:dca-discipline/integration-event-translated`
- [ ] Translate domain events → integration events — `rule:dca-discipline/integration-event-translated`
- [ ] **Anti-pattern flag:** publishing the domain event directly to other contexts → use an IntegrationEvent contract (schema version in IntegrationEventType metadata, business version allowed) — `rule:dca-discipline/integration-event-translated`

---

## Cross-cutting

### Cross-context imports

- [ ] No file in `contextA/...` imports `contextB/domain/...` — `DCA-STR-004`
- [ ] No file in `contextA/application/...` imports `contextB/application/...` — `DCA-STR-003`
- [ ] Cross-context calls go through the published packages only: `contextB/api/` (synchronous, Open Host Service)
      or `contextB/events/` (integration events) — `DCA-STR-006`, `DCA-MAP-011`
- [ ] {#dca-audit/partner-behind-own-port} The consuming use case depends on its own output port (`*DataPort` in `application/shared/`); the outgoing
      adapter in `adapter/outgoing/{partner}/` calls the `api/` contract and translates
- [ ] Incoming event consumers depend on the upstream's `events/` only (`DCA-HEX-007`)
- [ ] **Anti-pattern flag:** finding a `contextB.domain.*` or `contextB.application.*` import in `contextA/...` — `DCA-STR-003`, `DCA-STR-004`

### Spring placement

- [ ] `@Service`, `@Component`, `@Repository`, `@RestController`, `@Controller` only in `adapter/` or `application/` — `DCA-ONI-003`, `rule:review-hexagonal/no-framework-in-domain`
- [ ] **Never** on `domain/` classes — `DCA-ONI-003`
- [ ] **Never** on `*Command`, `*Query`, `*Result`, `*DomainEvent`, `*IntegrationEvent` — `DCA-ADV-004`

### Framework placement (.NET)

- [ ] `[ApiController]`, `Controller`, `[Route]`, EF Core types only in `Adapter/` or `Infrastructure/`; DI registration in `Infrastructure/` — `DCA-NET-006`, `rule:review-hexagonal/no-framework-in-domain`
- [ ] **Never** in `Domain/` or on `*Command`, `*Query`, `*Result`, events — `DCA-ONI-003`
- [ ] Architecture tests run against a **Debug** build — an optimized build hides async state machines from ArchUnitNET, so a green Release run proves nothing — `rule:dca-init/architecture-test-on-debug`

### Package structure

- [ ] Packages named by domain concept, not technical role — `DCA-NAM-009`
- [ ] **Anti-pattern flag:** technical bucket packages — `entities/`, `valueobjects/`, `helpers/`, `util/` — `DCA-NAM-009`
- [ ] Use cases of one context are either all flat (`application/{usecase}/`) or all grouped into features
      (`application/{feature}/{usecase}/`) — never both (`DCA-USE-014`); no use case directly in `application/`,
      none nested deeper than a feature
- [ ] {#dca-audit/feature-named-in-the-language} Feature names are lowercase terms of the ubiquitous language (`cartrecovery`, `checkoutcompletion`)
- [ ] **Anti-pattern flag — technical bucket as feature:** `commands/`, `queries/`, `handlers/`, `services/`,
      `web/`, `api/` directly below `application/` — `DCA-NAM-009`
- [ ] {#dca-audit/no-slice-as-feature} **Anti-pattern flag — vertical slice disguised as feature:** `{context}/{feature}/{domain,application,adapter}`
      — a layer below the feature makes it a module; either it is a bounded context or the slice must go
- [ ] No `application/{feature}/shared/` — repositories and stores stay in the context-wide `application/shared/` — `rule:dca-modelling/repository-context-wide`
- [ ] {#dca-audit/domain-not-split-by-feature} The domain is not mirrored by feature (no `domain/{feature}/`); a feature owns no aggregate
- [ ] Feature (or, in a flat context, use-case) packages form no dependency cycle (`DCA-CYC-005`); a
      one-directional dependency between two features is acceptable
- [ ] {#dca-audit/protocol-before-feature} Incoming adapters that mirror features keep the protocol first: `adapter/incoming/web/{feature}/`, never
      `adapter/incoming/{feature}/web/`

### DTOs

- [ ] Live only in `adapter/` — `DCA-NAM-007`, `DCA-USE-010`, `DCA-USE-011`
- [ ] **Anti-pattern flag:** `*Dto` found in `domain/` or `application/` — `DCA-NAM-007`, `DCA-USE-010`, `DCA-USE-011`

### Lombok usage (Java)

- [ ] If project uses Lombok: prefer `@Value`/`@RequiredArgsConstructor` over hand-written boilerplate
- [ ] Records are valid alternatives — both styles allowed
- [ ] **Anti-pattern flag:** `@Data` on domain classes (mutable, generates setters) — `DCA-TAC-006`

### Records (C#)

- [ ] `sealed record` for commands, queries, results, events; `readonly record struct` for ids and small values — `DCA-NET-005`
- [ ] **Anti-pattern flag:** a `record` with `{ get; set; }` or `init` on domain state that carries an invariant — a record spelled mutable is a class with setters — `DCA-TAC-006`

### Operation boundaries and ACL evidence

Ordinary use cases do not invoke other use cases, whether directly, through an
input port, or through an application helper. Shared collaborators that do not call
operations remain valid. `DCA-USE-016` follows dependencies within the module's
application layer and reports `Caller -> Target [via Helper]`. Explicit coordination
uses a caller-side exception, for example
`dca.rule.DCA-USE-016.ignore=^com\.example\.module\.application\.coordinate\.CoordinatorUseCase -> `.
This permits the coordinator to invoke operations; it does not permit an operation
to invoke the coordinator, and `DCA-CYC-005` still detects coordination cycles,
including two operations inside the same feature. No coordinator marker is implied.
When a reliable exception cannot be expressed, use WARN with a recorded reason and
review the coordinator's transaction boundaries and partial-failure semantics manually.
Reflection, container lookups and calls through interfaces outside the InputPort
hierarchy also require manual review.

The input port describes the complete effective public instance surface (`DCA-USE-017`).
Declared and inherited business methods, unrelated-interface methods and public
properties/getters/setters must be in the input-port contract. Constructors, Object
members and compiler-generated members are exempt; a property accessor is not exempt
merely because it has a special runtime name. Ordinary, inherited and explicit
input-port implementations are valid. In .NET, `DCA-NET-003` separately validates
`IUseCase<TIn,TOut>.ExecuteAsync(input, CancellationToken)` returning `Task<T>` through
the interface map; it does not count declared public methods.

### Declared relationships against the designed map

The strategic declarations on the context root (`@Upstream`, `@ExternalUpstream`, `@Partnership` on
`package-info.java`; C#: `[Upstream]`, `[ExternalUpstream]`, `[Partnership]` on the `XContext` marker class) are
the source for which relationships exist; the `contextmap` rule set (`DCA-MAP-*`) fails the build when a
declaration and the real dependencies disagree. What no rule sees is the designed map:

- [ ] {#dca-audit/declarations-match-the-map} Every declared relationship is on the designed map, and every relationship on the designed map is declared
      (or `PLANNED`) — a difference is a finding: designed and not built, or built without being designed
- [ ] {#dca-audit/declared-translation-matches} The declared `translation` matches the map's translation (`ANTI_CORRUPTION_LAYER` ↔ an ACL, `CONFORMIST` ↔
      Conformist) and the declared `via` its channel — `API` for an Open Host Service or Customer/Supplier over the
      upstream's `api/`, `EVENTS` for a Published Language over its `events/`
- [ ] A declaration's `rationale` and the map's reason say the same thing; a declaration without a rationale where
      the map has one is a nit
- [ ] {#dca-audit/rendered-map-generated} The rendered map (`ContextMapRenderer`, `docs/architecture/context-map.md` by default) is regenerated by its
      test, never hand-edited; a hand edit is a finding
- [ ] The map's subdomain type agrees with the rule sets the project runs (`dca-archunit.properties`) and with its
      pattern-selection decision: a Core context held only to the structural baseline, or a Supporting context held
      to the full tactical set, is a question for that decision, not a code fix

For every declared ACL interaction, the matching adapter must contain a class that
uses that upstream's channel contract and the declaring context's own domain or
application model (`DCA-MAP-008`). Two translators for different upstreams may share
an adapter package. Evidence for one upstream does not satisfy another interaction.
This identifies a structural translation site, without proving translation quality.

- [ ] {#dca-audit/twin-reviewed-together} Twin implementation (if the project has one): the counterpart change is reviewed alongside — same use case,
      same `events/` contracts and wire JSON; an intentional difference carries a recorded compatibility note.
- [ ] Past-tense names are reviewed as language (`Sent` is valid), never enforced by an `ed` suffix.
