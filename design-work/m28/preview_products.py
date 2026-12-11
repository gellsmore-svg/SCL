"""Preview committed consumer proposals through the reviewed local SCL service."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src/tooling"))

from scl.service import ModelService  # noqa: E402


def revision(root: Path) -> str:
    return subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip()


def preview(root: Path) -> dict:
    if subprocess.check_output(["git", "-C", root, "diff", "--name-only", "HEAD"], text=True).strip():
        raise ValueError(f"Expected committed review material in {root}")
    service = ModelService(root)
    base = service.execute("get_context")
    proposals = []
    for path in sorted((root / ".scl/proposals").glob("*.json")):
        if json.loads(path.read_text())["state"] not in {"proposed", "approved"}:
            continue
        result = service.execute("preview_change", proposal_id=path.stem, limit=1)
        data = result.get("data") or {}
        coverage = service.execute("get_intent_coverage", proposal_id=path.stem, limit=100)
        proposals.append({
            "proposal_id": path.stem,
            "proposal_revision": data.get("proposal_revision"),
            "candidate": (data.get("approval_payload") or {}).get("candidate_revision"),
            "validation": data.get("validation_status") or result["status"],
            "findings": result["findings"] + (data.get("validation_findings") or []),
            "approval_verified": data.get("approval_verified"),
            "coverage_status": coverage["status"],
            "intents": ((coverage.get("data") or {}).get("intents") or {}).get("total"),
        })
    return {"product_revision": revision(root), "model_revision": base["model_revision"],
            "context_status": base["status"], "proposals": proposals}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("products", type=Path, nargs="+")
    args = parser.parse_args()
    results = {path.resolve().name.removeprefix("m28-"): preview(path.resolve()) for path in args.products}
    print(json.dumps({"service": revision(ROOT), "products": results}, indent=2))


if __name__ == "__main__":
    main()
