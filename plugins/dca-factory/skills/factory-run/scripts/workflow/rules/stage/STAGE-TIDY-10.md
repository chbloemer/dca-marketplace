---
id: STAGE-TIDY-10
part: told
why: minor findings cleaned after delivery by separate tasks treated the symptom; the context that wrote the code fixes them cheapest
origin: fd193300
held_by: none: the tidy's review rows are read by the judge, not by a check
stages:
- tidy
section: Do
order: 31
---

# STAGE-TIDY-10

10. **The review findings of this change are yours.** Where the review read the built change before you, in a
   process of its own, the gate kept its findings that hold — each anchored, each on a line the story wrote — in
   `.dca-factory/runs/<story>/reviews.md`; read that file, never the report under `reviews/`. List every row of it once
   in `tidy.md` under `## Review findings`, its rule set as the perspective:
   `| Perspective | File:line | Severity | Defect | Status | Reason | Target | Type | Qualifier |` — the class
   cells as the judge writes them, so a finding you fixed still counts for the lessons. Fix what you can without changing behaviour —
   `Status` `fixed-by-tidy`. Leave a row `open`, with the reason, where its fix would change behaviour, need a test the
   test stage wrote changed, or break an architecture rule; a major or blocker stays `open` for the judge. A
   `fixed-by-tidy` row is checked by the judge against the code — one not fixed is a major. No kept finding: write
   `none` under the heading.
