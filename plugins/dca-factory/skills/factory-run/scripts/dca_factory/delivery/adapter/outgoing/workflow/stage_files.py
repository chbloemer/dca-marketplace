"""The workflow's stages as Markdown files, one per stage — `workflow/stages/<name>.md` beside the package, installed
with it as `.agents/factory/workflow/`. The front matter holds what the factory reads, the body what a person reads:

    ---
    name: build
    order: 3
    hand_over: build.md
    window: builder
    kinds:
    - story
    - task
    traits:
    - gated
    - in_order
    - lists
    commands:
    - architecture
    sizes:
    - build.md
    takes:
      code-defect: story task
    raises:
    - test-defect
    shell:
    - git rm
    carries:
    - brief
    - needs_human
    - back
    ---

    # build

    Writes the production code that turns the story's red tests green, with the smallest change that works.

`order` places the stage in the workflow; the run order's steps come first, the steps after it (adopt, integrate) last.
`takes` routes a refusal class to the stage for the kinds named, `raises` the classes its hand-over may name
(`back: <class>`), `shell` the commands its shell has beyond every stage's, `carries` the fields of its hand-over's
block — the facts the factory reads of the hand-over, its prose never. What holds for every stage — the shell all
of them have, the classes routed to no stage (`routes:`, `person` or `round`) and what each class means
(`classes:`) — is the front matter of `every-stage.md` beside the folder.
The repository's adapter for now — another one (a project's folder, a database) can take its place."""

from __future__ import annotations

import os
import typing

from ....domain.model.reach import ShellHead
from ....domain.model.stage import (Elsewhere, HandOver, HandOverField, RefusalClass, StageCommandKey, Role, Stage,
                                    StageName, StageText, StoryKind, Taken, Trait, Window)
from ....domain.model.workflow import DELIVERY, Meaning, Routed, Routing, Workflow, WorkflowName
from ....domain.model.workflow_rule import Written
from ....application.shared.workflow_repository import WorkflowRepository
from .....sharedkernel.adapter.outgoing.markdown.front_matter import parse_front, read_front_matter, read_text
from .rule_files import listed
from .....sharedkernel.adapter.outgoing.platform.files import write_utf8
from .....sharedkernel.adapter.outgoing.platform.paths import relative

#: The line in a stage's body after which its frame starts — what it is told, its rules by marker.
FRAME = "<!-- frame: what the stage is told, each rule by its marker -->"
#: What every stage is told, beside the stages' folder.
EVERY_STAGE = "every-stage.md"

#: The stages beside the package: `scripts/workflow/stages` in the plugin, `.agents/factory/workflow/stages` installed.
FOLDER = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "..", "..",
                                       "workflow", "stages"))


class StageFiles(WorkflowRepository):
    """The workflow's repository (`WorkflowRepository`) over a folder of Markdown files, one per stage — the folder
    holds the one workflow every story runs, `delivery`."""

    def __init__(self, folder: str = FOLDER) -> None:
        self._folder = folder

    def find_by_id(self, aggregate_id: WorkflowName) -> typing.Optional[Workflow]:
        if aggregate_id != DELIVERY or not os.path.isdir(self._folder):
            return None
        read = [self._read(os.path.join(self._folder, name)) for name in sorted(os.listdir(self._folder))
                if name.endswith(".md")]
        if not read:
            return None
        places = [place for place, _ in read]
        twice = sorted({p for p in places if places.count(p) > 1})
        if twice:
            raise ValueError(f"{self._folder}: several stages at order {', '.join(map(str, twice))}")
        stages = [stage for _, stage in sorted(read, key=lambda r: r[0])]
        every = os.path.join(os.path.dirname(self._folder), EVERY_STAGE)
        text = read_text(every) if os.path.isfile(every) else ""
        front, body = parse_front(text, every) if text.startswith("---") else ({}, text)
        frame = body.split(FRAME, 1)[-1].strip("\n") if body else ""
        return Workflow.restore(aggregate_id, stages, {s.name: self._written(s.name) for s in stages},
                                StageText(frame) if frame else None, routing_of(front))

    def save(self, aggregate: Workflow) -> Workflow:
        if aggregate.id != DELIVERY:
            raise ValueError(f"workflow {aggregate.id.value}: this folder holds the delivery workflow alone")
        os.makedirs(self._folder, exist_ok=True)
        names = {s.name.value for s in aggregate.stages}
        for name in os.listdir(self._folder):
            if name.endswith(".md") and name[:-3] not in names:
                os.remove(os.path.join(self._folder, name))
        for place, stage in enumerate(aggregate.stages, 1):
            write_utf8(self._path_of(stage.name), self.text(stage, place))
        every = os.path.join(os.path.dirname(self._folder), EVERY_STAGE)
        head = routing_text(aggregate.routing) if aggregate.routing is not None else ""
        if aggregate.every_stage is not None or head:
            told = f"\n\n{FRAME}\n\n{aggregate.every_stage.value}" if aggregate.every_stage is not None else ""
            write_utf8(every, f"{head}# What every stage is told{told}\n")
        elif os.path.isfile(every):
            os.remove(every)
        found = self.find_by_id(aggregate.id)
        assert found is not None
        return found

    def delete_by_id(self, aggregate_id: WorkflowName) -> None:
        if aggregate_id == DELIVERY and os.path.isdir(self._folder):
            for name in os.listdir(self._folder):
                if name.endswith(".md"):
                    os.remove(os.path.join(self._folder, name))

    def _path_of(self, name: StageName) -> str:
        return os.path.join(self._folder, f"{name.value}.md")

    def _written(self, name: StageName) -> Written:
        """The stage's file as a person finds it — below the folder that holds the workflow."""
        return Written(relative(self._path_of(name), os.path.dirname(os.path.dirname(self._folder))))

    def _read(self, path: str) -> typing.Tuple[int, Stage]:
        front, body = read_front_matter(path)
        file_name = os.path.splitext(os.path.basename(path))[0]
        name = str(front.get("name") or file_name)
        if name != file_name:
            raise ValueError(f"{path}: its name is {name} — the file is named after the stage")
        order = str(front.get("order") or "")
        if not order.isdigit():
            raise ValueError(f"{path}: order {order!r} — the stage's place, a number")
        hand_over, window = front.get("hand_over"), front.get("window")
        return int(order), Stage(
            StageName(name), HandOver(str(hand_over)) if hand_over else None, Window(str(window)) if window else None,
            frozenset(StoryKind(k) for k in listed(front.get("kinds"))),
            frozenset(Trait(t) for t in listed(front.get("traits"))),
            tuple(StageCommandKey(c) for c in listed(front.get("commands"))),
            tuple(HandOver(h) for h in listed(front.get("sizes"))), about_of(body.split(FRAME, 1)[0], name),
            frame_of(body), Role(str(front["role"])) if front.get("role") else None,
            tuple(Taken(RefusalClass(refusal), frozenset(StoryKind(k) for k in str(kinds).replace(",", " ").split()))
                  for refusal, kinds in mapped(front.get("takes"), path, "takes").items()),
            tuple(RefusalClass(r) for r in listed(front.get("raises"))),
            tuple(ShellHead(h) for h in listed(front.get("shell"))),
            tuple(HandOverField(f) for f in listed(front.get("carries"))))

    @staticmethod
    def text(stage: Stage, place: int) -> str:
        """The stage's file: the front matter the factory reads, the body a person reads."""
        lines = ["---", f"name: {stage.name.value}"] + ([f"role: {stage.role.value}"] if stage.role else []) + [
            f"order: {place}"]
        if stage.hand_over is not None:
            lines.append(f"hand_over: {stage.hand_over.value}")
        if stage.window is not None:
            lines.append(f"window: {stage.window.value}")
        for key, values in (("kinds", [k.value for k in StoryKind if k in stage.kinds]),
                            ("traits", [t.value for t in Trait if t in stage.traits]),
                            ("commands", [c.value for c in stage.commands]),
                            ("sizes", [h.value for h in stage.sizes])):
            if values:
                lines += [f"{key}:"] + [f"- {v}" for v in values]
        if stage.takes:
            lines += ["takes:"] + [f"  {t.refusal.value}: {' '.join(k.value for k in StoryKind if k in t.kinds)}"
                                   for t in stage.takes]
        for key, values in (("raises", [r.value for r in stage.raises]), ("shell", [h.value for h in stage.shell]),
                            ("carries", [f.value for f in stage.carries])):
            if values:
                lines += [f"{key}:"] + [f"- {v}" for v in values]
        lines += ["---", "", f"# {stage.name.value}", ""]
        if stage.about is not None:
            lines += [stage.about.value, ""]
        if stage.frame is not None:
            lines += [FRAME, "", stage.frame.value, ""]
        return "\n".join(lines)


def mapped(value: typing.Any, path: str, key: str) -> typing.Dict[str, str]:
    """A front-matter map (`key:` and indented `name: value` lines) — {} where the key is absent."""
    if not value:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{path}: `{key}:` is a map — indented `name: value` lines under it")
    return {str(k): str(v) for k, v in value.items()}


def routing_of(front: typing.Mapping[str, typing.Any]) -> typing.Optional[Routing]:
    """What `every-stage.md` says for every stage at once: its shell, the classes routed to no stage, what each class
    means — None where its front matter says none of it: such a workflow routes no refusal class."""
    if not any(front.get(key) for key in ("shell", "routes", "classes")):
        return None
    return Routing(tuple(ShellHead(h) for h in listed(front.get("shell"))),
                   tuple(Routed(RefusalClass(r), Elsewhere(to))
                         for r, to in mapped(front.get("routes"), EVERY_STAGE, "routes").items()),
                   tuple(Meaning(RefusalClass(r), StageText(words))
                         for r, words in mapped(front.get("classes"), EVERY_STAGE, "classes").items()))


def routing_text(routing: Routing) -> str:
    """The front matter of `every-stage.md` for <routing> — "" for one that says nothing."""
    lines = []
    if routing.shell:
        lines += ["shell:"] + [f"- {h.value}" for h in routing.shell]
    if routing.elsewhere:
        lines += ["routes:"] + [f"  {r.refusal.value}: {r.to.value}" for r in routing.elsewhere]
    if routing.meanings:
        lines += ["classes:"] + [f"  {m.refusal.value}: {m.words.value}" for m in routing.meanings]
    return "---\n" + "\n".join(lines) + "\n---\n\n" if lines else ""


def about_of(body: str, name: str) -> typing.Optional[StageText]:
    """The body's prose under its `# <name>` heading, its lines joined — None where it says nothing."""
    lines = [line.strip() for line in body.splitlines()]
    said = " ".join(line for line in lines if line and line != f"# {name}")
    return StageText(said) if said else None


def frame_of(body: str) -> typing.Optional[StageText]:
    """The body after its frame line, as written — None where it has none."""
    if FRAME not in body:
        return None
    frame = body.split(FRAME, 1)[1].strip("\n")
    return StageText(frame) if frame else None
