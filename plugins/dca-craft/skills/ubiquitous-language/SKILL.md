---
name: ubiquitous-language
applies_to: [domain, application]
description: |
  Maintains a per-bounded-context Ubiquitous Language glossary (`glossary.md` per context) and checks code naming for
  consistency. Use when adding a new domain concept, renaming an existing one, or auditing naming drift, and as the
  carrier of the glossary for any skill or delivery stage that enters a term. Holds the one glossary format; updates
  the glossary, finds outdated terms in code, and proposes consistent renames.
disable-model-invocation: false
---

# /ubiquitous-language — Domain glossary per bounded context

- The one definition of the glossary's location and format. A skill that builds domain types, or a delivery stage,
  enters a term through this skill, never with an entry shape of its own.
- Glossary and code disagree → surface it; the user / domain expert decides which side moves.

## Glossary location

```
{spec}/{context}/glossary.md        # default: product/spec/{context}/glossary.md
```

- `{spec}`: the `spec:` key of the configuration file `AGENTS.md` names (``- configuration: `<file>` ``);
  `product/spec` where file or key is absent. A project naming its own glossary place there keeps it.
- `{context}`: context name lowercased, words joined by `-` (`Product Catalog` → `product-catalog`).
- The glossary is the one spec file a skill writes; the scenarios beside it change only through a delivery.
- {#ubiquitous-language/one-glossary-per-context} Glossaries still beside the domain code: move them (the delivery
  pipeline's update where there is one, else `git mv`). Never start a second glossary beside one.
- {#ubiquitous-language/shared-term-defined-once} **Shared kernel** (model several contexts share identically):
  `{spec}/shared-kernel/glossary.md`, same format; not a context — no scenarios, no features. A context names a shared
  term where it uses it (an aggregate's `**Identity:**` line names its shared id), never defines it again.
- {#ubiquitous-language/words-in-the-glossary} **A context has its file from the moment it is designed**, code or not:
  its words go there and in no other document — a project description names the contexts and how they relate, never
  their words.
- {#ubiquitous-language/drafts-apart} **Words designed, not yet built:** a word decided before any change used it
  stands at the end of the context's file under `## Words not yet confirmed by a story`, one row each
  (`| Word | In the code | Kind | Meaning |`); the first change that uses it turns its row into an entry. Drafts and
  entries never mix.
- {#ubiquitous-language/one-place-per-word} **Words of a context found in another document** (an older project
  description's table of terms): move them into the context's file — a word the file already names stays as the file
  says it, every other row joins the table of words not yet confirmed — and remove them from that document: moved,
  not copied, one place per word. A word the file defines under another code is shown to the user, never chosen. An accepted ADR is exempt: it is a
  historical record and never edited (`rule:adr/accepted-immutable`); the glossary is the current word, and an ADR that
  defines a term differently is superseded by a new ADR when the difference matters.

## Glossary entry format

```markdown
### Order

**Definition:** Vom Kunden bestätigter Kaufwunsch über eine oder mehrere
Positionen, der zur Auslieferung führt.

**Type:** Aggregate Root

**Identity:** `OrderId` (UUID)

**Synonyms (avoid):** ~~Purchase~~, ~~Booking~~ — diese Begriffe waren in
früheren Iterationen im Umlauf, sind aber abgelöst.

**Related terms:**
- `OrderLine` (Entity inside the aggregate)
- `OrderPlaced` (Domain Event)
- `Customer` (referenced by ID, lives in `customer` context)

**Operations:** aufgeben (`place`), stornieren (`cancel`), als bezahlt markieren (`markPaid`),
ausliefern (`fulfill`)
```

- {#ubiquitous-language/required-fields} Required: `Definition`, `Type`; `Operations` too for every domain term with
  operations a person of the domain names. Optional: `Identity`, `Synonyms (avoid)`, `Related terms`, `Notes`.
- {#ubiquitous-language/type-from-list} `Type` is one of: `Aggregate Root`, `Entity`, `Value Object`, `Domain Event`,
  `Integration Event`, `Domain Service`, `Specification`, `Feature`, `Use Case`, `Concept` (anything else).
- {#ubiquitous-language/heading-with-code-word} Heading: the term as its owners say it, plus the code's word in
  parentheses where it differs — `### Titel (TaskTitle)`; readers and checks find it by either word. Code word alone =
  a glossary of the code.

### What a glossary covers

- **Domain:** aggregates, entities, value objects carrying meaning (each with its operations); domain events and
  the integration events other contexts read.
- **Application:** features and use cases.
- **Feature** = a term, `**Type:** Feature`: behaviour its people name; groups use cases and, with a living spec,
  a folder `<spec>/<context>/<feature>/scenarios.md`. Heading carries the package spelling:
  `### Produktdetails (productdetails)`. Definition says what it groups; `Related terms` its use cases where the
  code mirrors them.
- Test for term and operation alike: would a person of the domain name it? Not entered: constructors and conversions
  (`of`, `fromHash`), getters, purely technical objects.

### Operations are entered like terms

- `Operations` lists commands and queries (*is it available*, *does it match*) a domain person names.
- Domain verb, code word in parentheses where it differs: `anlegen (create)`, `erledigen (complete)`. Where the
  domain word could name more than one operation, add one line saying which.
- {#ubiquitous-language/code-word-asked} The code word is a modelling decision, asked, never chosen while translating:
  *anlegen* = *create* (comes into existence) or *add* (goes into a collection); *löschen* = *delete* (gone) or
  *cancel*/*archive* (kept, with a state). The effect decides which object holds the rules.
- How to ask (event first, Event-Storming grammar) and look up the field's vocabulary per context: read
  `reference/entering-operations.md` before entering an operation.
- {#ubiquitous-language/code-follows-entry} Code names follow the entry: the code word names method, command and
  whatever calls the operation; the event is term + past participle (`OrderPlaced` for `place`).

## Operations

### `/ubiquitous-language add <Term>`

1. Determine the context; unclear → ask.
2. Term already in this context's glossary → refuse: "already defined, did you mean update?".
3. Term in **other** contexts → warn, propose a cross-reference (allowed, but make it conscious).
4. Term in code under another word (user says "Order", code "Purchase") → suggest renaming the code or adding the
   code term as a synonym.
5. For an operation: follow `reference/entering-operations.md` (lookup, then event, then code word, then which
   effect). Enter it on the term it acts on, never as a heading of its own.
6. Write the entry; add cross-references in related entries.

### `/ubiquitous-language check [path]`

Scope: changed files (git diff), or the path. Per source file (`*.java`, `*.cs`): context from the path, read its
`glossary.md`, extract class/method/field identifiers:

- in the glossary → silent pass
- {#ubiquitous-language/no-near-miss-synonym} near-miss synonym (`OrderItem` vs `OrderLine`) → finding
- {#ubiquitous-language/operation-verb-from-glossary} names an operation by a verb the term's `Operations` lack
  (`addEntry` where the glossary says `create`) → finding
- {#ubiquitous-language/no-generic-name} generic technical name (`*Helper`, `*Util`, `*Data`, `*Info`) → finding,
  suggest a domain name. `*Manager` is domain vocabulary when the glossary says so (`PortfolioManager`)
- absent and domain-significant → suggest `add`

Report grouped by file:

- {#ubiquitous-language/no-deprecated-synonym} **must-fix:** identifier is a deprecated synonym (struck-through in
  glossary)
- **should-fix:** near-miss spelling or generic technical name
- **nit:** new domain concept not in glossary yet (propose `add`)

### `/ubiquitous-language rename <Old> <New>`

1. Read the glossary: does `Old` exist?
2. Show plan: affected code files, glossary entries, other contexts referencing `Old`.
3. Mark `Old` superseded (`Synonyms (avoid)` of `New`).
4. On confirmation: search-and-replace, the user reviewing each change — never auto-apply repo-wide.
5. Substantial rename → suggest `/adr new "Rename {Old} to {New} in {Context} context"`.

### `/ubiquitous-language audit`

- Term in 2+ glossaries → list as "polysemous" (fine, or needs an ACL).
- Glossary entry no longer in code → propose cleanup (delete or mark deprecated).
- Domain-significant code identifier in no glossary → propose `add`.

## Anti-patterns flagged

- {#ubiquitous-language/no-technical-suffix-in-domain} `OrderDto`, `OrderEntity`, `OrderHelper`, `OrderManager` inside
  `domain/` (DTOs belong in adapters; entity needs no suffix).
- {#ubiquitous-language/no-implementation-verb} Implementation verbs: `processItem`, `executeAction`, `handleRequest`.
- {#ubiquitous-language/polysemy-explicit} Same term in two contexts, glossaries not referencing each other → suggest
  making the polysemy explicit.
- {#ubiquitous-language/entry-describes-the-term} Entry describing a class ("OrderRepository is a Spring Data
  interface…") instead of the business term.

## Related skills

- `/clean-code` uses the glossary's words; this skill keeps them accurate.
- Same term in two contexts is allowed; the project's architecture rules keep the code apart.
- `/context-map`: shared term + a code-level relationship → nudge toward ACL or Published Language.
- `/adr`: substantial language changes (renaming an aggregate, retiring a concept).

## Project conventions

From the configuration file `AGENTS.md` names (``- configuration: `<file>` ``), or `AGENTS.md` itself:

- glossary location (`spec:`, or a place of its own instead of `{spec}/{context}/glossary.md`)
- format extensions (e.g. mandatory `Examples:` section)
- forbidden suffixes beyond the defaults

## Not in scope

- Writing definitions: suggest, the human ratifies.
- Translating: keep the language's own words (`Bestellung`, `Auftrag`); where code is in another language, the
  code word stands beside the domain word, decided by the domain's owners.
- Entry length: one sentence or a paragraph.
