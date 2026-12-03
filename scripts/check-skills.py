#!/usr/bin/env python3
"""Every skill folder carries a SKILL.md with a name and a description in its front matter, and
`dca-craft` names no DCA artifact.

Two reasons the front matter is a check and not a convention. A skill whose front matter a tool
cannot read is not a broken skill, it is an *absent* one — the tool lists everything else and says
nothing. And the `name` has to match its directory, because that is the name a project writes into
a stack profile (`carrier.build:`, `review.<perspective>:`) and the one a slash command resolves.

The boundary is a check because the place a skill sits in attracts content: `dca-craft` holds what
works without the method's artifacts, and without the check its general skills drift back towards
rule ids, `dca-*` skills, marker names and the conventions overlay. `--self-test` runs only the
boundary check's own cases.

Every SKILL.md stays under 500 lines and ~5,000 tokens (characters / 4), the published limit for what a model reads
on every call, and warns past 300 lines or ~3,000 tokens. Every SKILL.md stays under 32 KiB, because some tools stop reading a project document there and cut the
rest without saying so: an instruction past that point does not exist for them. Detail moves into files
beside the skill that its SKILL.md names.

A rule a skill names for citation carries `{#<skill>/<slug>}` beside it (skill-writing's `rule-ids`): every such id
is well-formed, names the skill folder it stands in, and is declared once across every plugin's skills — findings,
plans and briefs cite it, and a delivery pipeline resolves a citation against the skills a project installed.

A skill that declares rule ids carries its rule index `rules.md` beside SKILL.md, exactly as generated from it
(`scripts/render-rule-index.py`, with the function the delivery pipeline renders a project's rule sets with): a review
loads the index instead of the skill, so a stale or missing one checks a change against rules the skill no longer says.

A holder table `holders.md` — which check holds which rule of a rule set, beside the holder: the factory's workflow
for its gate checks, the skill that carries a rule suite for the suite's rules — names only what exists: every rule it
cites is declared by a skill, once across the tables; every gate check is a rule of the factory's gate; every rule of a
suite has its set and maturity under `## Holders`, as the rule libraries' `rules.json` say where their checkouts sit
beside this one (else that lookup is skipped, with a note). dca-craft carries none: what holds a craft rule is the
holder's to say.

No factory skill tells a model to write a decision record's `## Answer` or to set a story's state: the verbs
(`factory.sh answer`, `accept`, `reopen`, `confirm-owned`, `backlog release|supersede|prove`) write, commit and land
the event.
"""

import glob
import os
import re
import tempfile
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The general plugin and the folders under it that the boundary check reads; its README may say
# what the plugin pairs with.
BOUNDARY_PLUGIN = "dca-craft"
BOUNDARY_FOLDERS = ("skills", "agents")

# The `dca-` names a general skill may use: the plugin's own name and the marketplace's.
ALLOWED_DCA_NAMES = {"dca-craft", "dca-marketplace"}

# The skill prefix `dca-` says "this skill carries the method" and is this plugin's alone; every other
# plugin's skills carry none. The plugin prefix is the marketplace's mark of origin, not a claim about the
# method — so a plugin may be called `dca-factory` and its skills may not be called `dca-*`.
METHOD_PLUGIN = "dca-core"

# Type names the building blocks and rules give that DDD has no word for — the list used where no
# `dca-java` checkout sits beside this one, and always merged with what that checkout declares.
FIXED_DCA_TYPES = {
    "BaseAggregateRoot", "ContextMapRenderer", "DomainGateway", "IntegrationEventType",
    "ReadInputPort", "TransactionBoundary", "UseCaseException", "WriteInputPort",
}
# Strategic markers that are DDD words as words and DCA's only in annotation or attribute form.
FIXED_DCA_ANNOTATIONS = {"ExternalUpstream", "OpenHostService", "Partnership", "SharedKernel", "Upstream"}

# Public types of `dca-java` that are DDD's or Hexagonal's own vocabulary: never matched as a word.
# `BoundedContext` stays general in every form — other libraries carry the same annotation.
GENERAL_WORDS = {
    "AggregateRoot", "BoundedContext", "DomainEvent", "DomainEventPublisher", "DomainException",
    "DomainService", "Entity", "Factory", "Id", "InputPort", "IntegrationEvent",
    "IntegrationEventPublisher", "OpenHostService", "OutputPort", "Partnership", "Repository",
    "SharedKernel", "Specification", "Store", "Upstream", "UseCase", "Value", "ValueObject",
}

# `dca-java`'s published modules whose public types count; samples and tests do not.
DCA_JAVA_MODULES = ("dca-building-blocks", "dca-archunit", "dca-archunit-spring-modulith", "dca-spring")
PUBLIC_TYPE = re.compile(
    r"^public\s+(?:(?:final|abstract|sealed|non-sealed|static)\s+)*(@interface|interface|class|record|enum)\s+([A-Z]\w*)",
    re.MULTILINE)

FIXED_PATTERNS = (
    (re.compile(r"DCA-[A-Z]{3}-"), "a DCA rule id"),
    (re.compile(r"\bdev\.domaincentric\b"), "the building blocks' Java namespace"),
    (re.compile(r"\bDomainCentric\."), "the building blocks' .NET namespace"),
    (re.compile(r"\.(?:agents|claude)/dca\b"), "the DCA conventions overlay"),
    (re.compile(r"\bDca[A-Z][A-Za-z]+"), "a DCA type"),
)
DCA_NAME = re.compile(r"(?<![\w-])dca-[a-z][a-z0-9]*(?:-[a-z0-9]+)*")


def front_matter(path):
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    if not text.startswith("---"):
        return {}
    block = text.split("---", 2)[1]
    data = {}
    for line in block.splitlines():
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, value = line.split(":", 1)
            data[key.strip()] = value.strip()
    return data


def dca_java_types(root):
    """The public type names of the sibling `dca-java` checkout: (types, annotations), or None."""
    checkout = os.path.join(os.path.dirname(root), "dca-java")
    if not os.path.isdir(checkout):
        return None
    types, annotations = set(), set()
    for module in DCA_JAVA_MODULES:
        sources = os.path.join(checkout, module, "src", "main")
        for folder, _, files in os.walk(sources):
            for name in files:
                if not name.endswith(".java"):
                    continue
                with open(os.path.join(folder, name), encoding="utf-8") as handle:
                    for kind, type_name in PUBLIC_TYPE.findall(handle.read()):
                        (annotations if kind == "@interface" else types).add(type_name)
    return types, annotations


def boundary_patterns(read=None):
    """What the boundary check matches: the fixed patterns, one per DCA-only type name, and the
    strategic markers in annotation (`@Upstream`) or attribute (`[Upstream(`) form."""
    types, annotations = set(FIXED_DCA_TYPES), set(FIXED_DCA_ANNOTATIONS)
    if read:
        types |= read[0] | read[1]
        annotations |= read[1]
    patterns = list(FIXED_PATTERNS)
    for name in sorted(types - GENERAL_WORDS):
        patterns.append((re.compile(r"\bI?" + name + r"\b"), f"the DCA type `{name}`"))
    for name in sorted(annotations - {"BoundedContext"}):
        patterns.append((re.compile(r"(?:@" + name + r"|\[" + name + r"[\](])"), f"the DCA marker `@{name}`"))
    return patterns


def boundary_findings(line, patterns):
    """The DCA artifacts one line names."""
    found = [f"{what} (`{match.group(0)}`)" for pattern, what in patterns for match in pattern.finditer(line)]
    found += [f"the DCA name `{match.group(0)}`" for match in DCA_NAME.finditer(line)
              if match.group(0) not in ALLOWED_DCA_NAMES]
    return found


def check_boundary(root, patterns):
    problems = []
    plugin = os.path.join(root, "plugins", BOUNDARY_PLUGIN)
    for sub in BOUNDARY_FOLDERS:
        for folder, _, files in os.walk(os.path.join(plugin, sub)):
            for name in sorted(files):
                path = os.path.join(folder, name)
                try:
                    with open(path, encoding="utf-8") as handle:
                        lines = handle.read().splitlines()
                except UnicodeDecodeError:
                    continue
                where = os.path.relpath(path, os.path.join(root, "plugins"))
                for number, line in enumerate(lines, 1):
                    for finding in boundary_findings(line, patterns):
                        problems.append(f"{where}:{number}: names {finding}")
    return problems


# Lines from the texts the boundary check was written against, and lines it must leave alone.
SELF_TEST_RED = (
    "  (`DCA-NET-006` — the boundary is `ITransactionBoundary`); an `async` member",
    "- An incoming adapter injecting a domain service (`DCA-HEX-012`) — the use",
    "a rule id in prose form such as DCA-HEX-* is still a rule id",
    "  and the real dependencies disagree, and `ContextMapRenderer` renders",
    "- **`/dca-bootstrap`** — The Subdomain column feeds module selection (\"By",
    "@Upstream(context = \"product\", translation = Upstream.Translation.ANTI_CORRUPTION_LAYER,",
    "[Upstream(\"Product\", Translation.AntiCorruptionLayer, Consumes.Api, Rationale = \"…\")]",
    "`.agents/dca/conventions.md`, `.claude/dca/conventions.md`, `AGENTS.md`, `CLAUDE.md`. Take from it:",
    "   (`skills/dca-knowledge/catalog/`: `guide/elements.md`, `guide/rules.md`,",
    "- **`/dca-discipline`** — When the user wants to bend a DCA rule (e.g.",
    "the project's `DcaLayout` from the architecture test",
    "The markers are the library's (`dev.domaincentric.dca.buildingblocks.…` / `DomainCentric.BuildingBlocks.…`).",
    "A DomainGateway exception needs an explicit rationale.",
    "`dca-archunit.properties`: rule sets switched off there",
)
SELF_TEST_GREEN = (
    "/plugin install dca-craft@dca-marketplace",
    "The general reviewers live in `dca-craft`.",
    "Is the aggregate root the **only entry point** to its children? A marker on an Entity or a Repository",
    "Shared Kernel use should be minimal; an Upstream context publishes, a Partnership coordinates.",
    "an Open Host Service publishes a stable API; `@BoundedContext` is another library's annotation too",
    "- [ ] Implements `AggregateRoot<T, ID>`, a `DomainEvent` record, a `ValueObject`, an `OutputPort`",
    "a `candidate-dca` suffix or `my-dca-thing` is not a dca name; `abcdca-core` neither",
)


def self_test(patterns):
    """The boundary check's own cases; returns the failures."""
    failures = [f"not flagged: {line}" for line in SELF_TEST_RED if not boundary_findings(line, patterns)]
    failures += [f"flagged: {line} -> {boundary_findings(line, patterns)}"
                 for line in SELF_TEST_GREEN if boundary_findings(line, patterns)]
    return failures


# The size past which some tools cut a project document without saying so.
SKILL_LIMIT = 32 * 1024


def check_skill_sizes(root):
    """Every SKILL.md below the root, hidden folders aside: (problems, the largest as (bytes, path))."""
    problems, largest = [], (0, "")
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        if "SKILL.md" not in files:
            continue
        path = os.path.join(folder, "SKILL.md")
        with open(path, "rb") as handle:
            text = handle.read().replace(b"\r\n", b"\n")
        # Measured as a Windows checkout has it: every line ending is two bytes there.
        size = len(text) + text.count(b"\n")
        where = os.path.relpath(path, root)
        largest = max(largest, (size, where))
        if size >= SKILL_LIMIT:
            problems.append(f"{where}: {size} bytes with CRLF line endings, over the {SKILL_LIMIT // 1024} KiB a tool may cut without "
                            f"saying so — move detail into a file beside it that it names")
    return problems, largest


# What a model reads on every call of a skill: the published limit for SKILL.md (Anthropic's skill authoring best
# practices, the Agent Skills specification) — under 500 lines and under ~5,000 tokens. Tokens are estimated as
# characters / 4; past the warning a skill carries detail that belongs in a reference file it names.
LINE_LIMIT, TOKEN_LIMIT = 500, 5000
LINE_WARN, TOKEN_WARN = 300, 3000


def estimated_tokens(text):
    return (len(text) + 3) // 4


def budget_finding(text):
    """('error' | 'warn' | None, what) for one SKILL.md's text against the line and token limits."""
    lines, tokens = len(text.splitlines()), estimated_tokens(text)
    measured = f"{lines} lines, ~{tokens} tokens"
    if lines > LINE_LIMIT or tokens > TOKEN_LIMIT:
        return "error", f"{measured} — over {LINE_LIMIT} lines or ~{TOKEN_LIMIT} tokens; move detail into reference/"
    if lines > LINE_WARN or tokens > TOKEN_WARN:
        return "warn", f"{measured} — past {LINE_WARN} lines or ~{TOKEN_WARN} tokens; cut what the model already knows"
    return None, measured


def check_skill_budgets(root):
    """Every SKILL.md under plugins/ against the line and token limits: (problems, warnings)."""
    problems, warnings = [], []
    plugins = os.path.join(root, "plugins")
    for folder, dirs, files in os.walk(plugins):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        if "SKILL.md" not in files:
            continue
        path = os.path.join(folder, "SKILL.md")
        with open(path, encoding="utf-8") as handle:
            level, what = budget_finding(handle.read())
        where = os.path.relpath(path, plugins)
        if level == "error":
            problems.append(f"{where}: {what}")
        elif level == "warn":
            warnings.append(f"{where}: {what}")
    return problems, warnings


# The budget check's own cases: (text, expected level).
SELF_TEST_BUDGET = (
    ("---\nname: x\n---\n" + "- one line\n" * 20, None),
    ("x\n" * (LINE_WARN + 1), "warn"),
    ("x" * (TOKEN_WARN * 4 + 8), "warn"),
    ("x\n" * (LINE_LIMIT + 1), "error"),
    ("x" * (TOKEN_LIMIT * 4 + 8), "error"),
    ("x" * (TOKEN_LIMIT * 4), "warn"),
)


def budget_self_test():
    return [f"budget: expected {want}, got {budget_finding(text)}"
            for text, want in SELF_TEST_BUDGET if budget_finding(text)[0] != want]


# Paragraphs every delivery stage holds to, said once in what every stage is told — a `STAGE-COMMON-<n>` rule file the
# frame `workflow/every-stage.md` places; a stage's frame that carries one of them again has drifted back to saying it
# four times per shared builder.
WORKFLOW = "plugins/dca-factory/skills/factory-run/scripts/workflow"
STAGE_COMMON_SENTENCES = (
    "Never adopt a knowledge source the profile did not name",
    "A missing carrier never skips the stage",
    "the story's next two-digit number",
    "you pay twice for one answer",
    "never a reason to edit or re-run",
    "Never read the gate's source",
    "that one stage, yourself, no delegation",
    "batch independent reads, searches and writes into one turn",
    "Any other verdict: stop after `judge.md`, no `document.md`",
)


RULE_MARKER = re.compile(r"^\s*<!--\s*rule:\s*(\S+)\s*-->\s*$")


def folded(path):
    with open(path, encoding="utf-8") as handle:
        return " ".join(handle.read().split())      # the paragraphs wrap; a sentence is matched across the break


def check_rule_markers(root):
    """No skill of the factory marks a paragraph `<!-- rule: <id> -->`: a told rule's words stand in its rule file,
    placed by its stage's frame — a copy in a skill drifts from them."""
    problems = []
    skills = os.path.join(root, "plugins", "dca-factory", "skills")
    for top, dirs, files in os.walk(skills):
        dirs[:] = sorted(d for d in dirs if d not in ("scripts", "templates"))
        for name in sorted(f for f in files if f.endswith(".md")):
            path = os.path.join(top, name)
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    marker = RULE_MARKER.match(line)
                    if marker:
                        problems.append(f"dca-factory/skills/{os.path.relpath(path, skills)}: marks "
                                        f"`{marker.group(1)}` — its words stand in its rule file, never in a skill")
    return problems


# A factory skill acts through the verbs (`factory.sh answer`, `accept`, `reopen`, `confirm-owned`,
# `backlog release|supersede|prove`): a verb writes, commits alone and lands the event; a model writing the file gets
# the form wrong and raises none. A sentence that tells the model to write a record's `## Answer` or to set a story's
# state — any but the `draft` a new story is written with — is a problem; one that forbids it, or names who else
# writes it (the gate, the verb), is not.
HAND_WRITE = re.compile(r"\b(?:write|writes|append|appends|set|sets|change|changes|edit|edits)\b[^.;]*?"
                        r"(?:`## Answer`|`answer: [^`]*`|`status:\s*(?:approved|superseded|adopted|delivered)`"
                        r"|`(?:approved|superseded|adopted)`)"
                        r"|`## Answer`[^.;]*?\b(?:write|append)", re.I)
NOT_BY_HAND = re.compile(r"\b(?:never|not|no|don't|nobody|refuses?|the gate|the step|the runner|the verb|verbs?"
                         r"|factory\.sh|factory-cli)\b", re.I)
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z`*(-])")


def hand_writes(text):
    """The sentences of <text> that tell a model to write an answer or a story's state by hand."""
    return [sentence for sentence in SENTENCE.split(" ".join(text.split()))
            if HAND_WRITE.search(sentence) and not NOT_BY_HAND.search(sentence)]


def check_hand_writes(root):
    """No factory skill tells a model to write a record's answer or a story's state itself."""
    problems = []
    skills = os.path.join(root, "plugins", "dca-factory", "skills")
    for top, dirs, files in os.walk(skills):
        dirs[:] = sorted(d for d in dirs if d not in ("scripts", "templates"))
        for name in sorted(f for f in files if f.endswith(".md")):
            path = os.path.join(top, name)
            with open(path, encoding="utf-8") as handle:
                for sentence in hand_writes(handle.read()):
                    problems.append(f"dca-factory/skills/{os.path.relpath(path, skills)}: writes by hand what a verb "
                                    f"writes — `{sentence[:120]}`")
    return problems


# The hand-write check's own cases: (sentence, flagged).
SELF_TEST_HAND = (
    ("Write `answer: accepted` into the record.", True),
    ("Set `status: approved` and `approved_contract:` once they say so.", True),
    ("Present the `## Answer` block you are about to append, then write it.", True),
    ("Change the `status:` line to `status: superseded` in the same edit.", True),
    ("Do not write `## Answer` from a recommendation.", False),
    ("Run `factory.sh accept <story>`, which writes `answer: accepted`.", False),
    ("The gate writes `status: delivered` when it passes.", False),
    ("Write the story with `status: draft` and a first assumption.", False),
)


def hand_self_test():
    return [f"hand-write check {'missed' if flagged else 'flagged'}: {text}"
            for text, flagged in SELF_TEST_HAND if bool(hand_writes(text)) != flagged]


# A rule id a skill declares: `{#<skill>/<slug>}`, both lowercase words joined by `-` — found anywhere in a skill's file,
# as a delivery pipeline finds it. A `{#…}` first on a rule's line (after the list marker, or in a table's first cell)
# outside a code block is meant as one, so one not in that form is a problem; elsewhere `{#…}` is a template language's
# (`{#if}`, `${#fields…}`). One with `<` in it is a placeholder of the form (`{#<skill>/<slug>}`), never a declaration.
RULE_ID_DECLARED = re.compile(r"\{#([a-z0-9]+(?:-[a-z0-9]+)*)/([a-z0-9]+(?:-[a-z0-9]+)*)\}")
RULE_ID_PLACED = re.compile(r"^\s*(?:(?:[-*]|\d+\.)\s+|\|\s*)\{#([^}\s]*)\}")
FENCE = re.compile(r"^\s*(```|~~~)")


def rule_id_findings(text, skill):
    """(declared ids, problems) of one skill file's <text>, the file standing in the skill folder <skill>."""
    declared, problems = [], []
    for match in RULE_ID_DECLARED.finditer(text):
        if match.group(1) != skill:
            problems.append(f"`{match.group(0)}` names the skill `{match.group(1)}` but stands in `{skill}`")
        else:
            declared.append(f"{match.group(1)}/{match.group(2)}")
    fenced = False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
            continue
        placed = RULE_ID_PLACED.match(line)
        if not fenced and placed and "<" not in placed.group(1) and not RULE_ID_DECLARED.fullmatch(f"{{#{placed.group(1)}}}"):
            problems.append(f"`{{#{placed.group(1)}}}` is no rule id — `{{#<skill>/<slug>}}`, lowercase words joined "
                            f"by `-`")
    return declared, problems


def duplicate_rule_ids(declared):
    """The ids of <declared> — (id, where) pairs — declared more than once, each with every place."""
    places = {}
    for rule, where in declared:
        places.setdefault(rule, []).append(where)
    return [f"`{rule}` is declared {len(at)} times — {', '.join(at)}; an id names one rule"
            for rule, at in sorted(places.items()) if len(at) > 1]


# A citation of a rule: `rule:<skill>/<slug>`. Bare in backticks (`<skill>/<slug>`) it reads as a path, and a pipeline
# resolving `rule:` anchors misses it; one naming a skill of the tree that declares no such id points nowhere.
RULE_CITED = re.compile(r"rule:([a-z0-9]+(?:-[a-z0-9]+)*)/([a-z0-9]+(?:-[a-z0-9]+)*)")
RULE_BARE = re.compile(r"`([a-z0-9]+(?:-[a-z0-9]+)*/[a-z0-9]+(?:-[a-z0-9]+)*)`")


def citation_findings(text, declared):
    """Problems of the rule citations in one file's <text>, against the ids the tree <declared> (a set)."""
    skills = {rule.split("/", 1)[0] for rule in declared}
    problems = [f"`{match.group(1)}` cites a rule without `rule:` — write `rule:{match.group(1)}`"
                for match in RULE_BARE.finditer(text) if match.group(1) in declared]
    problems += [f"`{match.group(0)}` names no rule `{match.group(1)}` declares"
                 for match in RULE_CITED.finditer(text)
                 if match.group(1) in skills and f"{match.group(1)}/{match.group(2)}" not in declared]
    return problems


#: The parts of a change a rule set may name under `applies_to:` in its front matter (skill-writing) — a review runs one
#: process per part and loads a rule set only where it applies.
APPLIES_TO_WORDS = ("domain", "application", "adapter", "frontend", "tests")


def check_applies_to(root):
    """Every `applies_to:` line a skill's front matter carries is a one-line list of the words a review knows, each once
    — a misspelt part would silently keep a rule set from every review."""
    problems = []
    for path in sorted(glob.glob(os.path.join(root, "plugins", "*", "skills", "*", "SKILL.md"))):
        where = os.path.relpath(path, os.path.join(root, "plugins"))
        value = front_matter(path).get("applies_to")
        if value is None:
            continue
        if not (value.startswith("[") and value.endswith("]")):
            problems.append(f"{where}: `applies_to:` is a one-line list, `[domain, tests]` — got `{value}`")
            continue
        words = [w.strip() for w in value[1:-1].split(",") if w.strip()]
        for word in words:
            if word not in APPLIES_TO_WORDS:
                problems.append(f"{where}: `applies_to:` names `{word}` — one of {', '.join(APPLIES_TO_WORDS)}")
        if len(set(words)) != len(words):
            problems.append(f"{where}: `applies_to:` names a part twice")
    return problems


#: Where the one function that writes a rule index lives: the delivery pipeline renders a project's rule sets with it, so
#: a shipped index and one the pipeline writes are the same bytes (`scripts/render-rule-index.py` writes them here).
FACTORY_SCRIPTS = os.path.join(ROOT, "plugins", "dca-factory", "skills", "factory-run", "scripts")


def rule_index_module():
    """The pipeline's rule-index module (`INDEX_FILE`, `skill_index`)."""
    if FACTORY_SCRIPTS not in sys.path:
        sys.path.insert(0, FACTORY_SCRIPTS)
    from dca_factory.delivery.adapter.outgoing.files import rule_index
    return rule_index


def unfenced(text):
    """The lines of <text> outside fenced blocks — a declaration in a fence is an example of the form."""
    fenced = False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced:
            yield line


def check_rule_indexes(root):
    """Every skill of every plugin that declares rule ids carries its index beside SKILL.md, as generated from it now —
    a review loads the index, never the skill, so a stale one checks a change against rules that no longer read so —,
    every declared id stands in it (first on a rule's line), and no skill without ids carries one."""
    module = rule_index_module()
    problems = []
    plugins = os.path.join(root, "plugins")
    for plugin in sorted(os.listdir(plugins)):
        skills = os.path.join(plugins, plugin, "skills")
        if not os.path.isdir(skills):
            continue
        for skill in sorted(os.listdir(skills)):
            folder = os.path.join(skills, skill)
            if not os.path.isfile(os.path.join(folder, "SKILL.md")):
                continue
            where = f"{plugin}/skills/{skill}/{module.INDEX_FILE}"
            path = os.path.join(folder, module.INDEX_FILE)
            expected = module.skill_index(folder, skill)
            shipped = None
            if os.path.isfile(path):
                with open(path, encoding="utf-8", newline="") as handle:
                    shipped = handle.read()
            if expected is None:
                if shipped is not None:
                    problems.append(f"{where}: the skill declares no rule id — no index; run "
                                    f"`python3 scripts/render-rule-index.py`")
                continue
            if shipped is None:
                problems.append(f"{where}: missing — the skill declares rule ids; run "
                                f"`python3 scripts/render-rule-index.py`")
            elif shipped != expected:
                problems.append(f"{where}: stale — not as generated from the skill now; run "
                                f"`python3 scripts/render-rule-index.py`, never edit it")
            declared = {f"{m.group(1)}/{m.group(2)}" for _path, text in module.skill_sources(folder)
                        for line in unfenced(text) for m in RULE_ID_DECLARED.finditer(line) if m.group(1) == skill}
            indexed = {line.split(" | ", 1)[0] for line in expected.splitlines() if line.startswith(f"{skill}/")}
            for rule in sorted(declared - indexed):
                problems.append(f"{plugin}/skills/{skill}: `{{#{rule}}}` stands where no rule starts — first on its "
                                f"line, after the list marker or in a table's first cell, or the index misses it")
    return problems


def rule_index_self_test():
    """A stale index and a missing one are refused, a fresh one is not, and one beside a skill without ids is refused."""
    failures = []
    skill = "---\nname: team-rules\napplies_to: [domain]\ndescription: x\n---\n\n- {#team-rules/one-rule} One rule.\n"
    module = rule_index_module()
    with tempfile.TemporaryDirectory() as root:
        folder = os.path.join(root, "plugins", "team", "skills", "team-rules")
        os.makedirs(folder)
        with open(os.path.join(folder, "SKILL.md"), "w", encoding="utf-8") as handle:
            handle.write(skill)
        if not any("missing" in p for p in check_rule_indexes(root)):
            failures.append("rule index: a missing index is not refused")
        with open(os.path.join(folder, module.INDEX_FILE), "w", encoding="utf-8", newline="") as handle:
            handle.write(module.skill_index(folder))
        if check_rule_indexes(root):
            failures.append(f"rule index: a fresh index is refused: {check_rule_indexes(root)}")
        with open(os.path.join(folder, "SKILL.md"), "a", encoding="utf-8") as handle:
            handle.write("- {#team-rules/second-rule} A second rule.\n")
        if not any("stale" in p for p in check_rule_indexes(root)):
            failures.append("rule index: a stale index is not refused")
        with open(os.path.join(folder, "SKILL.md"), "w", encoding="utf-8") as handle:
            handle.write("---\nname: team-rules\ndescription: x\n---\n\nNo rule.\n")
        if not any("no index" in p for p in check_rule_indexes(root)):
            failures.append("rule index: an index beside a skill without ids is not refused")
    return failures


#: A holder table's name and the rule libraries whose `rules.json` give a suite's rules their set and maturity.
HOLDER_TABLE = "holders.md"
RULE_LIBRARIES = ("dca-java", "dca-dotnet")
SUITE_RULE = re.compile(r"\b[A-Z]{2,}(?:-[A-Z]{2,})*-\d{3}\b")


def holder_tables_module():
    """The pipeline's holder-table reader (`read_table`, `table_rows`) — the one reading of the tables."""
    if FACTORY_SCRIPTS not in sys.path:
        sys.path.insert(0, FACTORY_SCRIPTS)
    from dca_factory.delivery.adapter.outgoing.files import holder_tables
    return holder_tables


def library_rules(root):
    """{library: {rule id: (set, maturity)}} of each rule library checked out beside <root>."""
    import json
    found = {}
    for name in RULE_LIBRARIES:
        path = os.path.join(os.path.dirname(root), name, "rules.json")
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as handle:
                found[name] = {r["id"]: (r.get("set", ""), r.get("maturity", "released"))
                               for r in json.load(handle).get("rules", []) if isinstance(r, dict) and r.get("id")}
    return found


def declared_rule_ids(root):
    """Every rule id a skill of a plugin under <root> declares under its own name."""
    declared = set()
    for path in glob.glob(os.path.join(root, "plugins", "*", "skills", "*", "**", "*.md"), recursive=True):
        skill = os.path.relpath(path, os.path.join(root, "plugins")).split(os.sep)[2]
        with open(path, encoding="utf-8") as handle:
            for line in unfenced(handle.read()):
                declared |= {f"{m.group(1)}/{m.group(2)}" for m in RULE_ID_DECLARED.finditer(line) if m.group(1) == skill}
    return declared


def check_holder_tables(root, libraries=None):
    """(problems, notes) of every holder table under <root> — the factory's beside its workflow and each skill's."""
    module = holder_tables_module()
    from dca_factory.sharedkernel.adapter.outgoing.profile.profile_files import PROFILE_KEYS
    libraries = library_rules(root) if libraries is None else libraries
    notes = [] if libraries else [f"no {' or '.join(RULE_LIBRARIES)} checkout beside — a suite's holders are not "
                                  f"looked up in its rules.json"]
    paths = sorted(glob.glob(os.path.join(root, "plugins", "*", "skills", "*", HOLDER_TABLE)))
    paths += [p for p in [os.path.join(root, WORKFLOW, HOLDER_TABLE)] if os.path.isfile(p)]
    declared = declared_rule_ids(root) if paths else set()
    gate = {name[:-3] for name in os.listdir(os.path.join(root, WORKFLOW, "rules", "gate"))
            if name.endswith(".md")} if os.path.isdir(os.path.join(root, WORKFLOW, "rules", "gate")) else set()
    problems, seen = [], {}
    for path in paths:
        where = os.path.relpath(path, root)
        if where.startswith(os.path.join("plugins", BOUNDARY_PLUGIN) + os.sep):
            problems.append(f"{where}: {BOUNDARY_PLUGIN} stands alone — what holds a craft rule is the holder's to say, "
                            f"in a table beside it")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        table = module.read_table(text)
        written = module.table_rows(text, "Rules")
        if len(written) != len(table.rows):
            problems.append(f"{where}: {len(written) - len(table.rows)} row(s) under `## Rules` cite no rule as "
                            f"`rule:<skill>/<slug>`")
        if not table.rows:
            problems.append(f"{where}: no row under `## Rules`")
        if table.runs_with and table.runs_with not in PROFILE_KEYS:
            problems.append(f"{where}: `runs_with: {table.runs_with}` is no key of the stack profile")
        named = set()
        for row in table.rows:
            rule = row.rule.value
            if rule not in declared:
                problems.append(f"{where}: `rule:{rule}` — no skill declares it")
            if rule in seen:
                problems.append(f"{where}: `rule:{rule}` has a row in {seen[rule]} too — one row per rule")
            seen.setdefault(rule, where)
            if not row.holders and not row.how.value:
                problems.append(f"{where}: `rule:{rule}` names neither a holder nor how a check could hold it")
            for holder in (h.value for h in row.holders):
                named.add(holder)
                if table.runs_with and holder not in table.holders:
                    problems.append(f"{where}: {holder} holds `rule:{rule}` but has no row under `## Holders`")
                elif not table.runs_with and holder not in gate:
                    problems.append(f"{where}: {holder} holds `rule:{rule}` but is no check of the gate "
                                    f"({WORKFLOW}/rules/gate)")
        for holder, (rule_set, maturity) in sorted(table.holders.items()):
            if holder not in named:
                problems.append(f"{where}: {holder} under `## Holders` holds no rule")
            if maturity not in ("released", "experimental"):
                problems.append(f"{where}: {holder} has the maturity `{maturity}` — released or experimental")
            for library, rules in sorted(libraries.items()):
                if holder not in rules:
                    problems.append(f"{where}: {holder} is no rule of {library}")
                elif rules[holder] != (rule_set, maturity):
                    problems.append(f"{where}: {holder} is `{rule_set}`, {maturity} here but `{rules[holder][0]}`, "
                                    f"{rules[holder][1]} in {library}")
        known = set().union(*libraries.values()) if libraries else set()
        for rule in sorted(set(SUITE_RULE.findall(text)) - known - gate) if libraries and table.runs_with else ():
            problems.append(f"{where}: {rule} is named but no rule of {', '.join(sorted(libraries))}")
    return problems, notes


#: A table under test: a rule set and its holders, one gate check.
SELF_TEST_HOLDERS = """---
runs_with: architecture
---

## Rules

| rule | held by | how |
|---|---|---|
| `rule:team-rules/one` | DCA-TAC-001 | |
| `rule:team-rules/two` | | a lint |

## Holders

| holder | set | maturity |
|---|---|---|
| DCA-TAC-001 | tactical | released |
"""


def holder_self_test():
    """A table naming what exists passes; an undeclared rule, a holder no library or gate has, a mismatched maturity, a
    rule in two rows and a table in dca-craft are refused."""
    failures = []
    library = {"dca-java": {"DCA-TAC-001": ("tactical", "released")}}
    with tempfile.TemporaryDirectory() as root:
        def write(rel, text):
            os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
            with open(os.path.join(root, rel), "w", encoding="utf-8") as handle:
                handle.write(text)
        write("plugins/team/skills/team-rules/SKILL.md", "- {#team-rules/one} One.\n- {#team-rules/two} Two.\n")
        write(f"{WORKFLOW}/rules/gate/GATE-ONE.md", "---\nid: GATE-ONE\n---\n")
        write("plugins/team/skills/team-suite/holders.md", SELF_TEST_HOLDERS)
        if check_holder_tables(root, library)[0]:
            failures.append(f"holders: a table naming what exists is refused: {check_holder_tables(root, library)[0]}")
        cases = (
            ("an undeclared rule", SELF_TEST_HOLDERS.replace("team-rules/two", "team-rules/three"), library, "declares"),
            ("a holder no library has", SELF_TEST_HOLDERS, {"dca-java": {}}, "no rule of dca-java"),
            ("a mismatched maturity", SELF_TEST_HOLDERS.replace("| released |", "| experimental |"), library, "in dca-java"),
            ("a holder without its set", SELF_TEST_HOLDERS.replace("| DCA-TAC-001 | tactical", "| DCA-TAC-009 | tactical"),
             library, "no row under `## Holders`"),
        )
        for what, text, libraries, said in cases:
            write("plugins/team/skills/team-suite/holders.md", text)
            if not any(said in p for p in check_holder_tables(root, libraries)[0]):
                failures.append(f"holders: {what} is not refused: {check_holder_tables(root, libraries)[0]}")
        write("plugins/team/skills/team-suite/holders.md", SELF_TEST_HOLDERS)
        write(f"{WORKFLOW}/holders.md", "## Rules\n\n| rule | held by | how |\n|---|---|---|\n"
                                        "| `rule:team-rules/one` | GATE-TWO | |\n")
        problems = check_holder_tables(root, library)[0]
        if not any("one row per rule" in p for p in problems) or not any("no check of the gate" in p for p in problems):
            failures.append(f"holders: a rule in two tables or an unknown gate check is not refused: {problems}")
        os.remove(os.path.join(root, WORKFLOW, "holders.md"))
        write(f"plugins/{BOUNDARY_PLUGIN}/skills/craft/holders.md", "## Rules\n")
        if not any("stands alone" in p for p in check_holder_tables(root, library)[0]):
            failures.append("holders: a holder table in dca-craft is not refused")
    return failures


def check_rule_ids(root):
    """Every rule id the skills of every plugin declare: (problems, how many ids)."""
    problems, declared = [], []
    texts = []
    plugins = os.path.join(root, "plugins")
    for plugin in sorted(os.listdir(plugins)):
        skills = os.path.join(plugins, plugin, "skills")
        if not os.path.isdir(skills):
            continue
        for skill in sorted(os.listdir(skills)):
            for folder, dirs, files in os.walk(os.path.join(skills, skill)):
                dirs.sort()
                for name in sorted(f for f in files if f.endswith(".md")):
                    path = os.path.join(folder, name)
                    with open(path, encoding="utf-8") as handle:
                        text = handle.read()
                    where = os.path.relpath(path, plugins)
                    ids, found = rule_id_findings(text, skill)
                    problems += [f"{where}: {problem}" for problem in found]
                    declared += [(rule, where) for rule in ids]
                    texts.append((where, text))
    known = {rule for rule, _where in declared}
    for where, text in texts:
        problems += [f"{where}: {problem}" for problem in citation_findings(text, known)]
    return problems + duplicate_rule_ids(declared), len(declared)


# The rule-id check's own cases: (text, skill folder, ids declared, problems found).
SELF_TEST_RULE_IDS = (
    ("- {#clean-code/decision-once} One decision in one place.", "clean-code", 1, 0),
    ("| {#testing/seen-red} C6 | ... |", "testing", 1, 0),
    ("the form `{#<skill>/<slug>}`, cited as `rule:<skill>/<slug>`; `{#<id>}`", "skill-writing", 0, 0),
    ("- {#clean-code/Decision_Once} x", "clean-code", 0, 1),
    ("- {#decision-once} x", "clean-code", 0, 1),
    ("- {#testing/seen-red} x", "clean-code", 0, 1),
    ("- {#clean-code/a/b} x", "clean-code", 0, 1),
    ("{#if open}<p>{#each}</p>{/if} and `${#fields.hasErrors('x')}`", "frontend", 0, 0),
    ("```\n- {#each}\n```", "frontend", 0, 0),
    ("- {#each}", "frontend", 0, 1),
)


def rule_id_self_test():
    failures = [f"rule ids: {text!r} in {skill} gave {rule_id_findings(text, skill)}"
                for text, skill, count, wrong in SELF_TEST_RULE_IDS
                if (len(rule_id_findings(text, skill)[0]), len(rule_id_findings(text, skill)[1])) != (count, wrong)]
    twice = duplicate_rule_ids([("clean-code/decision-once", "a.md"), ("clean-code/decision-once", "b.md"),
                                ("clean-code/no-encoding", "a.md")])
    if len(twice) != 1 or "a.md, b.md" not in twice[0]:
        failures.append(f"rule ids: a duplicate is not named once with both places: {twice}")
    known = {"testing/seen-red", "clean-code/decision-once"}
    for text, wrong in (("(`rule:testing/seen-red`)", 0), ("(`testing/seen-red`)", 1), ("`rule:testing/gone`", 1),
                        ("`rule:team-conventions/no-null`, `docs/adr`, `rule:<skill>/<slug>`", 0)):
        if len(citation_findings(text, known)) != wrong:
            failures.append(f"rule citations: {text!r} gave {citation_findings(text, known)}")
    failures += two_skills_self_test()
    return failures


def two_skills_self_test():
    """One id declared in two skills — the same skill folder in two plugins, or another skill declaring it under the
    first one's name — is refused by the check over the whole tree."""
    rule = "- {#clean-code/decision-once} One decision in one place.\n"
    with tempfile.TemporaryDirectory() as root:
        for plugin, skill in (("craft", "clean-code"), ("team", "clean-code"), ("craft", "review")):
            folder = os.path.join(root, "plugins", plugin, "skills", skill)
            os.makedirs(folder)
            with open(os.path.join(folder, "SKILL.md"), "w", encoding="utf-8") as handle:
                handle.write(rule)
        problems, _count = check_rule_ids(root)
    twice = [p for p in problems if "declared 2 times" in p]
    foreign = [p for p in problems if "stands in `review`" in p]
    if len(twice) != 1 or len(foreign) != 1:
        return [f"rule ids: an id declared in two skills is not refused: {problems}"]
    return []


def check_every_stage(root):
    """Each sentence every stage holds to stands in one `STAGE-COMMON-<n>` rule file, and no stage's frame repeats it."""
    problems = []
    workflow = os.path.join(root, WORKFLOW)
    common = {path: folded(path) for path in sorted(glob.glob(os.path.join(workflow, "rules", "stage", "STAGE-COMMON-*.md")))}
    if not common:
        return [f"{WORKFLOW}/rules/stage: no STAGE-COMMON rule — what every stage is told is missing"]
    for sentence in STAGE_COMMON_SENTENCES:
        if not any(sentence in text for text in common.values()):
            problems.append(f"{WORKFLOW}/rules/stage: no STAGE-COMMON rule says `{sentence}`")
    for path in sorted(glob.glob(os.path.join(workflow, "stages", "*.md"))):
        frame = folded(path)
        for sentence in STAGE_COMMON_SENTENCES:
            if sentence in frame:
                problems.append(f"{os.path.relpath(path, root)}: repeats `{sentence}` — what every stage is told says it")
    return problems


def main():
    read = dca_java_types(ROOT)
    patterns = boundary_patterns(read)
    failures = self_test(patterns) + self_test(boundary_patterns()) + budget_self_test() + hand_self_test() \
        + rule_id_self_test() + rule_index_self_test() + holder_self_test()
    for failure in failures:
        print(f"check-skills: self-test: {failure}", file=sys.stderr)
    if "--self-test" in sys.argv[1:]:
        print(f"check-skills: self-test {'failed' if failures else 'passed'} "
              f"({len(SELF_TEST_RED)} red and {len(SELF_TEST_GREEN)} green lines, "
              f"with and without the dca-java type list; {len(SELF_TEST_BUDGET)} budget cases, "
              f"{len(SELF_TEST_HAND)} hand-write cases, {len(SELF_TEST_RULE_IDS) + 6} rule-id cases, 4 rule-index cases, 8 holder-table cases)")
        return 1 if failures else 0
    problems, counted = [], 0
    for plugin in sorted(os.listdir(os.path.join(ROOT, "plugins"))):
        skills = os.path.join(ROOT, "plugins", plugin, "skills")
        if not os.path.isdir(skills):
            continue
        for name in sorted(os.listdir(skills)):
            folder = os.path.join(skills, name)
            if not os.path.isdir(folder) or name.startswith("."):
                continue
            path = os.path.join(folder, "SKILL.md")
            where = f"{plugin}/skills/{name}"
            if not os.path.isfile(path):
                problems.append(f"{where}: no SKILL.md")
                continue
            counted += 1
            if name.startswith("dca-") and plugin != METHOD_PLUGIN:
                problems.append(f"{where}: the `dca-` prefix names the method and is {METHOD_PLUGIN}'s alone")
            front = front_matter(path)
            if not front.get("name"):
                problems.append(f"{where}: front matter has no `name`")
            elif front["name"] != name:
                problems.append(f"{where}: front matter says name `{front['name']}`")
            if not front.get("description"):
                problems.append(f"{where}: front matter has no `description`")
    for problem in problems:
        print(f"check-skills: {problem}", file=sys.stderr)
    print(f"check-skills: {counted - len(problems)}/{counted} skills carry a name and a description")
    common = check_every_stage(ROOT)
    for problem in common:
        print(f"check-skills: {problem}", file=sys.stderr)
    print(f"check-skills: what every stage is told says each of its {len(STAGE_COMMON_SENTENCES)} rules once, and no "
          f"stage's frame repeats one" if not common else f"check-skills: {len(common)} every-stage problem(s)")
    problems += common
    markers = check_rule_markers(ROOT)
    for problem in markers:
        print(f"check-skills: {problem}", file=sys.stderr)
    print("check-skills: no skill of the factory marks a told rule's paragraph"
          if not markers else f"check-skills: {len(markers)} rule-marker problem(s)")
    problems += markers
    by_hand = check_hand_writes(ROOT)
    for problem in by_hand:
        print(f"check-skills: {problem}", file=sys.stderr)
    print("check-skills: no factory skill writes a record's answer or a story's state by hand — the verbs do"
          if not by_hand else f"check-skills: {len(by_hand)} hand-write problem(s)")
    problems += by_hand
    applies = check_applies_to(ROOT)
    for problem in applies:
        print(f"check-skills: {problem}", file=sys.stderr)
    print(f"check-skills: every `applies_to:` names parts of a change a review knows ({', '.join(APPLIES_TO_WORDS)})"
          if not applies else f"check-skills: {len(applies)} applies-to problem(s)")
    problems += applies
    rule_ids, declared = check_rule_ids(ROOT)
    for problem in rule_ids:
        print(f"check-skills: {problem}", file=sys.stderr)
    print(f"check-skills: {declared} rule ids, each well-formed, named after its skill and declared once, each "
          f"citation `rule:` and declared"
          if not rule_ids else f"check-skills: {len(rule_ids)} rule-id problem(s)")
    problems += rule_ids
    indexes = check_rule_indexes(ROOT)
    for problem in indexes:
        print(f"check-skills: {problem}", file=sys.stderr)
    print("check-skills: every skill with rule ids carries its rule index as generated from it, and no other skill one"
          if not indexes else f"check-skills: {len(indexes)} rule-index problem(s)")
    problems += indexes
    holders, holder_notes = check_holder_tables(ROOT)
    for note in holder_notes:
        print(f"check-skills: note: {note}", file=sys.stderr)
    for problem in holders:
        print(f"check-skills: {problem}", file=sys.stderr)
    print("check-skills: every holder table names rules a skill declares, once, held by checks that exist"
          if not holders else f"check-skills: {len(holders)} holder-table problem(s)")
    problems += holders
    sizes, (size, where) = check_skill_sizes(ROOT)
    for problem in sizes:
        print(f"check-skills: {problem}", file=sys.stderr)
    print(f"check-skills: every SKILL.md is under {SKILL_LIMIT // 1024} KiB (the largest: {where}, {size} bytes)"
          if not sizes else f"check-skills: {len(sizes)} SKILL.md file(s) over {SKILL_LIMIT // 1024} KiB")
    problems += sizes
    budgets, budget_warnings = check_skill_budgets(ROOT)
    for warning in budget_warnings:
        print(f"check-skills: WARN {warning}", file=sys.stderr)
    for problem in budgets:
        print(f"check-skills: {problem}", file=sys.stderr)
    print(f"check-skills: every SKILL.md is under {LINE_LIMIT} lines and ~{TOKEN_LIMIT} tokens "
          f"({len(budget_warnings)} past {LINE_WARN} lines or ~{TOKEN_WARN} tokens)"
          if not budgets else f"check-skills: {len(budgets)} SKILL.md file(s) over {LINE_LIMIT} lines or ~{TOKEN_LIMIT} tokens")
    problems += budgets
    boundary = check_boundary(ROOT, patterns)
    for problem in boundary:
        print(f"check-skills: {problem}", file=sys.stderr)
    source = "dca-java's public types" if read else "the fixed type list (no dca-java checkout)"
    print(f"check-skills: {BOUNDARY_PLUGIN} names {len(boundary)} DCA artifacts (types from {source})")
    return 1 if problems or boundary or failures else 0


if __name__ == "__main__":
    sys.exit(main())
