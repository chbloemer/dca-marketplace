---
id: STAGE-BUILD-1A
part: told
why: reviews kept finding refusal messages shown apart from their field, unreachable for assistive technology
origin: 7e0df983
finding: code/interface
held_by: lesson
since: 2026-12-01
stages:
- build
section: Do
order: 2
---

# STAGE-BUILD-1A

1a. With accessibility under `## Qualities`: a refusal on a page is bound to its field — the message beside it and tied
   to it (`aria-describedby`, `aria-invalid`, or the stack's equivalent), the entered value kept where the product says so.
