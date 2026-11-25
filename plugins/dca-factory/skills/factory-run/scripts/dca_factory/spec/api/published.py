"""The published language, translated: a story's criteria and a plan's delta as delivery writes them, entries in and
out — and the model's rules (`Change`) in between."""

from __future__ import annotations

import re
import typing

from ..adapter.outgoing.files.spec_files import (
    CRITERION_HEADING, entry, feature_name, HAPPY, LINE_CRITERION, RULE_HEADING, trim)
from ...sharedkernel.adapter.outgoing.markdown.sections import section_of
from ..domain.model.criterion import Criterion, CriterionKey, FeatureName, Form, Line, Place, RuleText, Selector
from ..domain.model.delta import Delta, Move, Reason, Rename
from ..domain.model.living_spec import Change

#: A criterion in the published language: {key, rule, form, lines, tests} — `feature` where a context adds it.
Entry = typing.Dict[str, typing.Any]
Entries = typing.Sequence[Entry]
#: A delta in the published language, as `read_delta` reads it.
DeltaEntry = typing.Dict[str, typing.Any]
Tests = typing.Mapping[str, typing.Optional[typing.Sequence[str]]]

DELTA_LINE = re.compile(r"^[-*]\s*(adds|changes|removes|holds)\s+`?([a-z0-9][a-z0-9-]*)`?\s*(?::\s*(.*))?$", re.I)
MOVE_LINE = re.compile(r"^[-*]\s*moves\s+`?([a-z0-9][a-z0-9-]*)`?\s*:\s*`?([a-z0-9]+)`?\s*(?:→|->)\s*`?([a-z0-9]+)`?\s*$", re.I)
FEATURE_LINE = re.compile(r"^[-*]\s*adds\s+feature\s+`?([a-z0-9]+)`?\s*$", re.I)
#: A move from one context to another: `- moves <key>: <context>/<feature> → <context>/<feature>`.
CROSS_MOVE_LINE = re.compile(
    r"^[-*]\s*moves\s+`?([a-z0-9][a-z0-9-]*)`?\s*:\s*`?([a-z0-9][a-z0-9-]*)/([a-z0-9]+)`?\s*(?:→|->)\s*"
    r"`?([a-z0-9][a-z0-9-]*)/([a-z0-9]+)`?\s*$", re.I)
#: A feature brought into another context for a criterion moved there: `- adds feature <context>/<name>`.
CROSS_FEATURE_LINE = re.compile(r"^[-*]\s*adds\s+feature\s+`?([a-z0-9][a-z0-9-]*)/([a-z0-9]+)`?\s*$", re.I)
RENAME_LINE = re.compile(r'^[-*]\s*rule\s+"(.+?)"\s*(?:→|->)\s*"(.+?)"\s*$', re.I)


# --- what delivery hands over ----------------------------------------------------------------------------------------
def story_entries(body: str) -> typing.List[Entry]:
    """The criteria of a story's `## Acceptance criteria` as spec entries, the happy-path mark taken out. Read
    leniently — the gate's `criteria_of` checks the shape."""
    found: typing.List[Entry] = []
    rule: typing.Optional[str] = None
    current: typing.Optional[Entry] = None
    collecting = False
    for raw in body.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if stripped.lower().startswith("## acceptance criteria"):
            collecting = True
            continue
        if collecting and line.startswith("## "):
            break
        if not collecting:
            continue
        heading = RULE_HEADING.match(line)
        if heading:
            current, rule = None, heading.group(1)
            continue
        scenario = CRITERION_HEADING.match(line)
        if scenario:
            current = entry(scenario.group(1), rule, "scenario", [f"#### {scenario.group(1)}"])
            found.append(current)
            continue
        criterion = LINE_CRITERION.match(line) if not line.startswith((" ", "\t")) else None
        if criterion:
            current = entry(criterion.group(1), rule, "line", [f"- {criterion.group(1)}: {criterion.group(2)}"])
            found.append(current)
            continue
        if current is not None and stripped:
            current["lines"].append(HAPPY.sub("", line) if current["form"] == "scenario" else line)
    for item in found:
        trim(item["lines"])
    return found


def read_delta(plan_text: str) -> DeltaEntry:
    """The plan's `## Spec delta`: {"adds"|"changes"|"holds": {key}, "removes": {key: reason}, "renames": [(old, new)],
    "moves": {key: (from, to)}, "features": {name}} — a move names the feature a criterion leaves and the one it goes
    to (`context` for none), `adds feature <name>` a feature the story brings into being."""
    adds: typing.Set[str] = set()
    changes: typing.Set[str] = set()
    holds: typing.Set[str] = set()
    removes: typing.Dict[str, str] = {}
    renames: typing.List[typing.Tuple[str, str]] = []
    moves: typing.Dict[str, typing.Tuple[str, str]] = {}
    features: typing.Set[str] = set()
    named = {"adds": adds, "changes": changes, "holds": holds}
    delta: DeltaEntry = {"adds": adds, "changes": changes, "holds": holds, "removes": removes, "renames": renames,
                         "moves": moves, "features": features}
    for raw in section_of(plan_text, "spec delta") or []:
        line = raw.strip()
        moved = MOVE_LINE.match(line)
        if moved:
            moves[moved.group(1)] = (moved.group(2).lower(), moved.group(3).lower())
            continue
        born = FEATURE_LINE.match(line)
        if born:
            features.add(feature_name(born.group(1)))
            continue
        rename = RENAME_LINE.match(line)
        if rename:
            renames.append((rename.group(1).strip(), rename.group(2).strip()))
            continue
        match = DELTA_LINE.match(line)
        if not match:
            continue
        verb, key = match.group(1).lower(), match.group(2)
        if verb == "removes":
            removes[key] = (match.group(3) or "").strip()
        else:
            named[verb].add(key)
    return delta


# --- entries and deltas into the model and back ----------------------------------------------------------------------
def criterion(item: Entry) -> Criterion:
    return Criterion(CriterionKey(item["key"]), RuleText(item["rule"]) if item["rule"] is not None else None,
                     Form(item["form"]), tuple(Line(line) for line in item["lines"]),
                     tuple(Selector(test) for test in item["tests"]), FeatureName(item.get("feature", "")))


def criteria(items: Entries) -> typing.List[Criterion]:
    return [criterion(item) for item in items]


def model_delta(delta: DeltaEntry) -> Delta:
    return Delta(adds=frozenset(CriterionKey(k) for k in delta["adds"]),
                 changes=frozenset(CriterionKey(k) for k in delta["changes"]),
                 holds=frozenset(CriterionKey(k) for k in delta["holds"]),
                 removes={CriterionKey(k): Reason(v) for k, v in delta["removes"].items()},
                 renames=tuple(Rename(RuleText(old), RuleText(new)) for old, new in delta["renames"]),
                 moves={CriterionKey(k): Move(Place(a), Place(b)) for k, (a, b) in delta["moves"].items()},
                 features=frozenset(FeatureName(name) for name in delta["features"]))


def tests_of(tests: Tests) -> typing.Dict[CriterionKey, typing.Tuple[Selector, ...]]:
    return {CriterionKey(key): tuple(Selector(s) for s in selectors or ()) for key, selectors in tests.items()}


def entries_of(merged: typing.Sequence[Criterion], story: Entries, held: Entries) -> typing.List[Entry]:
    """The merged criteria as entries: each the entry it came from — the story's where the story names its key, else
    the spec's — with its rule, lines and tests as merged; whatever else that entry carried stays."""
    from_story = {item["key"]: item for item in story}
    from_spec = {(item.get("feature", ""), item["key"]): item for item in held}
    out: typing.List[Entry] = []
    for item in merged:
        base = from_story.get(item.key.value) or from_spec.get((item.feature.value, item.key.value)) or {}
        out.append(dict(base, rule=item.rule.value if item.rule is not None else None,
                        lines=[line.value for line in item.lines], tests=[test.value for test in item.tests]))
    return out


# --- the rules -------------------------------------------------------------------------------------------------------
def change(story: Entries, delta: typing.Optional[DeltaEntry] = None) -> Change:
    """The story's criteria and the plan's delta as the model's change."""
    return Change(tuple(criteria(story)), model_delta(delta) if delta is not None else Delta())


def derived(story: Entries, spec: Entries) -> typing.Dict[str, str]:
    """{key: "adds" | "holds" | "changes"} — what follows from comparing the story's criteria with the spec."""
    return {key.value: verdict.value for key, verdict in change(story).derived(criteria(spec)).items()}


def delta_problems(story: Entries, spec: Entries, delta: DeltaEntry) -> typing.List[str]:
    """What is wrong with a delta against the story and the spec — each a sentence, empty when it holds."""
    return [p.value for p in change(story, delta).delta_problems(criteria(spec))]


def renamed_rules(story: Entries, spec: Entries, delta: DeltaEntry) -> typing.Dict[str, typing.List[str]]:
    """{old rule: [key]} — the criteria the spec holds under each rule the delta renames, which follow its new text."""
    return {old.value: [key.value for key in keys]
            for old, keys in change(story, delta).renamed_rules(criteria(spec)).items()}


def rule_problems(changed: typing.Sequence[str], story: Entries, spec: Entries,
                  delta: DeltaEntry) -> typing.List[str]:
    """A rule `## Changed expectations` quotes word for word that the story no longer writes and the delta neither
    renames nor takes away (#164). `changed` is the section's lines."""
    return [p.value for p in change(story, delta).rule_problems([Line(line) for line in changed],
                                                                       criteria(spec))]


def place_name(feature: typing.Optional[str]) -> str:
    """A feature as the delta names it: its name, or `context` for what belongs to none."""
    return FeatureName(feature or "").place().value


def placement_problems(story: Entries, held: Entries, delta: DeltaEntry, feature: typing.Any,
                       features: typing.Iterable[str]) -> typing.List[str]:
    """What is wrong with where the story's criteria go (WP-105). `held` is the context's entries with their feature,
    `features` the context's feature folders."""
    return [p.value for p in change(story, delta).placement_problems(
        criteria(held), FeatureName(feature_name(feature)),
        {FeatureName(name) for name in features})]


def placement_lines(story: Entries, held: Entries, feature: typing.Any, features: typing.Iterable[str]) -> typing.List[str]:
    """The delta's lines for where the story's criteria go (WP-105): the feature born, then each criterion that moves —
    as the plan writes them and `placement_problems` holds them."""
    placed = change(story).placement(criteria(held), FeatureName(feature_name(feature)),
                                     {FeatureName(name) for name in features})
    return [f"- adds feature {name.value}" for name in sorted(placed.features, key=lambda f: f.value)] + \
        [f"- moves {key.value}: {move.source.value} → {move.destination.value}" for key, move in placed.moves.items()]


def touches(story: Entries, spec: Entries, delta: DeltaEntry) -> typing.List[str]:
    """The keys whose behaviour the story changes or takes away — what a person's sentence has to back."""
    return [key.value for key in change(story, delta).touches(criteria(spec))]


def merge(spec: Entries, story: Entries, delta: DeltaEntry, tests: Tests) -> typing.List[Entry]:
    """The spec after the story (#136): a removed criterion gone, a renamed rule renamed, the story's criteria of each
    rule together in the story's order. `tests` is {key: [selector]} — the story's mapping."""
    merged = change(story, delta).merge(criteria(spec), tests_of(tests))
    return entries_of(merged, story, spec)


def merge_context(held: Entries, story: Entries, delta: DeltaEntry, tests: Tests,
                  feature: typing.Any) -> typing.Dict[str, typing.List[Entry]]:
    """{feature: [entry]} after the story — every file of the context; a file left without a criterion maps to []."""
    merged = change(story, delta).merge_context(criteria(held), tests_of(tests),
                                                 FeatureName(feature_name(feature)))
    return {name.value: entries_of(items, story, held) for name, items in merged.items()}


def task_delta_problems(plan_text: str, held: Entries, features: typing.Iterable[str]) -> typing.List[str]:
    """What is wrong with a task's `## Spec delta`: every line moves a criterion between the context's features or
    brings in a feature one moves to — any other line is refused, a criterion added, held, changed, removed or reworded
    included. `held` is the context's entries with their feature, `features` the context's feature folders."""
    foreign = [line.strip() for line in section_of(plan_text, "spec delta") or []
               if line.strip() and not line.strip().startswith("<!--")
               and not any(p.match(line.strip()) for p in (MOVE_LINE, FEATURE_LINE, RENAME_LINE, DELTA_LINE,
                                                      CROSS_MOVE_LINE, CROSS_FEATURE_LINE))]
    return [f"`{line}` — a task's delta only moves criteria: `- moves <key>: <from> → <to>`, `- adds feature <name>`, "
            f"or from one context to another `- moves <key>: <context>/<feature> → <context>/<feature>`, "
            f"`- adds feature <context>/<name>`"
            for line in foreign] + \
        [p.value for p in change([], read_delta(plan_text)).regroup_problems(
            criteria(held), {FeatureName(name) for name in features})]


def task_delta_lines(plan_text: str) -> typing.List[str]:
    """The non-empty lines of a plan's `## Spec delta`, comments left out — none where a task regroups nothing."""
    return [line.strip() for line in section_of(plan_text, "spec delta") or []
            if line.strip() and not line.strip().startswith("<!--")]


def regroup_context(held: Entries, delta: DeltaEntry) -> typing.Dict[str, typing.List[Entry]]:
    """{feature: [entry]} after a task's moves — every file of the context, a moved criterion word for word in its new
    file; a file left without a criterion maps to []."""
    merged = change([], delta).regroup(criteria(held))
    return {name.value: entries_of(items, [], held) for name, items in merged.items()}


def selectors_of(entries: Entries) -> typing.Dict[str, typing.Any]:
    return {item["key"]: item["tests"] for item in entries if item["tests"]}


#: The word a context-wide place is shown as.
CONTEXT_WIDE_WORD = "context"

#: Where a criterion stands in the whole spec: (context, feature).
Spot = typing.Tuple[str, str]


def cross_moves(plan_text: str) -> typing.Dict[str, typing.Tuple[Spot, Spot]]:
    """A task's moves from one context to another: {key: ((context, feature), (context, feature))}."""
    moves: typing.Dict[str, typing.Tuple[Spot, Spot]] = {}
    for raw in section_of(plan_text, "spec delta") or []:
        moved = CROSS_MOVE_LINE.match(raw.strip())
        if moved:
            moves[moved.group(1)] = ((moved.group(2).lower(), _feature_of(moved.group(3))),
                                     (moved.group(4).lower(), _feature_of(moved.group(5))))
    return moves


def _feature_of(word: str) -> str:
    """A feature as a cross-context move names it: `context` is the context's own file, ""."""
    return "" if word.lower() == CONTEXT_WIDE_WORD else feature_name(word)


def cross_features(plan_text: str) -> typing.Set[Spot]:
    """The features a task brings into being in a context by `adds feature <context>/<name>`."""
    return {(born.group(1).lower(), feature_name(born.group(2)))
            for born in (CROSS_FEATURE_LINE.match(raw.strip()) for raw in section_of(plan_text, "spec delta") or [])
            if born}


def cross_move_problems(plan_text: str,
                        contexts: typing.Callable[[str], typing.Tuple[Entries, typing.Set[str]]]) -> typing.List[str]:
    """What is wrong with a task's moves from one context to another: each criterion moves from where it stands, word
    for word, into a feature of the other context that is there or that the delta brings in, and no context ends up
    holding one key twice. <contexts> reads a context: (its entries with their feature, its feature folders)."""
    moves, born = cross_moves(plan_text), cross_features(plan_text)
    read: typing.Dict[str, typing.Tuple[Entries, typing.Set[str]]] = {}

    def of(context: str) -> typing.Tuple[Entries, typing.Set[str]]:
        if context not in read:
            read[context] = contexts(context)
        return read[context]

    problems: typing.List[str] = []
    for key, ((src, src_feature), (dst, dst_feature)) in sorted(moves.items()):
        line = (f"`moves {key}: {src}/{src_feature or CONTEXT_WIDE_WORD} → "
                f"{dst}/{dst_feature or CONTEXT_WIDE_WORD}`")
        where = {item["key"]: item.get("feature", "") for item in of(src)[0]}
        if key not in where:
            problems.append(f"{line} — the spec of `{src}` has no `{key}`")
            continue
        if where[key] != src_feature:
            problems.append(f"{line} — it stands under {src}/{where[key] or CONTEXT_WIDE_WORD}")
        if (src, src_feature) == (dst, dst_feature):
            problems.append(f"{line} — it stays where it stands")
        elif dst != src and key in {item["key"] for item in of(dst)[0]}:
            problems.append(f"{line} — `{dst}` holds a `{key}` already")
        if dst_feature and dst_feature not in of(dst)[1] and (dst, dst_feature) not in born:
            problems.append(f"{line} — `{dst}` has no feature `{dst_feature}`: `adds feature {dst}/{dst_feature}`")
    destinations = {to for _from, to in moves.values()}
    for context, name in sorted(born):
        if name in of(context)[1]:
            problems.append(f"`adds feature {context}/{name}` — `{context}` has it already")
        elif (context, name) not in destinations:
            problems.append(f"`adds feature {context}/{name}` — no criterion moves there")
    return problems


def move_across(plan_text: str, contexts: typing.Callable[[str], Entries]) -> typing.Dict[str, typing.Dict[str, typing.List[Entry]]]:
    """{context: {feature: [entry]}} after a task's moves from one context to another — every file of each context the
    moves touch; a moved criterion out of its file and into its destination's, key, rule, lines and tests word for
    word, after the last criterion of its rule where the destination has the rule, else at the end. A file left
    without a criterion maps to []. <contexts> reads a context's entries with their feature."""
    moves = cross_moves(plan_text)
    files: typing.Dict[str, typing.Dict[str, typing.List[Entry]]] = {}
    for context in sorted({spot[0] for pair in moves.values() for spot in pair}):
        by_feature: typing.Dict[str, typing.List[Entry]] = {}
        for item in contexts(context):
            by_feature.setdefault(item.get("feature", ""), []).append(item)
        files[context] = by_feature
    moving: typing.List[typing.Tuple[Entry, Spot]] = []
    for key, ((src, src_feature), to) in sorted(moves.items()):
        kept = files[src].get(src_feature, [])
        moving += [(item, to) for item in kept if item["key"] == key]
        files[src][src_feature] = [item for item in kept if item["key"] != key]
    for item, (dst, dst_feature) in moving:
        target = files[dst].setdefault(dst_feature, [])
        arrived = {k: v for k, v in item.items() if k != "feature"}
        same_rule = [i for i, held in enumerate(target) if held.get("rule") == item.get("rule")]
        target.insert(same_rule[-1] + 1 if same_rule and item.get("rule") else len(target), arrived)
    return {context: {feature: [{k: v for k, v in item.items() if k != "feature"} for item in items]
                      for feature, items in by_feature.items()}
            for context, by_feature in files.items()}
