"""Refusal boundaries for pristine CI preparation; no business database needed."""
import tempfile
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import types

from scripts.test import dependency_baseline as baseline


class PreparationTests(unittest.TestCase):
    def environment(self):
        return dict(GITHUB_RUN_ID='12', GITHUB_RUN_ATTEMPT='1', SHARD_INDEX='0',
                    SOURCE_SHA='a'*40, SUITE_NAME='product',
                    COMPOSE_PROJECT_NAME='sc-suite-12-product-0',
                    SC_ENVIRONMENT='test', SC_TEST_TARGET_MODULE='portal',
                    SC_TEST_TARGET_DB='sc_suite_ci_portal')

    def test_exact_run_identity_changes_with_candidate_attempt_and_shard(self):
        env = self.environment()
        original = baseline.identity(env)
        for key, value in [('SOURCE_SHA', 'b'*40), ('GITHUB_RUN_ATTEMPT', '2')]:
            self.assertNotEqual(original, baseline.identity(dict(env, **{key: value})))
        self.assertNotEqual(original, baseline.identity(dict(
            env, SHARD_INDEX='1', COMPOSE_PROJECT_NAME='sc-suite-12-product-1')))
        self.assertNotEqual(original, baseline.identity(dict(
            env, SUITE_NAME='demo', COMPOSE_PROJECT_NAME='sc-suite-12-demo-0')))

    def test_reject_persistent_demo_wrong_target_and_unknown_identity(self):
        for key, value in [('COMPOSE_PROJECT_NAME', 'sc-local-test'),
                           ('COMPOSE_PROJECT_NAME', 'sc-suite-12-0'),
                           ('COMPOSE_PROJECT_NAME', 'sc-suite-12-product-1'),
                           ('SUITE_NAME', ''), ('SUITE_NAME', 'unknown'),
                           ('SUITE_NAME', 'product;DROP'),
                           ('SC_ENVIRONMENT', 'demo'), ('SC_ALLOW_DEMO_DATA', '1'),
                           ('SC_TEST_TARGET_DB', 'sc_dev_demo'),
                           ('SC_TEST_TARGET_DB', 'sc_suite_ci_other'),
                           ('SC_TEST_TARGET_MODULE', 'portal;DROP'),
                           ('GITHUB_RUN_ID', ''), ('SOURCE_SHA', 'unknown')]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                baseline.identity(dict(self.environment(), **{key: value}))

    def test_retry_has_distinct_target_and_same_pristine_baseline(self):
        env = self.environment()
        self.assertEqual(baseline.identity(env), baseline.identity(dict(env, SC_TEST_TARGET_DB='sc_suite_ci_portal_retry1')))

    def test_partition_targets_and_retries_share_only_pristine_baseline_identity(self):
        env = self.environment()
        for part in (0, 1, 3, 12):
            for retry in ('', '_retry1'):
                database = f'sc_suite_ci_portal__part_{part}{retry}'
                with self.subTest(database=database):
                    self.assertEqual(baseline.identity(env), baseline.identity(
                        dict(env, SC_TEST_TARGET_DB=database)))

    def test_partition_identity_keeps_module_namespace_and_name_limits(self):
        for database in (
            'sc_suite_ci_other__part_0', 'sc_suite_ci_portal_extra__part_0',
            'sc_suite_ci_portal__part_', 'sc_suite_ci_portal__part_-1',
            'sc_suite_ci_portal__part_01', 'sc_suite_ci_portal__part_0_retry2',
            'sc_suite_ci_portal__part_0_retry1_retry1',
            'sc_suite_ci_portal__part_0;DROP', 'sc_suite_ci_portal__part_0\n',
            'sc_suite_ci_portal__part_' + '1' * 40,
        ):
            with self.subTest(database=database), self.assertRaises(ValueError):
                baseline.identity(dict(self.environment(), SC_TEST_TARGET_DB=database))

    def test_industry_partition_still_uses_fresh_installation(self):
        for retry in ('', '_retry1'):
            env = dict(self.environment(), SC_TEST_TARGET_MODULE=baseline.CORE,
                       SC_TEST_TARGET_DB=f'sc_suite_ci_{baseline.CORE}__part_2{retry}')
            with self.subTest(retry=retry), patch.object(baseline.subprocess, 'run') as install:
                baseline.prepare(env)
                install.assert_not_called()

    def test_only_transitive_industry_consumers_use_baseline(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name, dependencies in [('wrapper', ['middle']), ('middle', [baseline.CORE]), ('other', ['base']), ('cycle', ['cycle'])]:
                (root/name).mkdir()
                (root/name/'__manifest__.py').write_text(repr({'depends': dependencies}))
            self.assertTrue(baseline.eligible('wrapper', (root,)))
            for name in ('other', 'cycle', baseline.CORE, 'smart_construction_demo'):
                self.assertFalse(baseline.eligible(name, (root,)))

    def test_demo_bypasses_preparation_even_with_its_separate_authority(self):
        with patch.object(baseline, 'identity', side_effect=AssertionError('must remain fresh')):
            baseline.prepare({'SC_TEST_TARGET_MODULE': 'smart_construction_demo'})

    def test_ambiguous_manifest_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            roots = [Path(folder)/'a', Path(folder)/'b']
            for root in roots:
                (root/'wrapper').mkdir(parents=True)
                (root/'wrapper'/'__manifest__.py').write_text(repr({'depends': [baseline.CORE]}))
            with self.assertRaises(ValueError):
                baseline.eligible('wrapper', roots)


    def test_pristine_baseline_installed_once_and_filestore_clones_are_independent(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            existing, queries, installs = set(), [], []
            cursor = MagicMock()
            result = []
            def execute(query, parameters=None):
                queries.append(str(query))
                result.clear()
                if str(query).startswith('SELECT datname'):
                    result.extend((name,) for name in parameters if name in existing)
                elif str(query).startswith('SELECT name'):
                    result.extend([(baseline.CORE, 'installed'), (parameters[1], 'uninstalled')])
            cursor.execute.side_effect = execute
            cursor.fetchall.side_effect = lambda: list(result)
            connection = MagicMock()
            connection.cursor.return_value.__enter__.return_value = cursor
            connection.__enter__.return_value = connection
            driver = types.ModuleType('psycopg2')
            driver.connect = MagicMock(return_value=connection)
            driver.sql = MagicMock()
            def install(command, **kwargs):
                installs.append(command)
                db = command[command.index('-d')+1]
                existing.add(db)
                (data/'filestore'/db).mkdir(parents=True)
                (data/'filestore'/db/'attachment').write_text('pristine')
                return types.SimpleNamespace(returncode=0)
            env = dict(self.environment(), DB_USER='odoo', DB_PASSWORD='unused-fixture')
            with patch.dict('sys.modules', {'psycopg2': driver}), patch.object(baseline, 'DATA', data), patch.object(baseline, 'eligible', return_value=True), patch.object(baseline.subprocess, 'run', side_effect=install):
                baseline.prepare(env)
                (data/'filestore'/env['SC_TEST_TARGET_DB']/'attachment').write_text('test mutation')
                second = dict(env, SC_TEST_TARGET_MODULE='seed', SC_TEST_TARGET_DB='sc_suite_ci_seed')
                baseline.prepare(second)
                self.assertEqual((data/'filestore'/second['SC_TEST_TARGET_DB']/'attachment').read_text(), 'pristine')
                self.assertEqual(len(installs), 1)
                self.assertNotIn('--test-enable', installs[0])
                self.assertFalse(any(x.startswith('--test-tags') for x in installs[0]))
                self.assertEqual(installs[0][installs[0].index('-i')+1], baseline.CORE)
                # The same target cannot be overwritten after it has run tests.
                with self.assertRaises(ValueError):
                    baseline.prepare(env)
                # Missing provenance must never adopt an arbitrary existing DB.
                next((data/'ci-dependency-preparation').glob('*.json')).unlink()
                with self.assertRaises(ValueError):
                    baseline.prepare(dict(env, SC_TEST_TARGET_MODULE='new', SC_TEST_TARGET_DB='sc_suite_ci_new'))


    def test_core_lifecycle_template_preserves_fresh_target_install(self):
        env = dict(self.environment(), SC_TEST_TARGET_MODULE='smart_core',
                   SC_TEST_TARGET_DB='sc_suite_ci_smart_core', DB_USER='odoo',
                   DB_PASSWORD='unused-fixture')
        key = baseline.identity(env)
        self.assertEqual(key['dependency'], 'smart_core')
        self.assertTrue(baseline.baseline_name(key).startswith('sc_test_template__ci_'))
        with tempfile.TemporaryDirectory() as folder:
            cursor = MagicMock()
            cursor.fetchall.side_effect = [[], [('smart_core', 'installed')]]
            connection = MagicMock()
            connection.cursor.return_value.__enter__.return_value = cursor
            connection.__enter__.return_value = connection
            driver = types.ModuleType('psycopg2')
            driver.connect = MagicMock(return_value=connection)
            driver.sql = MagicMock()
            with patch.dict('sys.modules', {'psycopg2': driver}), patch.object(
                baseline, 'DATA', Path(folder)
            ), patch.object(baseline.subprocess, 'run', return_value=types.SimpleNamespace(returncode=0)) as install:
                baseline.prepare(env)
            command = install.call_args.args[0]
            self.assertEqual(command[command.index('-i') + 1], 'smart_core')
            self.assertNotIn('--test-enable', command)
            self.assertNotIn('--test-tags', command)
            driver.sql.SQL.assert_not_called()  # no clone into the target under test
            self.assertFalse((Path(folder) / 'filestore' / env['SC_TEST_TARGET_DB']).exists())
            self.assertEqual(len(cursor.execute.call_args_list), 2)

    def test_shell_enables_matrix_only_for_prepared_core(self):
        script = Path(__file__).with_name('test.sh').read_text()
        fragment = script.split('PREPARATION_ARGS=()', 1)[1].split('RUN_RM=', 1)[0]
        env = dict(os.environ, ROOT_DIR='/fixture', DB_NAME='sc_suite_ci_smart_core',
                   COMPOSE_PROJECT_NAME='sc-suite-12-product-0', ADDONS_EXTERNAL_MOUNT='/fixture')
        for module, enabled, tags, expected in [
            ('smart_core', '1', '', True), ('portal', '1', '', False),
            ('smart_core', '0', '', False), ('smart_core', '1', 'sc_gate', False),
        ]:
            with self.subTest(module=module, enabled=enabled, tags=tags):
                result = subprocess.run(['bash', '-eu', '-c', 'PREPARATION_ARGS=()\n' + fragment
                                         + '\nprintf "%s" "$PREPARATION_COMMAND"'],
                                        env=dict(env, MODULE=module, SC_TEST_DEPENDENCY_PREPARATION=enabled,
                                                 TEST_TAGS_INPUT=tags), capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual('export SC_EXTENSION_LIFECYCLE_MATRIX=1' in result.stdout, expected)
                if expected:
                    self.assertIn('$(python3 /tmp/sc-dependency-baseline.py --extension-template-name)', result.stdout)

    def test_real_shell_gate_disables_preparation_for_explicit_test_tags(self):
        script = (Path(__file__).with_name('test.sh')).read_text()
        fragment = script.split('PREPARATION_ARGS=()', 1)[1].split('RUN_RM=', 1)[0]
        env = dict(os.environ, SC_TEST_DEPENDENCY_PREPARATION='1', ROOT_DIR='/fixture',
                   MODULE='portal', DB_NAME='sc_suite_ci_portal',
                   COMPOSE_PROJECT_NAME='sc-suite-12-product-0',
                   ADDONS_EXTERNAL_MOUNT='/fixture/external')
        for override in ('', 'sc_gate/smart_construction_core,sc_gate/portal', 'sc_gate'):
            with self.subTest(override=override):
                result = subprocess.run(['bash', '-eu', '-c', 'PREPARATION_ARGS=()\n' + fragment
                                         + '\nprintf "%s" "$PREPARATION_COMMAND"'],
                                        env=dict(env, TEST_TAGS_INPUT=override), capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(bool(result.stdout), not bool(override))

    def test_test_container_receives_exact_attempt_database_identity(self):
        script = (Path(__file__).with_name('test.sh')).read_text()
        self.assertIn('-e "SC_TEST_DB_NAME=${DB_NAME}"', script)
        self.assertLess(
            script.index('-e "SC_TEST_DB_NAME=${DB_NAME}"'),
            script.index('--entrypoint bash odoo'),
        )

    def test_preparation_container_receives_exact_suite_environment_identity(self):
        script = (Path(__file__).with_name('test.sh')).read_text()
        fragment = script.split('PREPARATION_ARGS=()', 1)[1].split('RUN_RM=', 1)[0]
        env = dict(
            os.environ,
            ROOT_DIR='/fixture',
            MODULE='smart_construction_acceptance_fixture',
            DB_NAME='sc_suite_ci_smart_construction_acceptance_fixture',
            GITHUB_RUN_ID='45341434954',
            GITHUB_RUN_ATTEMPT='1',
            SHARD_INDEX='0',
            SOURCE_SHA='a' * 40,
            SUITE_NAME='acceptance',
            COMPOSE_PROJECT_NAME='sc-suite-45341434954-acceptance-0',
            ADDONS_EXTERNAL_MOUNT='/fixture/external',
            SC_TEST_DEPENDENCY_PREPARATION='1',
            SC_ENVIRONMENT='test',
            SC_ALLOW_DEMO_DATA='0',
            TEST_TAGS_INPUT='',
        )
        result = subprocess.run(
            ['bash', '-eu', '-c', 'PREPARATION_ARGS=()\n' + fragment
             + '\nprintf "%s\\n" "${PREPARATION_ARGS[@]}"'],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for expected in (
            'SC_TEST_TARGET_MODULE=smart_construction_acceptance_fixture',
            'SC_TEST_TARGET_DB=sc_suite_ci_smart_construction_acceptance_fixture',
            'SUITE_NAME=acceptance',
            'SC_ENVIRONMENT=test',
            'SC_ALLOW_DEMO_DATA=0',
            'COMPOSE_PROJECT_NAME=sc-suite-45341434954-acceptance-0',
        ):
            self.assertIn(expected, result.stdout.splitlines())


if __name__ == '__main__':
    unittest.main()
