"""What the unit cases share: the package on the path, and a throwaway project with epics, stories and a run folder.

The cases call the package's functions directly — no gate process, no runner — so they run in seconds and pin
down what the parsers, the story state and the schedule say today."""

import contextlib
import os
import sys
import tempfile

sys.dont_write_bytecode = True                              # the repository carries no __pycache__
SCRIPTS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..",
                                        "factory-run", "scripts"))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
os.environ.pop("FACTORY_HOME", None)                        # a case runs in no story's worktree

from dca_factory.infrastructure import schedule  # noqa: E402,F401
from dca_factory.infrastructure.workflow import load_workflow  # noqa: E402

load_workflow()                                   # the stages and the rules, as every composition root loads them
from dca_factory.infrastructure import cli as _cli  # noqa: E402

_cli.wire()                                         # every command line, as a cli call wires the one it needs
from dca_factory.delivery.adapter.outgoing.pipeline.stage_rows import stage_files  # noqa: E402
from dca_factory.delivery.adapter.outgoing.files import journal_files as journal
from dca_factory.sharedkernel.adapter.outgoing.profile import profile_files as profiles
from dca_factory.delivery.adapter.outgoing.files import story_layout as layout
from dca_factory.sharedkernel.adapter.outgoing.markdown import front_matter as markdown
from dca_factory.delivery.application.delivery.check_stage import Verdict
from dca_factory.delivery.adapter.outgoing.files.stage_evidence_files import StageEvidenceFiles, story_content
from dca_factory.delivery.adapter.outgoing.files.story_files import status_of
from dca_factory.delivery.domain.model.epic import EpicId
from dca_factory.delivery.domain.model.story import DeliveredOn, Delivery, Story, StoryId
from dca_factory.delivery.adapter.outgoing.files.story_layout import delivered_on, deliverer_of, named_kind


STORY = """---
id: {id}
status: {status}
depends_on: [{deps}]
---
# {title}

## Acceptance criteria
- shows-the-thing (happy path): the thing shows
"""


EPIC = """---
intent: widgets for everyone
goal: more widgets
metric: widgets shown
domain_contact: the-expert
depends_on: [{deps}]
---
# {epic}
"""


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


class Project:
    """A project in a temporary folder: `product/epics/` and `.dca-factory/runs/` under it, absolute paths."""

    def __init__(self, root):
        self.root = root
        self.epics = os.path.join(root, "product", "epics")
        self.runs = os.path.join(root, ".dca-factory", "runs")
        os.makedirs(self.epics)
        os.makedirs(self.runs)

    def epic(self, name, deps=()):
        return write(os.path.join(self.epics, name, layout.EPIC_FILE), EPIC.format(epic=name, deps=", ".join(deps)))

    def story(self, story_id, epic="sample", status="approved", deps=(), text=None):
        if not os.path.isfile(os.path.join(self.epics, epic, layout.EPIC_FILE)):
            self.epic(epic)
        body = text if text is not None else STORY.format(id=story_id, status=status, deps=", ".join(deps),
                                                          title=story_id)
        return write(os.path.join(self.epics, epic, story_id, layout.STORY_FILE), body)

    def handover(self, story_id, stage, text=None):
        """A stage's hand-over file under the run folder, as the stage would leave it."""
        name = stage_files()[stage]
        return write(os.path.join(self.runs, story_id, name), text if text is not None else f"# {stage}\n")

    def run_file(self, story_id, name, text=""):
        return write(os.path.join(self.runs, story_id, name), text)

    def evidence(self, story_id, name, text=""):
        return write(os.path.join(profiles.evidence_dir(self.runs, story_id), name), text)

    def wrote(self, story_id, stage, at=None):
        """The journal's `wrote` event for the hand-over as it is on disk now."""
        name = stage_files()[stage]
        digest = layout.file_digest(os.path.join(self.runs, story_id, name))
        return journal.journal_append(self.runs, story_id, "wrote", name, f"sha={digest}", at=at)

    def write_and_journal(self, story_id, stage, text=None, at=None):
        self.handover(story_id, stage, text)
        return self.wrote(story_id, stage, at=at)

    def state_of(self, story_id):
        path = layout.find_story(self.epics, story_id)
        front, _body = markdown.read_front_matter(path)
        return schedule.story_state(self.root, self.runs, story_id, front, path)


@contextlib.contextmanager
def held_to(contract):
    """The places read from a profile that declares <contract> — a hand-over of a story held to it is read as then."""
    kept = dict(profiles.DECLARED)
    profiles.DECLARED["contract"] = str(contract)
    try:
        yield
    finally:
        profiles.DECLARED.clear()
        profiles.DECLARED.update(kept)


@contextlib.contextmanager
def project():
    """A project, and the process working in it — the pipeline reads its places relative to the project."""
    here = os.getcwd()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
        os.chdir(root)
        try:
            yield Project(os.path.realpath(root))
        finally:
            os.chdir(here)


def verdict(findings=()):
    """A gate run's verdict holding a domain check's findings, as the gate reports them."""
    result = Verdict()
    result.take(findings)
    return result


def evidence(root, runs):
    """The evidence of the project <root> with its run folder <runs>, as a gate run reads it."""
    return StageEvidenceFiles(root, runs, profiles.place("epics"), {})


def gate_story(story_id, path="", front=None, body="", criteria=(), releasing=None):
    """The story under a gate, read off its front matter and its body (no criteria)."""
    front = front or {}
    on = delivered_on(front)
    delivery = Delivery(DeliveredOn(on), deliverer_of(front)) if on or front.get("delivered_by") else None
    return Story.restore(StoryId(story_id), EpicId(str(front.get("epic") or "")), status_of(front.get("status")),
                         delivery=delivery, named_kind=named_kind(front), content=story_content(front, body, criteria),
                         **({"releasing": releasing} if releasing is not None else {}))
