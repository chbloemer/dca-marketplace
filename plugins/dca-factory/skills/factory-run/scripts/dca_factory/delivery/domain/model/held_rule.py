"""Which rules of a project's rule sets a check holds (WP-235): the review checks only what no machine checks.

A rule a rule set names for citation is held where checks hold its condition in full — the factory's gate always, a
project's rule suite where the project runs every rule named as its holder. A held rule is left out of the review's
index and a finding citing it is dropped (`held-by-check`): the check is its judge. A rule a check could hold, or one
held by checks this project does not run, stays in the review and is marked checkable, so the review's report or a
lesson can collect it as a candidate. A rule with no row is judgement. The rows are the holders' own tables, read by
the adapter; which holders run is the project's, told here as the set of them."""

from __future__ import annotations

import typing

from ....building_blocks import Value
from .story_words import Detail


class HolderRow(Value):
    """One row of a holder table: the rule, the checks that together hold it in full (none where none does), and how a
    check could hold it."""

    rule: Detail
    holders: typing.Tuple[Detail, ...] = ()
    how: Detail = Detail("")


class Holding(Value):
    """What the checks a project runs hold of its rule sets' rules: each held rule with its holders, and each rule a
    check could hold with how — rules of neither kind are judgement."""

    held: typing.Tuple[HolderRow, ...] = ()
    checkable: typing.Tuple[HolderRow, ...] = ()

    def holders_of(self, rule: Detail) -> typing.Tuple[Detail, ...]:
        """The checks that hold <rule> in this project — none where it is reviewed."""
        return next((row.holders for row in self.held if row.rule == rule), ())

    def how_of(self, rule: Detail) -> Detail:
        """How a check could hold <rule> — "" where it is held or judgement."""
        return next((row.how for row in self.checkable if row.rule == rule), Detail(""))


def holding_of(rows: typing.Sequence[HolderRow], running: typing.AbstractSet[Detail]) -> Holding:
    """The holding of the holder tables' <rows> in a project whose checks run the holders <running>: a rule is held
    where one of its rows names holders and every one of them runs; a rule whose holders do not all run here is
    checkable — switching them on would hold it —, as is one whose row names no holder but how one could."""
    held: typing.Dict[Detail, HolderRow] = {}
    for row in rows:
        if row.holders and all(holder in running for holder in row.holders) and row.rule not in held:
            held[row.rule] = row
    checkable: typing.Dict[Detail, HolderRow] = {}
    for row in rows:
        if row.rule in held or row.rule in checkable:
            continue
        if row.holders:
            idle = ", ".join(holder.value for holder in row.holders if holder not in running)
            how = f"held by {', '.join(h.value for h in row.holders)} — {idle} not run in this project"
            checkable[row.rule] = HolderRow(row.rule, (), Detail(f"{how}; {row.how.value}" if row.how.value else how))
        elif row.how.value:
            checkable[row.rule] = row
    return Holding(tuple(held.values()), tuple(checkable.values()))
