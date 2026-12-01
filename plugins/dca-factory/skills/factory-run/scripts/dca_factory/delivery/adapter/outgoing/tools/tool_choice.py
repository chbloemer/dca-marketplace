"""Which tool, model and effort a unit of a run starts with, what shell it may use and how long it may run — read from
the profile and the person's environment against the tool records.

A unit is what one process carries: the shared builder and verifier, a review, a separate stage, the integrate step.
The profile is asked again on every question: a person may edit it while a run waits.
"""

from __future__ import annotations

import os
import re
import shlex
import sys
import typing

from ....application.profile.profile_rules import command_heads, effort_for, first_word, model_for, tool_for
from .agents import isolation_args, TOOL
from ....application.delivery.pipeline_rules import decides
from ....application.shared.pipeline_workflow import workflow
from ....domain.model.reach import Reach
from ....domain.model.stage import StageName

Profile = typing.Mapping[str, typing.Any]

#: Where a tool ran past this many seconds, it is stopped (0: no limit) — FACTORY_STAGE_TIMEOUT, else the profile's
#: `stageTimeout:`. A number with `s`, `m` or `h`; a bare number is seconds.
TIMEOUT_UNITS = {"": 1, "s": 1, "m": 60, "h": 3600}

def seconds_of(text: typing.Any) -> typing.Optional[int]:
    """`90`, `90s`, `30m`, `2h` → seconds; None for anything else."""
    match = re.fullmatch(r"\s*(\d+)\s*([smh]?)\s*", str(text or ""))
    return int(match.group(1)) * TIMEOUT_UNITS[match.group(2)] if match else None


class ToolChoice:
    """The choices of one run: <profile> reads the profile as it stands, <py> and <gate> are how a stage calls the
    gate, <cli> the cli's path as a stage's prompt names it. `reach` is what the run it starts may reach — a stage's,
    or a request's while its skill runs."""

    def __init__(self, profile: typing.Callable[[], Profile], py: str, gate: str,
                 cli: typing.Callable[[], str] = lambda: ".agents/factory/factory-cli.py") -> None:
        self._profile = profile
        self._py = py
        self._gate = gate
        self._cli = cli
        self.reach = Reach.stage()

    @decides(
        "RUN-LIMIT-1",
        "RUN-LIMIT-2",
    )
    def stage_timeout(self, gate_installed: bool) -> int:
        given = os.environ.get("FACTORY_STAGE_TIMEOUT")
        if given is None:
            given = first_word(self._profile().get("stageTimeout", "")) if gate_installed else ""
        value = seconds_of(given) if given else 0
        if given and value is None:
            sys.stdout.flush()
            print(f"factory: the stage time limit '{given}' is no number of seconds (90, 90s, 30m, 2h) — no limit "
                  f"applies", file=sys.stderr, flush=True)
        return value or 0

    @staticmethod
    def isolated() -> bool:
        return os.environ.get("FACTORY_ISOLATION", "on") != "off"

    def isolation_flags(self, tool: str) -> str:
        if not self.isolated():
            return ""
        return (" ".join(shlex.quote(w) for w in isolation_args(TOOL[tool])) if tool in TOOL else "") + " "

    def heads(self, unit: str = "") -> typing.List[str]:
        """The commands the shell of <unit> may start, each with any arguments after it — one list the tool's allow-list
        and the prompt's words are both written from, so a command is allowed exactly where it is offered: the gate;
        the cli whole, or the flags the reach names; the factory's verbs it names; the profile's commands where it
        builds; the stage table's shell for the stages the unit carries (a stage, a window), a request's own heads."""
        reach, cli = self.reach, f"{self._py} {self._cli()}"
        heads = [f"{self._py} {self._gate}"]
        heads += [cli] if reach.cli_flags is None else [f"{cli} {f.value}" for f in reach.cli_flags]
        heads += [f"bash .agents/factory/factory.sh {verb.value}" for verb in reach.verbs]
        shell = workflow().shell(carried(unit)) if reach.builds else reach.shell_heads
        for head in (command_heads(self._profile()) if reach.builds else []) + [h.value for h in shell]:
            if head not in heads:
                heads.append(head)
        return heads

    def allowed_commands(self, unit: str = "") -> str:
        """The shell <unit> may use, as the tools' allow-lists name it (`heads`)."""
        return ",".join(f"Bash({head}:*)" for head in self.heads(unit))

    def offered(self, unit: str = "") -> str:
        """The shell <unit> may use, as its prompt offers it — the same heads as its allow-list, and how the tool
        checks a command against them."""
        return ("The shell you have without asking, each command with any arguments after it: "
                + ", ".join(f"`{head}`" for head in self.heads(unit))
                + ". One plain command per call, from where you work, with paths inside the project: the tool checks "
                  "every part of a command — a pipe into another command, `&&`, a loop, a variable or `$(…)`, a "
                  "redirect, a script on stdin, an absolute path — and refuses what is not listed before it runs, a "
                  "turn spent. Change files with the editor tools; read with Read, list with Glob, search with Grep.")

    def model_key(self, tool: str, stage: typing.Optional[str]) -> str:
        """The profile's model for the tool and stage, else the tool's default model; a custom command gets the
        profile's alone, since the default is a name of the tool's binary."""
        named = model_for(self._profile(), tool, (stage or "").split(":")[0])
        if named or os.environ.get("FACTORY_TOOL_CMD"):
            return named
        return TOOL[tool].default_model if tool in TOOL else ""

    @staticmethod
    def tool_args(tool: str) -> str:
        record = TOOL.get(tool)
        return os.environ.get(record.args_env, "") if record and record.args_env else ""

    def env_model(self, tool: str) -> str:
        match = re.search(r".*(?:^| )(?:-m|--model)[ =]([^ ]*)", self.tool_args(tool))
        return match.group(1) if match else ""

    def tool_for(self, unit: str, given: str) -> str:
        """The tool one unit runs with: `--tool` when the person named one for this run (FACTORY_TOOL_EXPLICIT), else
        the profile's `tool.<unit>` (a review `tool.review.<perspective>`, then `tool.review`), else `tool:`, else
        the run's tool."""
        if os.environ.get("FACTORY_TOOL_EXPLICIT") or os.environ.get("FACTORY_TOOL_CMD"):
            return given
        return tool_for(self._profile(), unit) or given

    def effort_choice(self, tool: str, unit: typing.Optional[str]) -> typing.Tuple[str, str]:
        """(level, note) — the reasoning effort of one unit: the profile's `effort.<tool>.<unit>`, else
        `effort.<tool>`; a `--effort`/`model_reasoning_effort` in FACTORY_<TOOL>_ARGS wins, and a tool that takes no
        effort gets a note, never a silent drop."""
        level = effort_for(self._profile(), tool, unit)
        if not level:
            return "", ""
        if re.search(r"(--effort|model_reasoning_effort)", self.tool_args(tool)):
            return "", f"overridden by FACTORY_{tool.upper()}_ARGS"
        if tool not in TOOL or not TOOL[tool].effort:
            return "", f"effort not applied — tool {tool} takes none"
        return level, ""

    def effort_field(self, tool: str, unit: str) -> str:
        level, note = self.effort_choice(tool, unit)
        if note:
            print(f"factory: effort for {unit}: {note}")
        return f"\teffort={level}" if level else (f"\teffort=no ({note})" if note else "")

    def tools_of_run(self, given: str) -> typing.List[str]:
        """Every tool this run may start: the given one and every `tool`/`tool.<unit>` the profile names."""
        named = {first_word(v) for k, v in self._profile().items() if (k == "tool" or k.startswith("tool.")) and v}
        return sorted({given} | {n for n in named if n})

    def model_choice(self, tool: str, stage: typing.Optional[str]) -> typing.Tuple[str, str]:
        """The model flag for one stage, and why a request does not become one: (flag words, note). The model is
        the project's choice, stated in the profile per tool and stage (`model.<tool>.<stage>`, falling back to
        `model.<tool>`), else the tool's `default_model`. A `--model`/`-m` in FACTORY_<TOOL>_ARGS wins — the person's local
        override — and the run says so. Exactly one model flag is ever passed."""
        requested = self.model_key(tool, stage)
        if not requested:
            return "", ""
        if os.environ.get("FACTORY_TOOL_CMD"):
            return "", "passed as FACTORY_MODEL to the custom command"
        if self.env_model(tool):
            return "", f"overridden by FACTORY_{tool.upper()}_ARGS ({self.env_model(tool)})"
        flag = TOOL[tool].model_flag if tool in TOOL else ""
        return (f"{flag} {requested}", "") if flag else ("", f"no model flag for tool {tool}")

    def model_flag(self, tool: str, stage: typing.Optional[str] = "") -> str:
        """The model a tool ran with, where its output does not say."""
        if stage and self.model_key(tool, stage) and not self.env_model(tool):
            return self.model_key(tool, stage)
        match = re.search(r".*(?:-m|--model)[ =]([^ ]*)", self.tool_args(tool))
        return match.group(1) if match else ""

    @staticmethod
    def usage_format(tool: str) -> str:
        if os.environ.get("FACTORY_TOOL_CMD"):
            return os.environ.get("FACTORY_USAGE_FORMAT") or "none"
        return (TOOL[tool].usage if tool in TOOL else "") or "none"


def carried(unit: str) -> typing.Tuple[StageName, ...]:
    """The stages a process unit carries: a stage, or every stage of a shared window (`builder`, `verifier`); none for
    a review or a request, which the shell every stage has serves."""
    names = {s.name.value for s in workflow().stages}
    if unit in names:
        return (StageName(unit),)
    return tuple(s.name for s in workflow().stages if s.window is not None and s.window.value == unit)
