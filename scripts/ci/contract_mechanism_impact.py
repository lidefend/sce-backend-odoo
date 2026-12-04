#!/usr/bin/env python3
"""Separate mechanism changes from facts and presentation; never claim tests ran."""
from __future__ import annotations

import argparse
import ast
import fnmatch
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
POLICY = 'config/ci/contract_mechanism_impact_v1.json'
SHA = re.compile(r'^[0-9a-f]{40}$')
NATIVE_MODELS = {'ir.ui.view', 'ir.ui.menu', 'ir.actions.act_window', 'ir.actions.act_window.view'}
CONFIG_MODULE = 'smart_construction_core'
CONFIG_TEST_PATH = f'addons/{CONFIG_MODULE}/tests/test_configuration_fact_validity.py'
CONFIG_TEST_CLASS = 'TestConfigurationFactValidity'
CONFIG_TARGET = 'verify.configuration.fact_validity.orm'


def native_configuration_scope(paths, *, root=ROOT, base='', head='WORKTREE'):
    """Narrow only native configuration with an installed-fact test carrier.

    Business seeds, ACL/rules, commands and policy changes keep their separate
    existing validation. A configuration filename alone never grants this lane.
    """
    paths = sorted(set(paths))
    bookkeeping = ('.agent/goals/', '.agent/runs/', 'docs/ops/iterations/')
    product = [p for p in paths if p != '.agent/active-runs.json' and not p.startswith(bookkeeping)]
    if not product or assess(product)['mechanism_changed'] or not SHA.fullmatch(base or ''):
        return None
    if not all(re.fullmatch(r'addons/smart_construction_core/(views|data)/.+\.xml', p) for p in product):
        return None

    def source(path, revision):
        if revision == 'WORKTREE':
            file = root / path
            if file.is_symlink():
                raise ValueError('symlink configuration')
            return file.read_text()
        return _git(root, 'show', f'{revision}:{path}')

    def configuration(text):
        tree = ElementTree.fromstring(text)
        if tree.tag != 'odoo':
            raise ValueError('not a native configuration document')
        records, security = [], []
        def walk(node):
            if node.tag in ('odoo', 'data'):
                for child in node:
                    walk(child)
            elif node.tag == 'record' and node.get('model') in NATIVE_MODELS and node.get('id'):
                records.append((node.get('id'), node.get('model')))
                for field in node:
                    if field.tag != 'field':
                        raise ValueError('non-declarative record command')
                    if field.get('name') in ('groups_id', 'groups', 'domain', 'context'):
                        security.append((node.get('id'), ElementTree.tostring(field, encoding='unicode')))
                for element in node.iter():
                    for attribute in ('groups', 'domain', 'context'):
                        if element.get(attribute) is not None:
                            security.append((node.get('id'), element.tag, element.get('name', ''), attribute, element.get(attribute)))
            elif node.tag == 'menuitem' and node.get('id'):
                records.append((node.get('id'), 'ir.ui.menu'))
                if node.get('groups') is not None:
                    security.append((node.get('id'), node.get('groups')))
            else:
                raise ValueError('outside native view/action/menu facts')
        walk(tree)
        if not records:
            raise ValueError('zero native configuration records')
        return records, security

    try:
        records = {}
        manifest_path = f'addons/{CONFIG_MODULE}/__manifest__.py'
        manifest_source = source(manifest_path, head)
        if source(manifest_path, base) != manifest_source:
            return None
        declared = ast.literal_eval(manifest_source).get('data', [])
        if not all(p.split(f'addons/{CONFIG_MODULE}/', 1)[1] in declared for p in product):
            return None
        # The carrier itself must exist at the candidate and remain unchanged.
        if source(CONFIG_TEST_PATH, base) != source(CONFIG_TEST_PATH, head):
            return None
        for path in product:
            old_records, old_security = configuration(source(path, base))
            new_records, new_security = configuration(source(path, head))
            # Creation/removal and security/query policy evolution have distinct
            # validation duties, rather than borrowing an existing-view proof.
            if sorted(old_records) != sorted(new_records) or old_security != new_security:
                return None
            records[path] = [list(record) for record in new_records]
    except (ValueError, OSError, subprocess.CalledProcessError, ElementTree.ParseError, SyntaxError):
        return None
    return {'module': CONFIG_MODULE, 'target': CONFIG_TARGET, 'test_path': CONFIG_TEST_PATH,
            'selector': f'*/{CONFIG_MODULE}:{CONFIG_TEST_CLASS}', 'paths': product,
            'record_identities': records, 'base': base, 'head': head,
            'reason': 'native_configuration_facts_with_locked_mechanism'}


def _matches(path, patterns):
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def _git(root, *args):
    return subprocess.run(['git', *args], cwd=root, check=True,
                          capture_output=True, text=True).stdout


def style_only(old: str, new: str) -> bool:
    """Prove only terminal Vue style bodies changed, with identical attributes.

    Deliberately conservative: no SFC rewrite, imports, bindings, new blocks or
    script/template changes can qualify. A real frontend build still validates CSS.
    """
    def split(source):
        start = re.search(r'(?m)^<style(?:\s[^<>]*)?>', source)
        if not start:
            return None
        prefix, suffix = source[:start.start()], source[start.start():]
        # A fake tag inside script/template cannot consume the real closing tag.
        blocks = re.findall(r'(<style(?:\s[^<>]*)?>)([\s\S]*?)(</style>)(\s*)', suffix)
        if not blocks or ''.join(''.join(block) for block in blocks) != suffix:
            return None
        if any(re.search(r'</?(?:script|template|style)\b|v-bind\s*\(|@(?:import|use|forward)\b', body, re.I)
               for _, body, _, _ in blocks):
            return None
        return prefix, tuple((opening, closing, whitespace) for opening, _, closing, whitespace in blocks)
    before, after = split(old), split(new)
    return old != new and before is not None and before == after


def assess(paths, *, root=ROOT, base='', head='', policy=None):
    paths = tuple(paths)
    policy = policy or json.loads((ROOT / POLICY).read_text())
    if policy.get('schema') != 'contract-mechanism-impact/v1':
        raise ValueError('invalid contract mechanism impact policy')
    factors = {key: list(value) for key, value in policy['factors'].items()}
    inventory = json.loads((ROOT / policy['inventory']).read_text())
    factors['registered_mechanisms'] = [p for group in inventory['groups'].values() for p in group]
    hits, facts, presentation, other, unknown, assessment_inputs = {}, [], [], [], [], []
    proof = []
    for path in sorted(set(paths)):
        parsed = PurePosixPath(path)
        if not path or parsed.is_absolute() or '..' in parsed.parts or '\\' in path:
            unknown.append(path)
            continue
        matched = [name for name, patterns in factors.items() if _matches(path, patterns)]
        if "impact_policy" in matched:
            assessment_inputs.append(path)
            matched.remove("impact_policy")
        # Test changes affect validation, not production contractualization.
        if '/tests/' in path or Path(path).name.startswith('test_'):
            matched = []
        if matched and path.endswith('.vue') and SHA.fullmatch(base or '') and (SHA.fullmatch(head or '') or head == 'WORKTREE'):
            try:
                old = _git(root, 'show', f'{base}:{path}')
                if head == 'WORKTREE' and (root / path).is_symlink():
                    raise ValueError('symlink cannot prove presentation-only source')
                new = ((root / path).read_text() if head == 'WORKTREE'
                       else _git(root, 'show', f'{head}:{path}'))
            except (subprocess.CalledProcessError, OSError, ValueError):
                pass  # added/deleted/unreadable sources retain mechanism validation
            else:
                if style_only(old, new):
                    proof.append({'path': path, 'reason': 'identical_script_template_and_style_attributes'})
                    matched = []
        if matched:
            hits[path] = matched
        elif _matches(path, policy['configuration_patterns']):
            facts.append(path)
        elif _matches(path, policy['presentation_patterns']):
            presentation.append(path)
        else:
            other.append(path)
    # A change to the assessor itself is not a product mechanism change. But it
    # cannot certify simultaneous runtime edits using its newly edited rules.
    if assessment_inputs:
        mixed = [p for p in paths if p not in assessment_inputs
                 and p.startswith(('addons/', 'frontend/', 'customer_addons/'))
                 and '/tests/' not in p and not Path(p).name.startswith('test_')]
        for path in mixed:
            hits.setdefault(path, []).append('assessment_and_runtime_changed_together')
            facts = [p for p in facts if p != path]
            presentation = [p for p in presentation if p != path]
    changed = bool(hits or unknown)
    return {'schema': 'contract-mechanism-impact/v1', 'mechanism_changed': changed,
            'alignment': 'revalidation_required' if changed else 'inherited_locked_mechanism',
            'factor_hits': hits, 'configuration_facts': facts,
            'frontend_presentation': presentation, 'other_changes': other,
            'unknown_paths': unknown, 'assessment_inputs': assessment_inputs,
            'semantic_proofs': proof, 'base': base, 'head': head,
            'tests_executed': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True)
    parser.add_argument('--head', default='HEAD')
    parser.add_argument('--output')
    parser.add_argument('--worktree', action='store_true')
    args = parser.parse_args()
    base, head = (_git(ROOT, 'rev-parse', ref).strip() for ref in (args.base, args.head))
    # No rename suppression: both removed and introduced dependency identities matter.
    paths = _git(ROOT, 'diff', '--name-only', '--no-renames', base, *([] if args.worktree else [head])).splitlines()
    if args.worktree:
        paths += _git(ROOT, 'ls-files', '--others', '--exclude-standard').splitlines()
        head = 'WORKTREE'
    report = assess(paths, base=base, head=head)
    text = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    print(text, end='')


if __name__ == '__main__':
    main()
