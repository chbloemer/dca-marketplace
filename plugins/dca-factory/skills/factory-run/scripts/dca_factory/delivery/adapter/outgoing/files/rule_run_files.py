"""What the project's rule suites ran and found, read from the SARIF 2.1.0 file each suite writes after its run
(WP-252) — where the profile's `ruleRuns: <glob> …` finds it.

- a rule's state in the run is `properties.state` of its descriptor in `tool.driver.rules`: `enabled`, `disabled`,
  `experimental-off`, `not-applicable`. Where several files list a rule (a suite per module), it ran only where every
  one of them says `enabled`;
- a finding that fails the run is a result of level `error`; the rules failing a command are read from the files that
  command wrote, never from an earlier run's.

Where the profile names no `ruleRuns:`, or no file is there yet (a suite that has not run once), there is no reading,
and the callers keep the profile's selection lines. A file that does not read as SARIF is no reading either. The
factory knows no rule of a suite: the ids are the suites' own."""

from __future__ import annotations

import glob
import json
import os
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.profile.profile_files import factory_home

#: The profile line that says where the rule suites write their SARIF, one or more globs.
RULE_RUNS = "ruleRuns"
ENABLED = "enabled"


def run_files(root: str, profile: typing.Mapping[str, typing.Any]) -> typing.List[str]:
    """Every SARIF file the profile's `ruleRuns:` globs find below <root>, sorted."""
    globs = str(profile.get(RULE_RUNS, "") or "").split()
    return sorted({path for part in globs for path in glob.glob(os.path.join(root, part), recursive=True)
                   if os.path.isfile(path)})


def _runs(path: str) -> typing.List[typing.Mapping[str, typing.Any]]:
    """The `runs` of a SARIF file; [] where it does not read as one."""
    try:
        log = json.loads(read_text(path))
    except (ValueError, UnicodeDecodeError, OSError):
        return []
    runs = log.get("runs") if isinstance(log, dict) else None
    return [run for run in runs if isinstance(run, dict)] if isinstance(runs, list) else []


def _descriptors(run: typing.Mapping[str, typing.Any]) -> typing.List[typing.Mapping[str, typing.Any]]:
    driver = (run.get("tool") or {}).get("driver") or {}
    rules = driver.get("rules") if isinstance(driver, dict) else None
    return [rule for rule in rules if isinstance(rule, dict) and rule.get("id")] if isinstance(rules, list) else []


def rule_states(cwd: str, profile: typing.Mapping[str, typing.Any]) -> typing.Optional[typing.Dict[str, str]]:
    """{rule id: state in the run} over every SARIF file of the project at <cwd> — else of the main checkout a
    worktree belongs to; None where none is there. A rule several files list is `enabled` only where all say so."""
    for root in dict.fromkeys(r for r in (cwd, factory_home()) if r):
        paths = run_files(root, profile)
        states: typing.Dict[str, str] = {}
        read = False
        for path in paths:
            for run in _runs(path):
                read = True
                for rule in _descriptors(run):
                    rule_id = str(rule["id"]).strip()
                    props = rule.get("properties")
                    state = str((props if isinstance(props, dict) else {}).get("state") or ENABLED).strip().lower()
                    if states.get(rule_id, ENABLED) != ENABLED:
                        continue
                    states[rule_id] = state
        if read:
            return states
    return None


def failing_rules(cwd: str, profile: typing.Mapping[str, typing.Any],
                  since: float) -> typing.Optional[typing.Tuple[str, ...]]:
    """The rules with a result of level `error` in the SARIF files under <cwd> written at or after <since> (epoch
    seconds), each once in the order found; None where the run wrote none — then the files say nothing of it."""
    fresh = [path for path in run_files(cwd, profile) if os.path.getmtime(path) >= since]
    if not fresh:
        return None
    found: typing.Dict[str, None] = {}
    for path in fresh:
        for run in _runs(path):
            results = run.get("results")
            for result in results if isinstance(results, list) else ():
                if isinstance(result, dict) and result.get("level", "warning") == "error" and result.get("ruleId"):
                    found[str(result["ruleId"]).strip()] = None
    return tuple(found)
