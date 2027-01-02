import json
import hashlib
import copy
import os
import subprocess
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import yaml
from scripts.dev import local_test_runner as runner


def template_identity_fixture(
    root,
    paths,
    *,
    hidden_tests=(),
    schema='schema-a',
    dependency_closure=('smart_core',),
    runtime_image='sha256:' + '1' * 64,
    postgresql_image='sha256:' + '2' * 64,
    profile_sha='profile-a',
):
    installation_sources, source_manifest = (
        runner.product_template_installation_identity(
            {},
            hidden_tests,
            paths=paths,
        )
    )
    template_module = 'smart_core'
    key_inputs = {
        'schema': schema,
        'installation_sources': installation_sources,
        'profile': profile_sha,
        'image': runtime_image,
        'template_module': template_module,
    }
    template_key = hashlib.sha256(
        json.dumps(key_inputs, sort_keys=True).encode('utf-8')
    ).hexdigest()
    return runner.template_identity_document(
        template_key=template_key,
        key_inputs=key_inputs,
        schema=schema,
        installation_sources=installation_sources,
        runtime_image=runtime_image,
        postgresql_image=postgresql_image,
        profile_sha256=profile_sha,
        profile_values={
            'DB_NAME': 'sc_test',
            'DB_PASSWORD': 'must-not-be-persisted',
            'ODOO_PORT': '8073',
        },
        template_module=template_module,
        dependency_closure=dependency_closure,
        source_manifest=source_manifest,
    )


def baseline_upgrade_snapshot_fixture():
    return {
        'modules': [
            {'name': 'base', 'state': 'installed', 'version': '17.0.1'},
            {'name': 'smart_core', 'state': 'installed', 'version': '17.0.1.0'},
            {
                'name': 'smart_construction_core',
                'state': 'installed',
                'version': '17.0.1.0',
            },
            {
                'name': 'smart_construction_scene',
                'state': 'installed',
                'version': '17.0.1.0',
            },
            {'name': 'unrelated', 'state': 'installed', 'version': '17.0.1.0'},
        ],
        'dependencies': [
            {
                'module': 'smart_core',
                'dependency': 'base',
                'auto_install_required': True,
            },
            {
                'module': 'smart_construction_core',
                'dependency': 'smart_core',
                'auto_install_required': True,
            },
            {
                'module': 'smart_construction_scene',
                'dependency': 'smart_construction_core',
                'auto_install_required': True,
            },
            {
                'module': 'unrelated',
                'dependency': 'base',
                'auto_install_required': True,
            },
        ],
        'fields': [
            {
                'model': 'res.partner',
                'name': 'smart_code',
                'ttype': 'char',
                'relation': '',
                'relation_field': '',
                'store': True,
                'required': False,
                'readonly': False,
                'state': 'base',
                'modules': 'smart_core',
            },
            {
                'model': 'project.project',
                'name': 'sc_stage',
                'ttype': 'selection',
                'relation': '',
                'relation_field': '',
                'store': True,
                'required': False,
                'readonly': False,
                'state': 'base',
                'modules': 'smart_construction_core',
            },
            {
                'model': 'unrelated.model',
                'name': 'legacy',
                'ttype': 'char',
                'relation': '',
                'relation_field': '',
                'store': True,
                'required': False,
                'readonly': False,
                'state': 'base',
                'modules': 'unrelated',
            },
        ],
        'records': [
            {
                'module': 'smart_core',
                'name': 'view_partner_core',
                'model': 'ir.ui.view',
                'res_id': 1,
                'noupdate': False,
            },
            {
                'module': 'smart_construction_core',
                'name': 'menu_project',
                'model': 'ir.ui.menu',
                'res_id': 2,
                'noupdate': False,
            },
            {
                'module': 'unrelated',
                'name': 'menu_unrelated',
                'model': 'ir.ui.menu',
                'res_id': 3,
                'noupdate': False,
            },
        ],
    }


class LocalTestRunnerTest(unittest.TestCase):
    def test_definitive_scope_errors_precede_runtime_and_database(self):
        detail = 'addons/smart_construction_core/models/core/general_contract.py:state: dynamic positional field argument requires explicit mapping: 0'
        for key, scope, diagnostic in [
            ('SC_NATIVE_FIELD_SCOPE', {'mapping_status': 'blocked', 'blocked_reasons': [detail]}, detail),
            ('SC_CONFIGURATION_FACT_SCOPE', {'paths': ['views/item.xml'],
                                             'unresolved_fact_scope': 'ParseError: mismatched tag'}, 'views/item.xml'),
            ('SC_CONFIGURATION_FACT_SCOPE', {'paths': ['views/item.xml'],
                                             'unresolved_fact_scope': 'removed field declaration requires installed-value mapping: views/item.xml'}, 'views/item.xml'),
        ]:
            with self.subTest(key=key), patch.dict(os.environ, {key: json.dumps(scope)}, clear=True), \
                    patch.object(runner, 'managed_runtime') as runtime, patch('builtins.print') as output:
                self.assertEqual(runner.main(['test', '--module', 'smart_construction_core']), 2)
                runtime.assert_not_called()
                self.assertIn(diagnostic, output.call_args.args[0])

    def test_unresolved_configuration_scope_fails_static_but_unknown_native_field_defers(self):
        with self.assertRaisesRegex(ValueError, 'record lifecycle requires explicit mapping'):
            runner.check_static_fact_errors(
                {'unresolved_fact_scope': 'record lifecycle requires explicit mapping'},
                {'mapping_status': 'ready'},
            )
        runner.check_static_fact_errors(None, None)
        runner.check_static_fact_errors(None, {'mapping_status': 'blocked', 'blocked_reasons': [
            'module: dependency closure is not statically resolvable']})

    def test_formal_candidate_requires_clean_exact_head(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(runner, "ROOT", Path(directory)):
            def git(*args):
                return subprocess.check_output(["git", *args], cwd=directory, text=True).strip()
            git("init", "-q")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit", "--allow-empty", "-qm", "base")
            head = git("rev-parse", "HEAD")
            with patch.dict(os.environ, LOCAL_TEST_EXPECTED_HEAD=head):
                self.assertEqual(runner.candidate_head({}), head)
                with patch.dict(os.environ, LOCAL_TEST_EXPECTED_HEAD="0" * 40):
                    with self.assertRaisesRegex(ValueError, "HEAD mismatch"):
                        runner.candidate_head({})
                (Path(directory) / "pending").write_text("draft")
                with patch.object(runner, "managed_runtime", return_value=({}, {}, "", {}, [], {})), \
                        patch.object(runner, "require_template_coverage"), patch.object(runner, "test_network") as runtime:
                    self.assertEqual(runner.main(["test", "--module", "example", "--tags", "/example"]), 2)
                    runtime.assert_not_called()
                git("add", "pending")
                with self.assertRaisesRegex(ValueError, "clean worktree"):
                    runner.candidate_head({})

    def test_main_baseline_commit_requires_clean_main_at_origin(self):
        sha = 'a' * 40

        def output(value):
            return SimpleNamespace(stdout=value)

        with patch.object(
            runner,
            'command',
            side_effect=(
                output('main\n'),
                output(sha + '\n'),
                output(sha + '\n'),
                output(''),
            ),
        ):
            self.assertEqual(runner.main_baseline_commit({}), sha)
        with patch.object(
            runner,
            'command',
            side_effect=(output('feature/example\n'),),
        ):
            self.assertIsNone(runner.main_baseline_commit({}))
        with patch.object(
            runner,
            'command',
            side_effect=(
                output('main\n'),
                output(sha + '\n'),
                output('b' * 40 + '\n'),
            ),
        ):
            self.assertIsNone(runner.main_baseline_commit({}))
        with patch.object(
            runner,
            'command',
            side_effect=(
                output('main\n'),
                output(sha + '\n'),
                output(sha + '\n'),
                output('1 .M N...\n'),
            ),
        ):
            self.assertIsNone(runner.main_baseline_commit({}))

    def test_candidate_snapshot_and_drift_before_execution(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as dest:
            root, snapshot = Path(directory), Path(dest)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            test = root / "addons/example/tests/test_one.py"
            test.parent.mkdir(parents=True)
            test.write_text("original")
            (root / ".env").write_text("private")
            with patch.object(runner, "ROOT", root):
                (root / "docker-compose.yml").write_text("services: {}")
                initial = runner.source_fingerprint({})
                override = runner.freeze_inputs(root, snapshot, [
                    "addons/example/tests/test_one.py", ".env", "docker-compose.yml",
                ], "sha256:" + "a" * 64)
                self.assertEqual(runner.product_template_installation_sources({}),
                                 runner.product_template_installation_sources({}, snapshot=snapshot))
                mounts = json.loads(override.read_text())["services"]["odoo"]["volumes"]
                self.assertTrue(all(v["read_only"] and Path(v["source"]).is_relative_to(snapshot) for v in mounts))
                self.assertIn("/mnt/source-addons", [v["target"] for v in mounts])
                self.assertFalse((snapshot / ".env").exists())
                self.assertEqual(initial, runner.source_fingerprint({}, snapshot))
                test.write_text("edited")
                self.assertEqual((snapshot / test.relative_to(root)).read_text(), "original")
                self.assertNotEqual(initial, runner.source_fingerprint({}))
                with patch.object(runner, "candidate_head", return_value="old"):
                    with self.assertRaisesRegex(ValueError, "candidate changed"):
                        runner.check_frozen({}, "old", initial)

    def test_install_reads_bind_helpers_and_defer_only_unopened_code(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            module = root / "addons/example"
            helper = module / "core/on_demand.py"
            loaded = module / "services/from_hook.py"
            model = module / "models/record.py"
            manifest = module / "__manifest__.py"
            for path in (helper, loaded, model, manifest):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{}")
            with runner.observe_install(root, "example") as unverified:
                loaded.read_bytes()
            self.assertFalse(unverified)
            with runner.observe_install(root, "example") as unread:
                manifest.read_bytes()
                loaded.read_bytes()
            if not unread:
                self.skipTest("no reliable Linux open observation")
            self.assertEqual(unread, {"addons/example/core/on_demand.py"})
            with patch.object(runner, "ROOT", root):
                def identity():
                    return runner.product_template_installation_sources({}, snapshot=root, unread=unread)
                before = identity()
                exact = runner.product_template_installation_sources({})
                surface = runner.test_surface_fingerprint(root, "example")
                helper.write_text("changed")
                self.assertEqual(before, identity())
                self.assertNotEqual(exact, runner.product_template_installation_sources({}))
                self.assertNotEqual(surface, runner.test_surface_fingerprint(root, "example"))
                self.assertNotEqual(before, runner.product_template_installation_sources({}, unread=unverified))
                for path in (loaded, model, manifest):
                    path.write_text("{'changed': True}")
                    self.assertNotEqual(before, identity())
                    path.write_text("{}")
                helper.unlink()
                with self.assertRaises(ValueError):
                    identity()
                marker = root / "marker"
                marker.write_text(json.dumps({"unread_helpers": ["addons/example/models/record.py"]}))
                self.assertEqual(runner.prior_unread_inputs(marker, root), ())

    def test_addon_test_sources_are_always_excluded_from_installation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module = root / 'addons/example'
            test = module / 'tests/test_payment.py'
            test.parent.mkdir(parents=True)
            test.write_text('version = 1')
            inputs = [module / name for name in (
                '__manifest__.py', 'handler.py', 'view.xml', 'models/tests/example.py',
                'tests_extra/test.py', 'static/tests/report.js',
            )]
            for path in inputs:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('{}')
            names = '\0'.join(str(p.relative_to(root)) for p in [test, *inputs]) + '\0'
            with patch.object(runner, 'ROOT', root), patch.object(
                runner, 'command', return_value=SimpleNamespace(stdout=names)
            ), patch('scripts.dev.local_test_inputs.subprocess.run', return_value=SimpleNamespace(stdout=names.encode())):
                hidden = runner.installation_test_directories()
                self.assertEqual(hidden, ('addons/example/tests',))
                self.assertEqual(runner.installation_test_mounts(root, hidden), [
                    '-v', f'{root}/empty-tests:/mnt/source-addons/example/tests:ro',
                ])
                before = runner.product_template_installation_sources({}, hidden)
                before_without_mask = runner.product_template_installation_sources({})
                self.assertEqual(before, before_without_mask)
                surface = runner.test_surface_fingerprint(root, 'example')
                source = runner.source_fingerprint({})
                test.write_text('version = 2')
                self.assertEqual(before, runner.product_template_installation_sources({}, hidden))
                self.assertEqual(
                    before_without_mask,
                    runner.product_template_installation_sources({}),
                )
                self.assertNotEqual(surface, runner.test_surface_fingerprint(root, 'example'))
                self.assertNotEqual(source, runner.source_fingerprint({}))
                for path in inputs:
                    with self.subTest(path=path):
                        path.write_text('changed')
                        self.assertNotEqual(before, runner.product_template_installation_sources({}, hidden))
                        path.write_text('{}')

    def test_ci_installation_witness_matches_local_masked_sources(self):
        from scripts.ci import prepare_product_template_identity as prepare

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            test = root / 'addons/example/tests/test_record.py'
            test.parent.mkdir(parents=True)
            test.write_text('test_only = True')
            args = SimpleNamespace(profile=root / 'profile', odoo_image='app', postgres_image='db',
                                   odoo_base_image='odoo@sha256:' + '1' * 64)
            with patch.object(runner, 'ROOT', root), patch.object(
                runner, 'command', return_value=SimpleNamespace(stdout='addons/example/tests/test_record.py')
            ), patch.object(prepare.argparse.ArgumentParser, 'parse_args', return_value=args), patch.object(
                runner, 'profile', return_value={}
            ), patch.object(prepare.archive, 'archive_directory', return_value=root / 'cache'), patch.object(
                prepare.archive, 'odoo_runtime_fingerprint', return_value='2' * 64
            ), patch.object(prepare.subprocess, 'check_output', side_effect=['app', 'db']), patch('builtins.print'):
                prepare.main()
                test.write_text('test_only = False')
                source = runner.product_template_installation_sources({}, runner.installation_test_directories())
                self.assertEqual(prepare.archive.installation_witness(
                    root / 'cache', odoo_image_id='app', postgres_image_id='db',
                    base_image=args.odoo_base_image, source_sha256=source,
                ), '2' * 64)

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
                    if argv == ["git", "rev-parse", "HEAD"]:
                        return SimpleNamespace(stdout=os.environ.get("LOCAL_TEST_EXPECTED_HEAD", "a" * 40))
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
            ('approval_default_ownership', 'smart_construction_core', True),
            ('approval_default_ownership', 'smart_core', False),
            ('business_foundation_ownership', 'smart_construction_core', True),
            ('business_foundation_ownership', 'smart_core', False),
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
        with self.assertRaises(ValueError):
            runner.upgrade_rehearsal_script('approval_default_ownership', 'smart_core', database)
        with self.assertRaises(ValueError):
            runner.upgrade_rehearsal_script('business_foundation_ownership', 'smart_core', database)
        with patch.object(runner, 'profile') as profile:
            self.assertEqual(runner.main(['prepare', '--upgrade-scenario', 'payment_approval_order']), 2)
            profile.assert_not_called()
        script = runner.upgrade_rehearsal_script('payment_approval_order', 'smart_construction_core', database)
        self.assertIn(f'-d {database}', script)
        self.assertIn(f"--db-filter='^{database}$'", script)
        self.assertIn('-u smart_construction_core --stop-after-init', script)
        self.assertIn(
            'SC_APPROVAL_OWNERSHIP_UPGRADE_PHASE',
            runner.upgrade_rehearsal_script(
                'approval_default_ownership',
                'smart_construction_core',
                database,
            ),
        )
        self.assertIn(
            'SC_BUSINESS_FOUNDATION_UPGRADE_PHASE',
            runner.upgrade_rehearsal_script(
                'business_foundation_ownership',
                'smart_construction_core',
                database,
            ),
        )
        self.assertNotIn('dropdb', script)
        self.assertNotIn('sc_dev_demo', script)

    def test_upgrade_evidence_requires_all_three_successful_phases(self):
        database = runner.attempt_database_name('1795425004279808499')
        phases = ['prepare', 'after_upgrade_1', 'after_upgrade_2']
        rows = [dict(phase=phase, status='passed', database=database) for phase in phases]
        log = '\n'.join('APPROVAL_UPGRADE_EVIDENCE=' + json.dumps(row) for row in rows)
        log += '\nLOCAL_TEST_REAL_UPGRADE=after_upgrade_1\nLOCAL_TEST_REAL_UPGRADE=after_upgrade_2\n'
        self.assertEqual(len(runner.upgrade_rehearsal_outcome(log, 'payment_approval_order', database)), 3)
        ownership_log = log.replace(
            'APPROVAL_UPGRADE_EVIDENCE=',
            'APPROVAL_OWNERSHIP_UPGRADE_EVIDENCE=',
        )
        self.assertEqual(
            len(runner.upgrade_rehearsal_outcome(
                ownership_log,
                'approval_default_ownership',
                database,
            )),
            3,
        )
        foundation_log = log.replace(
            'APPROVAL_UPGRADE_EVIDENCE=',
            'BUSINESS_FOUNDATION_UPGRADE_EVIDENCE=',
        )
        self.assertEqual(
            len(runner.upgrade_rehearsal_outcome(
                foundation_log,
                'business_foundation_ownership',
                database,
            )),
            3,
        )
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

    def test_work_and_drilldowns_do_not_inflate_post_test_total(self):
        log = """FACT_WORK_BEGIN=business
FACT_DETAIL=roles sql=120 seconds=0.600000
FACT_DETAIL=roles sql=30 seconds=0.100000
FACT_DETAIL=approval sql=40 seconds=0.250000
FACT_WORK_END=business sql=250 seconds=1.000
FACT_WORK_BEGIN=configuration
FACT_WORK_END=configuration sql=13 seconds=0.200
FACT_WORK_BEGIN=fields
FACT_WORK_END=fields sql=7 seconds=0.003
FACT_DETAIL=scene_contract sql=15 seconds=0.100000
INFO attempt odoo.service.server: 1 post-tests in 3.42s, 456 queries"""
        metrics = {**runner.orm_execution_metrics(log, 'attempt'), **runner.fact_stage_metrics(log)}
        self.assertEqual(runner.fact_stage_metrics('FACT_WORK_END=fields sql=17 seconds=1.500'), {})
        self.assertEqual(metrics['post_test_sql_queries'], 456)
        self.assertEqual(metrics['fact_work']['business'], dict(sql=250, seconds=1.0))
        self.assertEqual(metrics['fact_work']['configuration']['sql'], 13)
        self.assertEqual(metrics['fact_work']['fields']['sql'], 7)
        self.assertEqual(metrics['fact_detail']['roles'], dict(calls=2, sql=150, seconds=0.7))
        self.assertEqual(metrics['fact_detail']['approval']['sql'], 40)
        self.assertEqual(metrics['fact_detail']['scene_contract']['sql'], 15)
        self.assertNotIn('analysis', metrics['fact_work'])

    def test_cold_install_and_clone_counters_use_attempt_database(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertEqual(runner.preparation_metrics(root, 'attempt', None), {})
            self.assertEqual(runner.preparation_metrics(root, 'attempt', 0.45), {'clone_seconds': 0.45})
            (root / 'prepare.log').write_text(
                'INFO other odoo.modules.loading: 13 modules loaded in 2.0s, 700 queries (+0 extra)\n'
                'INFO attempt odoo.modules.loading: 71 modules loaded in 236.97s, 352793 queries (+352794 extra)\n')
            metrics = runner.preparation_metrics(root, 'attempt', 0.44)
            self.assertEqual(metrics['template_module_loads'], [
                dict(modules=71, seconds=236.97, sql=352793, extra_sql=352794)])
            self.assertEqual(metrics['clone_seconds'], 0.44)

    def test_restored_template_swap_is_one_transaction_with_scoped_names(self):
        attempt = runner.attempt_database_name('12345')
        slot = runner.template_database_name('smart_core')
        with patch.object(runner, 'command') as command:
            runner.swap_restored_template(['pg'], {}, slot, attempt, 'a' * 64)
            sql = command.call_args.args[0][-1]
            self.assertEqual(sql.split('; '), [
                'BEGIN', f'ALTER DATABASE {slot} RENAME TO {attempt}_old',
                f'ALTER DATABASE {attempt} RENAME TO {slot}',
                f'ALTER DATABASE {attempt}_old RENAME TO {attempt}',
                f"COMMENT ON DATABASE {slot} IS '{'a' * 64}'", 'COMMIT',
            ])
            for unsafe in [('postgres', attempt, 'a' * 64), (slot, 'postgres', 'a' * 64),
                           (slot, attempt, 'invalid')]:
                with self.assertRaises(ValueError):
                    runner.swap_restored_template(['pg'], {}, *unsafe)
            command.assert_called_once()

    def test_failed_restore_publication_retains_old_slot_and_identity(self):
        slot = runner.template_database_name('smart_core')
        attempt = runner.attempt_database_name('12345')
        original = {slot: ('old', 'b' * 64), attempt: ('restored', None)}
        # Model the catalog visible after a psql connection exits. Only COMMIT
        # publishes staged catalog changes; disconnection discards an open tx.
        for failure in (f'ALTER DATABASE {attempt} RENAME', 'COMMENT ON DATABASE'):
            with self.subTest(failure=failure):
                catalog = original.copy()

                def fail_statement(argv, env):
                    staged = catalog
                    for statement in argv[-1].split('; '):
                        if statement.startswith(failure):
                            raise subprocess.CalledProcessError(1, argv)
                        words = statement.split()
                        if statement == 'BEGIN':
                            staged = catalog.copy()
                        elif statement == 'COMMIT':
                            catalog.update(staged)
                            staged = catalog
                        elif words[:2] == ['ALTER', 'DATABASE']:
                            staged[words[-1]] = staged.pop(words[2])
                        else:
                            self.fail(f'unexpected SQL before failure: {statement}')

                with patch.object(runner, 'command', side_effect=fail_statement):
                    with self.assertRaises(subprocess.CalledProcessError):
                        runner.swap_restored_template(['pg'], {}, slot, attempt, 'a' * 64)
                self.assertEqual(catalog, original)
                self.assertEqual(catalog.pop(attempt), ('restored', None))
                self.assertEqual(catalog, {slot: ('old', 'b' * 64)})

    def test_template_phase_timings_keep_rebuild_and_restore_distinct(self):
        with tempfile.TemporaryDirectory() as folder:
            metrics = runner.preparation_metrics(
                Path(folder),
                'attempt',
                0.75,
                timings={
                    'lock_acquisition_seconds': 0.0012,
                    'runtime_startup_seconds': 3.3333,
                    'template_restore_seconds': 4.4444,
                    'template_rebuild_seconds': None,
                    'template_asset_publish_seconds': 0.0,
                },
            )
        self.assertEqual(metrics['clone_seconds'], 0.75)
        self.assertEqual(metrics['lock_acquisition_seconds'], 0.001)
        self.assertEqual(metrics['runtime_startup_seconds'], 3.333)
        self.assertEqual(metrics['template_restore_seconds'], 4.444)
        self.assertIsNone(metrics['template_rebuild_seconds'])
        self.assertEqual(metrics['template_asset_publish_seconds'], 0)

    def test_administrative_sql_excludes_non_sql_and_resets(self):
        counters = {}
        token = runner._CONTROL_SQL.set(counters)
        try:
            with patch.object(subprocess, 'run'):
                for args in (['psql', '-Atc', 'SELECT current_user'], ['createdb'], ['dropdb'], ['pg_isready']):
                    runner.command(['docker', 'compose', 'exec', '-T', 'db', *args], {})
                runner.command(['git', 'status'], {})
            self.assertEqual(counters, {'psql': 1, 'createdb': 1, 'dropdb': 1})
        finally:
            runner._CONTROL_SQL.reset(token)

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
                installed_before = runner.product_template_installation_sources({})
                handler.write_text('value = 2')
                self.assertEqual(before, runner.schema_fingerprint({}))
                self.assertNotEqual(installed_before, runner.product_template_installation_sources({}))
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

    def test_template_identity_does_not_call_an_unrelated_addon_closure_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            core = root / 'addons/smart_core/models/project.py'
            unrelated = root / 'addons/unrelated/models/project.py'
            for path in (
                root / 'addons/smart_core/__manifest__.py',
                core,
                root / 'addons/unrelated/__manifest__.py',
                unrelated,
            ):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("depends = []\n" if path.name == '__manifest__.py' else 'value = 1\n')
            paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            with patch.object(runner, 'ROOT', root):
                before = template_identity_fixture(root, paths)
                unrelated.write_text('value = 2\n')
                current = template_identity_fixture(
                    root,
                    paths,
                    schema='schema-b',
                )
                report = runner.template_rebuild_report(
                    previous_key=before['template_key'],
                    previous_identity=before,
                    current_identity=current,
                    template_decision='rebuild:template_identity_changed',
                )
            changed = {
                row['path']: row
                for row in report['changed_inputs']
            }
            path = 'addons/unrelated/models/project.py'
            self.assertTrue(report['key_changed'])
            self.assertIn(path, changed)
            self.assertFalse(
                changed[path]['in_template_dependency_closure']
            )
            self.assertFalse(report['dependency_closure_changed'])
            self.assertFalse(report['installation_closure_changed'])

    def test_template_identity_reports_the_exact_install_input_difference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / 'addons/smart_core/models/project.py'
            manifest = root / 'addons/smart_core/__manifest__.py'
            model.parent.mkdir(parents=True)
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text("depends = []\n")
            model.write_text('value = 1\n')
            paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            with patch.object(runner, 'ROOT', root):
                before = template_identity_fixture(root, paths)
                model.write_text('value = 2\n')
                current = template_identity_fixture(root, paths)
                report = runner.template_rebuild_report(
                    previous_key=before['template_key'],
                    previous_identity=before,
                    current_identity=current,
                    template_decision='rebuild:template_identity_changed',
                )
            path = 'addons/smart_core/models/project.py'
            changed = {
                row['path']: row
                for row in report['changed_inputs']
                if row.get('category') == 'installation_source'
            }[path]
            self.assertTrue(report['key_changed'])
            self.assertTrue(report['installation_closure_changed'])
            self.assertNotEqual(
                changed['previous_digest'],
                changed['current_digest'],
            )
            self.assertTrue(changed['in_template_dependency_closure'])
            self.assertEqual(
                current['profile']['configuration']['DB_PASSWORD'],
                '[redacted]',
            )
            self.assertIn(
                'DB_PASSWORD',
                current['profile']['redacted_fields'],
            )

    def test_template_identity_reports_delete_dependency_and_environment_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            core_model = root / 'addons/smart_core/models/project.py'
            removable = root / 'addons/smart_core/models/removed.py'
            manifest = root / 'addons/smart_core/__manifest__.py'
            target_manifest = root / 'addons/new_dependency/__manifest__.py'
            for path in (core_model, removable, manifest):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("depends = []\n" if path.name == '__manifest__.py' else 'value = 1\n')
            previous_paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            with patch.object(runner, 'ROOT', root):
                before = template_identity_fixture(root, previous_paths)
                removable.unlink()
                manifest.write_text("depends = ['new_dependency']\n")
                target_manifest.parent.mkdir(parents=True)
                target_manifest.write_text("depends = []\n")
                current_paths = previous_paths + [
                    'addons/new_dependency/__manifest__.py',
                ]
                current = template_identity_fixture(
                    root,
                    current_paths,
                    dependency_closure=('smart_core', 'new_dependency'),
                    runtime_image='sha256:' + '3' * 64,
                    postgresql_image='sha256:' + '4' * 64,
                    profile_sha='profile-b',
                )
                report = runner.template_rebuild_report(
                    previous_key=before['template_key'],
                    previous_identity=before,
                    current_identity=current,
                    template_decision='rebuild:template_identity_changed',
                )
            removed = {
                row['path']
                for row in report['removed_inputs']
            }
            added = {
                row['path']
                for row in report['added_inputs']
            }
            categories = {
                row['category']
                for row in report['changed_inputs']
            }
            self.assertIn(
                'addons/smart_core/models/removed.py',
                removed,
            )
            self.assertIn('dependency:new_dependency', added)
            self.assertTrue(report['dependency_closure_changed'])
            self.assertTrue(report['installation_closure_changed'])
            self.assertIn('runtime_image', categories)
            self.assertIn('postgresql_image', categories)
            self.assertIn('profile', categories)

    def test_template_identity_manifest_persists_inputs_and_exclusions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            core = root / 'addons/smart_core/models/project.py'
            helper = root / 'addons/smart_core/core/observed_unread.py'
            test = root / 'addons/smart_core/tests/test_project.py'
            manifest = root / 'addons/smart_core/__manifest__.py'
            for path in (core, helper, test, manifest):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("depends = []\n" if path.name == '__manifest__.py' else 'value = 1\n')
            paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            with patch.object(runner, 'ROOT', root):
                _, source_manifest = (
                    runner.product_template_installation_identity(
                        {},
                        hidden_tests=('addons/smart_core/tests',),
                        unread=('addons/smart_core/core/observed_unread.py',),
                        paths=paths,
                    )
                )
            included = {
                row['path']
                for row in source_manifest['inputs']
            }
            excluded = {
                (row['path'], row['reason'])
                for row in source_manifest['excluded_inputs']
            }
            self.assertIn('addons/smart_core/models/project.py', included)
            self.assertNotIn(
                'addons/smart_core/tests/test_project.py',
                included,
            )
            self.assertNotIn(
                'addons/smart_core/core/observed_unread.py',
                included,
            )
            self.assertIn((
                'addons/smart_core/tests/test_project.py',
                'installation_test_package_masked',
            ), excluded)
            self.assertIn((
                'addons/smart_core/core/observed_unread.py',
                'observed_unread_during_install',
            ), excluded)

    def test_template_installation_identity_uses_only_database_installation_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = {
                'addons/smart_core/__manifest__.py': "depends = []\n",
                'addons/smart_core/models/project.py': 'value = 1\n',
                'config/product.json': '{"value": 1}\n',
                'docs/product/runtime.md': 'runtime product\n',
                'docs/contract/export.json': '{"value": 1}\n',
                '.agent/active-runs.json': '{"branch": "feature/example"}\n',
                'scripts/dev/local_test_runner.py': 'runner = 1\n',
                'frontend/apps/web/src/view.ts': 'export const view = 1\n',
                'docs/ops/iterations/record.md': 'iteration record\n',
            }
            for name, content in paths.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
            all_paths = sorted(paths)
            with patch.object(runner, 'ROOT', root):
                before, manifest = (
                    runner.product_template_installation_identity(
                        {},
                        paths=all_paths,
                    )
                )
                for name in (
                    '.agent/active-runs.json',
                    'scripts/dev/local_test_runner.py',
                    'frontend/apps/web/src/view.ts',
                    'docs/ops/iterations/record.md',
                ):
                    (root / name).write_text(
                        (root / name).read_text() + 'changed\n'
                    )
                control_only, control_manifest = (
                    runner.product_template_installation_identity(
                        {},
                        paths=all_paths,
                    )
                )
                self.assertEqual(before, control_only)
                self.assertEqual(manifest, control_manifest)
                for name in (
                    'config/product.json',
                    'docs/product/runtime.md',
                    'docs/contract/export.json',
                ):
                    (root / name).write_text(
                        (root / name).read_text() + 'changed\n'
                    )
                non_database_changed, _ = (
                    runner.product_template_installation_identity(
                        {},
                        paths=all_paths,
                    )
                )
                (root / 'addons/smart_core/models/project.py').write_text(
                    "value = 2\n"
                )
                addon_changed, _ = (
                    runner.product_template_installation_identity(
                        {},
                        paths=all_paths,
                    )
                )
            self.assertEqual(before, non_database_changed)
            self.assertNotEqual(before, addon_changed)
            excluded = {
                (row['path'], row['reason'])
                for row in manifest['excluded_inputs']
            }
            for name in (
                '.agent/active-runs.json',
                'scripts/dev/local_test_runner.py',
                'frontend/apps/web/src/view.ts',
                'docs/ops/iterations/record.md',
                'config/product.json',
                'docs/product/runtime.md',
                'docs/contract/export.json',
            ):
                self.assertIn((
                    name,
                    'not_database_installation_input',
                ), excluded)

    def test_installation_identity_digest_excludes_test_mount_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / 'addons/smart_core/models/project.py'
            helper = root / 'addons/smart_core/core/observed_unread.py'
            test = root / 'addons/smart_core/tests/test_project.py'
            manifest = root / 'addons/smart_core/__manifest__.py'
            for path in (model, helper, test, manifest):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('value = 1\n')
            hidden_tests = ('addons/smart_core/tests',)
            unread = ('addons/smart_core/core/observed_unread.py',)
            paths = sorted({
                str(path.relative_to(root))
                for path in root.rglob('*')
                if path.is_file()
            })
            visible = {
                name
                for name in paths
                if not name.startswith(hidden_tests[0] + '/')
            }
            excluded = set(unread)
            sources = (
                runner.template_archive
                .installation_source_fingerprint(
                    root,
                    sorted(visible - excluded),
                )
            )
            identity = [sources, []]
            identity.append([
                (
                    name,
                    (root / name).stat().st_mode,
                )
                for name in sorted(excluded)
            ])
            expected = hashlib.sha256(
                json.dumps(identity).encode()
            ).hexdigest()
            with patch.object(runner, 'ROOT', root):
                actual, _ = (
                    runner.product_template_installation_identity(
                        {},
                        hidden_tests,
                        unread=unread,
                        paths=paths,
                    )
                )
                without_hidden, _ = (
                    runner.product_template_installation_identity(
                        {},
                        unread=unread,
                        paths=paths,
                    )
                )
            self.assertEqual(actual, expected)
            self.assertEqual(actual, without_hidden)

    def test_template_identity_documents_roundtrip_for_the_next_rebuild(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / 'addons/smart_core/models/project.py'
            test = root / 'addons/smart_core/tests/test_project.py'
            manifest = root / 'addons/smart_core/__manifest__.py'
            model.parent.mkdir(parents=True)
            test.parent.mkdir(parents=True)
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text("depends = []\n")
            model.write_text('value = 1\n')
            test.write_text('test_only = True\n')
            paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            with patch.object(runner, 'ROOT', root):
                identity = template_identity_fixture(
                    root,
                    paths,
                    hidden_tests=('addons/smart_core/tests',),
                )
            identity_path = root / 'template-identity.json'
            marker = root / 'sc-test-template__smart_core.json'
            report = runner.template_rebuild_report(
                previous_key=None,
                previous_identity=None,
                current_identity=identity,
                template_decision='rebuild:template_missing',
            )
            identity_path, report_path = (
                runner.persist_template_identity_observation(
                    root,
                    marker,
                    identity,
                    report,
                    publish_marker=True,
                    unread_helpers=[],
                    upgrade_schema_fingerprint='upgrade-schema',
                )
            )
            self.assertEqual(
                json.loads(identity_path.read_text()),
                identity,
            )
            self.assertEqual(
                json.loads(report_path.read_text()),
                report,
            )
            marker_payload = json.loads(marker.read_text())
            self.assertEqual(
                marker_payload['template_database'],
                'sc_test_template__smart_core',
            )
            self.assertEqual(
                marker_payload['upgrade_schema_fingerprint'],
                'upgrade-schema',
            )
            self.assertEqual(
                runner.prior_template_identity(
                    marker,
                    identity['template_key'],
                ),
                identity,
            )
            self.assertIsNone(
                runner.prior_template_identity(marker, '0' * 64)
            )

    def test_rebuild_retains_reason_previous_manifest_was_unavailable(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'marker.json'
            for payload, expected in (
                (None, 'backfill_missing'),
                ('{', 'replace_invalid'),
                ('{"key": "other"}', 'replace_database_identity_mismatch'),
            ):
                with self.subTest(expected=expected):
                    if payload is not None:
                        marker.write_text(payload)
                    action, previous = runner.inspect_template_identity_marker(
                        marker, 'old'
                    )
                    report = runner.template_rebuild_report(
                        previous_key='old', previous_identity=previous,
                        previous_marker_action=action,
                        current_identity={'template_key': 'new'},
                        template_decision='rebuild:template_identity_changed',
                    )
                    self.assertEqual(report['previous_marker_action'], expected)
                    self.assertFalse(report['previous_manifest_available'])
                    self.assertIn('previous_identity_manifest_unavailable',
                                  report['incomplete_reasons'])

    def test_reused_legacy_template_backfills_identity_before_next_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / 'addons/smart_core/models/project.py'
            manifest = root / 'addons/smart_core/__manifest__.py'
            model.parent.mkdir(parents=True)
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text("depends = []\n")
            model.write_text('value = 1\n')
            paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            marker = root / 'sc-test-template__smart_core.json'
            with patch.object(runner, 'ROOT', root):
                reused = template_identity_fixture(root, paths)
                self.assertEqual(
                    runner.template_reuse_decision(
                        database_comment=reused['template_key'],
                        template_key=reused['template_key'],
                        exists=True,
                        requested_module_installed=True,
                    ),
                    'reuse',
                )
                action = runner.template_identity_marker_action(
                    marker,
                    reused['template_key'],
                )
                self.assertEqual(action, 'backfill_missing')
                report = runner.template_rebuild_report(
                    previous_key=reused['template_key'],
                    previous_identity=None,
                    current_identity=reused,
                    template_decision='reuse',
                )
                runner.persist_template_identity_observation(
                    root,
                    marker,
                    reused,
                    report,
                    publish_marker=action != 'verified_existing',
                    unread_helpers=[],
                    upgrade_schema_fingerprint='upgrade-schema',
                )
                self.assertEqual(
                    runner.template_identity_marker_action(
                        marker,
                        reused['template_key'],
                    ),
                    'verified_existing',
                )
                model.write_text('value = 2\n')
                changed = template_identity_fixture(
                    root,
                    paths,
                    schema='schema-b',
                )
                next_report = runner.template_rebuild_report(
                    previous_key=reused['template_key'],
                    previous_identity=runner.prior_template_identity(
                        marker,
                        reused['template_key'],
                    ),
                    current_identity=changed,
                    template_decision='rebuild:template_identity_changed',
                )
            changed_path = {
                row['path']: row
                for row in next_report['changed_inputs']
                if row.get('category') == 'installation_source'
            }['addons/smart_core/models/project.py']
            self.assertTrue(
                next_report['previous_manifest_available']
            )
            self.assertEqual(next_report['incomplete_reasons'], [])
            self.assertNotEqual(
                changed_path['previous_digest'],
                changed_path['current_digest'],
            )

    def test_existing_sidecar_is_checked_against_database_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / 'addons/smart_core/models/project.py'
            manifest = root / 'addons/smart_core/__manifest__.py'
            model.parent.mkdir(parents=True)
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text("depends = []\n")
            model.write_text('value = 1\n')
            paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            marker = root / 'sc-test-template__smart_core.json'
            with patch.object(runner, 'ROOT', root):
                identity = template_identity_fixture(root, paths)
            runner.write_template_identity(marker, {
                'key': 'b' * 64,
                'identity': {'template_key': 'b' * 64},
            })
            action = runner.template_identity_marker_action(
                marker,
                identity['template_key'],
            )
            self.assertEqual(
                action,
                'replace_database_identity_mismatch',
            )
            self.assertEqual(
                runner.template_reuse_decision(
                    database_comment=identity['template_key'],
                    template_key=identity['template_key'],
                    exists=True,
                    requested_module_installed=True,
                ),
                'reuse',
            )
            report = runner.template_rebuild_report(
                previous_key=identity['template_key'],
                previous_identity=None,
                current_identity=identity,
                template_decision='reuse',
            )
            runner.persist_template_identity_observation(
                root,
                marker,
                identity,
                report,
                publish_marker=action != 'verified_existing',
                unread_helpers=[],
                upgrade_schema_fingerprint='upgrade-schema',
            )
            self.assertEqual(
                runner.template_identity_marker_action(
                    marker,
                    identity['template_key'],
                ),
                'verified_existing',
            )

    def test_template_identity_sidecar_rejects_tampering_with_same_key(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / 'addons/smart_core/models/project.py'
            manifest = root / 'addons/smart_core/__manifest__.py'
            model.parent.mkdir(parents=True)
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text("depends = []\n")
            model.write_text('value = 1\n')
            paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            with patch.object(runner, 'ROOT', root):
                identity = template_identity_fixture(root, paths)
            marker = root / 'sc-test-template__smart_core.json'
            mutations = {
                'key_inputs': lambda doc: doc['key_inputs'].update(
                    schema='tampered-schema'
                ),
                'manifest_digest': lambda doc: doc['source_manifest'].update(
                    digest='0' * 64
                ),
                'source_digest': lambda doc: doc['source_manifest'].update(
                    source_digest='0' * 64
                ),
                'source_input': lambda doc: doc['source_manifest'][
                    'inputs'
                ][0].update(content_sha256='0' * 64),
                'component_sources': lambda doc: doc['components'].update(
                    installation_sources='0' * 64
                ),
                'observation_digest': lambda doc: doc.update(
                    observation_digest='0' * 64
                ),
            }
            for name, mutate in mutations.items():
                with self.subTest(name=name):
                    tampered = json.loads(json.dumps(identity))
                    mutate(tampered)
                    self.assertFalse(
                        runner.template_identity_document_valid(
                            tampered,
                            identity['template_key'],
                        )
                    )
                    runner.write_template_identity(marker, {
                        'key': identity['template_key'],
                        'identity': tampered,
                    })
                    self.assertEqual(
                        runner.template_identity_marker_action(
                            marker,
                            identity['template_key'],
                        ),
                        'replace_invalid',
                    )
                    self.assertIsNone(
                        runner.prior_template_identity(
                            marker,
                            identity['template_key'],
                        )
                    )
                    self.assertEqual(
                        runner.template_reuse_decision(
                            database_comment=identity['template_key'],
                            template_key=identity['template_key'],
                            exists=True,
                            requested_module_installed=True,
                        ),
                        'reuse',
                    )
            runner.persist_template_identity_observation(
                root,
                marker,
                identity,
                runner.template_rebuild_report(
                    previous_key=identity['template_key'],
                    previous_identity=None,
                    current_identity=identity,
                    template_decision='reuse',
                ),
                publish_marker=True,
                unread_helpers=[],
                upgrade_schema_fingerprint='upgrade-schema',
            )
            self.assertEqual(
                runner.template_identity_marker_action(
                    marker,
                    identity['template_key'],
                ),
                'verified_existing',
            )
            self.assertEqual(
                runner.prior_template_identity(
                    marker,
                    identity['template_key'],
                ),
                identity,
            )

    def test_dependency_closure_has_an_independent_observation_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / 'addons/smart_core/models/project.py'
            manifest = root / 'addons/smart_core/__manifest__.py'
            model.parent.mkdir(parents=True)
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text("depends = []\n")
            model.write_text('value = 1\n')
            paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            with patch.object(runner, 'ROOT', root):
                identity = template_identity_fixture(
                    root,
                    paths,
                    dependency_closure=('smart_core',),
                )
                variant = template_identity_fixture(
                    root,
                    paths,
                    dependency_closure=('smart_core', 'stock'),
                )
            self.assertEqual(
                identity['observation_digest'],
                runner.template_dependency_observation_digest(
                    ['smart_core']
                ),
            )
            self.assertEqual(
                variant['template_key'],
                identity['template_key'],
            )
            self.assertNotIn(
                'dependency_closure',
                identity['key_inputs'],
            )
            self.assertNotEqual(
                variant['observation_digest'],
                identity['observation_digest'],
            )

            tampered = json.loads(json.dumps(identity))
            tampered['dependency_closure'].append('stock')
            marker = root / 'sc-test-template__smart_core.json'
            runner.write_template_identity(marker, {
                'key': identity['template_key'],
                'identity': tampered,
            })
            self.assertFalse(
                runner.template_identity_document_valid(
                    tampered,
                    identity['template_key'],
                )
            )
            self.assertEqual(
                runner.template_identity_marker_action(
                    marker,
                    identity['template_key'],
                ),
                'replace_invalid',
            )
            self.assertIsNone(
                runner.prior_template_identity(
                    marker,
                    identity['template_key'],
                )
            )
            self.assertEqual(
                runner.template_reuse_decision(
                    database_comment=identity['template_key'],
                    template_key=identity['template_key'],
                    exists=True,
                    requested_module_installed=True,
                ),
                'reuse',
            )
            runner.persist_template_identity_observation(
                root,
                marker,
                identity,
                runner.template_rebuild_report(
                    previous_key=identity['template_key'],
                    previous_identity=None,
                    current_identity=identity,
                    template_decision='reuse',
                ),
                publish_marker=True,
                unread_helpers=[],
                upgrade_schema_fingerprint='upgrade-schema',
            )
            self.assertEqual(
                runner.template_identity_marker_action(
                    marker,
                    identity['template_key'],
                ),
                'verified_existing',
            )

    def test_dangling_identity_marker_symlink_is_invalid_not_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'template-identity.json'
            marker.symlink_to(Path(directory) / 'missing-target.json')
            self.assertEqual(
                runner.template_identity_marker_action(
                    marker,
                    'a' * 64,
                ),
                'replace_invalid',
            )
            self.assertIsNone(
                runner.prior_template_identity(marker, 'a' * 64)
            )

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

    def test_template_upgrade_candidates_allow_installed_module_runtime_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / 'addons/smart_core/__manifest__.py'
            model = root / 'addons/smart_core/models/project.py'
            manifest.parent.mkdir(parents=True)
            model.parent.mkdir(parents=True)
            manifest.write_text("depends = []\n")
            model.write_text('value = 1\n')
            paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            with patch.object(runner, 'ROOT', root):
                previous = template_identity_fixture(root, paths)
                model.write_text('value = 2\n')
                current = template_identity_fixture(
                    root,
                    paths,
                    schema='schema-b',
                )
            self.assertEqual(
                runner.template_upgrade_candidates(previous, current),
                ('smart_core',),
            )

    def test_template_upgrade_ignores_tests_in_both_manifests(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / 'addons/smart_core/__manifest__.py'
            model = root / 'addons/smart_core/models/project.py'
            previous_test = root / 'addons/smart_core/tests/test_previous.py'
            current_test = root / 'addons/smart_core/tests/test_current.py'
            manifest.parent.mkdir(parents=True)
            model.parent.mkdir(parents=True)
            previous_test.parent.mkdir(parents=True)
            manifest.write_text("depends = []\n")
            model.write_text('value = 1\n')
            previous_test.write_text('version = 1\n')
            paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            with patch.object(runner, 'ROOT', root):
                previous = template_identity_fixture(root, paths)
                test_only = copy.deepcopy(previous)
                previous['source_manifest']['inputs'].append({
                    'path': str(previous_test.relative_to(root)),
                })
                current_test.write_text('version = 1\n')
                test_only['source_manifest']['inputs'].append({
                    'path': str(current_test.relative_to(root)),
                })
                previous['source_manifest']['inputs'].append({
                    'path': 'customer_addons/customer/tests/test_previous.py',
                })
                test_only['source_manifest']['inputs'].append({
                    'path': 'customer_addons/customer/tests/test_current.py',
                })
                self.assertEqual(
                    runner.template_upgrade_candidates(previous, test_only),
                    (),
                )
                legacy_asset = copy.deepcopy(
                    runner.template_upgrade_compatibility(previous)
                )
                legacy_asset.pop('outside_module_sources')
                legacy_asset['module_controls'] = {
                    module: 'e' * 64
                    for module in legacy_asset['module_controls']
                }
                self.assertEqual(
                    runner.template_upgrade_candidates_from_compatibility(
                        legacy_asset,
                        runner.template_upgrade_compatibility(test_only),
                    ),
                    (),
                )
                legacy_test_only = copy.deepcopy(test_only)
                legacy_test_only['template_key'] = 'b' * 64
                legacy_test_only['components']['installation_sources'] = 'c' * 64
                legacy_test_only['key_inputs']['installation_sources'] = 'c' * 64
                legacy_test_only['source_manifest']['digest'] = 'c' * 64
                legacy_test_only['source_manifest']['hidden_test_directories'] = [
                    'addons/smart_core/tests',
                ]
                legacy_candidates = runner.template_upgrade_candidates(
                    previous,
                    legacy_test_only,
                )
                self.assertEqual(legacy_candidates, ())
                self.assertEqual(
                    tuple(sorted({
                        *legacy_candidates,
                        legacy_test_only['components']['template_module'],
                    })),
                    ('smart_core',),
                )

                model.write_text('value = 2\n')
                current = template_identity_fixture(root, paths)
                current['source_manifest']['inputs'].append({
                    'path': str(current_test.relative_to(root)),
                })
                self.assertEqual(
                    runner.template_upgrade_candidates(previous, current),
                    ('smart_core',),
                )

    def test_template_upgrade_ignores_legacy_ci_control_plane_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / 'addons/smart_core/__manifest__.py'
            model = root / 'addons/smart_core/models/project.py'
            manifest.parent.mkdir(parents=True)
            model.parent.mkdir(parents=True)
            manifest.write_text("depends = []\n")
            model.write_text('value = 1\n')
            paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            with patch.object(runner, 'ROOT', root):
                current = template_identity_fixture(root, paths)
            legacy = copy.deepcopy(current)
            legacy['source_manifest']['inputs'].append({
                'path': 'config/ci/path_ownership_v1.json',
                'state': 'file',
                'mode': 0o100644,
                'content_sha256': 'a' * 64,
            })
            self.assertEqual(
                runner.template_upgrade_candidates(legacy, current),
                (),
            )

    def test_template_upgrade_ignores_modules_outside_installed_closure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / 'addons/smart_core/__manifest__.py'
            model = root / 'addons/smart_core/models/project.py'
            manifest.parent.mkdir(parents=True)
            model.parent.mkdir(parents=True)
            manifest.write_text("depends = []\n")
            model.write_text('value = 1\n')
            paths = [
                str(path.relative_to(root))
                for path in sorted(root.rglob('*'))
                if path.is_file()
            ]
            with patch.object(runner, 'ROOT', root):
                previous = template_identity_fixture(root, paths)
            outside = (
                root
                / 'customer_addons/sce_customer_sample/models/adapter.py'
            )
            outside.parent.mkdir(parents=True)
            outside.write_text('value = 1\n')
            with patch.object(runner, 'ROOT', root):
                current = template_identity_fixture(
                    root,
                    [*paths, str(outside.relative_to(root))],
                )
            self.assertEqual(
                runner.template_upgrade_candidates(previous, current),
                (),
            )

    def test_template_upgrade_normalizes_full_identity_before_asset_summary(self):
        source = Path(runner.__file__).read_text(encoding='utf-8')
        marker_identity = source.index(
            'if previous_identity is not None:\n'
            '                    previous_upgrade_compatibility = ('
        )
        asset_fallback = source.index(
            'if previous_upgrade_compatibility is None:\n'
            '                    previous_upgrade_compatibility = (',
            marker_identity,
        )
        self.assertLess(marker_identity, asset_fallback)

    def test_template_upgrade_rejects_installed_module_and_runtime_changes(self):
        cases = (
            'manifest',
            'hooks',
            'dependency_closure',
            'runtime_image',
            'profile',
        )
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                manifest = root / 'addons/smart_core/__manifest__.py'
                model = root / 'addons/smart_core/models/project.py'
                hooks = root / 'addons/smart_core/hooks.py'
                unrelated = root / 'addons/unrelated/models/project.py'
                for path, content in (
                    (manifest, "depends = []\n"),
                    (model, 'value = 1\n'),
                    (hooks, 'def post_init_hook(env):\n    pass\n'),
                    (
                        unrelated.parent / '__manifest__.py',
                        "depends = []\n",
                    ),
                    (unrelated, 'value = 1\n'),
                ):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(content)
                paths = [
                    str(path.relative_to(root))
                    for path in sorted(root.rglob('*'))
                    if path.is_file()
                ]
                with patch.object(runner, 'ROOT', root):
                    previous = template_identity_fixture(root, paths)
                    model.write_text('value = 2\n')
                    if case == 'manifest':
                        manifest.write_text("depends = []\n# changed\n")
                    elif case == 'hooks':
                        hooks.write_text('def post_init_hook(env):\n    return None\n')
                    current = template_identity_fixture(
                        root,
                        paths,
                        schema='schema-b',
                        dependency_closure=(
                            ('smart_core', 'stock')
                            if case == 'dependency_closure'
                            else ('smart_core',)
                        ),
                        runtime_image=(
                            'sha256:' + '9' * 64
                            if case == 'runtime_image'
                            else 'sha256:' + '1' * 64
                        ),
                        profile_sha=(
                            'profile-b'
                            if case == 'profile'
                            else 'profile-a'
                        ),
                    )
                self.assertIsNone(
                    runner.template_upgrade_candidates(previous, current),
                    case,
                )

    def test_baseline_upgrade_allowlist_follows_reverse_dependencies(self):
        snapshot = baseline_upgrade_snapshot_fixture()
        self.assertEqual(
            runner.baseline_upgrade_allowlist(
                snapshot,
                ('smart_core',),
            ),
            (
                'smart_construction_core',
                'smart_construction_scene',
                'smart_core',
            ),
        )
        self.assertEqual(
            runner.baseline_upgrade_allowlist(
                snapshot,
                ('smart_construction_scene',),
            ),
            ('smart_construction_scene',),
        )

    def test_baseline_upgrade_guard_allows_full_changes_inside_closure(self):
        before = baseline_upgrade_snapshot_fixture()
        after = copy.deepcopy(before)
        for module in after['modules']:
            if module['name'] in {
                'smart_core',
                'smart_construction_core',
                'smart_construction_scene',
            }:
                module['version'] = '17.0.9'
        after['fields'] = [
            {
                **after['fields'][0],
                'name': 'completely_changed_field',
                'ttype': 'integer',
            },
            {
                **after['fields'][1],
                'required': True,
            },
            after['fields'][2],
        ]
        after['records'] = [
            {
                **after['records'][0],
                'name': 'new_core_view',
                'res_id': 101,
            },
            {
                **after['records'][1],
                'model': 'ir.actions.act_window',
                'res_id': 202,
            },
            after['records'][2],
        ]
        verdict = runner.validate_baseline_upgrade(
            before,
            after,
            ('smart_core',),
        )
        self.assertEqual(verdict['status'], 'passed')
        self.assertEqual(
            verdict['allowed_modules'],
            [
                'smart_construction_core',
                'smart_construction_scene',
                'smart_core',
            ],
        )
        self.assertEqual(
            verdict['changed_modules'],
            [
                'smart_construction_core',
                'smart_construction_scene',
                'smart_core',
            ],
        )

    def test_baseline_upgrade_guard_rejects_outside_closure_drift(self):
        mutations = {
            'module version': lambda snapshot: next(
                row
                for row in snapshot['modules']
                if row['name'] == 'unrelated'
            ).update(version='17.0.9'),
            'module inventory': lambda snapshot: snapshot['modules'].append({
                'name': 'unexpected_module',
                'state': 'installed',
                'version': '17.0.1',
            }),
            'dependency': lambda snapshot: snapshot['dependencies'].append({
                'module': 'unrelated',
                'dependency': 'smart_core',
                'auto_install_required': True,
            }),
            'field': lambda snapshot: snapshot['fields'][2].update(
                ttype='integer'
            ),
            'xml identity': lambda snapshot: snapshot['records'][2].update(
                res_id=99
            ),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name):
                before = baseline_upgrade_snapshot_fixture()
                after = copy.deepcopy(before)
                mutate(after)
                with self.assertRaisesRegex(
                    ValueError,
                    'baseline upgrade escaped declared module closure',
                ):
                    runner.validate_baseline_upgrade(
                        before,
                        after,
                        ('smart_construction_scene',),
                    )

    def test_baseline_upgrade_snapshot_requires_exact_attempt_database(self):
        with self.assertRaisesRegex(ValueError, 'exact attempt database'):
            runner.baseline_upgrade_snapshot(
                ['docker', 'compose'],
                {},
                'sc_test_template__smart_construction_core',
            )
        output = SimpleNamespace(stdout=json.dumps(
            baseline_upgrade_snapshot_fixture()
        ) + '\n')
        database = 'sc_test_0123456789ab_0123456789ab'
        with patch.object(
            runner,
            'command',
            return_value=output,
        ) as command:
            self.assertEqual(
                runner.baseline_upgrade_snapshot(
                    ['docker', 'compose'],
                    {},
                    database,
                ),
                baseline_upgrade_snapshot_fixture(),
            )
        command.assert_called_once()

    def test_module_lifecycle_cli_switches_from_install_to_upgrade(self):
        self.assertEqual(
            runner.module_lifecycle_cli('smart_core'),
            '-i "$SC_TEST_MODULE"',
        )
        self.assertEqual(
            runner.module_lifecycle_cli(
                'smart_core',
                ('smart_core', 'stock', 'smart_core'),
            ),
            '-u smart_core,stock',
        )
        with self.assertRaisesRegex(ValueError, 'invalid upgrade module'):
            runner.module_lifecycle_cli('smart_core', ('../foreign',))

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
