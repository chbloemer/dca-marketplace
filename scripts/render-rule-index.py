#!/usr/bin/env python3
"""Write the rule index `rules.md` beside the SKILL.md of every skill of every plugin that declares rule ids
(`{#<skill>/<slug>}`), and remove one beside a skill that declares none.

The index is what a review loads of a rule set: one line per rule id, the skill's `applies_to:` at its top. The text
comes from the one function the delivery pipeline renders a project's rule sets with
(`dca_factory/delivery/adapter/outgoing/files/rule_index.py`), so a shipped index and one the pipeline writes for a
project are the same bytes. `scripts/check-skills.py` refuses an index that is stale or missing. Stdlib only.

Usage:  python3 scripts/render-rule-index.py
"""

from __future__ import annotations

import os
import sys

MARKETPLACE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(MARKETPLACE, "plugins", "dca-factory", "skills", "factory-run", "scripts"))

from dca_factory.delivery.adapter.outgoing.files.rule_index import INDEX_FILE, skill_index  # noqa: E402


def skill_folders(root: str):
    """Every skill folder of every plugin under <root>: (plugin, skill, folder)."""
    plugins = os.path.join(root, "plugins")
    for plugin in sorted(os.listdir(plugins)):
        skills = os.path.join(plugins, plugin, "skills")
        if not os.path.isdir(skills):
            continue
        for skill in sorted(os.listdir(skills)):
            folder = os.path.join(skills, skill)
            if os.path.isfile(os.path.join(folder, "SKILL.md")):
                yield plugin, skill, folder


def main() -> int:
    written = removed = 0
    for plugin, skill, folder in skill_folders(MARKETPLACE):
        path = os.path.join(folder, INDEX_FILE)
        text = skill_index(folder, skill)
        if text is None:
            if os.path.isfile(path):
                os.remove(path)
                removed += 1
            continue
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        written += 1
        print(f"render-rule-index: {plugin}/skills/{skill}/{INDEX_FILE} — {text.count(chr(10))} lines, "
              f"{len(text.encode('utf-8'))} bytes")
    print(f"render-rule-index: {written} index(es) written, {removed} removed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
