"""Read an explicitly granted SCL context at one exact model revision."""

import argparse
import json
from pathlib import Path

from scl.service import ModelService


def read_context(service, *, model_revision, record_grants, question_grants, requested, realisation=None):
    """The calling host supplies grants. Return only the permitted projection."""
    requested = tuple(dict.fromkeys(requested))
    if not requested or len(requested) > 16 or not set(requested) <= record_grants:
        raise ValueError("Requested context is unavailable.")

    def query(operation, **params):
        result = service.execute(operation, **params)
        if result["status"] != "ok" or result["model_revision"] != model_revision:
            raise ValueError("Requested context is unavailable.")
        return result["data"]

    records = []
    for identifier in requested:
        reply = query("get_record", record_id=identifier, realisation=realisation)
        if reply.get("context", {}).get("complete") is False:
            raise ValueError("Requested context is unavailable.")
        node = reply["record"]
        records.append({key: node[key] for key in ("id", "type", "name", "description", "status") if key in node})
    questions = []
    if question_grants:
        offset = 0
        while offset is not None:
            page = query("list_questions", offset=offset, limit=100)["questions"]
            questions.extend(
                {key: q[key] for key in ("ID", "Question", "Status")}
                for q in page["items"] if q["ID"] in question_grants
            )
            offset = page["next_offset"]
    return {"revision": model_revision, "records": records, "questions": questions}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--allow-record", action="append", default=[])
    parser.add_argument("--allow-question", action="append", default=[])
    parser.add_argument("--realisation")
    parser.add_argument("record", nargs="+")
    args = parser.parse_args()
    print(json.dumps(read_context(
        ModelService(args.root), model_revision=args.revision, record_grants=set(args.allow_record),
        question_grants=set(args.allow_question), requested=args.record, realisation=args.realisation,
    ), ensure_ascii=False))


if __name__ == "__main__":
    main()
