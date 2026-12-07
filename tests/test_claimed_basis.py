"""#90: a record's claimed basis survives integration without granting authority.

An ai-inferred proposal may carry records the owner stated and records the
agent inferred. Integration still normalises both to derived basis (an agent
cannot promote itself, and approval does not promote inference), but each
provenance entry now keeps the basis the record claimed as submitted, so a
committed consumer can tell them apart without reading proposals. The claim
travels through commit, history, export and trusted replay, and cannot be
edited afterwards outside a reviewed transition.
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_proposal_coverage import first_proposal
import test_service
from test_service import requirement

from scl.governance import verify_transition
from scl.model import load_model
from scl.service import ModelService, execute
from scl.storage import json_bytes


def mixed_changes():
    stated = requirement('Owner stated rule')
    stated['metadata']['basis'] = 'stated'
    inferred = requirement('Agent inferred rule')
    inferred['metadata']['basis'] = 'inferred'
    changes = []
    for record in (stated, inferred):
        record = dict(record, type='Requirement')
        changes.append({'op': 'add_record', 'record': record})
        rid = 'requirement-' + record['name'].lower().replace(' ', '-')
        changes.append({'op': 'add_relationship', 'relationship': {
            'type': 'specifies', 'from': rid, 'to': 'model-a', 'rationale': 'Constrains the model.'}})
    return changes


def last(record):
    return record['metadata']['provenance'][-1]


class ClaimedBasisTests(unittest.TestCase):
    """Borrows only the 2.0.0 seed project and approval helpers from test_service."""
    _base = test_service.ServiceTests
    setUp, tearDown, call, approve, commit = _base.setUp, _base.tearDown, _base.call, _base.approve, _base.commit

    def submit(self, changes, origin='ai-inferred'):
        result = self.call('propose_change', title='Mixed basis', changes=changes,
                           expected_revision=self.revision, origin=origin, author='agent')
        self.assertEqual(result['data']['validation_status'], 'valid', result)
        return result['data']['proposal_id']

    def test_mixed_basis_stays_distinguishable_after_commit(self):
        base = Path(self.temp.name) / 'base'
        shutil.copytree(self.root, base)
        self.commit(self.submit(mixed_changes()))
        nodes = load_model(self.root).by_id
        stated, inferred = nodes['requirement-owner-stated-rule'], nodes['requirement-agent-inferred-rule']
        # Neither is promoted: committed basis and original_basis are unchanged.
        for node in (stated, inferred):
            self.assertEqual(node['metadata']['basis'], 'derived')
            self.assertEqual(last(node)['original_basis'], 'inferred')
            self.assertEqual(last(node)['origin'], 'ai-inferred')
            self.assertEqual(last(node)['reviewer'], 'test-reviewer')
        # The record-specific claim is what tells them apart.
        self.assertEqual(last(stated)['claimed_basis'], 'stated')
        self.assertEqual(last(inferred)['claimed_basis'], 'inferred')
        history = self.call('get_history', id='requirement-owner-stated-rule')
        self.assertIn('"claimed_basis": "stated"', json.dumps(history))
        exported = json.dumps(self.call('export_model'))
        self.assertIn('"claimed_basis": "stated"', exported)
        self.assertIn('"claimed_basis": "inferred"', exported)
        self.assertEqual(verify_transition(base, self.root, self.verifier), [])

    def test_editing_the_claim_after_commit_is_rejected_by_trusted_replay(self):
        base = Path(self.temp.name) / 'base'
        shutil.copytree(self.root, base)
        self.commit(self.submit(mixed_changes()))
        forged = False
        for path in (self.root / 'knowledge/nodes').glob('*.json'):
            nodes = json.loads(path.read_text())
            for node in nodes:
                if node['id'] == 'requirement-agent-inferred-rule':
                    last(node)['claimed_basis'] = 'stated'
                    forged = True
            path.write_bytes(json_bytes(nodes))
        self.assertTrue(forged)
        self.assertEqual(verify_transition(base, self.root, self.verifier)[0].rule, 'governance.unsigned')

    def test_an_agent_update_claiming_stated_is_not_promoted(self):
        self.commit(self.submit(mixed_changes(), origin='human-authored'))
        self.revision = self.call('get_model_revision')['model_revision']
        before = load_model(self.root).by_id['requirement-agent-inferred-rule']
        self.assertEqual(before['metadata']['basis'], 'derived')
        result = self.call('update_requirement', record_id='requirement-agent-inferred-rule',
                           patch={'metadata': {**before['metadata'], 'basis': 'stated'}},
                           expected_revision=self.revision)
        self.assertEqual(result['data']['validation_status'], 'valid', result)
        self.commit(result['data']['proposal_id'])
        node = load_model(self.root).by_id['requirement-agent-inferred-rule']
        self.assertEqual(node['metadata']['basis'], 'derived')
        self.assertEqual(last(node)['claimed_basis'], 'stated')
        self.assertEqual(last(node)['original_basis'], 'derived')
        history = json.dumps(self.call('get_history', id='requirement-agent-inferred-rule'))
        self.assertIn('"claimed_basis": "inferred"', history)

    def test_human_authored_control_keeps_stated(self):
        self.commit(self.submit(mixed_changes(), origin='human-authored'))
        nodes = load_model(self.root).by_id
        stated, inferred = nodes['requirement-owner-stated-rule'], nodes['requirement-agent-inferred-rule']
        self.assertEqual(stated['metadata']['basis'], 'stated')
        self.assertEqual(last(stated)['claimed_basis'], 'stated')
        self.assertEqual(inferred['metadata']['basis'], 'derived')
        self.assertEqual(last(inferred)['claimed_basis'], 'inferred')


class ClaimedBasisJournalTests(unittest.TestCase):
    """The same claim on a 2.1.0 project, whose authoring lives in the journal."""

    def test_claim_survives_on_metamodel_2_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'product'
            root.mkdir()
            made = execute(root, 'bootstrap_project', model='knowledge', metamodel_version='2.1.0', model_id='claimed-basis')
            changes = first_proposal()
            for change in changes:
                if change.get('record', {}).get('id') == 'intent-left':
                    change['record']['metadata'].update(basis='inferred', inference='Agent inferred this purpose.')
            service = ModelService(root)
            proposed = service.execute('propose_change', title='Mixed', changes=changes, expected_revision=made['model_revision'],
                                       origin='ai-inferred', author='agent')
            pid = proposed['data']['proposal_id']
            self.assertEqual(proposed['data']['validation_status'], 'valid', proposed)
            self.assertEqual(service.execute('approve_change', proposal_id=pid, identity='reviewer',
                                             expected_revision=made['model_revision'])['status'], 'ok')
            self.assertEqual(service.execute('commit_change', proposal_id=pid, expected_revision=made['model_revision'])['status'], 'ok')
            nodes = load_model(root).by_id
            self.assertEqual(last(nodes['intent-root'])['claimed_basis'], 'stated')
            self.assertEqual(last(nodes['intent-left'])['claimed_basis'], 'inferred')
            for rid in ('intent-root', 'intent-left'):
                self.assertEqual(nodes[rid]['metadata']['basis'], 'derived')
            history = json.dumps(service.execute('get_history', id='intent-root'))
            self.assertIn('"claimed_basis": "stated"', history)



if __name__ == '__main__':
    unittest.main()
