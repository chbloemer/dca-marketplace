# dca-init — the questions

Every decision `dca-init` may need, in asking order. After Phase 1, look each answer up and ask **only the open ones
— all at once, in this order, word for word**; a question with a placeholder (`<type>`) is asked once per thing
found, in the order the inspection found them. An answer goes where the entry says.

Fields: **look up** (where the answer already is — found there, the question is not asked), **asked** (when the
question is put at all), **question** (word for word), **options**, **default** (the first choice offered, `—` where
there is none), **answer goes to**. *never asked*: decided by its rule; the report names the result, the person
changes it afterwards where they want another.

What detection settles is not a question: a layout that maps onto `DcaLayout` (`adapter/in`, other contract package
names, a framework preset) becomes builder calls, a single consistent suffix a suffix call. The summary before the
questions names them.

### INIT-MARKERS
- look up: Phase 1 item 6 — the marker-like types
- asked: once per marker-like type found
- question: `<type>` (<n> types use it) — keep it as an alias of the package marker, point the rules' role at it, or migrate it to the package marker?
- options: Alias — keep the type, make it extend the package marker · Role — keep the type unchanged, name it in the layout's marker roles · Migrate — replace it, delete the old type
- default: Alias
- answer goes to: the edits of Phase 3 (Java step 6, .NET step 6), or `withMarkers(...)` / `WithMarkers(...)` in the layout (Role). An own context, shared-kernel or integration-event-type annotation is not asked: it is always a role

### INIT-EXCLUDE
- look up: Phase 1 item 3 — a start-up module below the base package named like a layer
- asked: when one is found
- question: `<package>` holds the start-up code and is named like a layer, so the rules would read the base package as a module next to the contexts. Leave it out of the architecture test?
- options: leave it out · keep it in
- default: leave it out
- answer goes to: `DcaLayout` (`withExcludedPackages` / `WithExcludedNamespaces`)

### INIT-LAYOUT
- look up: Phase 1 item 5 — folders the layout cannot express (`service/` instead of `application/`, a flat `controller/`–`service/`–`repository/`)
- asked: when such folders exist
- question: The folders `<folders>` do not map onto domain, application and adapter. Adopt the DCA names later — with violations until the code moves — or leave the affected rule sets out for now?
- options: adopt the DCA names later · leave the affected sets out
- default: adopt the DCA names later
- answer goes to: `dca.rules.sets` (leave out) or nothing (adopt)

### INIT-SUFFIX
- look up: Phase 1 items 4 and 5 — the suffixes the code uses
- asked: once per role where the code uses two suffixes for it (use case, input-port interface, MVC controller, REST adapter)
- question: `<role>` classes end in `<a>` and in `<b>`. Which one does the `naming` set hold the project to?
- options: `<a>` · `<b>`
- default: the one more classes use
- answer goes to: `DcaLayout` (`withUseCaseSuffix`, `withInputPortSuffix`, `withControllerSuffix`, `withRestControllerSuffix`)

### INIT-FAILURE-SUFFIX
- look up: `failure_suffix:` in an existing `dca.profile.yaml`; else Phase 1 item 5 — the names of the domain and use-case failures
- asked: when the failures are named both ways — some ending in `Exception`, some not
- question: Failures end in `Exception` (`<a>`) and without it (`<b>`). Which form do new failures take?
- options: `Exception` · none
- default: the one more failures use
- answer goes to: `failure_suffix:` in `dca.profile.yaml` (`Exception` or `none`)

### INIT-RULES
- look up: an existing `dca-archunit.properties` (`dca.rules.sets`)
- asked: always, where none exists
- question: Which rule sets does the architecture test run? `cycles` always runs, and `dotnet` always on .NET.
- options: the whole catalog · the recommendation for this project from `reference/module-selection-guide.md` · a selection of `layered`, `onion`, `hexagonal`, `naming`, `tactical`, `strategic`, `contextmap`, `advanced`, `usecase`, `errors`
- default: the whole catalog for a new project (`dca-new`); the guide's profile for an existing one — the profile named in the question
- answer goes to: `dca.rules.sets` in `dca-archunit.properties` (the key omitted for the whole catalog)

### INIT-LOCAL-PORTS
- look up: the output ports that are no repository, store or event publisher (Phase 1 item 6, the port interfaces)
- asked: when the `usecase` set runs and such ports exist
- question: Which of these output ports never leave the process (a hasher, a clock, an id source, a metrics port) — `<ports>`? The rest count as remote calls a transaction must not wait on.
- options: a selection of `<ports>` · none
- default: none
- answer goes to: `DcaLayout` (`withLocalOutputPorts` / `WithLocalOutputPorts`; one own supertype covers them all)

### INIT-MODULITH
- look up: Phase 1 item 1 — Spring Modulith on the class path
- asked: when Spring Modulith is present (Java)
- question: Spring Modulith is on the class path. Add `dca-archunit-spring-modulith` and a second test that runs Modulith's own analyzer?
- options: yes · no
- default: yes
- answer goes to: the test dependencies and `ModulithTest`

### INIT-CONTEXT-MAP
- *never asked* — rule: `ContextMapDocumentationTest` is installed when more than one context is declared, not with one
- answer goes to: the test next to the architecture test; `docs/architecture/context-map.md`

### INIT-CATALOG
- *never asked* — rule: the catalog vendored with the plugin; a live catalog is `catalog_path:` in `dca.profile.yaml`, set by hand
- answer goes to: `dca.profile.yaml`
