---
id: STAGE-TEST-2C
part: told
why: two implementations of one story named the same end-user test differently, each stage inventing a title; a test's comment that repeated its name was a judge's finding story after story
origin: 5c45b766
stages:
- test
section: Do
order: 5
---

# STAGE-TEST-2C

2c. An end-user test's display name is its scenario's `Title:` verbatim, else its key in words (`GATE-TEST-TITLES`).
   A Rust test has no display name: its function's name is the title in words (`shows_version_line`). A comment
   above a test says what its name cannot, or there is none — never the name again in words (`/// Shows version line`).
