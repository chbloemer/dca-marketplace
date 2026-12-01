# DCA Naming Conventions Reference

DCA defaults. A project that consistently uses other names (and the team decided so): respect them — a consistent
deviation is no finding.

## Application layer

| Pattern | Purpose | Example |
|---|---|---|
| `*InputPort` | use-case interface (DCA original) | `PlaceOrderInputPort` |
| `*UseCase` | use-case interface (Hombergs-style) | `PlaceOrderUseCase` |
| `*UseCase` | use-case impl (DCA original) | `PlaceOrderUseCase` |
| `*ApplicationService` | use-case impl (Hombergs-style) | `PlaceOrderApplicationService` |
| `*Service` | use-case impl (Spring tradition) | `PlaceOrderService` |
| `*Command` | write input | `PlaceOrderCommand` |
| `*Query` | read input | `GetOrderByIdQuery` |
| `*Result` | use-case output (application layer) | `PlaceOrderResult` |
| `*Repository` | output port for aggregate persistence (Aggregate Roots) | `OrderRepository` |
| `*Store` | output port for operational data (Value Objects, events) | `LoginProtectionStore`, `AuditLogStore` |
| `*DataPort` | output port for cross-context data fetch | `ArticleDataPort` |
| `*EventPublisher` | output port for integration events | `OrderEventPublisher` |

**Use-case names come from the glossary:** the operation's code word plus the term (`PlaceOrder`), the same word in
the command, the result and the domain event (`OrderPlaced`). A use-case verb the context's glossary does not carry
is a finding: the word was translated, not decided.

**Use-case folder names:** `placeorder`, `getorderbyid` (`rule:dca-audit/use-case-folder-lowercase`); .NET
`PlaceOrder`.

**Feature folder names** (optional group of use cases, `application/{feature}/{usecasename}/`): lowercase terms of
the ubiquitous language (`ordering`, `cartrecovery`, `checkoutcompletion`) — never technical buckets (`commands`,
`queries`, `handlers`, `services`, `utils`), never delivery mechanisms (`web`, `api`). A context is flat or grouped,
never both.

## Java ↔ C# mapping

One set of conventions, two spellings; review either against the same checklist.

| Concept | Java (Spring) | C# (.NET) |
|---|---|---|
| Module boundary | package `com.acme.shop.cart` | namespace `Acme.Shop.Cart` (typically one project per context) |
| Context declaration | `@BoundedContext` on `package-info.java` | `[BoundedContext]` on marker class `CartContext` in the root namespace |
| Context-map relations | `@Upstream`, `@Partnership`, `@ExternalUpstream` on `package-info` | same attributes on the marker class |
| Layer folders | `domain/model`, `application/shared`, `adapter/incoming/web` | `Domain/Model`, `Application/Shared`, `Adapter/Incoming/Web` |
| Feature folders | `application/{feature}/{usecase}` | `Application/{Feature}/{UseCase}` |
| Input port | `PlaceOrderInputPort extends UseCase<Cmd, Result>` | `IPlaceOrderInputPort : IUseCase<Cmd, Result>` — async `ExecuteAsync(cmd, ct)` |
| Use case impl | `PlaceOrderUseCase` (`@Service`, `@Transactional`) | `PlaceOrderUseCase` (plain class, registered in `AddCartContext()`) |
| Command / Query / Result | Java `record` | `sealed record` |
| Identifier | `record OrderId(UUID value) implements Id` | `readonly record struct OrderId(Guid Value) : IId` |
| Aggregate root | `extends BaseAggregateRoot<T, ID>` | `: AggregateRootBase<T, TId>`; domain synchronous |
| Markers | `AggregateRoot`, `Entity`, `Value`, `DomainEvent`, `DomainService`, … | `IAggregateRoot`, `IEntity`, `IValue`, `IDomainEvent`, `IDomainService`, … |
| Output ports | `Repository<T,ID>`, `Store`, `OutputPort` | `IRepository<T,TId>`, `IStore`, `IOutputPort` — all methods `Task`-based |
| Transaction boundary | `@Transactional` or `TransactionBoundary.inTransaction(...)` | `ITransactionBoundary.InTransactionAsync(...)` or a decorator around `IUseCase` — no attribute |
| REST adapter | `*Resource` (`@RestController`) | `*Resource` or `*Controller` (`[ApiController]`) — layout option |
| MVC adapter | `*PageController` | `*PageController : Controller` |
| DI wiring | Spring component scan | `services.AddScoped<IXInputPort, XUseCase>()` in `Infrastructure/` |
| Architecture test | `class ArchitectureTest extends DcaArchitectureTest` (JUnit 5) | `class ArchitectureTest : DcaArchitectureTest` (xUnit), Debug build |

## Domain layer

| Pattern | Purpose |
|---|---|
| `*` (PascalCase) | aggregate root, e.g. `Order`, `Cart` |
| `*Id` | strongly-typed identifier, e.g. `OrderId` |
| Past-tense | domain event, e.g. `OrderPlaced`, `CartCleared` |
| Past-tense + `Event` | integration event (optional convention), e.g. `OrderPlacedEvent` |
| `*Service` (in `domain/service/`) | domain service |
| named by the question (in `domain/gateway/`) | domain gateway, e.g. `CategoryPriceLookup`, `PasswordHasher` — read-only, implemented in `adapter/outgoing/` |
| `*Snapshot`, `*View` (in `domain/readmodel/`) | read model / snapshot `Value` an aggregate hands out |
| `*Factory` | factory for complex aggregate creation |
| `*Specification` | business rule object (`DCA-ADV-017`) |
| the broken rule + failure suffix | domain or use-case failure, e.g. `InsufficientStockException`; `InsufficientStock` where `dca.profile.yaml` says `failure_suffix: none` |

**Event members:** every `DomainEvent` and `IntegrationEvent` carries `eventId` and `occurredOn` (C#: `EventId`,
`OccurredOn`) — the marker's contract. An integration event's type name and schema version live in
`@IntegrationEventType(name, version)`, not in a field.

**Avoid:** only `*Helper`, `*Util`, `*Impl`, `*Implementation` are forbidden domain suffixes (`DCA-NAM-010`); a term
of the ubiquitous language such as `PortfolioManager` passes. `*Handler` is a review prompt: usually an application
concern, not a domain one.

**Packages:** package by domain concept (`domain/model/`, `domain/event/`, `domain/service/`, `domain/gateway/`,
`domain/readmodel/`) — never technical buckets like `entities/`, `valueobjects/`, `helpers/`, `util/` (`DCA-NAM-009`).

## Adapter layer

| Pattern | Purpose | Location |
|---|---|---|
| `*Resource` | REST controller (DCA convention, ADR-020) | `adapter/incoming/api/` |
| `*Controller` | MVC view controller | `adapter/incoming/web/` |
| `*EventConsumer` | integration event listener | `adapter/incoming/event/` |
| `*Response` | adapter-layer DTO (e.g. JSON shape, provider reply) | `adapter/incoming/...` or `adapter/outgoing/...` |
| `*ViewModel` | MVC view model | `adapter/incoming/web/` |
| `*Dto` | data transfer object | `adapter/...` (NEVER in domain/application) |
| `*Converter` | mapping logic between adapter and application | `adapter/...` |
| `InMemory*Repository` | in-memory repository impl | `adapter/outgoing/persistence/` |
| `Jpa*Repository`, `Jdbc*Repository` | JPA/JDBC repository impl | `adapter/outgoing/persistence/` |
| `*EventPublisher` (impl) | integration event publisher impl | `adapter/outgoing/event/` |
| `*EventTranslator`, `*ACL` | anti-corruption layer | `adapter/.../acl/` |

## Markers (sharedkernel)

| Marker | Role |
|---|---|
| `AggregateRoot<T, ID>` | aggregate root marker |
| `BaseAggregateRoot<T, ID>` | optional base class with domain-events list |
| `Entity<T, ID>` | non-root entity marker |
| `Value` | value object marker |
| `Id` | identifier marker |
| `Repository<T, ID>` | aggregate repository output port |
| `Store` | operational-data output port (for Value Objects, events) |
| `OutputPort` | generic output port marker |
| `InputPort` | generic input port marker |
| `UseCase<I, O>` | use-case input port marker |
| `DomainEvent` | domain event marker |
| `IntegrationEvent` | cross-context event marker — separate hierarchy, does *not* extend `DomainEvent`; version via `@IntegrationEventType` |
| `DomainService` | domain service marker |
| `DomainGateway` | domain-owned, read-only gateway interface — the explicit exception to "services over supplied facts" |
| `Factory` | factory marker |
| `Specification` | specification marker |
| `DomainEventPublisher` / `IntegrationEventPublisher` | publisher output ports (extend `OutputPort`) |
| `@IntegrationEventType(name, version)` | the integration event's logical name and schema version |
| `TransactionBoundary` | execution abstraction of the application layer — not a port, not a marker |
| `@BoundedContext("name")` | strategic marker on `package-info.java` |
| `@SharedKernel` | strategic marker on sharedkernel `package-info.java` |
| `@OpenHostService` | strategic marker for cross-context-callable service |
| `@Upstream`, `@Partnership`, `@ExternalUpstream` | context-map relations on `package-info.java` (`DCA-MAP-*`) |

## Layer folders

| DCA default | Hombergs-style alternative |
|---|---|
| `adapter/incoming/` | `adapter/in/` |
| `adapter/outgoing/` | `adapter/out/` |
| `application/{usecasename}/` — or `application/{feature}/{usecasename}/` once grouped | `application/service/` (flat) + `application/port/in/` + `application/port/out/` |
| `sharedkernel/` | `shared/`, `common/`, `core/` |

- Operation implementations are discovered by InputPort assignability or the configured use-case suffix — the one
  `dca.profile.yaml` records as `use_case_suffix:` (with `input_port_suffix:`, `repository_suffix:`,
  `controller_suffix:`, `rest_controller_suffix:` beside it), the same values the `DcaLayout` holds.
- Optional organisational segments are configured with `withOperationContainers(...)` /
  `WithOperationContainers(...)` and removed before measuring flat/grouped operation depth; one context still uses
  one depth. Supporting subfolders do not define operations.
- A Repository or Store used by one use case may live with it; `application/shared` is the reuse default.
