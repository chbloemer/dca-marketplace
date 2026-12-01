"""An agent tool is a record — what the runner needs to start one, probed once against its binary.

One `Tool` per tool (command, help probe, isolation, usage format, skill folder, model flag, add-dir mode, deny
rules, allow-list, permission block, plugins). The runner asks `tool_invocation` for the command line; a fourth
tool is one more row.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import typing

from ....domain.model.reach import Reach


class Tool(typing.NamedTuple):
    """One agent tool the runner can start a stage with. Everything the runner knows about a tool is here; the
    runner builds an invocation from it (`tool_invocation`) and runs it."""
    name: str
    command: typing.Tuple[str, ...]  #: the binary and its fixed arguments; the prompt goes last
    help: typing.Tuple[str, ...]  #: how its flags are probed: the help of the subcommand the command runs
    isolation: typing.Tuple[typing.Tuple[str, ...], ...]  #: flag groups that keep the person's own setup out, each passed only where probed
    usage: str                #: the raw output's format, for `--usage-from`
    skills: str               #: the project folder the tool discovers skills in
    model_flag: str           #: the flag that names a model
    args_env: str             #: the person's extra flags (FACTORY_<TOOL>_ARGS), word-split, appended last
    add_dirs: str             #: which linked folders it is named: "all" (writable and read-only), "writable", or
                              #: "permission" — no flag, the permission block names them
    deny: bool = False        #: the protected folders are refused through `--disallowedTools Edit(//<dir>/**)`
    allow_list: bool = False  #: the shell a stage has is passed as `--allowed-tools`
    permission_env: str = ""  #: the environment variable a permission block is passed in
    isolation_env: typing.Tuple[typing.Tuple[str, str], ...] = ()  #: environment variables that do the same where the tool has no flag: (name, value),
                              #: `{empty}` an empty folder of the pipeline's own
    effort: typing.Tuple[str, ...] = ()  #: how the tool takes a reasoning effort, `{level}` the value: flag words; () — none
    default_model: str = ""   #: the model a stage runs on where the profile names none; "" — the tool's own default,
                              #: which follows whatever the person last chose and so is no default at all
    online: typing.Tuple[str, ...] = ()  #: the flags that give a stage the network; a request runs without them (WP-184)
    offline: typing.Tuple[str, ...] = ()  #: the flags that take it away, where the tool has the network otherwise
    plugins: bool = False     #: it loads the method skills from its plugins, so its skill folder holds the pipeline's
                              #: alone; a tool without plugins finds only its folder, which then holds them all
    plugin_home: str = ""     #: where it keeps the plugins it loads, from the home — read by a run, never edited
    credentials: typing.Tuple[str, ...] = ()  #: the variables it signs in with — kept for a run that gets no other
                              #: secret (a story whose text came from outside), or the tool could not start
    session_key: str = ""     #: the field of its stream that names the session (`stream_session`)
    resume: typing.Tuple[str, ...] = ()  #: the words that continue a session, `{session}` its id, put after the
                              #: command's subcommand; () — the tool cannot be resumed and a stage runs fresh
    reports_session: bool = False  #: a resumed process's reported usage counts the whole session from its start, not
                              #: the process alone — the stage's share is then the difference (`stage_usage_lines`)


def codex_profile() -> typing.Tuple[str, ...]:
    """Codex's permission profile for a factory run: the built-in workspace — the project written, temp folders too —
    with the home folder's secret folders denied (`Reach.secret_folders`; Codex's sandbox reads the whole disk, its
    permission profile — beta, probed 0.153 — denies them). A profile applies only where no `--sandbox` is passed."""
    home = os.path.expanduser("~")
    denied = ", ".join(f'"{home}/{folder.value}"="deny"' for folder in Reach.stage().secret_folders)
    return ("-c", 'default_permissions="factory"', "-c", 'permissions.factory.extends=":workspace"',
            "-c", f"permissions.factory.filesystem={{{denied}}}")


TOOLS = (
    # stream-json: one event per line as it happens, so a stage can be followed while it runs (`factory.sh
    # follow`); the last line, `"type":"result"`, carries the usage.
    Tool("claude", ("claude", "-p", "--permission-mode", "acceptEdits", "--output-format", "stream-json",
                    "--verbose"),
         help=("claude", "--help"),
         isolation=(("--setting-sources", "project"), ("--strict-mcp-config",), ("--tools", "{stage_tools}"),
                    ("--exclude-dynamic-system-prompt-sections",),
                    # the file tools and the shell's reading verbs read only inside the working folders — the project,
                    # the worktree and the folders named with --add-dir —, whatever a prompt asks (WP-184)
                    ("--settings", '{"permissions":{"blockReadsOutsideWorkingDirectories":true}}')),
         usage="claude-json", skills=".claude/skills", model_flag="--model", args_env="FACTORY_CLAUDE_ARGS",
         add_dirs="all", deny=True, allow_list=True, effort=("--effort", "{level}"), default_model="opus",
         plugins=True, plugin_home=".claude/plugins",
         credentials=("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"),
         session_key="session_id", resume=("--resume", "{session}"), reports_session=True),
    # The user's config.toml (MCP servers, profiles, a model) stays out; the login does not. stdin is closed by the
    # runner: `codex exec` also reads a prompt from stdin, and an unattended run has none.
    Tool("codex", ("codex", "exec", "--json", *codex_profile()),
         help=("codex", "exec", "--help"), isolation=(("--ignore-user-config",),),
         usage="codex-jsonl", skills=".codex/skills", model_flag="-m", args_env="FACTORY_CODEX_ARGS",
         add_dirs="writable", effort=("-c", 'model_reasoning_effort="{level}"'),
         online=("-c", "permissions.factory.network.enabled=true"),
         offline=("-c", "permissions.factory.network.enabled=false"),
         credentials=("OPENAI_API_KEY", "CODEX_API_KEY"),
         # `codex exec resume <id>` exists but takes no --add-dir (probed 0.153): a worktree's linked folders would
         # not be writable, so a stage runs fresh
         session_key="thread_id"),
    # `opencode run` otherwise attaches to a background service started with another configuration: the permission
    # block, the isolation and the model would be that process's. A config folder of its own keeps the person's
    # opencode.json, plugins and MCP servers out; the login lives in the data folder and stays (probed 2.0.20).
    Tool("opencode", ("opencode", "run", "--standalone", "--format", "json"),
         help=("opencode", "run", "--help"), isolation=(), isolation_env=(("OPENCODE_CONFIG_DIR", "{empty}"),),
         usage="opencode-json", skills=".opencode/skills", model_flag="-m", args_env="FACTORY_OPENCODE_ARGS",
         add_dirs="permission", permission_env="OPENCODE_CONFIG_CONTENT",
         credentials=("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"),
         session_key="sessionID", resume=("--session", "{session}")),        # `opencode run --session` (probed 2.3.2)
)


TOOL = {tool.name: tool for tool in TOOLS}


#: The built-in tools a stage process gets: the same list for every stage, so the prompt prefix is shared.
STAGE_TOOLS = "Read,Write,Edit,Glob,Grep,Bash,Skill"
#: What a run that researches the web adds — a discovery's request (WP-184); reading stays held to the project
WEB_TOOLS = "WebSearch,WebFetch"


def tool_help(tool: Tool) -> str:
    """The tool's help text, probed once per binary and kept beside the temp files keyed by the binary's path, size
    and time — every stage of a run gets the same flags, and a tool that is updated is probed again. "" when the
    binary is not there. FACTORY_TOOL_HELP_<TOOL> stands in for the probe."""
    stand_in = os.environ.get(f"FACTORY_TOOL_HELP_{tool.name.upper()}")
    if stand_in is not None:
        return stand_in
    binary = shutil.which(tool.help[0])
    if not binary:
        return ""
    stat = os.stat(binary)
    key = f"{os.path.realpath(binary)}|{stat.st_size}|{int(stat.st_mtime)}|{' '.join(tool.help[1:])}"
    cache = os.path.join(tempfile.gettempdir(), f"dca-factory-probes-{os.getuid() if hasattr(os, 'getuid') else 0}.json")
    try:
        with open(cache, encoding="utf-8") as handle:
            known = json.load(handle)
    except (OSError, ValueError):
        known = {}
    if key in known:
        return known[key]
    try:
        done = subprocess.run([binary, *tool.help[1:]], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""                                  # not kept: the next stage probes again
    text = done.stdout + done.stderr
    if done.returncode == 0 and text.strip():
        known[key] = text
        with contextlib.suppress(OSError):
            temporary = f"{cache}.{os.getpid()}"
            with open(temporary, "w", encoding="utf-8") as handle:
                json.dump(known, handle)
            os.replace(temporary, cache)
    return text


def empty_folder() -> str:
    """A folder of the pipeline's own that holds nothing: what a tool reads as its configuration folder when the
    person's must stay out."""
    folder = os.path.join(tempfile.gettempdir(), f"dca-factory-empty-{os.getuid() if hasattr(os, 'getuid') else 0}")
    with contextlib.suppress(OSError):
        os.makedirs(folder, exist_ok=True)
    if os.path.isdir(folder) and not os.listdir(folder):
        return folder
    return tempfile.mkdtemp(prefix="dca-factory-empty-")


def has_flag(help_text: str, flag: str) -> bool:
    return re.search(r"(^|[\s,])" + re.escape(flag) + r"([\s,=<\[]|$)", help_text, re.M) is not None


def isolation_args(tool: Tool, web: bool = False) -> typing.List[str]:
    """The isolation flags this binary knows: an older one refuses a flag it does not know and the stage would not
    start, so each is passed only where the help names it — or every one where there is no binary to ask."""
    if os.environ.get("FACTORY_ISOLATION", "on") == "off":
        return []
    help_text = tool_help(tool)
    words = []
    for group in tool.isolation:
        if not help_text or has_flag(help_text, group[0]):
            words += [word.replace("{stage_tools}", STAGE_TOOLS + ("," + WEB_TOOLS if web else "")) for word in group]
    return with_kept_hooks(words)


#: The person's hooks a stage keeps although it reads no user settings: a settings file with a `hooks` object only —
#: measuring a run's tokens, say — named by FACTORY_CLAUDE_HOOKS, else `~/.claude/factory-hooks.json` where it exists.
HOOKS_FILE = os.path.join("~", ".claude", "factory-hooks.json")


def kept_hooks() -> typing.Dict[str, typing.Any]:
    """The `hooks` of the person's hook file for stages — {} where there is none or it does not read as JSON."""
    path = os.path.expanduser(os.environ.get("FACTORY_CLAUDE_HOOKS") or HOOKS_FILE)
    try:
        with open(path, encoding="utf-8") as handle:
            hooks = json.load(handle).get("hooks")
    except (OSError, ValueError, AttributeError):
        return {}
    return hooks if isinstance(hooks, dict) else {}


def with_kept_hooks(words: typing.List[str]) -> typing.List[str]:
    """<words> with the person's kept hooks merged into the stage's `--settings` JSON: one settings object, so the
    isolation's own keys stay as they are and only the hooks are added."""
    hooks = kept_hooks()
    if not hooks or "--settings" not in words:
        return words
    at = words.index("--settings") + 1
    try:
        settings = json.loads(words[at])
    except (IndexError, ValueError):
        return words
    settings["hooks"] = hooks
    return words[:at] + [json.dumps(settings, separators=(",", ":"))] + words[at + 1:]


def unprobed_flags(tool: Tool) -> typing.Optional[typing.Tuple[typing.List[str], typing.List[str]]]:
    """What the binary's help does not name, as (required, isolation): a fixed, model, add-dir or allow-list flag the
    record passes — a stage started with it fails — and an isolation flag the runner then leaves out, so the stage runs
    with the tool's own setup. None when the binary is not there."""
    help_text = tool_help(tool)
    if not help_text:
        return None
    flags = [w for w in [*tool.command[len(tool.help) - 1:], *tool.online] if w.startswith("-")] + [tool.model_flag]
    flags += ["--add-dir"] if tool.add_dirs in ("all", "writable") else []
    flags += ["--allowed-tools", "--disallowedTools"] if tool.allow_list else []
    def missing(names: typing.Iterable[str]) -> typing.List[str]:
        return sorted({flag for flag in names if not has_flag(help_text, flag)})
    return missing(flags), missing(group[0] for group in tool.isolation)


def checkout_walls(home: str, cwd: str, linked: typing.Iterable[str]) -> typing.List[str]:
    """What a stage working in its own checkout <cwd> may not edit of the main checkout <home>: every path of it but
    the stage's checkout, the folders linked to the stage (<linked>, where it writes its hand-overs and records) and
    the git folder git itself writes to — the fewest paths that cover the rest, a folder as `<folder>/**`, a file as
    itself, absolute. None when the stage works in the main checkout."""
    home, cwd = os.path.abspath(home), os.path.abspath(cwd)
    if os.path.normcase(home) == os.path.normcase(cwd):
        return []
    open_paths = [cwd, *(os.path.abspath(p) for p in linked), os.path.join(home, ".git")]

    def inside(path: str, folder: str) -> bool:
        return os.path.normcase(path) == os.path.normcase(folder) or \
            os.path.normcase(path).startswith(os.path.normcase(folder.rstrip(os.sep)) + os.sep)

    walls: typing.List[str] = []
    def walk(folder: str) -> None:
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return
        for name in names:
            path = os.path.join(folder, name)
            if any(inside(path, p) for p in open_paths):
                continue
            if any(inside(p, path) for p in open_paths) and os.path.isdir(path) and not os.path.islink(path):
                walk(path)
                continue
            shown = path.replace(os.sep, "/")
            walls.append(f"{shown}/**" if os.path.isdir(path) else shown)
    if inside(cwd, home) or any(inside(os.path.abspath(p), home) for p in linked):
        walk(home)
    else:
        walls.append(home.replace(os.sep, "/") + "/**")
    return walls


def permission_block(allowed: str, protected: typing.Iterable[str], linked: typing.Iterable[str],
                     cwd: typing.Optional[str] = None, home: typing.Optional[str] = None, web: bool = False,
                     guarded: typing.Iterable[str] = (), walled: typing.Iterable[str] = ()) -> str:
    """OpenCode's permission block: the same shell as Claude's allow-list; every edit allowed but under the protected
    folders, which its edit rules match relative to the project (an absolute pattern matches nothing there — probed
    2.0.20); the linked folders as external ones it may use, and the protected ones among them refused there."""
    cwd, home = os.path.abspath(cwd or os.getcwd()), os.path.abspath(home or os.environ.get("FACTORY_HOME") or cwd or ".")
    bash = {"*": "deny"}
    for entry in allowed.split(","):
        if entry.startswith("Bash(") and entry.endswith(":*)"):
            bash[entry[5:-3] + "*"] = "allow"
    # outside the project nothing but the linked folders — read or written — and the web only for a run that
    # researches (WP-184); the last pattern that matches decides, as the shell's do
    edit, external = {"*": "allow"}, {"*": "deny", **{folder.rstrip("/") + "/**": "allow" for folder in linked}}
    for folder in (f for f in protected if f):
        absolute = os.path.abspath(folder)
        inside = os.path.relpath(absolute, home)
        if not inside.startswith(".."):
            edit[inside.replace(os.sep, "/") + "/**"] = "deny"          # the project's, and a worktree's link of it
        if os.path.relpath(absolute, cwd).startswith(".."):
            # named as the folder was given, with `/`: on Windows abspath puts a drive and `\` on a `/home/…` path
            named = folder if folder.startswith("/") else absolute.replace(os.sep, "/")
            external[named.rstrip("/") + "/**"] = "deny"                # the main checkout's, named by its path
    # what judges a stage — a file or a glob, as the profile's `guarded:` names it — matched the same way
    for path in (g for g in guarded if g):
        inside = os.path.relpath(path, home) if os.path.isabs(path) else path
        if not inside.startswith(".."):
            edit[inside.replace(os.sep, "/")] = "deny"
    # the main checkout outside the stage's own (`checkout_walls`): outside its project, refused by its path
    for path in (w for w in walled if w):
        external[path] = "deny"
    web_tools = "allow" if web else "deny"
    return json.dumps({"permission": {"bash": bash, "edit": edit, "external_directory": external,
                                      "webfetch": web_tools, "websearch": web_tools}})


def tool_command(tool: Tool, model: str = "", writable: typing.Sequence[str] = (), readable: typing.Sequence[str] = (),
                 protected: typing.Sequence[str] = (), allowed: str = "",
                 effort: str = "", offline: bool = False,
                 web: bool = False, guarded: typing.Sequence[str] = (),
                 session: str = "", walled: typing.Sequence[str] = ()) -> typing.Tuple[typing.Dict[str, str], typing.List[str]]:
    """What starts one stage with this tool: the variables it is started with and its arguments, the prompt not
    among them — the caller appends it. `offline`: a request's run, which gets no network; `web`: one that researches
    the web, a discovery's, which gets the tools for it (WP-184); `guarded`: the files and globs that judge a stage,
    absolute, refused to every editing tool as the protected folders are; `session`: the session it continues, where
    the tool can (`Tool.resume`); `walled`: the main checkout outside the stage's own (`checkout_walls`), refused to
    every editing tool — a tool whose sandbox already confines writes to its working folders (codex) needs none."""
    # a variable the person set is theirs and wins — a config folder that carries their local providers, say
    env = {name: value.replace("{empty}", empty_folder()) for name, value in tool.isolation_env
           if os.environ.get("FACTORY_ISOLATION", "on") != "off" and not os.environ.get(name)}
    if tool.permission_env:
        block = os.environ.get(tool.permission_env, "")
        if not block and os.environ.get("FACTORY_OPENCODE_PERMISSIONS", "on") != "off":
            block = permission_block(allowed, protected, [*writable, *readable], web=web, guarded=guarded,
                                     walled=walled)
        env[tool.permission_env] = block
    argv = list(tool.command) + list(tool.offline if offline else tool.online)
    if session and tool.resume:
        at = len(tool.help) - 1                      # after the binary and its subcommand
        argv[at:at] = [word.replace("{session}", session) for word in tool.resume]
    if tool.allow_list:
        argv += ["--allowed-tools", f"Read,Write,Edit,Glob,Grep,Skill,{WEB_TOOLS + ',' if web else ''}{allowed}"]
    if tool.add_dirs in ("all", "writable"):
        for folder in [*writable, *(readable if tool.add_dirs == "all" else ())]:
            argv += ["--add-dir", folder]
    if tool.deny and (protected or guarded or walled):
        argv += ["--disallowedTools", ",".join([*(f"Edit(//{d.lstrip('/')}/**)" for d in protected),
                                                *(f"Edit(//{g.lstrip('/')})" for g in (*guarded, *walled))])]
    argv += isolation_args(tool, web)
    if model:
        argv += [tool.model_flag, model]
    if effort and tool.effort:
        argv += [word.replace("{level}", effort) for word in tool.effort]
    argv += shlex.split(os.environ.get(tool.args_env, ""))
    return env, argv


def tool_invocation(tool: Tool, model: str = "", writable: typing.Sequence[str] = (),
                    readable: typing.Sequence[str] = (), protected: typing.Sequence[str] = (), allowed: str = "",
                    guarded: typing.Sequence[str] = ()) -> str:
    """The same command line as shell words for a caller to `eval`, with the prompt left as `"$prompt"` — the
    caller's variable, never text quoted here."""
    env, argv = tool_command(tool, model, writable, readable, protected, allowed, guarded=guarded)
    words = [f"{name}={shlex.quote(value)}" for name, value in env.items()] + [shlex.quote(w) for w in argv]
    return " ".join(words + ['"$prompt"'])


def tools_shell() -> typing.Optional[typing.List[str]]:
    """The tool table as the runner reads it at its start: the names, each tool's skill folder, usage format,
    extra-flags variable and model flag, as `<tool>:<value>` words — every one checked to be a plain word."""
    bad = [w for t in TOOLS for w in (t.name, t.skills, t.usage, t.args_env, t.model_flag) if not TOOL_WORD.fullmatch(w)]
    if bad:
        print(f"factory-cli: the tool table holds a value the runner cannot take as a word: {', '.join(bad)}",
              file=sys.stderr)
        return None
    def pairs(field: str) -> str:
        return "' " + " ".join(f"{t.name}:{getattr(t, field)}" for t in TOOLS) + " '"
    return [f"TOOL_NAMES=({' '.join(t.name for t in TOOLS)})", f"TOOL_SKILLS={pairs('skills')}",
            f"TOOL_USAGE={pairs('usage')}", f"TOOL_ARGS_ENV={pairs('args_env')}",
            f"TOOL_MODEL_FLAG={pairs('model_flag')}", f"TOOL_SKILL_DIRS=({' '.join(t.skills for t in TOOLS)})",
            f"TOOL_PLUGIN_DIRS=({' '.join(t.skills for t in TOOLS if t.plugins)})"]


TOOL_WORD = re.compile(r"[A-Za-z0-9_.-][A-Za-z0-9_./-]*")
