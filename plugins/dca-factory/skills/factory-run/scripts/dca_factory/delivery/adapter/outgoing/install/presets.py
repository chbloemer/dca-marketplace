"""Detection: what a build tool looks like, and which commands it gets, is data — one flat `key: value` file per
detection case in `templates/presets/`, applied at setup and compared by `setup --check`. The factory knows no build
tool. A preset is never read at run time — the profile is the only contract there.

One program for every use of the presets, so detection, the first profile, the check and the write cannot disagree
about what was found:

    detect                         the detected keys, one `key<TAB>value` per line; `#governance` when found
    new <template> <profile>       write a first profile from the template and what was detected
    check <profile> [brief]        what detection proposes against the profile; exit 1 on a missing key
    write <profile> [<key>]        add the missing keys; with <key>, take the detected value for that one
"""

from __future__ import annotations

import glob
import os
import re
import sys
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.platform.files import read_utf8, write_utf8
from .....sharedkernel.adapter.outgoing.platform.paths import posix
from .....sharedkernel.adapter.outgoing.profile.profile_files import retired_profile_key
from ....domain.model.stack_profile import CARRIER_KEY
from ..files.skill_rules import SKILL_FOLDERS, folder_rules

Values = typing.Dict[str, str]

#: The roles a method skill fills, and what the role needs: the architecture governance a preset detects
#: (`governance`), a browser surface (`frontend`), a browser runner (`browser`), skills the project writes itself
#: (`skills`), nothing (`-`), or the person's choice alone (`chosen`: `setup --check` proposes the line, setup never
#: writes it). A key may list several skills (`carrier.build: dca-modelling, clean-code`); a skill may
#: carry several stages (clean-code in build and tidy). A line is written only where the skill is installed beside the
#: pipeline — a named carrier that is missing stops a run — and stays commented out otherwise, so resolution by
#: description applies. Of the skills the stages that write the change carry (plan, test, build, tidy), those that
#: declare rule ids (`{#<skill>/<slug>}`, read from their files) are the project's rule sets: no list of them is kept.
#: This table is also where a skill belongs when the profile does not carry it — `setup --check`'s proposal and
#: `factory.sh update`'s dissolving of the retired `rule_sets:` and `reviews:` read it (`carrier_keys_of`). No guard
#: written: the rule suite holds the invariants at the gate, and a skill read on every build costs more than what it
#: adds there; the guard is proposed where installed, and a project that wants one names `carrier.guard:` itself. A first profile names the frontend craft in build whatever
#: detection finds (`Detection.first`): a new project has no page yet to detect.
CARRIERS = (
    ("knowledge", "dca-knowledge", "governance"),
    ("carrier.plan", "dca-modelling", "governance"),
    ("carrier.test", "testing", "-"),
    ("carrier.test", "e2e-testing", "browser"),
    ("carrier.build", "dca-modelling", "governance"),
    ("carrier.build", "review-ddd", "-"),
    ("carrier.build", "review-hexagonal", "-"),
    ("carrier.build", "clean-code", "-"),
    ("carrier.build", "frontend", "frontend"),
    ("carrier.build", "skill-writing", "skills"),
    ("carrier.tidy", "clean-code", "-"),
    ("carrier.guard", "dca-discipline", "chosen"),
    ("carrier.glossary", "ubiquitous-language", "-"),
    ("carrier.domain", "context-map", "-"),
    ("carrier.discover", "product-discovery", "-"),
)
#: Where a skill with rule ids belongs that `CARRIERS` does not place: the stage that writes production code.
DEFAULT_CARRIER = "carrier.build"
#: Skills with rule ids that are no stage's carrier: a person runs them over a project, a context or a diff — never
#: proposed for a carrier line, never placed by the migration.
NO_CARRIER = ("dca-audit", "dca-init", "dca-new", "dca-add", "dca-describe")


def carrier_keys_of(skill: str) -> typing.List[str]:
    """The carrier keys <skill> (a `plugin:` prefix allowed) belongs under — its rows in `CARRIERS`, none for a skill
    in `NO_CARRIER`, else build."""
    name = skill.rsplit(":", 1)[-1]
    if name in NO_CARRIER:
        return []
    return list(dict.fromkeys(key for key, carried, _needs in CARRIERS if carried == name)) or [DEFAULT_CARRIER]


def list_words(value: str) -> typing.List[str]:
    """The skills a carrier value names, as written, once each — a comma list, brackets around it or not."""
    return list(dict.fromkeys(word for word in re.split(r"[,\s\[\]]+", value) if word))


def carried_by(profile: Values) -> typing.Set[str]:
    """Every skill a carrier key of <profile> names, without a `plugin:` prefix."""
    return {word.rsplit(":", 1)[-1] for key, value in profile.items() if CARRIER_KEY.match(key)
            for word in list_words(value)}


#: The order presets apply in; a later kind's value replaces an earlier one's, an empty value takes it back.
KINDS = ("stack", "browser", "format", "governance", "stub", "integration", "unit", "mutation", "double")
#: Folders no detection looks into: build output, dependencies, tool state. Bounded in depth as well, so a detection
#: never walks a whole disk from a mistaken directory.
PRUNED = {".git", ".gradle", ".idea", ".vs", "build", "bin", "obj", "target", "dist", "out",
          "node_modules", ".venv", "venv", "__pycache__", ".agents", ".claude", ".codex", ".opencode", ".dca-factory"}
DEPTH = 4
#: The project description's default places — the gate's defaults, so no key is needed for them.
LOCATIONS = {"product": "product/overview.md", "tech": "product/tech.md", "domain": "product/domain.md"}
#: Which check or stage a profile key switches on — what `--check` says beside a proposed line.
SWITCHES = {
    "required": "the gates refuse a change that breaks one of these — an empty test level counts as green until its first test",
    "knowledge": "every stage cites that catalog instead of recalling",
    "knowledge.read": "a stage reads these catalog nodes once before it writes code",
    "compile": "the test, build and tidy gates compile the tests",
    "test": "single tests and the required suites run with it",
    "e2eTest": "the criteria's end-user tests run with it",
    "filterFlag": "single tests are selected by it",
    "filterFormat": "single tests are selected by it",
    "architecture": "the build, tidy and document gates run it",
    "lint": "the build and tidy gates run it beside the architecture suite",
    "format": "the build and tidy gates run it",
    "formatFix": "the gates of the test, build and tidy stages run it before their checks",
    "browser": "the plan takes browser tests for a page",
    "guarded": "a stage changes these only where its plan announces it; the acceptance shows the diff",
    "experimentalRules": "the plan skeleton names the bare types the rule suite refuses, and the plan gate holds them",
    "ruleSets": "a rule a check of the suite holds is left out of the review where the selection runs it",
    "rulesOff": "a rule a check of the suite holds is left out of the review where the selection runs it",
    "ruleRuns": "what the suite's last run ran and failed is read from its SARIF, before the selection lines",
    "mutation": "after the judge, the story's tests are measured by the mutants they kill — informational",
    "testDouble": "the test gate refuses a test that doubles what its plan says produces the scenario's observation",
}
#: What decides whether a gate is green, beside the profile itself — proposed as `guarded:`. The commit hook's
#: folders; the architecture suite's rule-selection files — by name, or a project file that carries the suite's
#: section —; and the test classes that run the suite, by what each language's base or entry looks like.
HOOK_FOLDERS = (".githooks", ".husky")
RULE_SELECTION = "**/dca-archunit.properties"
RULE_SECTIONS = (("pyproject.toml", re.compile(r"^\[tool\.dca\]", re.M)),)
SUITE_SOURCES = (".java", ".kt", ".cs", ".py", ".rs")
SUITE_ENTRY = re.compile(r"\bextends\s+DcaArchitectureTest\b|:\s*DcaArchitectureTest\b|\barchitecture_tests\(|"
                         r"\bdca_tests!\s*\(")
#: How deep the walk for the suite's test classes goes — a Java package path is deeper than a preset looks.
SUITE_DEPTH = 12
#: Files that make a browser surface: templates, stylesheets, component files.
SURFACE = ("**/*.css **/*.scss **/*.sass **/*.less **/*.html **/*.pug **/*.jade **/*.cshtml **/*.razor **/*.jsx "
           "**/*.tsx **/*.vue **/*.svelte **/*.erb **/*.twig **/*.hbs **/*.njk **/*.jinja **/*.j2")
#: The files of a skill the project writes itself — outside the tools' skill folders, which the walk leaves out.
SKILL_SOURCES = "**/SKILL.md"


class PresetError(Exception):
    """A preset the detection cannot read, or a request it cannot answer — said in one line, exit 1."""


def conventions_file() -> str:
    """The method's configuration: `dca.profile.yaml` at the root; the conventions file of an older install until
    `factory.sh update` or `dca-init` moves it there."""
    for candidate in ("dca.profile.yaml", ".agents/dca/conventions.md", ".claude/dca/conventions.md"):
        if os.path.isfile(candidate):
            return candidate
    return ""


class Detection:
    """One detection over the project in the working directory, with the presets in <directory>."""

    def __init__(self, directory: str, python: str, conventions: str, skills: typing.Iterable[str],
                 rule_skills: typing.Iterable[str] = ()) -> None:
        self.directory = directory
        #: A project uv manages runs its own interpreter, with its own dependencies: the project's tools (pytest, the
        #: rule suite, the type checker) are installed there, not beside the pipeline's Python.
        self.python = "uv run python" if os.path.isfile("uv.lock") else python
        self.conventions = conventions
        self.skills = set(skills)
        #: Those of <skills> that declare rule ids — a rule set wherever a stage that writes the change carries it.
        self.rule_skills = set(rule_skills)
        #: Whether this detection writes a first profile — a new project's, which names the frontend craft in build
        #: before it has a page to detect.
        self.first = False
        self.tree: typing.Optional[typing.List[str]] = None

    def files(self) -> typing.List[str]:
        found: typing.List[str] = []
        for root, dirs, names in os.walk("."):
            depth = 0 if root == "." else posix(root).count("/")
            dirs[:] = sorted(d for d in dirs if d not in PRUNED and depth < DEPTH)
            rel = "" if root == "." else posix(root[2:]) + "/"
            found += [rel + name for name in sorted(names)]
        return found

    def matches(self, globs: str) -> typing.List[str]:
        if self.tree is None:
            self.tree = self.files()
        patterns = [glob_re(g) for g in globs.split()]
        return [f for f in self.tree if any(p.match(f) for p in patterns)]

    def holds(self, key: str, value: str) -> typing.List[str]:
        """The files one detection line matched — empty when it does not hold."""
        if key == "detect.exists":
            return self.matches(value)
        if key == "detect.contains":
            globs, _, pattern = value.partition(" :: ")
            wanted = re.compile(pattern, re.M)
            hits = []
            for path in self.matches(globs):
                try:
                    if os.path.getsize(path) < 2_000_000 and wanted.search(read(path, "ignore")):
                        hits.append(path)
                except OSError:
                    pass
            return hits
        raise PresetError(f"factory: unknown detection `{key}` — a preset has detect.exists and detect.contains only")

    def guarded(self) -> str:
        """What decides whether a gate is green, found in this project: the commit hook's folder, the rule-selection
        files and the test classes that run the architecture suite — as globs from the root, the hook's folder
        whole. Empty where the project has none of them: the profile itself is guarded without a key."""
        found = [f"{folder}/**" for folder in HOOK_FOLDERS if os.path.isdir(folder)]
        found += self.matches(RULE_SELECTION)
        for name, section in RULE_SECTIONS:
            if os.path.isfile(name) and section.search(read(name, "ignore")):
                found.append(name)
        for root, dirs, names in os.walk("."):
            depth = 0 if root == "." else posix(root).count("/")
            dirs[:] = sorted(d for d in dirs if d not in PRUNED and depth < SUITE_DEPTH)
            rel = "" if root == "." else posix(root[2:]) + "/"
            for name in sorted(names):
                if not name.endswith(SUITE_SOURCES):
                    continue
                try:
                    if os.path.getsize(os.path.join(root, name)) < 500_000 \
                            and SUITE_ENTRY.search(read(os.path.join(root, name), "ignore")):
                        found.append(rel + name)
                except OSError:
                    pass
        return " ".join(dict.fromkeys(found))

    @staticmethod
    def installed_rule_skills() -> typing.List[str]:
        """Every skill in the project's skill folders — every tool's — that declares rule ids (`{#<skill>/<slug>}`):
        published or the project's own alike, in the order of the folders, once each."""
        return list(dict.fromkeys(name for folder in SKILL_FOLDERS for name in folder_rules(folder)))

    def frontend_default(self, values: Values) -> bool:
        """Whether the frontend craft is the project's: it has a browser surface — a browser runner or the files of a
        page. The craft follows the method the technical description chose, so a project with rules of its own gets
        it too."""
        return values.get("browser", "none") not in ("", "none") or bool(self.matches(SURFACE))

    def detect(self) -> typing.Tuple[Values, typing.List[str], bool]:
        presets = []
        names = sorted(os.listdir(self.directory)) if os.path.isdir(self.directory) else []
        for name in names:
            if name.endswith(".preset"):
                entries = read_preset(os.path.join(self.directory, name))
                fields = dict(entries)
                if fields.get("kind") not in KINDS:
                    raise PresetError(f"factory: {name} has no `kind:` of {', '.join(KINDS)}")
                presets.append((KINDS.index(fields["kind"]), int(fields.get("order", 50)), name[:-7], entries))
        presets.sort()
        values: Values = {}
        applied: typing.List[str] = []
        governance = False
        stack: typing.Optional[str] = None
        derived: Values = {}
        for kind, _order, name, entries in presets:
            if kind == 0 and stack is not None:
                continue                                   # the first stack that holds wins
            match: typing.Optional[str] = None
            held = True
            for key, value in entries:
                if key.startswith("detect."):
                    hit = self.holds(key, value)
                    if not hit:
                        held = False
                        break
                    match = hit[0]
            if not held:
                continue
            applied.append(name)
            if kind == 0:
                stack = name
            if kind == 3:
                governance = True
            for key, value in entries:
                if key in ("kind", "order") or key.startswith("detect."):
                    continue
                if key.startswith("conventions."):
                    derived[key[len("conventions."):]] = value
                    continue
                values[key] = value.replace("{match_dir}", os.path.dirname(match or "") or ".") \
                    .replace("{match}", match or "").replace("{python}", self.python)
        values = {key: value for key, value in values.items() if value}
        # A command the method's configuration states wins over the preset's, so the profile is not a second truth:
        # the first value there (or backticked command, in an older conventions file) the preset's pattern matches.
        conventions = self.conventions
        if conventions and os.path.isfile(conventions) and derived:
            text = read(conventions)
            stated = re.findall(r"`([^`\n]+)`", text) + [line.split(":", 1)[1].strip().strip("`")
                                                         for line in text.splitlines()
                                                         if ":" in line and not line.lstrip().startswith("#")]
            for key, pattern in derived.items():
                said = next((s for s in stated if re.search(pattern, s, re.I)), "")
                if said:
                    values[key] = said
        # What depends on the installed method skills: a carrier line only for a skill that is there; a key lists
        # every skill selected for it. The rule sets follow from these lines — no list of them is written.
        needed = {"-": True, "governance": governance, "frontend": self.first or self.frontend_default(values),
                  "browser": values.get("browser", "none") not in ("", "none"),
                  "skills": bool(self.matches(SKILL_SOURCES))}
        for key, skill, needs in CARRIERS:
            if skill in self.skills and needed.get(needs, False):
                values[key] = ", ".join(list_words(values.get(key, "")) + [skill])
        # What a stage reads once before it writes code, from the method's conventions file (its API node) — the file
        # is the source, the profile the factory's view of it; the runner reads only the profile.
        if values.get("knowledge") and conventions and os.path.isfile(conventions):
            found = re.search(r"^building_blocks_api:[^`\n]*`([^`\n]+)`", read(conventions), re.M)
            if found:
                values["knowledge.read"] = found.group(1)
        guarded = self.guarded()
        if guarded:
            values["guarded"] = guarded
        # What the method's configuration already gives — the architecture command — is not proposed for the
        # factory's profile: it reads it from there, and a copy would be a second truth.
        if os.path.isfile("dca.profile.yaml"):
            method = {line.split(":", 1)[0].strip(): line.split(":", 1)[1].strip().strip("`")
                      for line in read("dca.profile.yaml").splitlines(True)
                      if ":" in line and not line.lstrip().startswith("#")}
            if method.get("verify_command") and values.get("architecture", "").strip() == method["verify_command"]:
                values.pop("architecture")
        return values, applied, governance


def read(path: str, errors: str = "strict") -> str:
    return read_utf8(path, errors=errors)


def glob_re(pattern: str) -> typing.Pattern[str]:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


def read_preset(path: str) -> typing.List[typing.Tuple[str, str]]:
    entries = []
    for raw in read(path).splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and ":" in line:
            key, value = line.split(":", 1)
            entries.append((key.strip(), value.strip()))
    return entries


def norm(value: str) -> str:
    return value.strip().strip('"').strip("'").strip()


def active(path: str) -> Values:
    keys: Values = {}
    for raw in read(path).splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and ":" in line:
            key, value = line.split(":", 1)
            keys.setdefault(key.strip(), value.strip())
    return keys


def proposals(values: Values, profile: Values) -> typing.Tuple[typing.List[typing.Tuple[str, str]],
                                                               typing.List[typing.Tuple[str, str, str]]]:
    """(missing, differing): what detection finds that the profile lacks, and where it says otherwise. A key that
    qualifies another (`covers.test` for `test`) is proposed only while the qualified key holds the detected value —
    it describes that command, not the person's."""
    missing, differing = [], []
    for key, value in values.items():
        if key.startswith("covers."):
            base = key[len("covers."):]
            if base in profile and norm(profile[base]) != norm(values.get(base, "")):
                continue
        if key not in profile:
            missing.append((key, value))
        elif norm(profile[key]) != norm(value):
            differing.append((key, profile[key], value))
    return missing, differing


def switch(key: str) -> str:
    if key.startswith("test."):
        key = "test"
    if key.startswith("covers."):
        return f"says which tests `{key[len('covers.'):]}:` runs"
    if key.startswith("refusedTypes."):
        return f"the plan skeleton names the bare type `{key[len('refusedTypes.'):]}` refuses, and the plan gate holds it"
    if key.startswith("carrier."):
        return f"the {key[len('carrier.'):]} role is carried by that skill"
    if key in LOCATIONS:
        return "the stages read it there"
    return SWITCHES.get(key, "")


def run(detection: Detection, mode: str, rest: typing.Sequence[str]) -> int:
    """One use of the presets (the module's modes); its exit. What it cannot do is said on stderr, exit 1."""
    try:
        return modes(detection, mode, list(rest))
    except PresetError as failed:
        sys.stdout.flush()
        print(str(failed), file=sys.stderr, flush=True)
        return 1


def required_of(values: Values) -> str:
    """What a project's gates require from the start, from what detection found: the build, every test level, the
    architecture suite, the linters and the format check. A browser suite stays out — it may need a system someone starts; `setup
    --check` proposes it where the suite starts the application itself. A level with no test yet does not make the
    gates red (the suite run tells an empty level from a broken one), so nothing is left out for a new project and
    written back after its first story."""
    browser = values.get("browser", "none") not in ("", "none")
    keys = [k for k in ("compile", "test") if values.get(k)]
    keys += sorted(k for k in values if k.startswith("test.") and values[k])
    if values.get("e2eTest") and not browser and values["e2eTest"] not in (values.get("test"),):
        keys.append("e2eTest")
    keys += [k for k in ("architecture", "lint", "format") if values.get(k)]
    return " ".join(keys)


def modes(detection: Detection, mode: str, rest: typing.List[str]) -> int:
    detection.first = mode == "new"
    values, applied, governance = detection.detect()
    if applied and values.get("test"):
        required = required_of(values)
        if required:
            values["required"] = required
    if mode == "detect":
        for key, value in values.items():
            print(f"{key}\t{value}")
        print("#applied\t" + " ".join(applied))
        if governance:
            print("#governance\tfound")
        return 0
    if mode == "new":
        return new_profile(values, applied, rest[0], rest[1])
    if mode == "check":
        return check_profile(values, applied, rest, detection)
    if mode == "write":
        return write_profile(values, rest[0], rest[1] if len(rest) > 1 else "")
    raise PresetError(f"factory: unknown presets mode {mode}")


def new_profile(values: Values, applied: typing.List[str], template: str, target: str) -> int:
    out = []
    for line in read(template).splitlines():
        key = line.split(":", 1)[0].strip()
        if "{{" in line:
            # An undetected command is left out, not left as a placeholder: the gate skips and names what the profile
            # does not declare, but it would try to run a placeholder.
            if values.get(key):
                out.append(f"{key}: {values[key]}")
            continue
        out.append(line)
    written = {l.split(":", 1)[0].strip() for l in out if l and not l.startswith("#") and ":" in l}
    for key, value in values.items():
        if key in written:
            continue
        # a commented line of the template is the key's place; otherwise it goes at the end
        slot = next((i for i, line in enumerate(out) if re.match(rf"#\s*{re.escape(key)}\s*:", line)), None)
        if slot is None:
            out.append(f"{key}: {value}")
        else:
            out[slot] = f"{key}: {value}"
    write_utf8(target, "\n".join(out) + "\n")
    print(f"factory: wrote {target} from {', '.join(applied) or 'no preset (nothing detected)'} — check the")
    print("factory:   commands, then add knowledge: and carrier.<role>: where the project has them")
    return 0


def uncarried_rule_skills(profile: Values, values: Values, installed: typing.Sequence[str],
                          rule_skills: typing.Collection[str]) -> typing.List[str]:
    """The skills with rule ids no carrier key of <profile> names: those detection selects for this project (<values>'
    carrier keys), then every other one installed in the project's skill folders (<installed>) — once each, in that
    order. One a key the profile lacks altogether would carry is left to that key: `setup --write` adds it. A skill in
    `NO_CARRIER` is never one."""
    have = carried_by(profile)
    adding = {word.rsplit(":", 1)[-1] for key, value in values.items() if CARRIER_KEY.match(key) and key not in profile
              for word in list_words(value)}
    selected = [word.rsplit(":", 1)[-1] for key, value in values.items() if CARRIER_KEY.match(key)
                for word in list_words(value)]
    candidates = [name for name in selected if name in rule_skills or name in installed] + list(installed)
    return [name for name in dict.fromkeys(candidates)
            if name not in have and name not in adding and name not in NO_CARRIER]


def carrier_proposals(profile: Values, skills: typing.Sequence[str]) -> typing.List[str]:
    """The carrier lines that carry <skills> where each belongs (`carrier_keys_of`), the profile's skills under the key
    kept first — one line per key, in the order the keys first come up."""
    lines: typing.Dict[str, typing.List[str]] = {}
    for skill in skills:
        for key in carrier_keys_of(skill):
            lines.setdefault(key, list_words(profile.get(key, ""))).append(skill)
    return [f"{key}: {', '.join(words)}" for key, words in lines.items()]


def said_uncarried(uncarried: typing.Sequence[str], optional: typing.Collection[str]) -> str:
    """<uncarried> as one sentence's subject and verb: each one setup would not select for this project marked so."""
    listed = ", ".join(f"`{name}`" + (" (not selected for this project)" if name in optional else "")
                       for name in uncarried)
    return listed + (" declares rule ids and no stage carries it" if len(uncarried) == 1
                     else " declare rule ids and no stage carries them")


#: The switch that makes the JUnit Platform write Open Test Reporting events — the one test report that keeps a test's
#: method beside its display name; JUnit XML keeps the display name alone.
OPEN_TEST_REPORTING = "junit.platform.reporting.open.xml.enabled"
#: Where a JVM build would set it.
JVM_BUILD_FILES = ("**/build.gradle", "**/build.gradle.kts", "**/pom.xml", "**/gradle.properties",
                   "**/junit-platform.properties", "**/gradle/**/*.gradle")


def lacks_open_test_reporting(root: str, applied: typing.Sequence[str]) -> bool:
    """A Gradle or Maven project whose build files nowhere switch Open Test Reporting on."""
    if not any(name.startswith(("gradle", "maven")) for name in applied):
        return False
    files = {path for pattern in JVM_BUILD_FILES for path in glob.glob(os.path.join(root, pattern), recursive=True)
             if os.path.isfile(path) and "/build/" not in posix(path)}
    return not any(OPEN_TEST_REPORTING in read_text(path) for path in files)


def check_profile(values: Values, applied: typing.List[str], rest: typing.List[str],
                  detection: typing.Optional[Detection] = None) -> int:
    profile = active(rest[0])
    missing, differing = proposals(values, profile)
    # A carrier key lists skills, and the list is the person's: it differs only where it leaves out a skill that no
    # other carrier key names either and that declares no rule ids — a skill with rule ids nobody carries is proposed
    # below, as the line to paste, and never written.
    rule_skills = set(detection.rule_skills) | set(detection.installed_rule_skills()) if detection else set()
    carried = carried_by(profile)
    differing = [entry for entry in differing if not CARRIER_KEY.match(entry[0])
                 or any(word.rsplit(":", 1)[-1] not in carried and word.rsplit(":", 1)[-1] not in rule_skills
                        for word in list_words(entry[2]))]
    installed = detection.installed_rule_skills() if detection else []
    uncarried = uncarried_rule_skills(profile, values, installed, rule_skills)
    selected = {word.rsplit(":", 1)[-1] for key, value in values.items() if CARRIER_KEY.match(key)
                for word in list_words(value)}
    optional = [name for name in uncarried if name not in selected]
    carrying = carrier_proposals(profile, uncarried)
    # Every scenario but a story's happy path runs at the integration level (contract 9), so a profile without one
    # stops the first plan. Nothing detects a decision, so it is named until it is taken.
    no_level = not any(k.startswith("test.") for k in list(profile) + list(values)) and "integration" not in profile \
        and "integration" not in values
    # A browser suite outside `required:` never runs whole at a gate: each story runs its own tests, so a test that
    # depends on another's data or on the order passes every gate and fails the first full run.
    browser = str(profile.get("e2eTest", "")).strip()
    required = profile.get("required", "").split()
    browser_out = bool(browser) and browser != "none" and bool(required) and "e2eTest" not in required
    # A key an earlier contract read is named until the line goes: the gate would read past it without a word.
    retired = [(key, why) for key in sorted(profile) if (why := retired_profile_key(key)) is not None]
    # A display-named test is found in a JUnit XML report by its display name alone; the event report keeps both.
    no_events = lacks_open_test_reporting(os.getcwd(), applied)
    if rest[1:] == ["brief"]:
        for key, why in retired:
            print(f"factory: profile — `{key}:` is read no more: {why}")
        if missing:
            print(f"factory: profile — detection finds {', '.join(k for k, _ in missing)} the profile does not declare "
                  "(factory.sh setup --check)")
        if no_level:
            print("factory: profile — no integration level (`test.<name>:`, or `integration: none`); the first "
                  "story's plan stops on it (/factory-setup)")
        if browser_out:
            print("factory: profile — the browser suite (e2eTest) is not in `required:`, so no gate runs it whole "
                  "(factory.sh setup --check)")
        if no_events:
            print("factory: profile — the JVM tests write no Open Test Reporting events, so a display-named test "
                  "is found by its display name alone (factory.sh setup --check)")
        if uncarried:
            print(f"factory: profile — {said_uncarried(uncarried, optional)} — add "
                  f"{' and '.join(f'`{line}`' for line in carrying)}? (factory.sh setup --check)")
        return 0
    # The same view as the status: a table, marks, and what to do in an agent and in a shell.
    colour = sys.stdout.isatty() and not os.environ.get("NO_COLOR")

    def paint(text: str, code: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if colour else text

    title = f"Profile — {os.path.basename(os.getcwd())}"
    print("\n" + paint(title, "1") + "\n" + "═" * len(title) + "\n")
    print(f"  detected   {', '.join(applied) or 'nothing a preset knows'}\n")

    def label(text: str) -> str:
        return paint(text.ljust(12), "2")

    for key, value in missing:
        print("    " + paint(f"? {key}", "33") + "   missing" + (f" — {switch(key)}" if switch(key) else ""))
        print(f"        {label('detected')}   {norm(value)}\n")
    for key, have, value in differing:
        print("    " + paint(f"· {key}", "2") + "   differs — kept: the profile's value is a person's decision")
        print(f"        {label('the profile')}   {norm(have)}")
        print(f"        {label('detected')}   {norm(value)}")
        print(f"        {label('to take it')}   bash .agents/factory/factory.sh setup --write --replace {key}\n")
    if no_level:
        print("    " + paint("? integration level", "33") + "   none — every scenario but a story's happy path runs there")
        print(f"        {label('set one up')}   the method's integration-test capability (in a DCA project "
              f"`dca-add integration-tests`), then setup --write")
        print(f"        {label('or decide')}   `integration: none` in the profile — the scenarios then take the next "
              "level the project has\n")
    if no_events:
        print("    " + paint("? test events", "33") + "   the JUnit Platform writes no Open Test Reporting events")
        print(f"        {label('why')}   JUnit XML names a display-named test by its display name alone, so a test "
              "the plan names by its method is not found")
        print(f"        {label('to add it')}   `testRuntimeOnly(\"org.junit.platform:junit-platform-reporting\")` and "
              f"`systemProperty(\"{OPEN_TEST_REPORTING}\", \"true\")` on the test tasks")
        print(f"        {label('')}   (Maven: the dependency and the property in the Surefire/Failsafe "
              "configuration)\n")
    if browser_out:
        print("    " + paint("? e2eTest in required", "33") + "   the browser suite runs only story by story — no gate "
              "runs it whole")
        print(f"        {label('why')}   a test that depends on another's data or on the order passes every gate and "
              "fails the first full run")
        print(f"        {label('to add it')}   `required: {' '.join(required + ['e2eTest'])}` — where the suite starts "
              "the application itself;")
        print(f"        {label('')}   one that needs a system started by hand stays out and runs in CI\n")
    if uncarried:
        print("    " + paint("? rule sets", "33") + f"   {said_uncarried(uncarried, optional)} — add?")
        print(f"        {label('why')}   a skill with rule ids is a rule set where a stage that writes the change "
              "(plan, test, build, tidy) carries it: that stage loads it, the review checks against it and its ids "
              "anchor a finding")
        for i, line in enumerate(carrying):
            print(f"        {label('to carry it' if i == 0 else '')}   `{line}`")
        print(f"        {label('')}   your decision; setup never writes it\n")
    for key, why in retired:
        print("    " + paint(f"× {key}", "33") + f"   read no more — {why}\n")
    if not missing and not differing and not uncarried:
        print("    The profile declares everything detection finds.\n")
    print("─" * 72)
    if missing:
        print(f"  {paint('Next', '1')}   add the {len(missing)} missing key(s).")
        print(f"         {paint('agent'.ljust(10), '2')}   {paint('/factory-setup', '36')}")
        print(f"         {paint('shell'.ljust(10), '2')}   bash .agents/factory/factory.sh setup --write")
        print()
        return 1
    if no_level:
        print(f"  {paint('Next', '1')}   decide the integration level.")
        print(f"         {paint('agent'.ljust(10), '2')}   {paint('/factory-setup', '36')}")
        print()
        return 0
    if uncarried:
        print(f"  {paint('Next', '1')}   decide whether {', '.join(uncarried)} "
              f"{'is a rule set' if len(uncarried) == 1 else 'are rule sets'} of this project — name "
              f"{'it' if len(uncarried) == 1 else 'them'} in the carrier line by hand, or leave "
              f"{'it' if len(uncarried) == 1 else 'them'} out.")
        print()
        return 0
    print(f"  {paint('Next', '1')}   Nothing to add." + (" The notes are yours to keep." if differing else ""))
    print()
    return 0


def write_profile(values: Values, path: str, replace: str) -> int:
    if replace and replace not in values:
        raise PresetError(f"factory: detection finds no `{replace}:` — nothing to replace")
    profile = active(path)
    missing, _ = proposals(values, profile)
    lines = read(path).splitlines()
    changed = []
    if replace and replace in profile:
        for i, line in enumerate(lines):
            if not line.lstrip().startswith("#") and line.split(":", 1)[0].strip() == replace:
                lines[i] = f"{replace}: {values[replace]}"
                changed.append(f"{replace} (replaced)")
                break
    for key, value in missing:
        slot = next((i for i, line in enumerate(lines) if re.match(rf"#\s*{re.escape(key)}\s*:", line)), None)
        if slot is None:
            lines.append(f"{key}: {value}")
        else:
            lines[slot] = f"{key}: {value}"
        changed.append(key)
    if changed:
        write_utf8(path, "\n".join(lines) + "\n")
        print(f"factory: {path} — wrote {', '.join(changed)}; every other line is as it was")
    else:
        print(f"factory: {path} already declares everything detection finds — nothing written")
    return 0
