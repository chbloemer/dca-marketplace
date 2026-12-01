# Rule Set Selection Guide

For `dca-init` installing the rules and `dca-add rules` adding a set later. A recommendation is a `dca.rules.sets`
line in `dca-archunit.properties` — the same key in Java (`dca-archunit`) and .NET (`DomainCentric.ArchRules`). Key
omitted → the whole catalog. A single rule the team rejects → `dca.rules.off` with a `dca.rule.<id>.reason`; one the
team is working towards → `dca.rules.warn`. Both stay in the report with their reason — prefer that over leaving a set
out.

Sets: `cycles`, `layered`, `onion`, `hexagonal`, `naming`, `tactical`, `strategic`, `contextmap`, `advanced`,
`usecase`, `errors`; on .NET additionally `dotnet` (always on — async ports, synchronous domain, framework-free
application layer). The authoritative list is the generated `RULES.md` of the library version the project pins.

## By project profile

| Profile | `dca.rules.sets` |
|---|---|
| **Greenfield DCA project** (full DCA from day 1) | *(omit — whole catalog)* |
| **Brownfield retrofit** (DCA into legacy code) | `cycles,hexagonal,naming,usecase` — add `tactical` and `errors` once classes implement the markers; freeze (`dca-add freeze`) or warn on the rest meanwhile |
| **CRUD app, layered but not DDD** | `cycles,layered,onion,hexagonal,naming` — add `errors` as soon as the app has failure types of its own |
| **Spring Modulith project** | whole catalog + `dca-archunit-spring-modulith` (`ModulithTest extends DcaSpringModulithTest`) |
| **Microservice (single bounded context)** | `cycles,layered,onion,hexagonal,naming,usecase,tactical,advanced,errors` — `strategic` and `contextmap` are no-ops with one context |
| **Modulith with several contexts** | whole catalog; `contextmap` keeps the `@Upstream` / `@Partnership` declarations honest |
| **Layer enforcement only, no DDD vocabulary** | `cycles,layered,onion,hexagonal,naming` |
| **Named failures instead of framework exceptions** | add `errors` — it selects nothing until the project has `DomainException` / `UseCaseException` subtypes |

## By subdomain type

Record the choice per subdomain in a pattern-selection ADR.

| Subdomain type | `dca.rules.sets` |
|---|---|
| **Core** (competitive differentiator — full tactical DDD) | *(omit — whole catalog)* |
| **Supporting** (transaction script / active record is fine) | `cycles,layered,onion,hexagonal,naming,usecase,errors` — structural baseline, no `tactical` / `advanced` |
| **Generic** (adopted off the shelf, thin integration) | `cycles,hexagonal,naming` — boundary protection only |

One selection applies to the whole test class. Contexts of different types: either run the strictest selection and
record the exceptions per rule (`dca.rule.<id>.ignore` with a package pattern), or run one architecture test per group
of contexts with its own properties file.

## By concern

| "I want to …" | Sets |
|---|---|
| keep my domain framework-free | `onion`, `layered` |
| make sure adapters and domain don't bleed | `hexagonal`, `layered` |
| naming consistency across the team | `naming` |
| use cases follow Command/Query/Result, results carry values not aggregates | `usecase` |
| enforce aggregate boundaries | `tactical` |
| bounded contexts don't leak into each other | `strategic`, `hexagonal` |
| declared context relationships match the code | `contextmap` |
| events follow conventions (records, timestamps, versioning) | `advanced` |
| failures are named domain types, and only the adapter answers with a status | `errors` |

## Order of strictness

Only one set to start: **`cycles`** — the cheapest, catches the worst structural problems. Raise the bar in this
order: `cycles` → `hexagonal` → `layered` → `naming` → `usecase` → `onion` → `tactical` → `errors` → `strategic`,
`contextmap` → `advanced`.

## Common reasons to leave a set out

- **`tactical`**: the classes do not implement the markers yet. Migrate or alias them first, or run the set at `warn`
  while migrating.
- **`strategic`, `contextmap`**: a single bounded context — the rules check nothing.
- **`naming`**: the team's suffixes differ. Configure them first (`withUseCaseSuffix`, `withControllerSuffix`,
  `withRestControllerSuffix`); leave the set out only for conventions the layout cannot express.
- **`dca-archunit-spring-modulith`**: `spring-modulith-starter-test` is not on the class path — the base class does
  not load.
