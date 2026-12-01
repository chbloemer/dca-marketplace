# Use Case Pattern Reference

## 1. Complete folder structure of a use case

```
{basePackage}/{boundedcontext}/application/{usecasename}/
├── {Name}InputPort.java       # interface: extends UseCase<{Input}, {Output}>
├── {Name}{ImplSuffix}.java    # impl:      @Service [@Transactional], implements *InputPort
├── {Name}Command.java         # input (writes)  -- Java record
│   OR
│   {Name}Query.java           # input (reads)   -- Java record
└── {Name}Result.java          # output          -- Java record
```

**Example** (`placeOrder` in the `orders` context, default convention):

```
com.example.shop/orders/application/placeorder/
├── PlaceOrderInputPort.java   # extends UseCase<PlaceOrderCommand, PlaceOrderResult>
├── PlaceOrderUseCase.java     # @Service @Transactional implements PlaceOrderInputPort
├── PlaceOrderCommand.java     # record(CustomerId customerId, List<LineItem> items)
└── PlaceOrderResult.java      # record(OrderId orderId, Instant placedAt)
```

### Flat or grouped by feature

A small context keeps `application/{usecasename}/`. Past a dozen entries, once cohesive groups have emerged, the
optional **feature** level goes in between: `application/{feature}/{usecasename}/` — a domain-named navigation frame
below the layer (`session`, `cartrecovery`, `checkoutcompletion`), not a module, not an aggregate owner.

- Exactly one form per context (`DCA-USE-014`); no cycle between feature packages (`DCA-CYC-005`).
- `application/shared/` stays context-wide — no `application/{feature}/shared/`. The domain is not mirrored per
  feature.
- A vertical slice `{context}/{feature}/{domain,application,adapter}` is **not** a feature.

### Folder name (lowercase, no separator)

**Always lowercase without a separator**: `placeorder`, `getorderbyid`, `cancelorder` — not `placeOrder`,
`place-order`, `PlaceOrder`. Why: the folders are Java packages — lowercase by convention, no `-` (`place-order`
does not compile; `placeOrder` compiles but breaks the convention). The readability loss (`getorderbyid`) is
accepted: consistency weighs more, and the PascalCase classes inside carry readability.

## 2. File roles in detail

### `{Name}InputPort.java` — the interface

```java
public interface PlaceOrderInputPort extends UseCase<PlaceOrderCommand, PlaceOrderResult> {
    // no additional methods -- execute(Input) comes from UseCase
}
```

- **Single method:** `UseCase<I, O>` defines exactly `O execute(I input)`. No further methods — a second operation
  is a second use case.
- **Owned by the application layer:** in `application/{usecasename}/`, not `domain/`. Adapters (controllers, event
  consumers) depend on it.
- **Alternative suffixes:** `*UseCase` as interface (Hombergs style) with `*ApplicationService` as implementation is
  DCA-compliant too — **one** scheme per project.

### `{Name}{ImplSuffix}.java` — the implementation

```java
@Service
@Transactional
public class PlaceOrderUseCase implements PlaceOrderInputPort {

    private final OrderRepository orderRepository;
    private final CustomerDataPort customerData;
    private final DomainEventPublisher events;

    // constructor injection
    public PlaceOrderUseCase(OrderRepository r, CustomerDataPort c, DomainEventPublisher e) { ... }

    @Override
    public PlaceOrderResult execute(PlaceOrderCommand cmd) {
        // 1. load aggregates / data through output ports
        // 2. call domain methods (aggregate behaviour, never write fields directly)
        // 3. persist through the repository
        // 4. publish domain events
        // 5. map to the result
    }
}
```

- **Stereotype or registration**, both valid: Spring preset → `@Service` on the implementation, never on the
  interface, never in `domain/`; another preset or no framework → a configuration registers it behind its input
  port. `DCA-NAM-002` reports a missing stereotype as information only — static references cannot prove runtime
  wiring.
- **`@Transactional`** only for **commands**. Queries: `@Transactional(readOnly = true)` optional, sensible where
  the project uses it consistently.
- **No remote port inside the transaction.** A use case calling an output port that may leave the process (another
  context's API, a payment provider, a mail gateway) has no class-level `@Transactional`: remote read first, then
  `transactionBoundary.inTransaction(() -> { load; mutate; save; publish; })` (`TransactionBoundary` from the
  building blocks — an execution abstraction of the application layer, not a port). Otherwise the transaction holds
  the database connection for the remote round trip (`DCA-USE-013`).
- **Constructor injection**, no `@Autowired` on fields; records or `@RequiredArgsConstructor` (Lombok) are fine.
- **Output ports only** — never `EntityManager`, `JdbcTemplate`, `KafkaTemplate` and the like directly.

### `{Name}Command.java` / `{Name}Query.java` — the input

```java
public record PlaceOrderCommand(
    CustomerId customerId,
    List<LineItem> items,
    Address shippingAddress
) {
    public PlaceOrderCommand {
        Objects.requireNonNull(customerId, "customerId required");
        if (items == null || items.isEmpty()) throw new IllegalArgumentException("items must not be empty");
        items = List.copyOf(items); // defensive copy for immutability
    }
}
```

- **`record`**, not `class`.
- **Validation in the compact constructor:** null checks, required fields, defensive copies of collections.
- **Domain types instead of primitives:** `CustomerId` not `String`, `Money` not `BigDecimal`.
- **Command versus Query** is a hard rule, not a style:
  - **Command:** changes state, runs in a transaction, usually ends with domain-event publication.
  - **Query:** reads only. No mutation, no events.
  - Reads *and* writes → a command.
  - The split allows a later CQRS separation (read models on replicas) without refactoring the callers.

### `{Name}Result.java` — the output

```java
public record PlaceOrderResult(
    OrderId orderId,
    Instant placedAt,
    Money totalAmount
) {}
```

- **`record`**, in the **same package** as the use case — not a shared `dto/` folder.
- **Values, never identities.** Allowed: primitives, nested part records, value objects (shared kernel included:
  `Money`, `ProductId`), enriched domain models and read models (`Value` records from `domain/model` or
  `domain/readmodel`). Forbidden: any `AggregateRoot` or `Entity` — also transitively through part records and
  `List<T>`/`Optional<T>`/`Map<K,V>` (`DCA-USE-015`). Never `Order order` as a result field.
- **Part records named by content** (`CartItemSummary`, `LineItemData`, `ProfileView`), never `*Result` — that is
  the top level only. Parts nest inside the result; one shared by several use cases moves to `application/shared`.
- **Command results are small:** ids, status/outcome, what the caller needs for the next step; the view comes from a
  query or a read model. Documented exception: a command returning the whole read model (saves a remote caller a
  round trip) — then the read-model `Value`, not a parade of primitives.
- **Large aggregates hand out a snapshot** (`Value` in `domain/readmodel`, `Snapshot.from(aggregate)`); the snapshot
  *is* the result field — the use case does not flatten it a second time.
- **Who assembles the result** — the application layer, in order of effort: (a) a static factory `from(...)` on the
  result, parts with their own `from`; (b) a projection needing several ports is orchestration → the use-case body;
  (c) when it grows or several use cases need it, an `*Assembler` in the use-case folder or `application/shared`.
  Never `*Mapper`, `*Converter` (`DCA-NAM-008`), never `*Helper`.
- **Anti-pattern:** result with **the same fields as the aggregate** → questionable: either the use case performs no
  meaningful transformation (maybe not needed), or the adapter should receive the aggregate's snapshot directly.
- Void use cases (`cancelOrder`) still return a `Result` record, possibly one confirmation field
  (`record CancelOrderResult(Instant cancelledAt) {}`) — no API break when fields are added later.
- **A result with expected refusals** — in a context that returns its refusals (the technical description records
  the style per context; the other contexts throw them — returned is preferred, thrown is allowed): the result is
  sealed, one success case named for what happened and one nested record per refusal named after it, implementing
  `Refusal`, carrying ids and figures. C#: a closed union (OneOf `OneOfBase<…>` until C# `union` is released),
  refusal cases `: IRefusal`. One outcome → the plain record above; several successes and no refusal
  (`Sent` | `AlreadySent`) may be sealed all the same, no case marked `Refusal`. `DCA-ERR-008` lists every sealed
  result without a marked case: confirm none of its outcomes refuses, or mark the one that does.

  ```java
  public sealed interface CancelOrderResult
          permits CancelOrderResult.Cancelled, CancelOrderResult.OrderNotFound {
      record Cancelled(OrderId orderId) implements CancelOrderResult {}
      record OrderNotFound(OrderId orderId) implements CancelOrderResult, Refusal {}
  }
  ```

## 3. Decision guide: local versus shared output port

Output ports live **in the use-case folder** (local) or in **`application/shared/`** (shared).

### Default: shared (`application/shared/`)

Aggregate repositories and cross-use-case ports:

- `OrderRepository` — used by `placeOrder`, `cancelOrder`, `getOrderById`, ...
- `CustomerDataPort` — cross-context read, used by several use cases
- `OrderEventPublisher` — event output, often used by several use cases
- `IdentityProvider`, `Clock`, `RandomGenerator` — generic infrastructure ports

```
application/
├── shared/
│   ├── OrderRepository.java       # extends Repository<Order, OrderId>
│   ├── CustomerDataPort.java      # extends OutputPort
│   └── OrderEventPublisher.java   # extends OutputPort
├── placeorder/
│   └── ...
└── cancelorder/
    └── ...
```

### Exception: a local port in the use-case folder

Only in narrowly bounded cases:

| Case | Example | Why local |
|---|---|---|
| Use-case-specific call to an external system | `placeorder/PaymentGatewayPort.java` | Only `placeOrder` needs payment authorisation; no other use case does |
| Specialised read projection | `getorderdashboard/OrderDashboardProjectionPort.java` | A specific query optimisation, not reusable |
| Use-case-local validator / external check | `registeruser/EmailDeliverabilityPort.java` | Only registration checks mailbox reachability |

```
application/
├── shared/
│   └── UserRepository.java
└── registeruser/
    ├── RegisterUserInputPort.java
    ├── RegisterUserUseCase.java
    ├── RegisterUserCommand.java
    ├── RegisterUserResult.java
    └── EmailDeliverabilityPort.java   # local -- used only here
```

### Decision rule

> **If a second caller is plausible → shared. Otherwise local.**

- **Wrongly shared:** `application/shared/` swells with unused ports → harder to navigate, unclear ownership.
- **Wrongly local:** a second use case duplicates the port (or imports it from a foreign use-case folder, which
  violates the rules); refactor as soon as it is shared.
- **Tie-breaker:** in doubt, `shared/` — moving shared → local touches one use case, the other way round re-wires
  several callers.

### Anti-pattern: per-use-case repository

Every use case with its own `*Repository` holding only the methods *it* needs (`PlaceOrderOrderRepository` with only
`save`, `GetOrderByIdOrderRepository` with only `findById`) is a smell. **Aggregate repositories are per aggregate**,
not per use case: consolidate into one `OrderRepository` in `application/shared/`.

## 4. Adapter wiring: who calls what?

```
┌─────────────────────┐                  ┌──────────────────────┐
│ Incoming adapter    │                  │ Outgoing adapter     │
│ (controller,        │                  │ (repository impl,    │
│  event consumer)    │                  │  event publisher)    │
└──────────┬──────────┘                  └──────────▲───────────┘
           │ calls interface                        │ implements interface
           ▼                                        │
┌─────────────────────┐                  ┌──────────┴───────────┐
│ *InputPort          │ ─── uses ──────▶ │ OutputPort           │
│ (in application/    │                  │ (in application/     │
│  usecasename/)      │                  │  shared/ or local)   │
└──────────┬──────────┘                  └──────────────────────┘
           │ implements
           ▼
┌─────────────────────┐
│ *UseCase (impl)     │
│ calls output ports  │
└─────────────────────┘
```

- The controller injects **the interface** (`PlaceOrderInputPort`), not the implementation.
- The repository implementation implements **the interface** from `application/shared/`, never another one.
- The use-case implementation depends **on interfaces only** (input and output ports), never on concrete adapter
  classes.

Mapping request and response at the adapter edge: [DTO Mapping Strategy](../../dca-new/SKILL.md#dto-mapping-at-the-adapter-boundary).

## 5. Static rules

The rule suite (`dca-archunit` / `DomainCentric.ArchRules`, the same id in both languages; `/dca-init` wires the
test) checks these points. The review does not repeat them; it checks what they cannot see.

| Rule | What it checks |
|---|---|
| `DCA-NAM-001`, `DCA-NAM-003` | Implementation ends with `UseCase` (or the configured suffix), interface with `InputPort` |
| `DCA-HEX-011` | Incoming adapters depend on the input-port interface, not on the use-case class |
| `DCA-USE-001` | The `InputPort`/`UseCase` base interface is not redeclared in the project |
| `DCA-USE-002`–`DCA-USE-007` | `*Command`/`*Query`/`*Result` are named so, live in `application/` and are immutable (`record`/`final`) |
| `DCA-USE-015` | No field, part record or generic argument of a `*Result` is an `AggregateRoot`/`Entity` (transitive) |
| `DCA-USE-009`, `DCA-USE-012` | Whoever saves an aggregate publishes its events and runs inside a transaction boundary |
| `DCA-USE-013` | No remote-capable output port inside a declaratively transactional use case (Java) |
| `DCA-USE-014`, `DCA-CYC-005` | One depth per context (flat or feature); no cycles between feature / use-case packages |
| `DCA-USE-016`, `DCA-USE-017` | No use case invokes another; the public surface is the input port |
| `DCA-HEX-002`, `DCA-LAY-*` | `application/` does not import from `adapter/`; no persistence or messaging frameworks in `application/` |
| `DCA-HEX-009`, `DCA-HEX-010`, `DCA-TAC-013/014/018/019` | Output ports are interfaces in `application/`, extend `Repository`/`Store`/`OutputPort`, never live in `domain/` |
| `DCA-HEX-012` | No `DomainService` in `adapter/incoming/` |
| `DCA-NAM-002` | Diagnostic only: a use case without an injectable stereotype |

Full list with selection and check: `archunit-rule-catalog.md` beside this file.

## 6. Common mistakes and their correction

| Mistake | Symptom | Correction |
|---|---|---|
| Use case has neither stereotype nor registration | `DCA-NAM-002` reports it, no adapter reaches it | `@Service` with the Spring preset; otherwise register it behind the input port in the configuration |
| Command mutates data | Setters, non-final fields, a plain class | Convert to a `record`, defensive copies in the compact constructor |
| Result contains an aggregate | `record PlaceOrderResult(Order order)` — also hidden in `List<Order>` or a part record | Reduce to values: `record PlaceOrderResult(OrderId orderId, Money total)`; for large aggregates deliver a snapshot (`Value` in `domain/readmodel`) |
| Command result carries the whole view | `SubmitDeliveryResult` with 14 string/decimal fields no controller reads | Shrink to `(sessionId, currentStep, status)`; the next page asks the query |
| Incoming adapter recalculates | `*PageViewModel` injects `TaxCalculator`/`CartTotalCalculator` to derive a value from the result | Put the value into the result or read model; the adapter reads and formats (`DCA-HEX-012`) |
| Use case has two public methods | `placeOrder()` + `placeOrderUrgent()` | Split into two use cases or parameterise through a command field |
| Folder is `place-order` or `placeOrder` | Compile error or convention drift | Rename to `placeorder` |
| Output port in the domain layer | `domain/port/OrderRepository.java` | Move to `application/shared/` (ports belong to the application layer) |
| `*UseCase` without a `*InputPort` interface | Adapter depends directly on the implementation | Introduce the `*InputPort` interface, re-wire the adapter |
| More than five output ports injected | "God use case" | Split the use case (different bounded use-case cuts) or introduce a domain service |
| Per-use-case repository | `PlaceOrderOrderRepository` with only `save` | Consolidate into `OrderRepository` in `application/shared/` |

## 6a. The same pattern in C# (.NET)

Same folder, different spelling: `Application/PlaceOrder/` (or `Application/{Feature}/PlaceOrder/`), ports with an
`I` prefix and asynchronous, no framework attribute on the implementation.

```csharp
public interface IPlaceOrderInputPort : IUseCase<PlaceOrderCommand, PlaceOrderResult> { }

public sealed record PlaceOrderCommand(Guid CustomerId, IReadOnlyList<LineItem> Items);

public sealed record PlaceOrderResult(Guid OrderId, DateTimeOffset PlacedAt)
{
    public static PlaceOrderResult From(Order order) => new(order.Id.Value, order.PlacedAt);
}

public sealed class PlaceOrderUseCase : IPlaceOrderInputPort
{
    private readonly IOrderRepository _orders;
    private readonly IDomainEventPublisher _events;
    private readonly ITransactionBoundary _transaction;

    public PlaceOrderUseCase(IOrderRepository orders, IDomainEventPublisher events, ITransactionBoundary transaction)
    { _orders = orders; _events = events; _transaction = transaction; }

    public Task<PlaceOrderResult> ExecuteAsync(PlaceOrderCommand cmd, CancellationToken ct = default) =>
        _transaction.InTransactionAsync(async innerCt =>
        {
            var order = Order.Place(new CustomerId(cmd.CustomerId), cmd.Items);
            await _orders.SaveAsync(order, innerCt);
            await _events.PublishAndClearEventsAsync(order, innerCt);
            return PlaceOrderResult.From(order);
        }, ct);
}
```

- **Registration** instead of component scan: `services.AddScoped<IPlaceOrderInputPort, PlaceOrderUseCase>()` in
  `Infrastructure/Add{Context}Context()`.
- **Transaction boundary** is a call (`ITransactionBoundary.InTransactionAsync`) or a decorator around `IUseCase<,>`,
  not an attribute; `DCA-NET-006` keeps EF Core / `System.Transactions` out of `Application/`. `DCA-USE-012` checks
  in .NET too that every entry path to `IRepository.SaveAsync`/`DeleteByIdAsync` or `IDomainEventPublisher` passes
  an `InTransactionAsync` boundary (a static approximation) — mandatory even without events, since a save may issue
  several statements; only `DCA-USE-013` is n/a in .NET.
- **Ports async, domain synchronous:** `order.Place(...)` does not block; `await` only at the ports.
- **Output ports** in `Application/Shared/` as `I*Repository : IRepository<T,TId>` or `I*Store : IStore`;
  `FindByIdAsync`/`SaveAsync` are inherited from the repository interface.
- **Architecture tests** run against the Debug build (`dotnet test tests/*.ArchitectureTests`).

## 7. Related references

- [checklist.md](checklist.md) — per-layer audit checks (Application — Use Cases, Application — Output Ports)
- [naming-conventions.md](naming-conventions.md) — complete naming tables
- [archunit-rule-catalog.md](archunit-rule-catalog.md) — the static rules that enforce the pattern
- DTO mapping — how adapters map to commands and results: the `dca-new` skill's `reference/dto-mapping.md`
- Module selection — which rule sets enforce the use-case pattern: the `dca-init` skill's
  `reference/module-selection-guide.md`
