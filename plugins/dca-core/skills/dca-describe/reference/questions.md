# dca-describe — the questions

One entry per heading of the three templates, and one for the contexts' glossaries, in the order they are asked. The skill looks each
answer up first and asks **only the open ones — all at once, in this order, word for word**. The
answer goes under the heading the entry names, in the person's words; an entry whose answer is
already there is not asked again.

Each entry has the same fields:

- **look up** — where the answer already is; found there, the question is not asked;
- **asked** — when the question is put at all;
- **question** — the text, word for word;
- **options** — the choices offered, where there are some; the person may always answer otherwise;
- **default** — offered as the first choice where a convention exists; `—` where there is none;
- **answer goes to** — the file and heading.

A question that depends on an answer still open in the same pass is asked with its condition in front
("Where the product has pages: …"); its answer is dropped where the condition turns out false.

"Open" means the heading is missing, empty, or holds only the template's comment or a `{{…}}`
placeholder; a context's glossary is open while its file holds no entry. A heading drafted — from existing code, or from what the person said with the call — counts
as open until the person confirms it: its question is asked word for word all the same, with the draft
offered as the first option. The
paths are the defaults; `dca.profile.yaml` (`root:`, `overview:`, `tech:`, `domain:`, `spec:`) holds the places a
project uses where they differ.

## Product — `product/overview.md`

### DESC-WHAT
- look up: `## What and for whom`
- asked: when open
- question: What is built, and for whom? Name the product in two or three sentences and its actors — who uses it, and for what.
- options: —
- default: —
- answer goes to: `product/overview.md → ## What and for whom`

### DESC-SURFACES
- look up: `## Surfaces`
- asked: when open
- question: How does each actor reach the product — pages, notifications, an HTTP API, a command line, a tool — and on which devices?
- options: —
- default: —
- answer goes to: `product/overview.md → ## Surfaces`

### DESC-HOW
- look up: `## How it works`
- asked: when open
- question: How does the main flow go, where does state live (the client, the server, both), and what is persisted?
- options: —
- default: —
- answer goes to: `product/overview.md → ## How it works`

### DESC-LOOK
- look up: `## Look and feel`
- asked: when open
- question: How should it look — style direction, language, accessibility level, a design system where there is one?
- options: —
- default: —
- answer goes to: `product/overview.md → ## Look and feel`

### DESC-SIZES
- look up: the size table under `## Look and feel`
- asked: when open and DESC-SURFACES names pages or is itself open
- question: Where the product has pages: which page sizes is it designed for? The defaults are s up to 480 px (phones upright), m up to 768 px (small tablets, phones on their side), l up to 1180 px (tablets) and xl above (laptops and desktops).
- options: the defaults · other limits
- default: the defaults
- answer goes to: `product/overview.md → ## Look and feel`, the size table

### DESC-QUALITIES
- look up: `## Qualities`
- asked: when open
- question: Which qualities does the product need — security and authorisation, privacy, performance, availability — as this product needs them?
- options: —
- default: —
- answer goes to: `product/overview.md → ## Qualities`

### DESC-NOT
- look up: `## Not part of the product`
- asked: when open
- question: What will the product not do?
- options: —
- default: —
- answer goes to: `product/overview.md → ## Not part of the product`

## Technical decisions — `product/tech.md`

### DESC-STACK
- look up: `## Stack`
- asked: when open
- question: Which language, framework and build tool — and why, where it is not obvious?
- options: Java with Spring Boot and Gradle · Java with Spring Boot and Maven · C# with ASP.NET Core
- default: —
- answer goes to: `product/tech.md → ## Stack` (a capability added later — formatter, browser tests, HTTP stub, coverage — adds its own line under the same heading)

### DESC-REFUSALS
- look up: a `Refusals:` line under `## Stack`, and any `Refusals (<context>):` line beside it
- asked: when not found
- question: How do a use case's expected refusals — the thing does not exist, the caller may not act on it, a business rule says no — reach its callers: thrown as named failures, or returned as cases of a closed result? Answer for the whole project, and name any context that goes the other way. Returned: a new refusal is a compile error at every caller that must answer it, for a little more translation code. Thrown: one handler per context answers them all, and a refusal nobody answers shows only at run time.
- options: returned, in every context · thrown, in every context · one for the project, the other for the contexts named
- default: returned, in every context (the method's preferred style; thrown is allowed, the person decides)
- answer goes to: `product/tech.md → ## Stack` (a line `Refusals: thrown` or `Refusals: returned`, and one `Refusals (<context>): thrown | returned` per context that departs from it)

### DESC-FRONTEND
- look up: `## Frontend approach`
- asked: when open
- question: Server-rendered pages, a client application, or no frontend — and what does that exclude?
- options: server-rendered pages, no client framework · a client application · no frontend
- default: —
- answer goes to: `product/tech.md → ## Frontend approach`

### DESC-BROWSERS
- look up: a `Browsers:` line under `## Frontend approach`
- asked: when DESC-SURFACES names pages and DESC-FRONTEND is not "no frontend", or either is itself open in this pass
- question: Which browsers must the pages serve — the current ones only, or older ones too, and down to which?
- options: current browsers only (the last two versions of each) · a broad public, older phones and browsers included · a list the organisation names
- default: current browsers only
- answer goes to: `product/tech.md → ## Frontend approach` (a line `Browsers: …`)

### DESC-STYLING
- look up: a `Styling:` line under `## Frontend approach`
- asked: when DESC-SURFACES names pages and DESC-FRONTEND is not "no frontend", or either is itself open in this pass
- question: How are the styles kept apart — native CSS scoping, BEM names, the framework's scoped styles, utility classes, or a component library?
- options: native scoping (`@scope`, cascade layers, state in attributes) · BEM names with cascade layers · the framework's scoped styles (CSS Modules, Vue or Svelte) · utility classes (Tailwind) · a component library or design system (name it)
- default: native scoping where only current browsers are served; BEM names where older ones are
- answer goes to: `product/tech.md → ## Frontend approach` (a line `Styling: …`)

### DESC-GALLERY
- look up: a `Gallery:` line under `## Frontend approach`
- asked: when DESC-SURFACES names pages and DESC-FRONTEND is not "no frontend", or either is itself open in this pass
- question: Where are the components shown in every state — Storybook, a gallery page of the application, or none yet?
- options: Storybook (also for server-rendered templates) · a gallery page of the application, in development only · none yet
- default: Storybook where the project builds with Node; a gallery page of the application otherwise
- answer goes to: `product/tech.md → ## Frontend approach` (a line `Gallery: …`)

### DESC-PERSISTENCE
- look up: `## Persistence`
- asked: when open
- question: Where is state kept — one database, files, in memory until a later story — and what does the product not use?
- options: in memory until a later story · one relational database · files
- default: —
- answer goes to: `product/tech.md → ## Persistence`

### DESC-RUNTIME
- look up: `## Runtime`
- asked: when open
- question: Where and how does it run — a container, a platform, a desktop, a device — and what does it need there?
- options: —
- default: —
- answer goes to: `product/tech.md → ## Runtime`

### DESC-INTEGRATIONS
- look up: `## Integrations`
- asked: when open
- question: Which external systems does the product talk to, in which direction, what is sent and received — each field with its type — and what counts as unavailable?
- options: none
- default: —
- answer goes to: `product/tech.md → ## Integrations`

### DESC-VERSIONS
- look up: `## Version policy`
- asked: when open
- question: How are dependency versions chosen and kept current?
- options: the generator's current defaults, kept current by hand · pinned, raised deliberately · the latest release
- default: the generator's current defaults, kept current by hand
- answer goes to: `product/tech.md → ## Version policy`

## Designed domain — `product/domain.md`

### DESC-CONTEXTS
- look up: the `## Bounded contexts` table
- asked: when open
- question: Which bounded contexts does the product have — each with its responsibility and its subdomain type (core, supporting, generic)?
- options: one context for now
- default: —
- answer goes to: `product/domain.md → ## Bounded contexts`; each context named gets its glossary file, `product/spec/<context>/glossary.md` (a title until DESC-GLOSSARY fills it)

### DESC-RELATIONSHIPS
- look up: the `## Relationships` table
- asked: when open and DESC-CONTEXTS names more than one context or is itself open
- question: Where there is more than one context: how do the contexts depend on each other — which is upstream, which downstream, with which pattern, which translation and for which reason?
- options: —
- default: —
- answer goes to: `product/domain.md → ## Relationships`

### DESC-GLOSSARY
- look up: each designed context's own glossary (`product/spec/<context>/glossary.md`), with code or without — never `product/domain.md`; a `## Glossary` left in an older `domain.md` is moved first (SKILL step 5); drafts per context from the lookup of how its field names its operations (SKILL step 5), each with its source
- asked: when open, once per designed context
- question: What happens in each context — the main events, in the past tense and in your words? For each: which operation causes it, on which term, and what does a person look at to decide — and what do you call looking at it (a read has no event, so its verb is asked on its own)? Give every word the code should use, and where a word could name more than one effect — creating or adding a thing, deleting or cancelling it — say which. For each thing that is changed over time: does it keep one identity for its whole life, is a rule to hold on every change, and is it changed on its own? All three yes — an aggregate; else a value or a part of another.
- options: none yet — each story asks for the words it needs
- default: —
- answer goes to: the context's own glossary (`product/spec/<context>/glossary.md`), entries through `ubiquitous-language` — never `product/domain.md`
