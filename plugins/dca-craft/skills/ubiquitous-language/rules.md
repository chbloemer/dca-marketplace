# ubiquitous-language — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: [domain, application]

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

ubiquitous-language/one-glossary-per-context | Glossaries still beside the domain code: move them. Never start a second glossary beside one.
ubiquitous-language/shared-term-defined-once | Shared kernel (model several contexts share identically): `{spec}/shared-kernel/glossary.md`, same format; not a context — no scenarios, no features. A context names a shared term where it uses it, never defines it again.
ubiquitous-language/words-in-the-glossary | A context has its file from the moment it is designed, code or not: its words go there and in no other document — a project description names the contexts and how they relate, never their words.
ubiquitous-language/drafts-apart | Words designed, not yet built: a word decided before any change used it stands at the end of the context's file under `## Words not yet confirmed by a story`, one row each; the first change that uses it turns its row into an entry. Drafts and entries never mix.
ubiquitous-language/one-place-per-word | Words of a context found in another document (an older project description's table of terms): move them into the context's file — a word the file already names stays as the file says it, every other row joins the table of words not yet confirmed — and remove them from that document: moved, not copied, one place per word. A word the file defines under another code is shown to the user, never chosen. An accepted ADR is exempt: it is a historical record and never edited; the glossary is the current word, and an ADR that defines a term differently is superseded by a new ADR when the difference matters.
ubiquitous-language/required-fields | Required: `Definition`, `Type`; `Operations` too for every domain term with operations a person of the domain names. Optional: `Identity`, `Synonyms (avoid)`, `Related terms`, `Notes`.
ubiquitous-language/type-from-list | `Type` is one of: `Aggregate Root`, `Entity`, `Value Object`, `Domain Event`, `Integration Event`, `Domain Service`, `Specification`, `Feature`, `Use Case`, `Concept` (anything else).
ubiquitous-language/heading-with-code-word | Heading: the term as its owners say it, plus the code's word in parentheses where it differs — `### Titel (TaskTitle)`; readers and checks find it by either word. Code word alone = a glossary of the code.
ubiquitous-language/code-word-asked | The code word is a modelling decision, asked, never chosen while translating: *anlegen* = *create* (comes into existence) or *add* (goes into a collection); *löschen* = *delete* (gone) or *cancel*/*archive* (kept, with a state). The effect decides which object holds the rules.
ubiquitous-language/code-follows-entry | Code names follow the entry: the code word names method, command and whatever calls the operation; the event is term + past participle.
ubiquitous-language/no-near-miss-synonym | near-miss synonym → finding
ubiquitous-language/operation-verb-from-glossary | names an operation by a verb the term's `Operations` lack → finding
ubiquitous-language/no-generic-name | generic technical name → finding, suggest a domain name. `*Manager` is domain vocabulary when the glossary says so
ubiquitous-language/no-deprecated-synonym | must-fix: identifier is a deprecated synonym (struck-through in glossary)
ubiquitous-language/no-technical-suffix-in-domain | `OrderDto`, `OrderEntity`, `OrderHelper`, `OrderManager` inside `domain/` (DTOs belong in adapters; entity needs no suffix).
ubiquitous-language/no-implementation-verb | Implementation verbs: `processItem`, `executeAction`, `handleRequest`.
ubiquitous-language/polysemy-explicit | Same term in two contexts, glossaries not referencing each other → suggest making the polysemy explicit.
ubiquitous-language/entry-describes-the-term | Entry describing a class ("OrderRepository is a Spring Data interface…") instead of the business term.
