import json
import subprocess
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import yaml
from scripts.dev import local_test_runner as runner


class LocalTestRunnerTest(unittest.TestCase):
    def test_explicit_network_skips_host_routes_docker_subnets_and_concurrent_leases(self):
        project = "sc-local-test-0123456789ab"
        commands = []

        def docker(argv, env):
            commands.append(argv)
            if argv == ["docker", "network", "ls", "-q"]:
                return SimpleNamespace(stdout="other")
            if argv == ["docker", "network", "inspect", "other"]:
                return SimpleNamespace(stdout=json.dumps([{
                    "Name": "other", "IPAM": {"Config": [
                        {"Subnet": "10.250.0.16/28"}, {"Subnet": "fd00::/64"},
                    ]},
                }]))
            if argv[0] == "ip":
                return SimpleNamespace(stdout='[{"dst":"default"},{"dst":"10.250.0.0/28"}]')
            if "10.250.0.32/28" in argv:
                raise subprocess.CalledProcessError(
                    1, argv, stderr="Pool overlaps with other one on this address space",
                )
            return SimpleNamespace(stdout="network-id")

        with patch.object(runner, "command", side_effect=docker):
            self.assertEqual(runner.test_network(project, {}, create=True), project + "_default")
        creation = [argv for argv in commands if argv[:3] == ["docker", "network", "create"]]
        self.assertEqual(len(creation), 2)
        self.assertEqual(creation[-1], [
            "docker", "network", "create", "--driver", "bridge", "--subnet", "10.250.0.48/28",
            "--label", f"com.docker.compose.project={project}", "--label",
            "com.docker.compose.network=default", project + "_default",
        ])

    def test_owned_existing_bridge_is_reused_and_a_foreign_bridge_is_rejected(self):
        project = "sc-local-test-0123456789ab"
        name = project + "_default"
        for owner in (project, "foreign"):
            network = {"Name": name, "Driver": "bridge", "Scope": "local",
                       "Labels": {"com.docker.compose.project": owner, "com.docker.compose.network": "default"}}
            with self.subTest(owner=owner), patch.object(runner, "command", side_effect=[
                SimpleNamespace(stdout="network-id"), SimpleNamespace(stdout=json.dumps([network])),
            ]) as command:
                if owner == project:
                    self.assertEqual(runner.test_network(project, {}, create=True), name)
                else:
                    with self.assertRaisesRegex(ValueError, "unowned test network"):
                        runner.test_network(project, {}, create=True)
                self.assertEqual(command.call_count, 2)

    def test_down_network_lookup_does_not_allocate_when_absent(self):
        with patch.object(runner, "command", side_effect=[
            SimpleNamespace(stdout="other"), SimpleNamespace(stdout='[{"Name":"other"}]'),
        ]) as command:
            self.assertIsNone(runner.test_network("sc-local-test-0123456789ab", {}, create=False))
            self.assertEqual(command.call_count, 2)

    def test_failed_start_releases_only_services_owned_by_the_test(self):
        with tempfile.TemporaryDirectory() as root:
            profile = self.profile_file(root)
            for running in ("", "db\nredis"):
                lifecycle = []

                def command(argv, env):
                    if argv[:3] == ["git", "rev-parse", "--git-common-dir"]:
                        return SimpleNamespace(stdout=root)
                    if argv[:3] == ["docker", "ps", "--filter"]:
                        return SimpleNamespace(stdout=running)
                    if argv[-3:] == ["config", "--format", "json"]:
                        return SimpleNamespace(stdout="{}")
                    if argv[-5:] == ["up", "-d", "--wait", "db", "redis"]:
                        lifecycle.append("up")
                        raise ValueError("synthetic carrier startup failure")
                    if argv[-1] == "down":
                        lifecycle.append("down")
                    return SimpleNamespace(stdout="")

                with self.subTest(running=running), patch.object(runner, "PROFILE", profile), \
                        patch.object(runner, "command", side_effect=command), \
                        patch.object(runner, "compose_config"), patch.object(runner, "test_network"):
                    self.assertEqual(runner.main(["test", "--env-file", str(profile),
                                                  "--module", "smart_core"]), 2)
                self.assertEqual(lifecycle, ["up"] if running else ["up", "down"])

    def test_test_database_has_expanded_shared_memory(self):
        compose = yaml.safe_load(
            (runner.ROOT / "docker-compose.test-isolation.yml").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(compose["services"]["db"]["shm_size"], "256m")

    def test_make_environment_scenario_is_validated_before_runtime(self):
        for scenario, module, valid in (
            ('payment_approval_order', 'smart_construction_core', True),
            ('payment_approval_order', 'smart_core', False),
            ('unknown', 'smart_construction_core', False),
        ):
            with self.subTest(scenario=scenario, module=module), \
                    patch.dict(runner.os.environ, {'LOCAL_TEST_UPGRADE_SCENARIO': scenario}), \
                    patch.object(runner, 'profile', side_effect=ValueError('test stop before runtime')) as profile, \
                    patch.object(runner, 'command') as command:
                self.assertEqual(runner.main(['test', '--module', module]), 2)
                self.assertEqual(profile.called, valid)
                command.assert_not_called()

    def test_upgrade_scenario_is_bounded_to_fresh_test_module(self):
        database = runner.attempt_database_name('1795425004279808499')
        self.assertEqual(runner.upgrade_rehearsal_script('', 'smart_core', database), '')
        with self.assertRaises(ValueError):
            runner.upgrade_rehearsal_script('payment_approval_order', 'smart_core', database)
        with patch.object(runner, 'profile') as profile:
            self.assertEqual(runner.main(['prepare', '--upgrade-scenario', 'payment_approval_order']), 2)
            profile.assert_not_called()
        script = runner.upgrade_rehearsal_script('payment_approval_order', 'smart_construction_core', database)
        self.assertIn(f'-d {database}', script)
        self.assertIn(f"--db-filter='^{database}$'", script)
        self.assertIn('-u smart_construction_core --stop-after-init', script)
        self.assertNotIn('dropdb', script)
        self.assertNotIn('sc_dev_demo', script)

    def test_upgrade_evidence_requires_all_three_successful_phases(self):
        database = runner.attempt_database_name('1795425004279808499')
        phases = ['prepare', 'after_upgrade_1', 'after_upgrade_2']
        rows = [dict(phase=phase, status='passed', database=database) for phase in phases]
        log = '\n'.join('APPROVAL_UPGRADE_EVIDENCE=' + json.dumps(row) for row in rows)
        log += '\nLOCAL_TEST_REAL_UPGRADE=after_upgrade_1\nLOCAL_TEST_REAL_UPGRADE=after_upgrade_2\n'
        self.assertEqual(len(runner.upgrade_rehearsal_outcome(log, 'payment_approval_order', database)), 3)
        for invalid in (log.replace('after_upgrade_2', 'after_upgrade_1'),
                        log.replace('"passed"', '"failed"'), log.replace(database, 'sc_dev_demo'),
                        log.replace('LOCAL_TEST_REAL_UPGRADE=after_upgrade_1', 'missing')):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                runner.upgrade_rehearsal_outcome(invalid, 'payment_approval_order', database)

    def test_actual_template_initializer_is_removed(self):
        import ast
        path = runner.ROOT / 'addons/smart_construction_core/models/support/approval_policy.py'
        tree = ast.parse(path.read_text())
        self.assertFalse(any(
            isinstance(node, ast.FunctionDef)
            and node.name == 'apply_user_visible_approval_templates'
            for node in ast.walk(tree)
        ))
        sync = runner.ROOT / 'addons/smart_construction_core/data/approval_policy_tier_sync.xml'
        self.assertNotIn(
            'apply_user_visible_approval_templates',
            sync.read_text(),
        )

    def profile_file(self, root, **changes):
        values = dict(runner.PROFILE_IDENTITY, SC_ENVIRONMENT='dev', DB_PASSWORD='private', ADMIN_PASSWD='private', JWT_SECRET='private')
        values.update(changes)
        path = Path(root) / '.env.local.test'
        path.write_text(''.join(f'{key}={value}\n' for key,value in values.items()))
        path.chmod(0o600)
        return path

    def test_exact_registered_profile_and_legacy_purpose_are_read_only(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.profile_file(root)
            before = path.read_bytes()
            with patch.object(runner, 'PROFILE', path):
                self.assertEqual(runner.profile(path)['DB_NAME'], 'sc_test')
            self.assertEqual(before, path.read_bytes())

    def test_foreign_identity_rejected_before_any_docker_command(self):
        for key in runner.PROFILE_IDENTITY:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as root:
                path = self.profile_file(root, **{key:'foreign'})
                with patch.object(runner, 'PROFILE', path), patch.object(runner, 'command') as command:
                    self.assertEqual(runner.main(['test','--env-file',str(path),'--module','smart_core']),2)
                    command.assert_not_called()

    def test_missing_module_rejected_before_profile_or_docker(self):
        with patch.object(runner, 'profile') as profile, patch.object(runner, 'command') as command:
            self.assertEqual(runner.main(['test']),2)
            profile.assert_not_called()
            command.assert_not_called()

    def test_foreign_file_and_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.profile_file(root)
            with self.assertRaises(ValueError): runner.profile(path)
            alias = Path(root)/'alias';alias.symlink_to(path)
            with patch.object(runner,'PROFILE',alias), self.assertRaises(ValueError): runner.profile(alias)

    def test_ci_ephemeral_profile_is_exact_identity_and_runner_temp_scoped(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            runner_temp = base / "runner-temp"
            runner_temp.mkdir()
            path = runner_temp / "local-test-profile.env"
            values = dict(
                runner.PROFILE_IDENTITY,
                SC_ENVIRONMENT="test",
                DB_PASSWORD="private",
                ADMIN_PASSWD="private",
                JWT_SECRET="private",
            )
            path.write_text(
                "".join(f"{key}={value}\n" for key, value in values.items()),
                encoding="utf-8",
            )
            path.chmod(0o600)
            environment = {
                "GITHUB_ACTIONS": "true",
                "GITHUB_REPOSITORY": "lidefend/sce-backend-odoo",
                "RUNNER_TEMP": str(runner_temp),
            }
            with patch.dict(runner.os.environ, environment, clear=False):
                self.assertEqual(runner.profile(path)["DB_NAME"], "sc_test")
            with patch.dict(runner.os.environ, environment, clear=False):
                with self.assertRaises(ValueError):
                    runner.profile(base / "local-test-profile.env")
            with patch.dict(runner.os.environ, {"GITHUB_ACTIONS": "false"}, clear=False):
                with self.assertRaises(ValueError):
                    runner.profile(path)

    def test_ci_profile_path_is_used_for_compose_identity_and_immutability(self):
        with tempfile.TemporaryDirectory() as root:
            runner_temp = Path(root) / "_temp"
            runner_temp.mkdir()
            path = runner_temp / "local-test-profile.env"
            values = dict(
                runner.PROFILE_IDENTITY,
                SC_ENVIRONMENT="test",
                DB_PASSWORD="private",
                ADMIN_PASSWD="private",
                JWT_SECRET="private",
            )
            path.write_text(
                "".join(f"{key}={value}\n" for key, value in values.items()),
                encoding="utf-8",
            )
            path.chmod(0o600)
            environment = {
                "GITHUB_ACTIONS": "true",
                "GITHUB_REPOSITORY": "lidefend/sce-backend-odoo",
                "RUNNER_TEMP": str(runner_temp),
            }
            with patch.dict(runner.os.environ, environment, clear=False), \
                    patch.object(runner, "command", side_effect=ValueError("stop")) as command:
                self.assertEqual(
                    runner.main(["prepare", "--env-file", str(path)]),
                    2,
                )
                argv, env = command.call_args.args
                self.assertIn(str(path), argv)
                self.assertEqual(env["ENV_FILE"], str(path))

    def test_shell_payload_duplicate_and_readable_secret_file_rejected(self):
        for extra in ('X=$(touch /tmp/never)\n', 'DB_NAME=sc_test\n'):
            with tempfile.TemporaryDirectory() as root:
                path=self.profile_file(root);path.write_text(path.read_text()+extra)
                with patch.object(runner,'PROFILE',path),self.assertRaises(ValueError): runner.profile(path)
        with tempfile.TemporaryDirectory() as root:
            path=self.profile_file(root);path.chmod(0o644)
            with patch.object(runner,'PROFILE',path),self.assertRaises(ValueError): runner.profile(path)

    def test_module_and_tags_cannot_inject_shell(self):
        for module,tags in [('smart_core;true',''),('smart_core','$(id)'),('../smart_core',''),('missing_module','')]:
            with self.subTest(module=module,tags=tags),self.assertRaises(ValueError): runner.selection(module,tags)
        self.assertEqual(runner.selection('smart_core',''),('smart_core','/smart_core'))

    def test_exact_contract_scopes_are_passed_to_the_test_carrier(self):
        with patch.dict(
            runner.os.environ,
            {
                'SC_CONFIGURATION_FACT_SCOPE': '{"scope":"configuration"}',
                'SC_NATIVE_FIELD_SCOPE': '{"scope":"field"}',
                'UNRELATED_SCOPE': 'must-not-pass',
            },
            clear=False,
        ):
            values = runner.selected_test_scope_environment()
        self.assertEqual(
            values,
            [
                'SC_CONFIGURATION_FACT_SCOPE={"scope":"configuration"}',
                'SC_NATIVE_FIELD_SCOPE={"scope":"field"}',
                'SC_PRODUCT_FACT_RELEASE_MODE=iteration',
            ],
        )

    def test_orm_execution_metrics_use_the_attempt_database(self):
        log = """INFO unrelated odoo.service.server: 3 post-tests in 999.99s, 999 queries
INFO attempt odoo.addons.smart_core.handlers.ui_contract_v2_authority: contractSlo {}
INFO attempt odoo.service.server: 1 post-tests in 123.45s, 9876 queries"""
        self.assertEqual(runner.orm_execution_metrics(log, "attempt"), {
            "contract_generations": 1, "post_test_count": 1,
            "post_test_seconds": 123.45, "post_test_sql_queries": 9876,
        })

    def test_large_scope_roundtrips_without_changing_receipt_identity(self):
        raw = json.dumps({"arch": "有效视图" * 40000})
        name = 'SC_CONFIGURATION_FACT_SCOPE'
        with patch.dict(runner.os.environ, {name: raw}):
            packed = runner.selected_test_scope_environment()[0].split("=", 1)[1]
            expected = runner.test_scope_receipt_values()
        self.assertLess(len(packed), 64 * 1024)
        with patch.dict(runner.os.environ, {name: packed}):
            self.assertEqual(runner.test_scope_receipt_values(), expected)

    def test_exact_contract_scopes_are_recorded_with_one_identity(self):
        scopes = {
            'SC_CONFIGURATION_FACT_SCOPE': '{"b":2,"a":1}',
            'SC_NATIVE_FIELD_SCOPE': '{"mapping_status":"ready"}',
        }
        with patch.dict(runner.os.environ, scopes, clear=False):
            configuration, field, digest = runner.test_scope_receipt_values()
        self.assertEqual(configuration, {'a': 1, 'b': 2})
        self.assertEqual(field, {'mapping_status': 'ready'})
        with patch.dict(
            runner.os.environ,
            {
                'SC_CONFIGURATION_FACT_SCOPE': '{"a":1,"b":2}',
                'SC_NATIVE_FIELD_SCOPE': '{"mapping_status":"ready"}',
            },
            clear=False,
        ):
            _, _, reordered = runner.test_scope_receipt_values()
        self.assertEqual(digest, reordered)
        with patch.dict(
            runner.os.environ,
            {'SC_CONFIGURATION_FACT_SCOPE': '[]'},
            clear=False,
        ), self.assertRaisesRegex(ValueError, 'must be an object or null'):
            runner.test_scope_receipt_values()

    def test_nonzero_unique_case_identities_and_module_are_required(self):
        database = runner.attempt_database_name('1795425004279808499')
        line=f'2026-10-26 00:00:00,000 1 INFO {database} odoo.addons.smart_core.tests.test_example: Starting Example.test_one ...\n'
        self.assertEqual(runner.outcome(line,'smart_core',database),['smart_core.tests.test_example:Example.test_one'])
        for text in ('',line+line,line.replace(database,'sc_dev_demo'),line.replace('smart_core','other')):
            with self.assertRaises(ValueError): runner.outcome(text,'smart_core',database)

    def test_make_and_environment_overrides_do_not_reach_compose(self):
        with tempfile.TemporaryDirectory() as root:
            path=self.profile_file(root)
            with patch.object(runner,'PROFILE',path), patch.dict(runner.os.environ,{'DB_NAME':'sc_dev_demo','MAKEFLAGS':'DB_NAME=sc_dev_demo','MAKEOVERRIDES':'DB_NAME=sc_dev_demo','COMPOSE_PROJECT_NAME':'foreign','COMPOSE_FILE':'foreign.yml'}),patch.object(runner,'command',side_effect=ValueError('stop')) as command:
                self.assertEqual(runner.main(['prepare','--env-file',str(path)]),2)
                argv,env=command.call_args.args
                self.assertEqual(env['DB_NAME'],'sc_test')
                self.assertEqual(env['SC_ENVIRONMENT'],'test')
                for key in ('MAKEFLAGS','MAKEOVERRIDES','COMPOSE_FILE'): self.assertNotIn(key,env)
                self.assertTrue(
                    any(
                        item.startswith('sc-local-test-')
                        for item in argv
                        if isinstance(item, str)
                    )
                )


    def test_cleanup_only_removes_exact_owned_carrier_and_checks_absence(self):
        from types import SimpleNamespace
        project = runner.IDENTITY['COMPOSE_PROJECT_NAME']
        name=project + '-attempt-123'
        row={'Name':'/'+name,'Id':'exact-id','Config':{'Labels':{'com.docker.compose.project':project,'com.docker.compose.service':'odoo'}}}
        replies=[name,json.dumps([row]),'', '']
        with patch.object(runner,'command',side_effect=[SimpleNamespace(stdout=x) for x in replies]) as command:
            self.assertEqual(runner.cleanup_carrier(name,{}),'removed_exact_carrier')
            self.assertEqual(command.call_args_list[2].args[0],['docker','rm','-f','exact-id'])
        row['Config']['Labels']['com.docker.compose.project']='sc-local-dev'
        with patch.object(runner,'command',side_effect=[SimpleNamespace(stdout=name),SimpleNamespace(stdout=json.dumps([row]))]) as command:
            with self.assertRaises(ValueError): runner.cleanup_carrier(name,{})
            self.assertEqual(command.call_count,2)

    def test_source_fingerprint_detects_untracked_changes_deletions_and_mode(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); f=root/'test.py';f.write_text('first')
            with patch.object(runner,'ROOT',root),patch.object(runner,'command',return_value=SimpleNamespace(stdout='test.py\0new.py\0')):
                before=runner.source_fingerprint({})
                (root/'new.py').write_text('new');self.assertNotEqual(before,runner.source_fingerprint({}))
                before=runner.source_fingerprint({});f.chmod(0o755);self.assertNotEqual(before,runner.source_fingerprint({}))
                before=runner.source_fingerprint({});f.unlink();self.assertNotEqual(before,runner.source_fingerprint({}))

    def test_schema_fingerprint_tracks_install_inputs_not_request_handlers(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / 'addons' / 'smart_core' / 'models' / 'model.py'
            handler = root / 'addons' / 'smart_core' / 'handlers' / 'handler.py'
            wizard = root / 'addons' / 'smart_core' / 'wizard' / 'wizard.py'
            wizard_view = root / 'addons' / 'smart_core' / 'wizard' / 'wizard_views.xml'
            manifest = root / 'addons' / 'smart_core' / '__manifest__.py'
            for path in (model, handler, wizard, wizard_view, manifest):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('value = 1')
            names = '\0'.join(
                str(path.relative_to(root))
                for path in (model, handler, wizard, wizard_view, manifest)
            ) + '\0'
            with patch.object(runner, 'ROOT', root), \
                    patch.object(runner, 'command', return_value=SimpleNamespace(stdout=names)):
                before = runner.schema_fingerprint({})
                handler.write_text('value = 2')
                self.assertEqual(before, runner.schema_fingerprint({}))
                model.write_text('value = 2')
                self.assertNotEqual(before, runner.schema_fingerprint({}))

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            wizard = root / 'addons' / 'smart_core' / 'wizard' / 'wizard.py'
            wizard_view = root / 'addons' / 'smart_core' / 'wizard' / 'wizard_views.xml'
            manifest = root / 'addons' / 'smart_core' / '__manifest__.py'
            for path in (wizard, wizard_view, manifest):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('value = 1')
            names = '\0'.join(
                str(path.relative_to(root))
                for path in (wizard, wizard_view, manifest)
            ) + '\0'
            with patch.object(runner, 'ROOT', root), \
                    patch.object(runner, 'command', return_value=SimpleNamespace(stdout=names)):
                before = runner.schema_fingerprint({})
                wizard.write_text('value = 2')
                self.assertNotEqual(before, runner.schema_fingerprint({}))
                before = runner.schema_fingerprint({})
                wizard_view.write_text('value = 2')
                self.assertNotEqual(before, runner.schema_fingerprint({}))

    def test_fresh_and_upgrade_fingerprints_split_migration_inputs(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / 'addons' / 'smart_core' / 'models' / 'model.py'
            migration = (
                root
                / 'addons'
                / 'smart_core'
                / 'migrations'
                / '17.0.0.1'
                / 'post-migrate.py'
            )
            manifest = root / 'addons' / 'smart_core' / '__manifest__.py'
            for path in (model, migration, manifest):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('value = 1')
            names = '\0'.join(
                str(path.relative_to(root))
                for path in (model, migration, manifest)
            ) + '\0'
            with patch.object(runner, 'ROOT', root), \
                    patch.object(runner, 'command', return_value=SimpleNamespace(stdout=names)):
                fresh = runner.schema_fingerprint({})
                upgrade = runner.upgrade_schema_fingerprint({})
                migration.write_text('value = 2')
                self.assertEqual(fresh, runner.schema_fingerprint({}))
                self.assertNotEqual(upgrade, runner.upgrade_schema_fingerprint({}))
                before_fresh = runner.schema_fingerprint({})
                before_upgrade = runner.upgrade_schema_fingerprint({})
                model.write_text('value = 2')
                self.assertNotEqual(before_fresh, runner.schema_fingerprint({}))
                self.assertNotEqual(before_upgrade, runner.upgrade_schema_fingerprint({}))

    def test_template_module_must_cover_requested_module_before_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifests = {
                'smart_core': {'depends': []},
                'smart_construction_bundle': {'depends': ['smart_core']},
                'smart_construction_acceptance_fixture': {
                    'depends': ['smart_construction_bundle'],
                },
            }
            for module, payload in manifests.items():
                path = root / 'addons' / module / '__manifest__.py'
                path.parent.mkdir(parents=True)
                path.write_text(repr(payload))
            with patch.object(runner, 'ROOT', root):
                self.assertEqual(
                    runner.module_dependency_closure(
                        'smart_construction_acceptance_fixture'
                    ),
                    {
                        'smart_core',
                        'smart_construction_bundle',
                        'smart_construction_acceptance_fixture',
                    },
                )
                runner.require_template_coverage(
                    'smart_construction_bundle',
                    'smart_core',
                )
                with self.assertRaisesRegex(
                    ValueError,
                    'does not include requested test module',
                ):
                    runner.require_template_coverage(
                        'smart_construction_bundle',
                        'smart_construction_acceptance_fixture',
                    )
                runner.require_template_coverage(
                    'smart_construction_acceptance_fixture',
                    'smart_construction_bundle',
                )

    def test_incompatible_template_fails_before_profile_or_docker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            driver = root / 'scripts/test/odoo_ordered_tests.py'
            driver.parent.mkdir(parents=True)
            driver.write_text('')
            for module, payload in {
                'smart_construction_bundle': {'depends': []},
                'smart_construction_acceptance_fixture': {
                    'depends': ['smart_construction_bundle'],
                },
            }.items():
                path = root / 'addons' / module / '__manifest__.py'
                path.parent.mkdir(parents=True)
                path.write_text(repr(payload))
            with patch.object(runner, 'ROOT', root), \
                    patch.object(runner, 'ORDER_DRIVER', driver), \
                    patch.dict(
                        runner.os.environ,
                        {'LOCAL_TEST_TEMPLATE_MODULE': 'smart_construction_bundle'},
                    ), \
                    patch.object(runner, 'profile') as profile, \
                    patch.object(runner, 'command') as command:
                self.assertEqual(
                    runner.main([
                        'test',
                        '--module',
                        'smart_construction_acceptance_fixture',
                    ]),
                    2,
                )
                profile.assert_not_called()
                command.assert_not_called()

    def test_template_database_slots_are_stable_and_module_specific(self):
        bundle = runner.template_database_name('smart_construction_bundle')
        fixture = runner.template_database_name(
            'smart_construction_acceptance_fixture'
        )
        self.assertEqual(bundle, 'sc_test_template__smart_construction_bundle')
        self.assertEqual(
            fixture,
            'sc_test_template__smart_construction_acceptance_fixture',
        )
        self.assertNotEqual(bundle, fixture)
        self.assertEqual(
            runner.template_marker('smart_construction_bundle').name,
            'sc-test-template__smart_construction_bundle.json',
        )
        with self.assertRaises(ValueError):
            runner.template_database_name('../foreign')

    def test_covering_template_is_selected_only_for_the_exact_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for module, payload in {
                'smart_construction_core': {'depends': []},
                'smart_construction_scene': {
                    'depends': ['smart_construction_core'],
                },
            }.items():
                path = root / 'addons' / module / '__manifest__.py'
                path.parent.mkdir(parents=True)
                path.write_text(repr(payload))
            marker_dir = root / '.runtime/test-baseline'
            marker_dir.mkdir(parents=True)
            runtime = {
                'profile_sha': 'a' * 64,
                'image_id': 'sha256:' + 'b' * 64,
            }
            identity = {
                'profile_sha256': 'a' * 64,
                'image_id': 'sha256:' + 'b' * 64,
                'schema_fingerprint': 'c' * 64,
                'upgrade_schema_fingerprint': 'd' * 64,
            }
            (marker_dir / 'sc-test-template__smart_construction_scene.json').write_text(
                json.dumps({
                    **identity,
                    'template_module': 'smart_construction_scene',
                    'template_database': runner.template_database_name(
                        'smart_construction_scene'
                    ),
                })
            )
            with patch.object(runner, 'ROOT', root):
                self.assertEqual(
                    runner.reusable_template_module(
                        root,
                        'smart_construction_core',
                        **{
                            **runtime,
                            'image_id': 'sha256:' + 'e' * 64,
                        },
                    ),
                    'smart_construction_core',
                )
                self.assertEqual(
                    runner.reusable_template_module(
                        root,
                        'smart_construction_core',
                        **runtime,
                    ),
                    'smart_construction_scene',
                )

    def test_template_refresh_requires_the_verified_runtime_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'sc-test-template__smart_construction_scene.json'
            value = {
                'key': 'a' * 64,
                'profile_sha256': 'b' * 64,
                'image_id': 'sha256:' + 'c' * 64,
                'template_module': 'smart_construction_scene',
                'template_database': 'sc_test_template__smart_construction_scene',
            }
            marker.write_text(json.dumps(value))
            options = {
                'database_comment': value['key'],
                'profile_sha': value['profile_sha256'],
                'image_id': value['image_id'],
                'template_module': value['template_module'],
                'template_database': value['template_database'],
            }
            self.assertTrue(runner.template_refresh_allowed(marker, **options))
            self.assertFalse(runner.template_refresh_allowed(
                marker,
                **{**options, 'database_comment': 'd' * 64},
            ))

    def test_template_upgrade_script_is_bounded_to_repository_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for module, payload in {
                'smart_construction_core': {'depends': ['base']},
                'smart_construction_scene': {
                    'depends': ['smart_construction_core', 'web'],
                },
            }.items():
                path = root / 'addons' / module / '__manifest__.py'
                path.parent.mkdir(parents=True)
                path.write_text(repr(payload))
            with patch.object(runner, 'ROOT', root):
                self.assertEqual(
                    runner.repository_template_modules(
                        'smart_construction_scene'
                    ),
                    (
                        'smart_construction_core',
                        'smart_construction_scene',
                    ),
                )
        script = runner.template_upgrade_script(
            ['smart_construction_scene', 'smart_construction_core'],
            'sc_test_123456789abc_abcdef123456',
        )
        self.assertIn(
            '-u smart_construction_core,smart_construction_scene',
            script,
        )
        with self.assertRaises(ValueError):
            runner.template_upgrade_script(['../foreign'], 'sc_test_123456789abc_abcdef123456')

    def test_template_identity_is_read_from_database_not_worktree_marker(self):
        identity_a = 'a' * 64
        identity_b = 'b' * 64
        self.assertFalse(runner.template_is_ready(
            database_comment=identity_b,
            template_key=identity_a,
            exists=True,
            requested_module_installed=True,
        ))
        self.assertTrue(runner.template_is_ready(
            database_comment=identity_a,
            template_key=identity_a,
            exists=True,
            requested_module_installed=True,
        ))
        self.assertFalse(runner.template_is_ready(
            database_comment=identity_a,
            template_key=identity_a,
            exists=True,
            requested_module_installed=False,
        ))

    def test_template_reuse_decision_names_the_exact_rebuild_cause(self):
        identity = 'a' * 64
        self.assertEqual(
            runner.template_reuse_decision(
                database_comment="",
                template_key=identity,
                exists=False,
                requested_module_installed=False,
            ),
            "rebuild:template_missing",
        )
        self.assertEqual(
            runner.template_reuse_decision(
                database_comment="b" * 64,
                template_key=identity,
                exists=True,
                requested_module_installed=True,
            ),
            "rebuild:template_identity_changed",
        )
        self.assertEqual(
            runner.template_reuse_decision(
                database_comment=identity,
                template_key=identity,
                exists=True,
                requested_module_installed=False,
            ),
            "rebuild:requested_module_missing",
        )
        self.assertEqual(
            runner.template_reuse_decision(
                database_comment=identity,
                template_key=identity,
                exists=True,
                requested_module_installed=True,
            ),
            "reuse",
        )

    def test_environment_plan_is_emitted_for_reuse_disabled(self):
        import io
        from contextlib import redirect_stdout
        stream = io.StringIO()
        with redirect_stdout(stream):
            runner.emit_environment_plan(
                environment=runner.IDENTITY['COMPOSE_PROJECT_NAME'] + '/sc_test',
                template_module="smart_construction_core",
                requested_module="smart_construction_core",
                template_database="sc_test_template__smart_construction_core",
                template_key="a" * 64,
                decision="rebuild:template_reuse_disabled",
            )
        line = stream.getvalue().strip()
        self.assertTrue(line.startswith("[local.test] environment_plan="))
        payload = json.loads(line.split("=", 1)[1])
        self.assertEqual(
            payload["decision"],
            "rebuild:template_reuse_disabled",
        )
        self.assertEqual(
            payload["template_database"],
            "sc_test_template__smart_construction_core",
        )
        self.assertEqual(
            payload["environment"],
            runner.IDENTITY["COMPOSE_PROJECT_NAME"] + "/sc_test",
        )

    def test_worktree_identity_isolates_project_volumes_and_lock(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            one = runner.test_identity(Path(first))
            two = runner.test_identity(Path(second))
            self.assertNotEqual(
                one["COMPOSE_PROJECT_NAME"],
                two["COMPOSE_PROJECT_NAME"],
            )
            self.assertNotEqual(one["DB_DATA"], two["DB_DATA"])
            self.assertNotEqual(one["REDIS_DATA"], two["REDIS_DATA"])
            self.assertNotEqual(one["ODOO_DATA"], two["ODOO_DATA"])
            self.assertEqual(one["DB_NAME"], "sc_test")
            self.assertEqual(two["DB_NAME"], "sc_test")
            self.assertNotEqual(
                runner.worktree_key(Path(first)),
                runner.worktree_key(Path(second)),
            )

    def test_attempt_uses_unique_database_cloned_into_worktree_carrier(self):
        one = runner.attempt_database_name("1795425004279808499")
        two = runner.attempt_database_name("1795425004279808500")
        self.assertNotEqual(one, two)
        self.assertRegex(one, r'^sc_test_[a-f0-9]{12}_[a-f0-9]{12}$')
        self.assertEqual(runner.attempt_identity(one)["DB_NAME"], one)
        self.assertEqual(runner.attempt_identity(one)["ODOO_DBFILTER"], f"^{one}$")
        self.assertEqual(
            runner.attempt_identity(one)["COMPOSE_PROJECT_NAME"],
            runner.IDENTITY["COMPOSE_PROJECT_NAME"],
        )
        with self.assertRaises(ValueError):
            runner.attempt_database_name("not-an-attempt")

if __name__=='__main__': unittest.main()
