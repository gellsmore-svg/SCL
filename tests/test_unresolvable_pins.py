"""Projection repair when exact archives remain legacy-partial."""
from hashlib import sha256
from unittest import TestCase

import test_metamodel_projection_patch as fixtures
from legacy_pins import archive, install_pin
from scl.domain import canonical
from scl.storage import JsonStorage

import scl.metamodel_patch as module


class LegacyProjectionTests(TestCase):
    setUp = fixtures.MetamodelProjectionPatchTests.setUp
    customise = fixtures.MetamodelProjectionPatchTests.customise
    plan = fixtures.MetamodelProjectionPatchTests.plan
    call = fixtures.MetamodelProjectionPatchTests.call

    def _legacy_pin(self, compatibility, realisation="realisation-research"):
        records = {"foundation-shared": {"id": "foundation-shared", "type": "Foundation"}}
        content = canonical({"records": records})
        revision = sha256(content).hexdigest()
        archives = self.root / "revisions"
        archives.mkdir(exist_ok=True)
        (archives / f"{revision}.json").write_bytes(content)
        install_pin(self.root, realisation, revision, compatibility=compatibility)

    def test_partial_legacy_pins_remain_visible_as_unchanged_refusals(self):
        self._legacy_pin("exact")
        self._legacy_pin("compatible", "realisation-book")
        self.customise()
        plan = self.plan()
        self.assertIsNotNone(plan["change"], plan["findings"])
        self.assertEqual(plan["unresolvable_pins"], ["realisation-book", "realisation-research"])

    def test_a_partially_resolved_realisation_with_a_nonlegacy_pin_stays_protected(self):
        self._legacy_pin("compatible")
        full_revision = archive(self.root)
        self.customise()
        loaded = JsonStorage(self.root).load()
        old = module.context_view(loaded, "realisation-research")
        link = next(link for link in loaded.relationships if link.get("pin"))
        additional = {**link, "pin": {**link["pin"], "revision": full_revision}}
        self.assertFalse(module._unchanged_legacy_refusal(loaded, [link, additional], old, old))
        self.assertFalse(module._unchanged_legacy_refusal(loaded, [link], old, {**old, "bodies": {}}))
