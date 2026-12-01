"""The install manifest, `.agents/factory/gate.installed`: what setup and update placed in the project, how and at
which version — one `field: value` per line, committed with the project, nothing machine-local in it.

    plugin: dca-factory
    version: <the pipeline's contract.VERSION>
    contract: <its contract.CONTRACT>
    files: <the pipeline files under .agents/factory/>
    sha256: <one hash over them, as the runner takes it>
    skills: <folder> <link|copy> <cache|checkout> <skill> <skill> …     (one line per tool folder)

A stamp from before the `skills:` lines reads as a manifest without placements; the installer reads those once from the
tools' folders (`PipelineInstaller.manifest`)."""

from __future__ import annotations

import os
import typing

from .....sharedkernel.adapter.outgoing.platform.files import read_utf8, write_utf8
from .....sharedkernel.adapter.outgoing.platform.paths import posix
from ....application.shared.pipeline_install import InstallManifest, Placement, SkillMode
from .pipeline_digest import STAMP


def folder_key(folder: str) -> str:
    """A tool folder as the manifest names it: relative to the project, with `/`."""
    return posix(os.path.normpath(folder))


def read_manifest(root: str = ".") -> InstallManifest:
    try:
        lines = read_utf8(os.path.join(root, STAMP)).splitlines()
    except OSError:
        return InstallManifest()
    fields: typing.Dict[str, str] = {}
    placements: typing.List[Placement] = []
    for line in lines:
        key, colon, value = line.partition(":")
        if not colon:
            continue
        if key == "skills":
            words = value.split()
            if len(words) >= 3 and words[1] in ("link", "copy"):
                placements.append(Placement(words[0], SkillMode(words[1]), words[2], tuple(words[3:])))
        else:
            fields[key] = value.strip()
    return InstallManifest(fields.get("version", ""), fields.get("contract", ""),
                           tuple(fields.get("files", "").split()), fields.get("sha256", ""), tuple(placements))


def write_manifest(manifest: InstallManifest, root: str = ".") -> None:
    """The manifest written whole: `<file>.new`, then put in place."""
    path = os.path.join(root, STAMP)
    text = (f"plugin: dca-factory\nversion: {manifest.version}\ncontract: {manifest.contract}\n"
            f"files: {' '.join(manifest.files)}\nsha256: {manifest.sha256}\n")
    text += "".join(f"skills: {' '.join((p.folder, p.mode.value, p.source) + p.names)}\n" for p in manifest.placements)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_utf8(path + ".new", text)
    os.replace(path + ".new", path)
