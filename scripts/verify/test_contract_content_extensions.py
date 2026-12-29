"""Counterexamples for the P0-owned industry content boundary."""
import copy
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NAME = 'contract_content_test.contract_content_extensions'
spec = importlib.util.spec_from_file_location(NAME, ROOT / 'addons/smart_core/core/contract_content_extensions.py')
content = importlib.util.module_from_spec(spec)
spec.loader.exec_module(content)


class ContractContentBoundaryTests(unittest.TestCase):
    def declaration(self, **values):
        return {'schema': content.SCHEMA, 'authority': 'test.industry', **values}

    def apply(self, contract, declaration):
        assembler = types.ModuleType('contract_content_test.unified_page_contract_v2_assembler')
        assembler._has_visible_submission_readiness_body_field = lambda c: False
        assembler._suppress_notice_owned_body_fields = lambda c: None
        with patch.dict(sys.modules, {assembler.__name__: assembler}):
            return content.apply_contract_content(contract, declaration)

    def test_provider_cannot_replace_contract_structure_or_issue_generic_patches(self):
        for key in ('layoutContract', 'statusContract', 'pageInfo', 'schemaVersion', 'patch', 'path', 'componentRegistry'):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'CONTRACT_CONTENT_INVALID'):
                self.apply({'layoutContract': {}}, self.declaration(**{key: {}}))

    def test_authority_and_version_are_required(self):
        for changes in ({'authority': ''}, {'schema': 'unknown'}, {'authority': None}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                content.validate_content({**self.declaration(), **changes})

    def test_denial_tightens_both_action_and_capability_without_mutating_input(self):
        contract = {'actionContract': {'deletePolicy': {'allowed': True, 'evidence': 'native'}},
                    'statusContract': {'globalStatus': {'effectiveRecordCapabilities': {'unlink': True, 'read': True}}},
                    'layoutContract': {'containerTree': [{'type': 'field', 'name': 'name'}]}}
        original = copy.deepcopy(contract)
        declaration = self.declaration(delete_denial={'reason_code': 'APPROVED', 'message': 'Approved record'})
        result = self.apply(contract, declaration)
        self.assertEqual(contract, original)
        self.assertEqual(result['layoutContract'], original['layoutContract'])
        self.assertFalse(result['actionContract']['deletePolicy']['allowed'])
        self.assertEqual(result['actionContract']['deletePolicy']['evidence'], 'native')
        self.assertEqual(result['statusContract']['globalStatus']['effectiveRecordCapabilities'], {'unlink': False, 'read': True})

    def test_provider_cannot_turn_a_denial_slot_into_a_permission_grant(self):
        with self.assertRaises(ValueError):
            content.validate_content(self.declaration(delete_denial={'allowed': True, 'reason_code': 'OK', 'message': 'Grant'}))

    def test_native_input_content_cannot_grant_actions(self):
        prompt = {"requires_reason": False, "reason_input": {"label": "Opinion"}}
        entry = {"method": "action_decide", "presentation": prompt}
        content.validate_content(self.declaration(native_action_inputs=[entry]))
        for invalid in ([entry, entry], [{**entry, "enabled": True}], [{**entry, "method": "_private"}],
                        [{**entry, "presentation": {"reason_input": {"label": "missing flag"}}}],
                        [{**entry, "presentation": {**prompt, "allowed": True}}]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                content.validate_content(self.declaration(native_action_inputs=invalid))

    def test_invalid_content_is_atomic(self):
        original = {'layoutContract': {'containerTree': [{'name': 'keep'}]}}
        before = copy.deepcopy(original)
        with self.assertRaises(ValueError):
            self.apply(original, self.declaration(delete_denial={'reason_code': 'DENY'}))
        self.assertEqual(original, before)

    def test_business_content_is_copied_without_authority_over_output_paths(self):
        action = {'key': 'open', 'label': 'Business facts', 'kind': 'open', 'url': '/records', 'allowed': True, 'enabled': True}
        declaration = self.declaration(business_actions=[action])
        result = self.apply({'layoutContract': {}}, declaration)
        action['label'] = 'changed'
        self.assertEqual(result['runtimeContract']['businessActions'][0]['label'], 'Business facts')

    def test_nested_vocabulary_cannot_overwrite_permissions_or_structure(self):
        for patch in ({'relationEntry': {'can_create': True}}, {'componentKey': 'anything'},
                      {'actionMethods': {'search': '_private'}}, {'introduceDialog': {'payloadFields': {'unknown': 'x'}}},
                      ['not-a-mapping']):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                content.validate_content(self.declaration(field_presentation={'vocabulary': {'registered': patch}}))

    def test_slots_reject_malformed_nested_content(self):
        for values in ({'hierarchy': {'config': {}}}, {'business_workspace': {}},
                       {'business_actions': [{'key': 'x', 'allowed': True, 'enabled': True, 'kind': 'object', 'method': '_private'}]},
                       {'field_presentation': {'attachment_roles': {'file': {}}}},
                       {'readiness': {'visible': True, 'sourceAuthority': 'test', 'message': {}}}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                content.validate_content(self.declaration(**values))

    def test_enabled_action_cannot_conflict_with_business_or_authorization_denial(self):
        base = {'key': 'x', 'kind': 'object', 'method': 'action_confirm', 'allowed': True, 'enabled': True}
        for flag in ({'authorization_allowed': False}, {'business_available': False}, {'disabled': True}):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                content.validate_content(self.declaration(business_actions=[{**base, **flag}]))

    def test_native_business_advisories_and_reason_prompt_are_preserved(self):
        action = {'key': 'reject', 'kind': 'object', 'method': 'action_reject', 'allowed': True, 'enabled': True,
                  'advisory_warnings': [{'reason_code': 'CHECK', 'message': 'Review first', 'hints': ['Read details'], 'force_block_enabled': False}],
                  'presentation': {'requires_confirmation': True, 'requires_reason': True,
                                   'reason_input': {'title': 'Reason', 'submit_label': 'Confirm'}}}
        result = self.apply({'layoutContract': {}}, self.declaration(business_actions=[action]))
        self.assertEqual(result['runtimeContract']['businessActions'][0], action)

    def test_readiness_requires_nonempty_status(self):
        for status in (None, '', '   '):
            notice = {'visible': True, 'sourceAuthority': 'fixture'}
            if status is not None:
                notice['status'] = status
            with self.subTest(status=status), self.assertRaises(ValueError):
                content.validate_content(self.declaration(readiness=notice))

    def test_field_content_rejects_undeclared_structure_keys(self):
        with self.assertRaises(ValueError):
            content.validate_content(self.declaration(field_presentation={'containerTree': []}))


if __name__ == '__main__':
    unittest.main()
