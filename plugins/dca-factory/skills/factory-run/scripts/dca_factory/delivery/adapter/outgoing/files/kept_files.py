"""The tests a story holds to, as files: the red ledger and the version of each test seen failing, the tests that
existed before the story and how they changed since, the plan's changed tests."""

from __future__ import annotations

from ....domain.model.stage import Role
from ..pipeline.stage_rows import stage_of

import calendar
import contextlib
import os
import re
import time
import typing
from .story_layout import file_digest
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir
from ..git.repository import git
from .decision_record_files import NOTHING
from .....sharedkernel.adapter.outgoing.markdown.sections import section_of
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .design_files import ASSERTION_STATEMENT
import shutil
import subprocess
import tempfile
from .owned_files import run_owned
from .delivery_files import TEST_DIR, TEST_FILE
from .....sharedkernel.adapter.outgoing.markdown.front_matter import GateError
from ..pipeline.stage_rows import all_stages
from .decision_record_files import answered_decisions
from .run_marks import last_ended
from .test_files import read_mapping
from .test_files import locate_tests
from ....domain.model.story_state import Detail
from ....domain.service.kept_checks import ProofExcuse, stale


#: A cited path usually carries where in the file it was read: `README.md:149`, `Book.cs:28-31`,
#: `guide.md#anchor`. The location is not part of the file name, so it is stripped before the file
#: is looked up — otherwise naming the line makes an existing file look missing.
LOCATION_SUFFIX = re.compile(r"(?::L?\d+(?:[-–:]\d+)?|#[\w.-]+)$")


def bare_path(name: str) -> str:
    return LOCATION_SUFFIX.sub("", name.strip().strip("`")).strip()


def row_cells(line: str) -> typing.List[str]:
    """Cells of a markdown table row, or an empty list when the line is not one."""
    if not line.startswith("|"):
        return []
    return [cell.strip() for cell in line.strip("|").split("|")]


def unproven_tests(cwd: str, located: typing.Dict[str, str], digests: typing.Dict[str, typing.Optional[str]]
                   ) -> typing.List[str]:
    """`<selector> (<file>)` for each test whose file is no longer the version its red proof was taken against."""
    moved: typing.List[str] = []
    for selector, digest in sorted(digests.items()):
        test_file = located.get(selector)
        if not digest or not test_file or not os.path.isfile(os.path.join(cwd, test_file)):
            continue
        if file_digest(os.path.join(cwd, test_file)) != digest:
            moved.append(f"{selector} ({test_file})")
    return moved


#: The tree at the test gate's pass (WP-151 A): the production code as the test stage left it — stubs that refuse to
#: answer — and the tests seen red. The tidy gate rebuilds it with tidy's tests laid over, to see them red again.
RED_TREE = "red-tree"


def red_tree(runs: str, story_id: str) -> typing.Optional[str]:
    """The recorded red tree's id, or None (an older story, outside git)."""
    path = os.path.join(evidence_dir(runs, story_id), RED_TREE) if runs and story_id else None
    tree = read_text(path).strip() if path and os.path.isfile(path) else ""
    return tree if tree and tree != "none" else None


def tidy_moves(cwd: str, runs: str, story_id: str, located: typing.Dict[str, str]) -> typing.List[str]:
    """The mapped tests whose file changed since the test stage saw them fail, by selector."""
    return [selector for selector, digest in sorted(read_red_digests(runs, story_id).items())
            if digest and located.get(selector) and os.path.isfile(os.path.join(cwd, located[selector]))
            and file_digest(os.path.join(cwd, located[selector])) != digest]


#: Which selectors the test stage saw fail. Kept as a file next to the round counter for the same
#: reason: the build gate must not take a stage's word that a test was red once.
def red_ledger_path(runs: str, story: str) -> typing.Optional[str]:
    if not runs or not story:
        return None
    return os.path.join(evidence_dir(runs, story), ".tests-red")


def read_red_digests(runs: str, story: str) -> typing.Dict[str, typing.Optional[str]]:
    """{selector: sha256 of its test file when it was recorded red, or None for an older ledger}.

    A red proof is a proof about one version of a test. The digest binds it to that version, so a
    test weakened after it was seen failing no longer carries the proof into the build gate."""
    path = red_ledger_path(runs, story)
    if not path or not os.path.isfile(path):
        return {}
    digests: typing.Dict[str, typing.Optional[str]] = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            selector, _, digest = line.strip().partition("\t")
            if selector:
                digests[selector] = digest.strip() or None
    return digests


def human_line(text: str) -> bool:
    """A line a person wrote: not empty, not "none", not a template placeholder or an HTML comment."""
    text = re.sub(r"<!--.*?-->", "", text).strip()
    return bool(text) and text.lower() not in NOTHING and "{{" not in text


def changed_tests_in_plan(runs: str, story_id: str) -> typing.Dict[str, str]:
    """{test file: backed-by cell} from the plan's `## Changed tests` table."""
    path = os.path.join(runs, story_id, "plan.md")
    rows: typing.Dict[str, str] = {}
    if not os.path.isfile(path):
        return rows
    for line in section_of(read_text(path), "changed tests") or []:
        cells = row_cells(line.strip())
        if len(cells) < 2 or cells[0].lower() in ("test file", "file") or set(cells[0]) <= {"-", " "}:
            continue
        name = cells[0].strip("`").strip()
        if name.lower() not in NOTHING:
            rows[bare_path(name).replace(os.sep, "/")] = cells[-1]
    return rows


# What a test file's lines mean once comments are gone: an added `/* … */` around an old assertion keeps
# every old line in the text and takes it out of the test. Applied to both versions alike, so a line
# the story left alone compares equal whatever the stripping does to it.
HASH_COMMENTS = (".py", ".rb", ".ex", ".exs")


def without_comments(text: str) -> str:
    """A C-like source without its `//` and `/* … */` comments, read as the compiler reads it: a `//` or `/*` inside
    a string — an XPath `"//*[@id='x']"`, a URL — is text, not a comment. A comment's line ends stay, so every line
    keeps its place. Strings: double- and single-quoted with their escapes, Java's and C#'s triple-quoted text blocks,
    JavaScript's backtick templates."""
    out: typing.List[str] = []
    i, n = 0, len(text)
    while i < n:
        if text.startswith('"""', i):
            end = text.find('"""', i + 3)
            end = n if end < 0 else end + 3
            out.append(text[i:end])
            i = end
        elif text[i] in "\"'`":
            quote, j = text[i], i + 1
            while j < n and text[j] != quote and not (text[j] == "\n" and quote != "`"):
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end < 0 else end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            out.append("\n" * text.count("\n", i, end))
            i = end
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


TRIPLE_QUOTED = re.compile(r'""".*?"""|\'\'\'.*?\'\'\'', re.S)


DISABLED_BLOCK = re.compile(r"^[ \t]*#if\s+(false|0)\b.*?^[ \t]*#endif\b", re.S | re.M)


# Lines that switch a test off without touching what it asserts: an added one is a changed test.
SKIP_MARKER = re.compile(
    r"@Disabled\b|@Ignore\b|@DisabledIf|@EnabledIf|\[Ignore\b|\bSkip\s*=|@pytest\.mark\.(skip|xfail)"
    r"|\bpytest\.skip\(|\bunittest\.skip|@skip\b|\b(xit|xdescribe|xtest|fit|fdescribe)\s*\("
    r"|\.(skip|only|todo)\s*\(|\bt\.Skip(Now|f)?\(|\bskip\s+[\"']")


def meaningful_lines(text: str, path: str) -> typing.List[str]:
    if path.endswith(HASH_COMMENTS):
        text = TRIPLE_QUOTED.sub("", text)
        lines = [re.sub(r"(^|\s)#.*$", "", line) for line in text.splitlines()]
    else:
        lines = DISABLED_BLOCK.sub("", without_comments(text)).splitlines()
    return [line.rstrip() for line in lines if line.strip()]


TOKEN = re.compile(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|\w+")


def statements(text: str) -> typing.List[typing.List[str]]:
    """The statements of a test source, each as its word and literal tokens: split at `;`, at a brace, and at a line
    end outside brackets unless the next line goes on with `.` (a call chain) — the shapes Java, C#, Kotlin, JS and
    Python test files are written in."""
    out: typing.List[str] = []
    current: typing.List[str] = []
    depth, quote, escaped = 0, "", False
    lines = text.splitlines()
    for index, line in enumerate(lines):
        for char in line:
            if quote:
                current.append(char)
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = ""
                continue
            if char in "\"'":
                quote = char
            elif char in "([":
                depth += 1
            elif char in ")]":
                depth = max(depth - 1, 0)
            if char in ";{}" and depth == 0:
                out.append("".join(current))
                current = []
                continue
            current.append(char)
        following = next((l.strip() for l in lines[index + 1:] if l.strip()), "")
        if depth == 0 and not following.startswith(".") and not line.rstrip().endswith((".", ",", "+", "&&", "||")):
            out.append("".join(current))
            current = []
        else:
            current.append("\n")
    out.append("".join(current))
    return [TOKEN.findall(statement) for statement in out if statement.strip()]


def assertions_kept(before: str, now: str, renames: typing.Optional[typing.Mapping[str, str]] = None) -> bool:
    """Whether every assertion the old test made is still made: each old assertion statement's tokens appear, in
    order, in a statement of the new version that is an assertion too — more arguments, never fewer, never another
    expected value. A changed arrangement (a constructor that gained a field, a renamed local) passes; a changed
    expectation, a removed assertion or a weaker matcher does not. `renames` rewrites the old statements' names
    first — a type or a method the story renamed, never a literal."""
    left = unmatched_assertions(before, now, renames)
    return left is not None and not left


def asserting(text: str) -> typing.List[typing.List[str]]:
    """The assertion statements of a test source, each as its tokens."""
    return [tokens for tokens in statements(text) if ASSERTION_STATEMENT.search(" ".join(tokens))]


def within(small: typing.Sequence[str], large: typing.Sequence[str]) -> bool:
    """Whether every token of `small` appears in `large`, in order — more arguments, never fewer."""
    rest = iter(large)
    return all(any(token == other for other in rest) for token in small)


def unmatched_assertions(before: str, now: str, renames: typing.Optional[typing.Mapping[str, str]] = None
                         ) -> typing.Optional[typing.List[typing.List[str]]]:
    """The old assertion statements the new version does not make, one to one, after `renames` — None where the old
    test made no assertion at all."""
    renames = renames or {}
    old = [[renames.get(token, token) for token in tokens] for tokens in asserting(before)]
    if not old:
        return None
    new = asserting(now)
    used: typing.Set[int] = set()
    left = []
    for tokens in old:
        match = next((i for i, candidate in enumerate(new) if i not in used and within(tokens, candidate)), None)
        if match is None:
            left.append(tokens)
        else:
            used.add(match)
    return left


#: A line that declares a type, with its name.
TYPE_DECLARATION = re.compile(r"\b(?:class|record|enum|interface|struct|object|trait)\s+([A-Za-z_]\w*)")
#: A line that declares a method: a type or a keyword word before `<name>(`.
METHOD_DECLARATION = re.compile(r"(?:^|[\s(])([A-Za-z_][\w<>\[\],.?]*)\s+([A-Za-z_]\w*)\s*(?:<[^>()]*>)?\s*\(")
#: Words before `(` that open a block, never a method.
CONTROL = frozenset(("if", "for", "foreach", "while", "switch", "catch", "using", "lock", "when", "fixed", "elif",
                     "with", "except", "return", "sizeof", "typeof", "nameof"))


class Held(typing.NamedTuple):
    """An assertion statement and the type and method around it — the nearest declarations above it."""

    type: str
    method: str
    tokens: typing.List[str]


def held_assertions(text: str) -> typing.List[Held]:
    """Each assertion statement of a test source with the type and the method that hold it."""
    chunks: typing.List[typing.Tuple[str, str, typing.List[str]]] = []
    kind, method, lines = "", "", []  # type: str, str, typing.List[str]
    for line in text.splitlines():
        stripped = line.strip()
        declared_type = TYPE_DECLARATION.search(stripped)
        declared = METHOD_DECLARATION.search(stripped)
        name = declared.group(2) if declared is not None and declared.group(1) not in NOT_A_TYPE \
            and declared.group(1) not in CONTROL and declared.group(2) not in CONTROL \
            and not ASSERTION_STATEMENT.fullmatch(declared.group(2)) else ""
        if declared_type or name:
            chunks.append((kind, method, lines))
            lines = []
            if declared_type:
                kind, method = declared_type.group(1), ""
            if name:
                method = name
        lines.append(line)
    chunks.append((kind, method, lines))
    return [Held(k, m, tokens) for k, m, chunk in chunks for tokens in asserting("\n".join(chunk))]


def story_test_files(cwd: str, base: typing.Optional[str]) -> typing.Dict[str, str]:
    """The test files — tests and their support — the story changed or added since its base tree (since HEAD
    without one), with their meaningful text: where an assertion a test no longer makes may have gone."""
    _code, diffed = git(cwd, "diff", "--name-only", base or "HEAD")
    _code, added = git(cwd, "ls-files", "--others", "--exclude-standard")
    found: typing.Dict[str, str] = {}
    for rel in sorted(set(diffed.splitlines()) | set(added.splitlines())):
        full = os.path.join(cwd, rel)
        if rel and is_test_path(rel) and os.path.isfile(full):
            with open(full, encoding="utf-8", errors="replace") as handle:
                found[rel] = "\n".join(meaningful_lines(handle.read(), rel))
    return found


def moved_to(source: str, before: str, now: typing.Optional[str], destinations: typing.Mapping[str, str],
             renames: typing.Optional[typing.Mapping[str, str]] = None) -> typing.Optional[typing.List[str]]:
    """Where the assertions a test no longer makes itself went — the destination files, or None where one is made
    nowhere. Each missing old assertion statement must be made, unweakened (`within`), in an assertion of another
    test file the story changed or added; the test must still call it — its new version names the method or the type
    that holds that assertion — or, for a test file that is gone (`now` None), the destination declares the test
    that held it under its name. Several sources may meet in one destination statement (a shared helper); within
    one file the matching stays one to one."""
    left = unmatched_assertions(before, now or "", renames)
    if not left:
        return None
    renames = renames or {}
    old_holders = held_assertions(before)
    own = without_comments(now).splitlines() if now is not None else []
    calls = set(TOKEN.findall("\n".join(own)))

    def called(name: str) -> bool:
        # a name the test only declares itself is no call of the destination's
        return bool(name) and name in calls and not declares(own, name)

    held = {rel: held_assertions(text) for rel, text in destinations.items() if rel != source}
    found: typing.Set[str] = set()
    for tokens in left:
        holder = next((h for h in old_holders if [renames.get(t, t) for t in h.tokens] == tokens), None)
        test_name = holder.method if holder is not None else ""
        where = None
        for rel, statements_there in sorted(held.items()):
            for candidate in statements_there:
                if not within(tokens, candidate.tokens):
                    continue
                if now is not None:
                    reached = called(candidate.method) or called(candidate.type)
                else:
                    reached = bool(test_name) and declares(destinations[rel].splitlines(), test_name)
                if reached:
                    where = rel
                    break
            if where:
                break
        if where is None:
            return None
        found.add(where)
    return sorted(found)


def tree_test_files(cwd: str) -> typing.Dict[str, str]:
    """Every test file of the working tree — tracked or new, tests and their support — with its meaningful text:
    where a duplicate a test dropped may still be made."""
    _code, tracked = git(cwd, "ls-files", "--cached", "--others", "--exclude-standard")
    found: typing.Dict[str, str] = {}
    for rel in sorted(set(tracked.splitlines())):
        full = os.path.join(cwd, rel)
        if rel and is_test_path(rel) and os.path.isfile(full):
            with open(full, encoding="utf-8", errors="replace") as handle:
                found[rel] = "\n".join(meaningful_lines(handle.read(), rel))
    return found


def still_made(source: str, before: str, now: typing.Optional[str], others: typing.Mapping[str, str],
               renames: typing.Optional[typing.Mapping[str, str]] = None) -> typing.Optional[typing.List[str]]:
    """Where the assertions a test dropped are still made — a duplicate gone, not an assertion: each old assertion
    statement the new version no longer makes one to one is made, unweakened (`within`), by an assertion of the new
    version itself or of another test file of the tree. The places (the source itself where a copy beside it
    holds it), or None where one is made nowhere — or the test dropped none."""
    left = unmatched_assertions(before, now or "", renames)
    if not left:
        return None
    held = {rel: asserting(text) for rel, text in others.items() if rel != source}
    if now is not None:
        held[source] = asserting(now)
    found: typing.Set[str] = set()
    for tokens in left:
        where = next((rel for rel, statements_there in sorted(held.items())
                      if any(within(tokens, candidate) for candidate in statements_there)), None)
        if where is None:
            return None
        found.add(where)
    return sorted(found)


#: A string literal of a test source.
STRING =re.compile(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'")
#: A stable marker a locator names: the value of a `data-test`, `data-testid` or `data-test-id` attribute.
MARKER = re.compile(r"data-test(?:-?id)?\s*=\s*\\?[\"']?([\w.:-]+)")


def marker_form(text: str) -> str:
    """The source with every string literal that names stable markers reduced to those markers, in order — so two
    locators that find the same markers on another path or position read alike, and one that drops or swaps a
    marker does not. A literal without a marker stays as it is."""
    def reduce(match: "re.Match[str]") -> str:
        markers = MARKER.findall(match.group(0))
        return ('"§' + "§".join(markers) + '"') if markers else match.group(0)
    return STRING.sub(reduce, text)


IDENTIFIER = re.compile(r"[A-Za-z_]\w*")
#: Words that stand before a call without declaring it: `return name(…)`, `new Name(…)`.
NOT_A_TYPE = frozenset(("return", "new", "await", "yield", "throw", "else", "case", "in", "is", "as", "not", "and",
                        "or", "typeof", "nameof", "sizeof", "then", "do", "assert"))


def rename_candidates(before: str, now: str) -> typing.List[typing.Tuple[str, str]]:
    """The name pairs (old, new) an old assertion statement and a new one of the same length differ by — every
    differing token a name on both sides. A statement that also differs in a literal or a matcher yields none."""
    def asserting(text: str) -> typing.List[typing.List[str]]:
        return [tokens for tokens in statements(text) if ASSERTION_STATEMENT.search(" ".join(tokens))]
    pairs: typing.Set[typing.Tuple[str, str]] = set()
    news = asserting(now)
    for old in asserting(before):
        if old in news:
            continue
        for new in news:
            if len(new) != len(old):
                continue
            differ = [(a, b) for a, b in zip(old, new) if a != b]
            if differ and all(IDENTIFIER.fullmatch(a) and IDENTIFIER.fullmatch(b) for a, b in differ):
                pairs.update(differ)
    return sorted(pairs)


def declares(lines: typing.Iterable[str], name: str, types_only: bool = False) -> bool:
    """Whether a source line declares `name` as a type (`class|record|enum|interface|struct|object|trait <name>`)
    or as a method (a type or a keyword word before `<name>(`, not a call after `return`, `new` and the like)."""
    as_type = re.compile(rf"\b(?:class|record|enum|interface|struct|object|trait)\s+{re.escape(name)}\b")
    as_method = re.compile(rf"(?:^|[\s(])([A-Za-z_][\w<>\[\],.?]*)\s+{re.escape(name)}\s*(?:<[^>()]*>)?\s*\(")
    for line in lines:
        text = line.strip()
        if text.startswith(("//", "*", "/*", "#")):
            continue
        if as_type.search(text):
            return True
        found = as_method.search(text)
        if found and not types_only and found.group(1) not in NOT_A_TYPE:
            return True
    return False


def declared_in(cwd: str, name: str, suffix: str, tree: typing.Optional[str] = None,
                types_only: bool = False) -> bool:
    """Whether a source with the test's suffix declares `name` — in the tree object `tree` (the story's base), or in
    the working tree as it is, untracked files included."""
    flags, trees = (["--untracked"], []) if not tree else ([], [tree])
    code, out = git(cwd, "grep", "-h", "-w", "-I", *flags, "-e", name, *trees, "--", f"*{suffix}")
    return not code and declares(out.splitlines(), name, types_only)


def renames_in(cwd: str, base: typing.Optional[str], before: str, now: str,
               suffix: str) -> typing.Dict[str, str]:
    """The renames a test follows, read from the tree, never from a claim: the old name declared before the story
    (in its base tree) and nowhere now, the new one declared now. Without a base tree only a type counts — its old
    declaration gone, its new one present. An old name that would map to two new ones is no rename."""
    found: typing.Dict[str, typing.Set[str]] = {}
    for old, new in rename_candidates(before, now):
        if declared_in(cwd, old, suffix) or not declared_in(cwd, new, suffix):
            continue
        if base:
            if not declared_in(cwd, old, suffix, base):
                continue
        elif not declared_in(cwd, new, suffix, types_only=True):
            continue
        found.setdefault(old, set()).add(new)
    return {old: next(iter(news)) for old, news in found.items() if len(news) == 1}


def glossary_names(cwd: str, name: str) -> bool:
    """Whether a context's glossary under `product/spec/` names `name` — as a term (`### Name`, `### Term (Name)`) or
    anywhere in a term's text."""
    word = re.compile(rf"\b{re.escape(name)}\b")
    for folder, _dirs, files in os.walk(os.path.join(cwd, "product", "spec")):
        if "glossary.md" in files and word.search(read_text(os.path.join(folder, "glossary.md"))):
            return True
    return False


def switched_off(before: typing.List[str], now: typing.List[str]) -> bool:
    """Whether the new version carries more skip markers than the old one."""
    def count(lines: typing.List[str]) -> int:
        return sum(1 for line in lines if SKIP_MARKER.search(line))
    return count(now) > count(before)


def stage_windows(runs: str, story_id: str) -> typing.List[typing.Tuple[int, float]]:
    """(start, end) of every stage window in the story's journal, as epoch seconds; an open one ends now."""
    journal = os.path.join(evidence_dir(runs, story_id), "journal.tsv")
    windows: typing.List[typing.Tuple[int, float]] = []
    open_: typing.Dict[str, int] = {}
    if not os.path.isfile(journal):
        return windows
    def stamp(text: str) -> int:
        return calendar.timegm(time.strptime(text[:19], "%Y-%m-%dT%H:%M:%S"))
    for line in read_text(journal).splitlines():
        parts = line.split("\t")
        if len(parts) < 3 or parts[1] not in ("stage-start", "stage-end"):
            continue
        with contextlib.suppress(ValueError):
            if parts[1] == "stage-start":
                open_[parts[2]] = stamp(parts[0])
            elif parts[2] in open_:
                windows.append((open_.pop(parts[2]), stamp(parts[0])))
    windows += [(start, time.time()) for start in open_.values()]
    return windows


def committed_by_a_stage(cwd: str, runs: str, story_id: str, rel: str) -> bool:
    """Whether a commit that changed `rel` was made inside one of the story's stage windows. A stage commits
    nothing; a commit in its window is the stage's change, and the story is held to it like any other."""
    windows = stage_windows(runs, story_id)
    if not windows:
        return False
    code, out = git(cwd, "log", "--format=%ct", "-n", "50", "--", rel)
    if code:
        return False
    return any(start - 1 <= int(t) <= end + 1 for t in out.split() if t.isdigit() for start, end in windows)


# A story may add tests and add cases to a test file; it may not change what a test that existed
# before it expects, unless a human decided that. The plan gate runs before any stage of the story
# touches a test, so it records the test files as git blobs; later gates compare against them.
TESTS_BASELINE = ".tests-baseline"


def is_test_path(path: str) -> bool:
    """A test file by its name, or any file below a test folder — the support a test uses beside the tests."""
    parts = path.replace("\\", "/").split("/")
    return bool(TEST_FILE.search(parts[-1])) or any(TEST_DIR.search(part) for part in parts[:-1])


@contextlib.contextmanager
def red_tree_copy(cwd: str, runs: str, tree: str) -> typing.Iterator[str]:
    """A scratch copy of the red tree with every test file and test-support file of the working tree laid over it —
    a test path the tree has and the working tree lost is removed. Removed afterwards; the tree is never touched."""
    scratch = tempfile.mkdtemp(prefix="dca-reproof-")
    try:
        copy = os.path.join(scratch, "tree")
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(scratch, "index"))
        for args in (["read-tree", tree], ["checkout-index", "-a", "-f", f"--prefix={copy}/"]):
            done = subprocess.run(["git"] + args, cwd=cwd, env=env, capture_output=True, text=True)
            if done.returncode != 0:
                raise GateError(f"the red tree {tree[:12]} cannot be read back: {(done.stderr or '').strip()[:200]}")
        listed = subprocess.run(["git", "ls-tree", "-r", "-z", "--name-only", tree], cwd=cwd, capture_output=True)
        now = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=cwd,
                             capture_output=True)
        names = {n for out in (listed.stdout, now.stdout) for n in out.decode("utf-8", "replace").split("\0") if n}
        for name in sorted(n for n in names if is_test_path(n) and not run_owned(n, runs)):
            source, target = os.path.join(cwd, name), os.path.join(copy, name)
            if os.path.isfile(source):
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copy2(source, target)
            elif os.path.lexists(target) and not os.path.lexists(source):
                os.remove(target)
        yield copy
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def write_red_ledger(runs: typing.Optional[str], story: typing.Optional[str], selectors: typing.Collection[str],
                     located: typing.Optional[typing.Mapping[str, typing.Optional[str]]] = None, cwd: str = ".",
                     kept: typing.Optional[typing.Mapping[str, typing.Optional[str]]] = None) -> None:
    """The red record: every selector seen red now, bound to its test file's digest — and, in `kept`, the
    entries an earlier run made that this run could neither confirm nor replace (a strengthened test whose
    break is still missing keeps its old proof, so the next run can prove the new version instead of
    treating a test it once saw red as one it never did)."""
    path = red_ledger_path(runs or "", story or "")
    if not path:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lines = []
    for selector in sorted(set(selectors) | set(kept or {})):
        if selector not in selectors:
            digest = (kept or {}).get(selector)
            lines.append(f"{selector}\t{digest}" if digest else selector)
            continue
        test_file = (located or {}).get(selector)
        full = os.path.join(cwd, test_file) if test_file else None
        lines.append(f"{selector}\t{file_digest(full)}" if full and os.path.isfile(full) else selector)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + ("\n" if lines else ""))


def stale_red_proof(cwd: str, runs: str, story: str, start: typing.Optional[str] = None) -> typing.List[str]:
    """The tests whose red proof the build and tidy gates would refuse (`red-proof`), read without running anything:
    each mapped test whose file changed after the test stage saw it fail — by a merge of the main line into the story,
    most often — and no answered decision of stage `test` changed what it expects. Empty without a red record."""
    digests = read_red_digests(runs, story)
    if not digests or all(d is None for d in digests.values()):
        return []
    try:
        _path, mapping = read_mapping(runs, story)
    except GateError:
        return []
    moved = unproven_tests(cwd, locate_tests(cwd, mapping)[0] if mapping else {}, digests)
    if moved and answered_decisions(cwd, story, "test"):
        excuse = ProofExcuse.DECIDED
    # A tidy that runs again moved the tests itself: its gate re-proves them on the red tree (WP-151 A).
    elif start == stage_of(Role.TIDIES) and red_tree(runs, story) and last_ended(
            runs, story, tuple(s.name for s in all_stages() if s.lists and not s.red)) == stage_of(Role.TIDIES):
        excuse = ProofExcuse.REPROVEN
    else:
        excuse = ProofExcuse.NONE
    return [m.value for m in stale(tuple(Detail(m) for m in moved), excuse)]
