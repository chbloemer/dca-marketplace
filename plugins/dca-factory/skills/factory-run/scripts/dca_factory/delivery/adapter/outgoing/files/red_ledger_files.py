"""The red ledger as a file (WP-243 #23): what proves each test of a story was seen failing — one line per proof,
`<test>\\t<digest of its file>\\t<kind>`, appended and never rewritten. This module is the ledger's one writer: no other
module names the file, and its only write is an append of the proofs the record does not hold yet. A record written
before the kinds (`<test>\\t<digest>`, or the test alone) reads as it always did."""

from __future__ import annotations

import os
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.platform.files import append_utf8
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir
from ....domain.model.story_state import Detail
from ....domain.model.story_words import Selector
from ....domain.model.test_identity import ProofKind, RedEntry, RedRecord
from .story_layout import file_digest

#: The ledger's name in a story's evidence folder — named here and nowhere else (`architecture.py` holds it).
RED_LEDGER = ".tests-red"


def ledger_path(runs: str, story: str) -> typing.Optional[str]:
    """Where the story's ledger lies, or None without a run folder or a story."""
    return os.path.join(evidence_dir(runs, story), RED_LEDGER) if runs and story else None


def has_ledger(runs: str, story: str) -> bool:
    """Whether the story has a ledger at all."""
    path = ledger_path(runs, story)
    return bool(path and os.path.isfile(path))


def red_record(runs: str, story: str) -> RedRecord:
    """Every proof the ledger holds, in the order it was appended."""
    path = ledger_path(runs, story)
    entries: typing.List[RedEntry] = []
    if path and os.path.isfile(path):
        for line in read_text(path).splitlines():
            parts = line.strip().split("\t")
            if not parts[0]:
                continue
            digest = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
            try:
                kind = ProofKind(parts[2].strip()) if len(parts) > 2 else ProofKind.RED
            except ValueError:
                kind = ProofKind.RED
            entries.append(RedEntry(Selector(parts[0]), Detail(digest) if digest else None, kind))
    return RedRecord(tuple(entries))


def proofs_of(cwd: str, tests: typing.Iterable[typing.Tuple[str, ProofKind]],
              located: typing.Mapping[str, typing.Optional[str]]) -> typing.List[RedEntry]:
    """Each test's proof, bound to the digest of its file as it is now — None where no file was located."""
    proofs = []
    for selector, kind in tests:
        test_file = located.get(selector)
        full = os.path.join(cwd, test_file) if test_file else None
        digest = file_digest(full) if full and os.path.isfile(full) else None
        proofs.append(RedEntry(Selector(selector), Detail(digest) if digest else None, kind))
    return proofs


def append_proofs(runs: typing.Optional[str], story: typing.Optional[str], proofs: typing.Iterable[RedEntry]) -> None:
    """The ledger's one write: the proofs it does not hold yet, appended. An earlier proof is never taken back — a
    run that saw a subset, or none, leaves every line before it as it was."""
    path = ledger_path(runs or "", story or "")
    if not path:
        return
    added = red_record(runs or "", story or "").adding(proofs)
    if not added:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    append_utf8(path, "".join(f"{p.test.value}\t{p.digest.value if p.digest else ''}\t{p.kind.value}\n" for p in added))


def moved_tests(cwd: str, record: RedRecord, located: typing.Mapping[str, str]) -> typing.List[str]:
    """The located tests the record names whose file is in a version it proves none for."""
    return [test.value for test in sorted(record.tests(), key=lambda t: t.value)
            if located.get(test.value) and os.path.isfile(os.path.join(cwd, located[test.value]))
            and not record.proves(test, Detail(file_digest(os.path.join(cwd, located[test.value]))))]


def proven_digests(record: RedRecord) -> typing.FrozenSet[str]:
    """Every file version the record proves a test for."""
    return frozenset(e.digest.value for e in record.entries if e.digest is not None)
