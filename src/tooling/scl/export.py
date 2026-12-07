"""Write generated artifacts. The model wins when they disagree."""

from __future__ import annotations

from pathlib import Path

import json
from pathlib import PurePosixPath

from scl.contracts import ServiceError
from scl.findings import Finding
from scl.model import Loaded
from scl.narrative import render_role, traceability

ROLES = ("developer", "tester", "power-user")
DEFAULT_LAYOUT = {"traceability": "TRACEABILITY.md", "requirements": "docs"}
_RESERVED = (".git", ".scl", "meta")


def generated_layout(config: dict | None) -> dict[str, str]:
    """Where generated documents go (#79): imk.json `generated`, else the defaults.

    `traceability` is a Markdown file and `requirements` a directory for the
    role narratives, both relative to the project. They may not leave the
    project or sit in the model, `meta/`, `.scl/` or `.git/`, and may not be a
    declared source. A bad layout is refused, never silently replaced.
    """
    config = config or {}
    chosen = config.get("generated", {})
    if not isinstance(chosen, dict) or set(chosen) - set(DEFAULT_LAYOUT):
        raise ServiceError("storage.path", "imk.json generated may set only traceability and requirements.")
    layout = dict(DEFAULT_LAYOUT)
    model = str(config.get("model") or "").strip("/")
    for key, value in chosen.items():
        if not isinstance(value, str) or not value.strip() or "\\" in value:
            raise ServiceError("storage.path", f"imk.json generated.{key} must be a relative path.")
        path = PurePosixPath(value)
        if path.is_absolute() or ".." in path.parts or (path.parts and path.parts[0] in _RESERVED) \
                or (model and (path.as_posix() == model or path.as_posix().startswith(model + "/"))):
            raise ServiceError("storage.path", f"imk.json generated.{key} must stay inside the project, outside the model, meta/, .scl/ and .git/.")
        if key == "traceability" and path.suffix != ".md":
            raise ServiceError("storage.path", "imk.json generated.traceability must be a Markdown file.")
        layout[key] = path.as_posix()
    paths = generated_paths(layout)
    for source in config.get("sources") or []:
        if isinstance(source, dict) and source.get("path") in paths:
            raise ServiceError("storage.path", f"Generated output {source.get('path')} would overwrite a declared source.")
    return layout


def role_paths(layout: dict[str, str], role: str) -> tuple[str, str]:
    directory = layout["requirements"].strip("/")
    prefix = "" if directory in ("", ".") else directory + "/"
    return f"{prefix}REQUIREMENTS-{role}.md", f"{prefix}REQUIREMENTS-{role}-appendix.md"


def generated_paths(layout: dict[str, str]) -> set[str]:
    paths = {layout["traceability"]}
    for role in ROLES:
        paths.update(role_paths(layout, role))
    return paths


def _root_layout(root: Path) -> dict[str, str]:
    try:
        config = json.loads((root / "imk.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        config = {}
    return generated_layout(config)


def generated_texts(loaded: Loaded, layout: dict[str, str] | None = None) -> dict[str, str]:
    layout = layout or dict(DEFAULT_LAYOUT)
    texts = {layout["traceability"]: traceability(loaded)}
    for role in ROLES:
        main, appendix = render_role(loaded, role)
        main_path, appendix_path = role_paths(layout, role)
        texts[main_path] = main
        if appendix:
            texts[appendix_path] = appendix
    return texts


def write_generated(root: Path, loaded: Loaded) -> dict[str, str]:
    layout = _root_layout(root)
    texts = generated_texts(loaded, layout)
    for relative, text in texts.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    for role in ROLES:
        relative = role_paths(layout, role)[1]
        if (root / relative).is_file() and relative not in texts:
            (root / relative).unlink()
    return texts


def generated_findings(root: Path, loaded: Loaded) -> list[Finding]:
    layout = _root_layout(root)
    expected = generated_texts(loaded, layout)
    findings = []
    for relative, text in expected.items():
        path = root / relative
        if not path.is_file():
            findings.append(Finding("model.source", f"missing generated {relative}"))
            continue
        if path.read_text(encoding="utf-8") != text:
            findings.append(Finding("model.source", f"{relative} does not match the model; regenerate it"))
    for role in ROLES:
        relative = role_paths(layout, role)[1]
        if relative not in expected and (root / relative).exists():
            findings.append(Finding("model.source", f"obsolete generated {relative}; regenerate it"))
    return findings
