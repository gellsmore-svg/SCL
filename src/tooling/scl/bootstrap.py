"""Create the minimal empty SCL project (#75).

Writes exactly what the service needs to start: imk.json, the model
directory with the shipped metamodel and empty node and relationship arrays,
and the question register header. No canonical record is written. It refuses
to touch an existing project, a non-empty model directory or an existing
register, and removes what it wrote if any write fails.
"""
from __future__ import annotations

import json
from pathlib import Path, PurePosixPath

from scl.contracts import ServiceError
from scl.model import MODEL_ID

METAMODELS = {"2.0.0": "iomr-evolved-2.0.0.json", "2.1.0": "iomr-evolved-2.1.0.json"}
_RESERVED = {".git", ".scl", "meta"}


def shipped_metamodel(version: str) -> bytes:
    name = METAMODELS.get(version)
    if name is None:
        raise ServiceError("bootstrap.version", f"metamodel_version must be one of {', '.join(sorted(METAMODELS))}.")
    return (Path(__file__).resolve().parent / "metamodels" / name).read_bytes()


def bootstrap_project(root: Path, model: str = "knowledge", metamodel_version: str = "2.1.0",
                      model_id: str | None = None) -> dict:
    from scl.questions import render_questions

    root = Path(root)
    if not root.is_dir():
        raise ServiceError("bootstrap.root", "The project root must be an existing directory.")
    if (root / "imk.json").exists():
        raise ServiceError("bootstrap.exists", "This directory already has an SCL project (imk.json); nothing was written.")
    if not isinstance(model, str) or not model.strip():
        raise ServiceError("bootstrap.model", "model must be a relative directory path.")
    path = PurePosixPath(model.strip())
    if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] in _RESERVED or "\\" in model:
        raise ServiceError("bootstrap.model", "model must stay inside the project and outside meta/, .scl/ and .git/.")
    if model_id is not None and (not isinstance(model_id, str) or not MODEL_ID.fullmatch(model_id)):
        raise ServiceError("bootstrap.model_id", "model_id must be lowercase letters, digits, dots and hyphens.")
    metamodel = shipped_metamodel(metamodel_version)
    model_dir = root / path.as_posix()
    if model_dir.exists() and (not model_dir.is_dir() or any(model_dir.iterdir())):
        raise ServiceError("bootstrap.exists", "The model directory already exists and is not empty; nothing was written.")
    register = root / "meta" / "open-questions.md"
    if register.exists():
        raise ServiceError("bootstrap.exists", "meta/open-questions.md already exists; nothing was written.")
    config = {"metamodel": "iomr-evolved", "metamodelVersion": metamodel_version, "model": path.as_posix(),
              "sources": [], "expect": []}
    if model_id is not None:
        config["model_id"] = model_id
    files = {
        "imk.json": (json.dumps(config, indent=2) + "\n").encode(),
        f"{path.as_posix()}/metamodel.json": metamodel,
        f"{path.as_posix()}/nodes/records.json": b"[]\n",
        f"{path.as_posix()}/relationships/links.json": b"[]\n",
        "meta/open-questions.md": render_questions([]).encode(),
    }
    created_files, created_dirs = [], []
    try:
        for relative, payload in files.items():
            target = root / relative
            missing = [parent for parent in reversed(target.parents) if parent.is_relative_to(root) and not parent.exists()]
            for directory in missing:
                directory.mkdir()
                created_dirs.append(directory)
            with open(target, "xb") as handle:
                handle.write(payload)
            created_files.append(target)
    except BaseException:
        for target in reversed(created_files):
            target.unlink(missing_ok=True)
        for directory in reversed(created_dirs):
            try:
                directory.rmdir()
            except OSError:
                pass
        raise
    return {"created": sorted(files), "model": path.as_posix(), "model_id": model_id,
            "metamodel": {"name": "iomr-evolved", "version": metamodel_version}}
