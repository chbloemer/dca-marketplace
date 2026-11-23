---
id: GATE-DESCRIPTION
title: The product and technical descriptions are there
part: check
reports:
- product
- tech
- domain
pass: both parts are there with their headings
fail: a part the profile names is missing, or a heading is empty
note: a part is missing and the profile names none — `/factory-setup` writes it; or the designed domain still holds a `## Glossary`, read by no stage — `factory.sh update` moves it
---

# GATE-DESCRIPTION

**When:** the plan gate runs

**Why:** every stage reads the product and the technical decisions
