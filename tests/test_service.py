"""Graph, transactions, approval and trusted publication boundary integration tests."""
from copy import deepcopy
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src/tooling'))
from test_scl import mini_model, rel
from scl.contracts import ServiceError
from scl.approval import ReviewerApproval, verifier_from_environment
from scl.domain import canonical, digest
from scl.export import generated_findings, write_generated
from scl.governance import verify_transition
from scl.model import load_model, structural_findings
from scl.service import ModelService
from scl.storage import JsonStorage, json_bytes


def seed(root):
    model = root / 'knowledge'
    (model/'nodes').mkdir(parents=True)
    (model/'relationships').mkdir()
    config = {'model': 'knowledge', 'metamodel': 'iomr-evolved', 'metamodelVersion': '2.0.0', 'sources': []}
    (root/'imk.json').write_bytes(json_bytes(config))
    shutil.copy(ROOT/'meta/iomr-model/metamodel.json', model/'metamodel.json')
    fixture = mini_model()
    fixture.root = root
    fixture.model_location = "knowledge"
    (model/'nodes/domain.json').write_bytes(json_bytes(fixture.nodes[:4]))
    (model/'nodes/context.json').write_bytes(json_bytes(fixture.nodes[4:]))
    (model/'relationships/graph.json').write_bytes(json_bytes(fixture.relationships))
    write_generated(root, fixture)
    return root


def requirement(name='New rule'):
    return {'name': name, 'description': 'The system shall preserve the submitted reason.',
            'metadata': {'inference': 'Inferred from the requested reason preservation.',
                         'acceptance': 'Given a reason, when stored, then the exact reason can be read.'}}


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self._signers_env = os.environ.pop('SCL_ALLOWED_SIGNERS', None)
        self.temp = tempfile.TemporaryDirectory()
        self.root = seed(Path(self.temp.name)/'project')
        self.service = ModelService(self.root)
        self.verifier = self.service.approval
        self.revision = self.call('get_model_revision')['model_revision']

    def tearDown(self):
        self.temp.cleanup()
        if self._signers_env is not None:
            os.environ['SCL_ALLOWED_SIGNERS'] = self._signers_env

    def call(self, operation_name, **params):
        return self.service.execute(operation_name, **params)

    def propose(self, name='New rule'):
        result = self.call('add_requirement',record=requirement(name),parent_id='model-a',expected_revision=self.revision)
        self.assertEqual(result['status'],'ok',result)
        return result['data']

    def approve(self, proposal_id):
        preview = self.call('preview_change',proposal_id=proposal_id,reviewer='test-reviewer')
        self.assertEqual(preview['data']['validation_status'],'valid',preview)
        response = self.call('approve_change', proposal_id=proposal_id,identity='test-reviewer',expected_revision=self.revision)
        self.assertEqual(response['status'],'ok',response)
        return response

    def commit(self, proposal_id):
        self.approve(proposal_id)
        response = self.call('commit_change',proposal_id=proposal_id,expected_revision=self.revision)
        self.assertEqual(response['status'],'ok',response)
        return response

    def test_requirement_workflow_and_provenance(self):
        proposal = self.propose()
        self.assertEqual(proposal['validation_status'],'valid',proposal)
        self.assertNotIn('requirement-new-rule',load_model(self.root).by_id)
        self.commit(proposal['proposal_id'])
        loaded = load_model(self.root)
        self.assertEqual(structural_findings(loaded),[])
        self.assertEqual(generated_findings(self.root,loaded),[])
        self.assertIn('Source: knowledge', (self.root/'TRACEABILITY.md').read_text())
        node = loaded.by_id['requirement-new-rule']
        self.assertEqual(node['metadata']['basis'],'derived')
        self.assertEqual(node['metadata']['provenance'][0]['original_basis'],'inferred')
        self.assertEqual(node['metadata']['provenance'][0]['reviewer'],'test-reviewer')
        self.assertIn('inference',node['metadata'])
        self.assertTrue((self.root/'knowledge/nodes/domain.json').exists())
        self.assertFalse((self.root/'knowledge/nodes/records.json').exists())

    def test_default_approval_records_the_reviewer(self):
        self.service = ModelService(self.root)
        p = self.propose()
        response = self.call('approve_change',proposal_id=p['proposal_id'],identity='test-reviewer',expected_revision=self.revision)
        self.assertEqual(response['status'],'ok',response)
        self.assertTrue(response['data']['approval_verified'])

    def test_commit_requires_an_explicit_reviewer(self):
        p = self.call('add_requirement',record=requirement(),parent_id='model-a',expected_revision=self.revision,origin='human-authored')['data']
        blocked = self.call('commit_change',proposal_id=p['proposal_id'],expected_revision=self.revision)
        self.assertEqual(blocked['findings'][0]['rule'],'approval.required')
        empty = self.call('approve_change',proposal_id=p['proposal_id'],identity=' ',expected_revision=self.revision)
        self.assertEqual(empty['findings'][0]['rule'],'approval.invalid')
        self.approve(p['proposal_id'])
        committed = self.call('commit_change',proposal_id=p['proposal_id'],expected_revision=self.revision)
        self.assertEqual(committed['status'],'ok',committed)

    def test_invalid_candidate_preserves_canonical_bytes(self):
        before = self.service.storage.snapshot()
        result = self.call('link_records',type='delivers',source='requirement-a',target='intent-a',rationale='This is deliberately an illegal graph relationship.',expected_revision=self.revision)
        p = result['data']
        self.assertEqual(p['validation_status'],'invalid')
        self.assertIn('rel.legality',{f['rule'] for f in p['validation_findings']})
        self.assertEqual(before,self.service.storage.snapshot())
        self.assertEqual(self.call('commit_change',proposal_id=p['proposal_id'],expected_revision=self.revision)['status'],'error')

    def test_invalid_change_can_be_corrected(self):
        p = self.call('link_records',type='delivers',source='requirement-a',target='intent-a',rationale='This link must use an appropriate context relationship.',expected_revision=self.revision)['data']
        stored = self.call('get_proposal',proposal_id=p['proposal_id'])['data']['proposal']
        stored['changes'][0]['relationship']['type']='depends_on'
        updated=self.call('update_proposal',proposal_id=p['proposal_id'],changes=stored['changes'],expected_revision=self.revision,expected_proposal_revision=p['proposal_revision'])
        self.assertEqual(updated['data']['validation_status'],'valid',updated)
        self.commit(p['proposal_id'])

    def test_complete_multi_record_interaction(self):
        r = requirement('Interaction guard');r.update(type='Requirement',id='requirement-guard')
        result=self.call('add_model',record={'name':'New interaction','interaction':['system-system'],
            'description':'Record a reason between systems.', 'steps':[{'from':'system-a','to':'system-interaction','message':'reason'}],
            'metadata':{'inference':'Interaction inferred from the request.'}},parent_id='outcome-a',participants=['system-a','system-interaction'],
            related_changes=[{'op':'add_record','record':{'id':'system-interaction','type':'System','name':'Interaction system','description':'The receiving system in the proposed interaction.','metadata':{'inference':'A distinct receiving participant is proposed.'}}},{'op':'add_record','record':r},{'op':'add_relationship','relationship':rel('specifies','requirement-guard','model-new-interaction')}],expected_revision=self.revision)
        self.assertEqual(result['data']['validation_status'],'valid',result)
        self.commit(result['data']['proposal_id'])

    def test_whole_graph_coverage_blocks_locally_legal_removal(self):
        p=self.call('propose_change',title='Remove coverage',changes=[{'op':'remove_relationship','id':'requirement-a-specifies-model-a','reason':'Remove this link while leaving the model uncovered.'}],expected_revision=self.revision)['data']
        rules={f['rule'] for f in p['validation_findings']}
        self.assertIn('trace.coverage',rules)
        self.assertIn('trace.reach-intent',rules)

    def test_duplicate_ids_and_names(self):
        for patch_record in ({'id':'requirement-a'}, {'name':'A'}):
            record=requirement();record.update(patch_record)
            p=self.call('add_requirement',record=record,parent_id='model-a',expected_revision=self.revision)['data']
            self.assertEqual(p['validation_status'],'invalid',p)

    def test_missing_endpoint(self):
        p=self.call('add_requirement',record=requirement(),parent_id='model-missing',expected_revision=self.revision)['data']
        self.assertIn('rel.legality',{f['rule'] for f in p['validation_findings']})

    def test_evidence_and_acceptance(self):
        for metadata, rule in [({'evidence':['missing:path#L1']},'ref.evidence'),({'acceptance':''},'record.acceptance')]:
            record=requirement();record['metadata'].update(metadata)
            p=self.call('add_requirement',record=record,parent_id='model-a',expected_revision=self.revision)['data']
            self.assertIn(rule,{f['rule'] for f in p['validation_findings']})

    def test_participants_steps_and_refinement(self):
        for changes, rule in [
            ([{'op':'remove_relationship','id':'model-a-involves-system-b','reason':'Remove an essential system participant from this interaction.'}],'model.participants'),
            ([{'op':'update_record','id':'model-a','patch':{'steps':[{'from':'system-missing','to':'system-b','message':''}]}}],'model.steps'),
            ([{'op':'add_relationship','relationship':rel('refines','model-a','model-a')}],'refines.discipline')]:
            p=self.call('propose_change',title=rule,changes=changes,expected_revision=self.revision)['data']
            self.assertIn(rule,{f['rule'] for f in p['validation_findings']})

    def test_invalid_lifecycle_and_immutable_identity(self):
        for patch_value in ({'id':'requirement-new'},{'status':'retired'},{'status':'nonsense'}):
            p=self.call('update_requirement',record_id='requirement-a',patch=patch_value,expected_revision=self.revision)['data']
            self.assertEqual(p['validation_status'],'invalid')

    def test_retirement_keeps_history_and_requires_same_type_successor(self):
        p=self.propose('Replacement rule')
        changes=self.call('get_proposal',proposal_id=p['proposal_id'])['data']['proposal']['changes']
        changes.append({'op':'retire_record','id':'requirement-a','superseded_by':'requirement-replacement-rule','reason':'The new requirement replaces the original constraint.'})
        updated=self.call('update_proposal',proposal_id=p['proposal_id'],changes=changes,expected_revision=self.revision,expected_proposal_revision=p['proposal_revision'])
        self.assertEqual(updated['data']['validation_status'],'valid')
        self.commit(p['proposal_id'])
        self.assertEqual(load_model(self.root).by_id['requirement-a']['status'],'retired')

    def test_rejected_proposal_cannot_commit_or_reopen(self):
        before=self.service.storage.snapshot();p=self.propose()
        rejected=self.call('reject_proposal',proposal_id=p['proposal_id'],reason='Not needed',expected_proposal_revision=p['proposal_revision'])
        self.assertEqual(rejected['status'],'ok')
        self.assertEqual(before,self.service.storage.snapshot())
        self.assertEqual(self.call('commit_change',proposal_id=p['proposal_id'],expected_revision=self.revision)['status'],'error')

    def test_stale_revision_and_explicit_rebase(self):
        first=self.propose('First');second=self.propose('Second')
        self.commit(first['proposal_id'])
        self.assertEqual(self.call('commit_change',proposal_id=second['proposal_id'],expected_revision=self.revision)['findings'][0]['rule'],'revision.conflict')
        current=self.call('get_model_revision')['model_revision']
        old=self.call('get_proposal',proposal_id=second['proposal_id'])['data']
        updated=self.call('update_proposal',proposal_id=second['proposal_id'],changes=old['proposal']['changes'],expected_revision=current,expected_proposal_revision=old['proposal_revision'])
        self.assertEqual(updated['data']['validation_status'],'valid')
        self.revision=current;self.commit(second['proposal_id'])
        self.assertIn('requirement-first',load_model(self.root).by_id)
        self.assertIn('requirement-second',load_model(self.root).by_id)

    def test_material_update_invalidates_approval(self):
        p=self.propose();self.approve(p['proposal_id'])
        old=self.call('get_proposal',proposal_id=p['proposal_id'])['data'];changes=old['proposal']['changes']
        changes[0]['record']['description']='The system shall store something different.'
        updated=self.call('update_proposal',proposal_id=p['proposal_id'],changes=changes,expected_revision=self.revision,expected_proposal_revision=old['proposal_revision'])
        self.assertEqual(updated['data']['state'],'proposed')
        blocked=self.call('commit_change',proposal_id=p['proposal_id'],expected_revision=self.revision)
        self.assertEqual(blocked['findings'][0]['rule'],'approval.required')
        self.approve(p['proposal_id'])

    def test_blank_reviewer_is_rejected(self):
        p=self.propose()
        r=self.call('approve_change',proposal_id=p['proposal_id'],identity='',expected_revision=self.revision)
        self.assertEqual(r['findings'][0]['rule'],'approval.invalid')

    def test_signature_without_signers_is_not_accepted(self):
        p = self.propose()
        refused = self.call('approve_change', proposal_id=p['proposal_id'], identity='test-reviewer',
                            signature='not-a-signature', expected_revision=self.revision)
        self.assertEqual(refused['findings'][0]['rule'], 'approval.unavailable')
        self.assertFalse(self.service.approval.signature_required)

    def test_configured_signers_require_a_valid_signature(self):
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey
        keys = tempfile.TemporaryDirectory()
        try:
            private = MLDSA65PrivateKey.generate()
            public = base64.b64encode(private.public_key().public_bytes_raw()).decode('ascii')
            signers = Path(keys.name) / 'allowed_signers'
            signers.write_text(f'# reviewer public key\ntest-reviewer mldsa65 {public}\n')
            with patch.dict(os.environ, {'SCL_ALLOWED_SIGNERS': str(signers)}):
                self.service = ModelService(self.root)
            self.verifier = self.service.approval
            self.assertTrue(self.service.approval.signature_required)
            p = self.propose()
            missing = self.call('approve_change', proposal_id=p['proposal_id'], identity='test-reviewer', expected_revision=self.revision)
            self.assertEqual(missing['findings'][0]['rule'], 'approval.invalid')
            self.assertIn('ML-DSA', missing['findings'][0]['message'])
            preview = self.call('preview_change', proposal_id=p['proposal_id'], reviewer='test-reviewer')
            payload = preview['data']['approval_payload']
            message = canonical(payload)
            ssh = self.call('approve_change', proposal_id=p['proposal_id'], identity='test-reviewer',
                            signature='-----BEGIN SSH SIGNATURE-----\nforged\n-----END SSH SIGNATURE-----\n',
                            expected_revision=self.revision)
            self.assertEqual(ssh['findings'][0]['rule'], 'approval.invalid')
            self.assertIn('ML-DSA', ssh['findings'][0]['message'])
            unbound = base64.b64encode(private.sign(message)).decode('ascii')
            wrong_context = self.call('approve_change', proposal_id=p['proposal_id'], identity='test-reviewer',
                                      signature=unbound, expected_revision=self.revision)
            self.assertEqual(wrong_context['findings'][0]['rule'], 'approval.invalid')
            signature = base64.b64encode(private.sign(message, b'scl-iomr-v1')).decode('ascii')
            base = Path(self.temp.name) / 'signed-base'
            shutil.copytree(self.root, base)
            approved = self.call('approve_change', proposal_id=p['proposal_id'], identity='test-reviewer',
                                 signature=signature, expected_revision=self.revision)
            self.assertEqual(approved['status'], 'ok', approved)
            self.call('commit_change', proposal_id=p['proposal_id'], expected_revision=self.revision)
            receipt = next((self.root / '.scl/receipts').glob('*.json'))
            data = json.loads(receipt.read_text())
            self.assertEqual(data['approval']['signature'], signature)
            self.assertEqual(verify_transition(base, self.root, ReviewerApproval(signers)), [])
            self.assertEqual(verify_transition(base, self.root, ReviewerApproval())[0].rule, 'approval.unavailable')
            data['approval']['signature'] = 'forged'
            receipt.write_bytes(json_bytes(data))
            self.assertEqual(verify_transition(base, self.root, ReviewerApproval(signers))[0].rule, 'approval.invalid')
        finally:
            keys.cleanup()

    def test_mldsa44_and_mldsa87_signatures_verify(self):
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey, MLDSA87PrivateKey
        payload = {"protocol": "scl-iomr-v1", "reviewer": "test-reviewer"}
        message = canonical(payload)
        keys = tempfile.TemporaryDirectory()
        try:
            signers = Path(keys.name) / "allowed_signers"
            for algorithm, private_type in (("mldsa44", MLDSA44PrivateKey), ("mldsa87", MLDSA87PrivateKey)):
                private = private_type.generate()
                public = base64.b64encode(private.public_key().public_bytes_raw()).decode("ascii")
                signers.write_text(f"test-reviewer {algorithm} {public}\n")
                signature = base64.b64encode(private.sign(message, b"scl-iomr-v1")).decode("ascii")
                ReviewerApproval(signers).verify(payload, {"identity": "test-reviewer", "signature": signature})
        finally:
            keys.cleanup()

    def test_classical_ssh_signer_is_rejected(self):
        keys = tempfile.TemporaryDirectory()
        try:
            signers = Path(keys.name) / 'allowed_signers'
            signers.write_text('test-reviewer ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFakeKeyMaterialForRejection\n')
            with patch.dict(os.environ, {'SCL_ALLOWED_SIGNERS': str(signers)}):
                self.service = ModelService(self.root)
            p = self.propose()
            refused = self.call('approve_change', proposal_id=p['proposal_id'], identity='test-reviewer',
                                signature=base64.b64encode(b'not-an-ml-dsa-signature').decode('ascii'),
                                expected_revision=self.revision)
            self.assertEqual(refused['findings'][0]['rule'], 'approval.invalid')
            self.assertIn('ML-DSA', refused['findings'][0]['message'])
        finally:
            keys.cleanup()

    def test_signers_file_inside_the_checkout_is_rejected(self):
        with patch.dict(os.environ, {'SCL_ALLOWED_SIGNERS': str(self.root / 'keys')}):
            with self.assertRaises(ServiceError) as caught:
                verifier_from_environment(self.root)
        self.assertEqual(caught.exception.findings[0].rule, 'approval.trust')

    def test_retries_are_idempotent(self):
        a=self.propose();b=self.propose();self.assertEqual(a['proposal_id'],b['proposal_id'])
        self.commit(a['proposal_id'])
        again=self.call('commit_change',proposal_id=a['proposal_id'],expected_revision=self.revision)
        self.assertTrue(again['data']['already_committed'])

    def test_repropose_after_update_conflicts(self):
        first=self.propose()
        stored=self.call('get_proposal',proposal_id=first['proposal_id'])['data']['proposal']
        changes=stored['changes']
        changes[0]['record']['description']='The system shall preserve a different reason entirely.'
        updated=self.call('update_proposal',proposal_id=first['proposal_id'],changes=changes,expected_revision=self.revision,expected_proposal_revision=first['proposal_revision'])
        self.assertEqual(updated['status'],'ok',updated)
        again=self.call('add_requirement',record=requirement(),parent_id='model-a',expected_revision=self.revision)
        self.assertEqual(again['findings'][0]['rule'],'proposal.conflict')
        kept=self.call('get_proposal',proposal_id=first['proposal_id'])['data']['proposal']
        self.assertEqual(kept['changes'][0]['record']['description'],'The system shall preserve a different reason entirely.')

    def test_closed_proposal_is_not_reopened_by_the_same_request(self):
        first=self.propose()
        self.call('reject_proposal',proposal_id=first['proposal_id'],reason='Not this change.',expected_proposal_revision=first['proposal_revision'])
        again=self.call('add_requirement',record=requirement(),parent_id='model-a',expected_revision=self.revision)
        self.assertEqual(again['findings'][0]['rule'],'proposal.conflict')

    def test_already_committed_rejects_a_changed_tree(self):
        proposal=self.propose()
        self.commit(proposal['proposal_id'])
        path=self.root/'knowledge/nodes/domain.json'
        nodes=json.loads(path.read_text())
        nodes[0]['description']='Tampered after commit'
        path.write_bytes(json_bytes(nodes))
        result=self.call('commit_change',proposal_id=proposal['proposal_id'],expected_revision=self.revision)
        self.assertEqual(result['findings'][0]['rule'],'revision.conflict')
        self.assertEqual(json.loads(path.read_text())[0]['description'],'Tampered after commit')

    def test_stated_basis_on_an_inferred_record_becomes_derived(self):
        record=requirement();record['metadata']['basis']='stated'
        result=self.call('add_requirement',record=record,parent_id='model-a',expected_revision=self.revision)
        self.assertEqual(result['data']['validation_status'],'valid',result)
        self.commit(result['data']['proposal_id'])
        node=load_model(self.root).by_id['requirement-new-rule']
        self.assertEqual(node['metadata']['basis'],'derived')
        self.assertEqual(node['metadata']['provenance'][0]['original_basis'],'inferred')

    def test_retire_does_not_replace_an_existing_relationship(self):
        from scl.domain import apply_changes
        loaded=load_model(self.root)
        existing={'id':'requirement-replacement-rule-supersedes-requirement-a','type':'supersedes','from':'requirement-replacement-rule','to':'requirement-a','rationale':'Already recorded supersession must stay as written.'}
        loaded.relationships.append(existing)
        record=requirement('Replacement rule')
        record.update(id='requirement-replacement-rule',type='Requirement')
        record['metadata']['basis']='stated'
        proposal={'id':'proposal-retire','origin':'human-authored','author':'tester','changes':[
            {'op':'add_record','record':record},
            {'op':'retire_record','id':'requirement-a','superseded_by':'requirement-replacement-rule','reason':'The new requirement replaces the original constraint.'},
        ]}
        with self.assertRaises(ServiceError) as caught:
            apply_changes(loaded, proposal, 'tester')
        self.assertEqual(caught.exception.findings[0].rule,'rel.identity')
        self.assertEqual(existing['rationale'],'Already recorded supersession must stay as written.')

    def test_stale_proposal_edit_is_rejected(self):
        p=self.propose()
        r=self.call('update_proposal',proposal_id=p['proposal_id'],changes=[],expected_revision=self.revision,expected_proposal_revision='old')
        self.assertEqual(r['findings'][0]['rule'],'proposal.conflict')

    def test_write_failure_rolls_back_model_docs_and_approval(self):
        p=self.propose();self.approve(p['proposal_id']);before=self.service.storage.snapshot()
        old_proposal=self.call('get_proposal',proposal_id=p['proposal_id'])['data']
        storage=self.service.storage; original=storage._replace; calls=0
        def fail_once(name,data):
            nonlocal calls
            calls+=1
            if calls==4: raise OSError('injected disk failure')
            original(name,data)
        with patch.object(storage,'_replace',side_effect=fail_once):
            response=self.call('commit_change',proposal_id=p['proposal_id'],expected_revision=self.revision)
        self.assertEqual(response['status'],'error')
        self.assertEqual(before,storage.snapshot())
        self.assertEqual(old_proposal,self.call('get_proposal',proposal_id=p['proposal_id'])['data'])
        self.assertFalse((self.root/'.scl/transaction.json').exists())

    def test_crash_journal_recovers_before_next_read(self):
        import base64
        path='knowledge/nodes/domain.json';original=(self.root/path).read_bytes()
        (self.root/'.scl/transaction.json').write_bytes(json_bytes({path:base64.b64encode(original).decode()}))
        (self.root/path).write_text('[]')
        response=ModelService(self.root).execute('get_record',record_id='requirement-a')
        self.assertEqual(response['status'],'ok',response)
        self.assertEqual((self.root/path).read_bytes(),original)

    def test_competing_writer_gets_busy(self):
        with self.service.storage.locked():
            other=ModelService(self.root).execute('get_model_revision')
        self.assertEqual(other['findings'][0]['rule'],'storage.busy')
        self.assertTrue(other['retryable'])

    def test_trusted_ci_accepts_signed_and_rejects_direct_edits(self):
        base=Path(self.temp.name)/'base';shutil.copytree(self.root,base)
        p=self.propose();self.commit(p['proposal_id'])
        self.assertEqual(verify_transition(base,self.root,self.verifier),[])
        path=self.root/'knowledge/nodes/domain.json';nodes=json.loads(path.read_text());nodes[0]['description']='Forged direct edit';path.write_bytes(json_bytes(nodes))
        findings=verify_transition(base,self.root,self.verifier)
        self.assertEqual(findings[0].rule,'governance.unsigned')

    def test_untrusted_receipt_cannot_establish_approval(self):
        base=Path(self.temp.name)/'base';shutil.copytree(self.root,base)
        p=self.propose();self.commit(p['proposal_id'])
        receipt=next((self.root/'.scl/receipts').glob('*.json'));data=json.loads(receipt.read_text());data['approval']['identity']='forged';receipt.write_bytes(json_bytes(data))
        self.assertEqual(verify_transition(base,self.root,self.verifier)[0].rule,'approval.invalid')

    def test_ci_rejects_tampered_proposal(self):
        base=Path(self.temp.name)/'base';shutil.copytree(self.root,base)
        p=self.propose();self.commit(p['proposal_id'])
        path=self.root/self.service.storage.proposal_path(p['proposal_id']);data=json.loads(path.read_text());data['title']='Unreviewed';path.write_bytes(json_bytes(data))
        self.assertEqual(verify_transition(base,self.root,self.verifier)[0].rule,'governance.proposal')

    def test_changed_generated_document_is_rejected(self):
        base=Path(self.temp.name)/'base';shutil.copytree(self.root,base)
        (self.root/'TRACEABILITY.md').write_text('forged')
        self.assertEqual(verify_transition(base,self.root,self.verifier)[0].rule,'governance.unsigned')

    def test_pagination_and_context_reuse(self):
        r=self.call('get_context',query='observable',limit=1)['data']
        self.assertEqual(r['projects'][0]['id'],'project-a')
        self.assertEqual(r['related_records']['items'][0]['id'],'outcome-a')
        self.assertEqual(self.call('find_records',limit=101)['findings'][0]['rule'],'query.page')
        trace=self.call('get_trace',record_id='requirement-a')['data']['records']['items']
        self.assertIn('intent-a',{r['id'] for r in trace})
        self.assertIn('requirement-a',self.call('get_dependants',record_id='model-a')['data']['items'])

    def test_malformed_requests_are_structured(self):
        for params in ({'changes':None},{'changes':[None]},{'changes':[{'op':'add_record','record':{}}]}):
            r=self.call('propose_change',title='bad',expected_revision=self.revision,**params)
            self.assertEqual(r['status'],'error',r)
            self.assertEqual(set(r),{'status','model_revision','findings','retryable','data'})

    def test_source_declaration_is_reviewed_with_content(self):
        source=self.root/'evidence.md';source.write_text('# Request\nA reason must be preserved.\n')
        record=requirement();record.update(type='Requirement');record['metadata']['evidence']=['request:evidence.md#Request']
        # Evidence sources enable evidence requirements for every chain record,
        # so use a source-free auxiliary change to test declaration semantics.
        loaded=load_model(self.root)
        changes=[{'op':'declare_source','source':{'alias':'request','path':'evidence.md','ref':'revision-1'}}]
        for n in loaded.nodes:
            if n['type'] in ('Intent','Outcome','Model','Requirement'):
                changes.append({'op':'update_record','id':n['id'],'patch':{'metadata':{'evidence':['request:evidence.md#Request']}}})
        p=self.call('propose_change',title='Capture source',changes=changes,expected_revision=self.revision)['data']
        self.assertEqual(p['validation_status'],'valid',p)
        self.commit(p['proposal_id'])
        self.assertEqual(load_model(self.root).sources[0]['alias'],'request')

    def test_path_escape_and_symlink_rejected(self):
        config=json.loads((self.root/'imk.json').read_text());config['model']='../escape';(self.root/'imk.json').write_bytes(json_bytes(config))
        with self.assertRaises(ServiceError): JsonStorage(self.root)

    def test_legacy_integration_is_disabled(self):
        from scl.slice import integrate_slice
        with self.assertRaises(ServiceError): integrate_slice(self.root,'anything')

    def test_multiple_signed_commits_form_a_verifiable_chain(self):
        base=Path(self.temp.name)/'base';shutil.copytree(self.root,base)
        first=self.propose('One');self.commit(first['proposal_id'])
        self.revision=self.call('get_model_revision')['model_revision']
        second=self.propose('Two');self.commit(second['proposal_id'])
        self.assertEqual(verify_transition(base,self.root,self.verifier),[])

    def test_declared_evidence_change_invalidates_review(self):
        p=self.propose();self.approve(p['proposal_id'])
        config=json.loads((self.root/'imk.json').read_text());config['expect']=['missing-record']
        (self.root/'imk.json').write_bytes(json_bytes(config))
        response=self.call('commit_change',proposal_id=p['proposal_id'],expected_revision=self.revision)
        self.assertEqual(response['findings'][0]['rule'],'revision.conflict')

    def test_shared_readers_do_not_contend_on_posix(self):
        if os.name=='nt': self.skipTest('Windows uses exclusive locks')
        with self.service.storage.locked(readonly=True):
            response=ModelService(self.root).execute('get_model_revision')
        self.assertEqual(response['status'],'ok',response)

    def test_malformed_line_anchor_returns_findings(self):
        from scl.model import _evidence_finding
        path=self.root/'source.md';path.write_text('a\nb\n')
        finding=_evidence_finding(self.root,{'source':{'path':'source.md'}},'source:source.md#L1-bad','requirement-a')
        self.assertEqual(finding.rule,'ref.evidence')

    def test_api_schema_exposes_exact_parameters(self):
        schema=self.call('get_api_schema',operation='get_record')['data']['input_schema']
        self.assertEqual(schema['required'],['record_id'])
        schema=self.call('get_api_schema',operation='add_requirement')['data']['input_schema']
        self.assertIn('acceptance',schema['properties']['record']['properties']['metadata']['properties'])

    def test_forged_committed_state_is_not_a_successful_retry(self):
        p=self.propose()
        stored=self.service.storage.read_proposal(p['proposal_id']);stored.update(state='committed',committed_revision='forged')
        with self.service.storage.locked():self.service.storage.save_proposal(stored)
        result=self.call('commit_change',proposal_id=p['proposal_id'],expected_revision=self.revision)
        self.assertEqual(result['findings'][0]['rule'],'approval.required')

    def test_candidate_code_is_never_executed_by_trusted_verifier(self):
        base=Path(self.temp.name)/'base';shutil.copytree(self.root,base)
        p=self.propose();self.commit(p['proposal_id'])
        (self.root/'sitecustomize.py').write_text('raise RuntimeError("candidate code executed")')
        (self.root/'src').mkdir();(self.root/'src/model.py').write_text('raise RuntimeError("candidate code executed")')
        self.assertEqual(verify_transition(base,self.root,self.verifier),[])

    def test_update_preserves_previous_authorship_history(self):
        p=self.propose();self.commit(p['proposal_id'])
        self.revision=self.call('get_model_revision')['model_revision']
        updated=self.call('update_requirement',record_id='requirement-new-rule',patch={'description':'The system shall retain all Unicode in the reason.'},expected_revision=self.revision)['data']
        self.commit(updated['proposal_id'])
        history=load_model(self.root).by_id['requirement-new-rule']['metadata']['provenance']
        self.assertEqual(len(history),2)
        self.assertEqual(history[0]['original_basis'],'inferred')
        self.assertEqual(history[1]['original_basis'],'derived')
        self.assertTrue(history[1]['previous_record_digest'])

    def test_consumer_source_transaction_passes_boundary(self):
        base=Path(self.temp.name)/'base';shutil.copytree(self.root,base)
        self.test_source_declaration_is_reviewed_with_content()
        self.assertEqual(verify_transition(base,self.root,self.verifier),[])

    def test_simultaneous_processes_never_lose_a_commit(self):
        from concurrent.futures import ThreadPoolExecutor
        first=self.propose('Parallel one');second=self.propose('Parallel two')
        self.approve(first['proposal_id']);self.approve(second['proposal_id'])
        code="""import json,sys
from pathlib import Path
from scl.service import execute
print(json.dumps(execute(Path(sys.argv[1]),'commit_change',proposal_id=sys.argv[2],expected_revision=sys.argv[3])))
"""
        env={**os.environ,'PYTHONPATH':str(ROOT/'src/tooling')}
        def worker(pid):
            completed=subprocess.run([sys.executable,'-c',code,str(self.root),pid,self.revision],capture_output=True,text=True,env=env,check=True)
            return json.loads(completed.stdout)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses=list(pool.map(worker,[first['proposal_id'],second['proposal_id']]))
        self.assertEqual(sum(r['status']=='ok' for r in responses),1,responses)
        loser=next(r for r in responses if r['status']=='error')
        self.assertIn(loser['findings'][0]['rule'],{'storage.busy','revision.conflict'})
        ids=load_model(self.root).by_id
        self.assertEqual(sum(rid in ids for rid in ['requirement-parallel-one','requirement-parallel-two']),1)

    def test_evidence_cannot_overwrite_service_outputs(self):
        for path in ['knowledge/nodes/domain.json', 'TRACEABILITY.md', '.scl/lock', 'imk.json']:
            changes=[{'op':'declare_source','source':{'alias':'collision','path':path,'ref':'r1'}}]
            for n in load_model(self.root).nodes:
                if n['type'] in ('Intent','Outcome','Model','Requirement'):
                    # Existing source-free fixture needs valid evidence after declaration.
                    changes.append({'op':'update_record','id':n['id'],'patch':{'metadata':{'evidence':['collision:'+path+'#L1']}}})
            before=self.service.storage.snapshot()
            response=self.call('propose_change',title='Source collision '+path,changes=changes,expected_revision=self.revision)
            self.assertEqual(response['data']['validation_status'],'invalid',response)
            self.assertEqual(before,self.service.storage.snapshot())

    def test_signed_file_map_must_match_reviewed_operations(self):
        base=Path(self.temp.name)/'base';shutil.copytree(self.root,base)
        p=self.propose();self.commit(p['proposal_id'])
        path=self.root/'knowledge/nodes/domain.json';nodes=json.loads(path.read_text());nodes[0]['description']='Unrelated signed edit';path.write_bytes(json_bytes(nodes))
        write_generated(self.root,load_model(self.root))
        receipt_path=next((self.root/'.scl/receipts').glob('*.json'));receipt=json.loads(receipt_path.read_text())
        receipt['payload']['after']=self.service.storage.snapshot()
        receipt['payload']['candidate_revision']=digest(receipt['payload']['after'])
        receipt_path.write_bytes(json_bytes(receipt))
        self.assertEqual(verify_transition(base,self.root,self.verifier)[0].rule,'governance.replay')

    def test_validate_model_checks_a_product_without_the_framework_layout(self):
        self.assertFalse((self.root / 'releases').exists())
        missing = self.call('validate_model')
        self.assertEqual(missing['status'], 'error', missing)
        self.assertIn('missing meta/open-questions.md', missing['findings'][0]['message'])

    def test_question_register_and_captured_source_commit_inside_the_model(self):
        (self.root / 'docs').mkdir(exist_ok=True)
        note = self.root / 'docs' / 'note.md'
        note.write_text('# Product reason\n\nKeep one reason.\n', encoding='utf-8')
        (self.root / 'meta').mkdir()
        (self.root / 'meta' / 'open-questions.md').write_text(
            '# Open questions\n\nThis is the only independent list. Refer to a question by its ID.\n',
            encoding='utf-8',
        )
        self.service = ModelService(self.root, approval=self.verifier)
        self.revision = self.call('get_model_revision')['model_revision']
        checked = self.call('validate_model')
        self.assertEqual(checked['data']['validation_status'], 'valid', checked)

        added = self.call('add_question', question={
            'Question': 'Which slice owns the stored reason?',
            'Context': 'The product record can store a reason before a slice is named.',
            'Raised by': 'agent',
            'Date raised': '2026-11-15',
            'Risk Level': 'Medium',
            'Owner': 'maintainer',
            'Blocks': 'model-a',
            'Evidence': 'The note names one product reason.',
        }, expected_revision=self.revision)
        self.assertEqual(added['data']['validation_status'], 'valid', added['data'].get('validation_findings'))
        self.assertNotIn('OQ-001', (self.root / 'meta' / 'open-questions.md').read_text(encoding='utf-8'))
        self.commit(added['data']['proposal_id'])
        self.revision = self.call('get_model_revision')['model_revision']
        register = (self.root / 'meta' / 'open-questions.md').read_text(encoding='utf-8')
        self.assertIn('- ID: OQ-001', register)
        self.assertIn('Which slice owns the stored reason?', register)

        mismatched = self.call('propose_change', title='Capture a different note', changes=[{
            'op': 'capture_source',
            'source': {'alias': 'note', 'path': 'docs/note.md', 'ref': '2026-11-15'},
            'content': 'different\n',
        }], expected_revision=self.revision)
        self.assertEqual(mismatched['data']['validation_findings'][0]['rule'], 'ref.evidence')

        evidence = ['note:knowledge/sources/note.md#Product reason']
        changes = [{
            'op': 'capture_source',
            'source': {'alias': 'note', 'path': 'docs/note.md', 'ref': '2026-11-15'},
            'content': note.read_text(encoding='utf-8'),
        }]
        for record_id in ('intent-a', 'outcome-a', 'model-a', 'requirement-a'):
            changes.append({'op': 'update_record', 'id': record_id, 'patch': {'metadata': {'evidence': evidence}}})
        captured = self.call('propose_change', title='Capture the product note', changes=changes, expected_revision=self.revision)
        self.assertEqual(captured.get('status'), 'ok', captured)
        self.assertEqual(captured['data']['validation_status'], 'valid', captured)
        self.assertFalse((self.root / 'knowledge' / 'sources' / 'note.md').exists())
        self.commit(captured['data']['proposal_id'])
        self.assertEqual((self.root / 'knowledge' / 'sources' / 'note.md').read_text(encoding='utf-8'), note.read_text(encoding='utf-8'))
        self.assertTrue(note.is_file())
        config = json.loads((self.root / 'imk.json').read_text(encoding='utf-8'))
        self.assertEqual(config['sources'][0]['path'], 'knowledge/sources/note.md')
        self.assertEqual(config['sources'][0]['captured_from'], 'docs/note.md')
        self.service = ModelService(self.root, approval=self.verifier)
        self.assertEqual(self.call('validate_model')['data']['validation_status'], 'valid')

    def test_capture_keeps_a_file_larger_than_the_old_400kb_cap(self):
        from scl.domain import MAX_CAPTURE_BYTES

        (self.root / 'docs').mkdir(exist_ok=True)
        wide = self.root / 'docs' / 'wide.txt'
        wide.write_text('a' * 400_001, encoding='utf-8')
        captured = self.call(
            'capture_source', alias='wide', path='docs/wide.txt', ref='sha256:wide',
            expected_revision=self.revision,
        )
        self.assertEqual(captured.get('status'), 'ok', captured)
        self.assertNotIn('request.size', [item['rule'] for item in captured['data'].get('validation_findings', [])])
        stored = json.loads(next((self.root / '.scl' / 'proposals').glob('*.json')).read_text(encoding='utf-8'))
        self.assertEqual(stored['changes'][0]['content'], wide.read_text(encoding='utf-8'))

        huge = self.root / 'docs' / 'huge.txt'
        huge.write_text('b' * (MAX_CAPTURE_BYTES + 1), encoding='utf-8')
        before = list((self.root / '.scl' / 'proposals').glob('*.json'))
        rejected = self.call(
            'capture_source', alias='huge', path='docs/huge.txt', ref='sha256:huge',
            expected_revision=self.revision,
        )
        self.assertEqual(rejected['status'], 'error', rejected)
        self.assertEqual(rejected['findings'][0]['rule'], 'request.size')
        self.assertEqual(before, list((self.root / '.scl' / 'proposals').glob('*.json')))

    def test_capture_preserves_crlf_bytes(self):
        (self.root / 'docs').mkdir(exist_ok=True)
        note = self.root / 'docs' / 'crlf.txt'
        raw = b'Keep both bytes.\r\nSecond line.\r\n'
        note.write_bytes(raw)
        evidence = ['crlf:knowledge/sources/crlf.txt#L1']
        changes = [{
            'op': 'capture_source',
            'source': {'alias': 'crlf', 'path': 'docs/crlf.txt', 'ref': 'sha256:crlf'},
            'content': raw.decode('utf-8'),
        }]
        for record_id in ('intent-a', 'outcome-a', 'model-a', 'requirement-a'):
            changes.append({'op': 'update_record', 'id': record_id, 'patch': {'metadata': {'evidence': evidence}}})
        captured = self.call('propose_change', title='Capture CR LF', changes=changes, expected_revision=self.revision)
        self.assertEqual(captured.get('status'), 'ok', captured)
        self.assertEqual(captured['data']['validation_status'], 'valid', captured)
        self.commit(captured['data']['proposal_id'])
        self.assertEqual((self.root / 'knowledge' / 'sources' / 'crlf.txt').read_bytes(), raw)
        self.assertEqual(note.read_bytes(), raw)


class HistoricalReceiptTests(unittest.TestCase):
    def test_historical_ssh_receipt_bytes_stay_in_place(self):
        path = ROOT / ".scl/receipts/proposal-556331989d4edf55c5f02df0.json"
        payload = path.read_bytes()
        self.assertEqual(hashlib.sha256(payload).hexdigest(), "9c65b0e83927f3b28dfb3005d36f287e9dfd483063357248a0c4c35883af2f8c")
        self.assertIn(b"BEGIN SSH SIGNATURE", payload)


if __name__ == '__main__': unittest.main()
