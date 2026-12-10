"""M2.7 candidate: legacy pins that already cannot be resolved do not block the projection patch."""
from unittest.mock import patch

from test_metamodel_projection_patch import MetamodelProjectionPatchTests
from legacy_pins import archive, install_pin

import scl.metamodel_patch as module

PARTIAL = {"rule": "revision.partial", "status": "partial"}


class UnresolvablePinTests(MetamodelProjectionPatchTests):
    def _pinned(self, compatibility):
        install_pin(self.root, "realisation-research", archive(self.root), compatibility=compatibility)
        self.customise()

    def test_unresolvable_before_and_after_is_reported_not_refused(self):
        for compatibility in ("compatible", "exact"):
            with self.subTest(compatibility=compatibility):
                self.setUp()
                self._pinned(compatibility)
                with patch.object(module, "context_view", lambda loaded, realisation: PARTIAL):
                    plan = self.plan()
                self.assertIsNotNone(plan["change"], plan["findings"])
                self.assertEqual(plan["unresolvable_pins"], ["realisation-research"])

    def test_a_pin_that_would_start_resolving_is_still_refused(self):
        self._pinned("exact")
        views = iter([PARTIAL, {"status": "resolved", "identity": "x"}])
        with patch.object(module, "context_view", lambda loaded, realisation: next(views)):
            plan = self.plan()
        self.assertIsNone(plan["change"])
        self.assertEqual(plan["findings"][0]["rule"], "metamodel.pin_semantics")


for _name in [n for n in dir(MetamodelProjectionPatchTests) if n.startswith("test_")]:
    if not hasattr(UnresolvablePinTests.__dict__, _name) and _name not in UnresolvablePinTests.__dict__:
        setattr(UnresolvablePinTests, _name, None)
del MetamodelProjectionPatchTests
