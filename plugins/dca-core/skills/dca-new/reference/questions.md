# dca-new project — the questions

Every decision `dca-new project` needs, in asking order. Before the generator runs, look each answer up and ask
**only the open ones — all at once, in this order, word for word**; nothing is asked later in the run. An answer goes
where the entry says, never into this run alone.

One pass, three parts:

1. **The description's open entries** — `dca-describe`'s catalogue (`dca-describe/reference/questions.md`), every
   open entry, in its order; no description → all of them. `dca-describe` writes the description from these answers
   afterwards. `dca-new` needs DESC-STACK, DESC-FRONTEND, DESC-SURFACES and DESC-PERSISTENCE before the skeleton.
2. **This catalogue's entries** below, in their order.
3. **`dca-init`'s entries that apply to an empty project** — its catalogue (`dca-init/reference/questions.md`); on a
   directory without code only INIT-RULES is asked.

Entry fields: **look up** (where the answer already is — found there, not asked), **asked** (when it is put at all),
**question** (word for word), **options**, **default** (the first choice offered, `—` where there is none), **answer
goes to**. A question depending on an answer still open in the same pass is asked with its condition in front
("Where the product has pages: …"); its answer is dropped where the condition turns out false.

### NEW-BASE
- look up: `product/tech.md → ## Stack` naming a base package or root namespace
- asked: when not found
- question: Which base package (Java) or root namespace (.NET) does the code live under?
- options: the default
- default: Java `com.example.<name>`, .NET `<Name>` — `<name>` from the directory, lower case without separators; `<Name>` in PascalCase
- answer goes to: the generator call (`groupId`, `packageName` / the project names) and `DcaLayout.forBasePackage` / `ForRootNamespace`

### NEW-FORMAT-JAVA
- look up: a formatter configuration already in the directory (an IDE formatter profile, a checkstyle file)
- asked: when none is found and DESC-STACK names Java, or is itself open in this pass
- question: Where the stack is Java: which formatting style does Spotless apply?
- options: `googleJavaFormat()` · `palantirJavaFormat()` · `eclipse()`
- default: `googleJavaFormat()`
- answer goes to: the build file (the Spotless step); the commands as `format:` and `formatFix:` in `dca.profile.yaml`

### NEW-FORMAT-DOTNET
- look up: an `.editorconfig` already in the directory
- asked: when none is found and DESC-STACK names .NET, or is itself open in this pass
- question: Where the stack is .NET: `dotnet format` takes its rules from `.editorconfig`. Take the SDK's file (`dotnet new editorconfig`) as it is, or go through its severities first?
- options: as it is · go through the severities
- default: as it is
- answer goes to: `.editorconfig`; the commands as `format:` and `formatFix:` in `dca.profile.yaml`

### NEW-BROWSER-RUNNER
- look up: a browser-test dependency or source set (none exists in an empty directory)
- asked: when DESC-SURFACES names pages, or is itself open in this pass
- question: Where the product has pages: which browser runner do the end-user tests use?
- options: Playwright in the project's language · another runner (name it)
- default: Playwright in the project's language
- answer goes to: the build file; `browser:` in `dca.profile.yaml`

### NEW-SELECTOR
- look up: `dca.profile.yaml` (`selector:`)
- asked: when DESC-SURFACES names pages, or is itself open in this pass
- question: Where the product has pages: which attribute marks the elements the tests reach for?
- options: `data-test` · `data-testid` · another attribute
- default: `data-test`
- answer goes to: `selector:` in `dca.profile.yaml`

### NEW-APP-START
- *never asked* — rule: the browser suite starts the application itself, in the test and on a free port,
  so it runs with nothing started beforehand — in CI and in a delivery pipeline's gate as on a laptop
- answer goes to: `appStart: started by the suite on a free port` in `dca.profile.yaml`
