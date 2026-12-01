---
id: STAGE-FILES-6
part: told
why: a judge that reviewed in its own context confirmed its own findings and kept its own bias
origin: 0879da72
section: Review file — `.dca-factory/runs/<story>/reviews/review.md`
retired: describes a file's form for every reader, not what a stage does — it stays reference text in factory-run/reference/file-contracts.md
---

# STAGE-FILES-6

One file per story, written by the one review process: the `review` skill with the project's rule sets loaded beside
it — the skills with rule ids plan, test, build and tidy carry, so what is checked is what they loaded —, in that skill's
report format — `## Findings` with one block per finding (place,
anchor, severity, defect), or `none`. The runner starts the review once the build gate passed, before tidy (before
the judge where the kind runs no tidy). The gate keeps the findings that hold in `reviews.md`; tidy takes its minor
findings; the judge reads `reviews.md` and converges — confirms each finding in the code or drops it with the reason —
and names under `## Perspectives covered` what came of each pass. The document gate reads the report as `reviews`: a
missing file is a note (the judge ran its passes itself and says so), a file without a findings section is refused.
A repeat round writes a new file; the old one is not kept. `--contract review` prints the shape.
