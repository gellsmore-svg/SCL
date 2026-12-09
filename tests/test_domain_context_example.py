import runpy
import unittest
from pathlib import Path

from scl.service import ModelService


class DomainContextTest(unittest.TestCase):
    def test_exact_revision_and_explicit_host_allowlist(self):
        root = Path(__file__).resolve().parents[1]
        read_context = runpy.run_path(str(root / "examples/read_domain_context.py"))["read_context"]
        service = ModelService(root)
        revision = service.execute("get_model_revision")["model_revision"]
        identifier = service.execute("get_context")["data"]["projects"][0]["id"]
        params = dict(model_revision=revision, record_grants={identifier}, question_grants=set())
        result = read_context(service, requested=[identifier], **params)
        self.assertEqual(result["records"][0]["id"], identifier)
        self.assertEqual(result["questions"], [])
        with self.assertRaisesRegex(ValueError, "unavailable"):
            read_context(service, requested=["outside"], **params)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            read_context(service, requested=[identifier], **(params | {"model_revision": "stale"}))
