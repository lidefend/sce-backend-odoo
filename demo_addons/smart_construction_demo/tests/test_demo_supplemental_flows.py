"""Offline orchestration tests; not proof of ORM authorization or installation."""
import ast
from datetime import date
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


def function_from(path, name, **bindings):
    tree = ast.parse(path.read_text())
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    namespace = dict(bindings)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), namespace)
    return namespace[name]


def function(filename, name, **bindings):
    return function_from(ROOT / "seed/steps" / filename, name, **bindings)


class RetiredExperimentalSeeds(unittest.TestCase):
    def test_retired_financial_shortcuts_are_not_callable(self):
        import runpy
        registry = runpy.run_path(str(ROOT / "seed/registry.py"))
        imports = ast.parse((ROOT / "seed/steps/__init__.py").read_text())
        imported = {alias.name for node in ast.walk(imports)
                    if isinstance(node, ast.ImportFrom) for alias in node.names}
        for name in ("payment_ledger_p1", "phase2_payment_request_demo",
                     "phase2_settlement_order_demo"):
            with self.subTest(step=name):
                self.assertNotIn("step_" + name, imported)
                self.assertFalse((ROOT / "seed/steps" / ("step_" + name + ".py")).exists())
                with self.assertRaisesRegex(ValueError, "unknown demo steps"):
                    registry["_resolve"](name)
                self.assertNotIn(name, registry["_PROFILES"]["demo_full"])


class DemoCompanyIdentity(unittest.TestCase):
    def test_company_identity_is_first_in_the_full_profile(self):
        tree = ast.parse((ROOT / "seed/registry.py").read_text())
        profiles = next(ast.literal_eval(n.value) for n in tree.body
                        if isinstance(n, ast.AnnAssign) and n.target.id == "_PROFILES")
        steps = profiles["demo_full"]
        self.assertEqual(steps[0], "demo_company_identity")
        self.assertLess(steps.index("demo_company_identity"), steps.index("demo_20_projects"))

    def test_full_profile_includes_current_formal_product_samples(self):
        tree = ast.parse((ROOT / "seed/registry.py").read_text())
        profiles = next(
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.AnnAssign) and node.target.id == "_PROFILES"
        )
        steps = profiles["demo_full"]
        self.assertEqual(len(steps), len(set(steps)))
        self.assertLess(
            steps.index("demo_60_attachments"),
            steps.index("demo_formal_product_surfaces"),
        )
        self.assertLess(
            steps.index("demo_formal_product_surfaces"),
            steps.index("demo_posted_journal"),
        )
        self.assertLess(
            steps.index("demo_posted_journal"),
            steps.index("z_demo_full_my_work"),
        )

    def test_step_renames_company_and_partner_idempotently(self):
        partner = SimpleNamespace(name="My Company")
        company = SimpleNamespace(name="My Company", partner_id=partner)
        writes = []

        def write(values):
            writes.append(dict(values))
            for field, value in values.items():
                setattr(company, field, value)
                if field == "name":
                    partner.name = value

        company.write = write
        import runpy
        apply_identity = runpy.run_path(
            str(ROOT / "hooks.py"), run_name="demo_company_hooks_test"
        )["apply_demo_company_identity"]
        env = SimpleNamespace(ref=lambda xmlid, **kwargs: company)
        apply_identity(env)
        self.assertEqual(company.name, "四川智汇某某建设集团有限公司")
        self.assertEqual(partner.name, "四川智汇某某建设集团有限公司")
        self.assertEqual(writes, [{"name": "四川智汇某某建设集团有限公司"}])
        apply_identity(env)
        self.assertEqual(writes, [{"name": "四川智汇某某建设集团有限公司"}])
        run = function(
            "step_company_identity.py",
            "_run",
            apply_demo_company_identity=apply_identity,
        )
        self.assertIs(run(env), company)

    def test_password_step_runs_after_every_demo_identity(self):
        tree = ast.parse((ROOT / "seed/registry.py").read_text())
        profiles = next(ast.literal_eval(n.value) for n in tree.body
                        if isinstance(n, ast.AnnAssign) and n.target.id == "_PROFILES")
        steps = profiles["demo_full"]
        self.assertIn("demo_85_passwords", steps)
        self.assertLess(steps.index("demo_80_finalize_stages"), steps.index("demo_85_passwords"))
        self.assertLess(steps.index("demo_85_passwords"), steps.index("demo_90_verify"))

    def test_showroom_lookup_still_returns_the_project_search(self):
        projects = SimpleNamespace(
            search=lambda domain: ("searched", domain),
        )
        env = {"project.project": SimpleNamespace(sudo=lambda: projects)}
        lookup = function("step_90_verify_demo.py", "_get_showroom_projects")
        result = lookup(env)
        self.assertEqual(result[0], "searched")
        self.assertIn(("project_code", "ilike", "DEMO-"), result[1])

    def test_seeded_users_use_the_fixed_showcase_password(self):
        events = []
        fake_os = SimpleNamespace(environ={}, getenv=lambda key, default: default)
        run = function(
            "step_10_users_demo.py",
            "run",
            os=fake_os,
            DEMO_USER_PASSWORD="123456",
            _resolve_lang=lambda *args, **kwargs: "en_US",
            _ensure_user=lambda *args, **kwargs: events.append(kwargs["password"]),
            guard_demo_data_space=lambda env: None,
        )
        run(object())
        self.assertEqual(set(events), {"123456"})

    def test_demo_credentials_check_each_declared_principal(self):
        class AccessDenied(Exception):
            pass

        class UserError(Exception):
            pass

        users = [
            SimpleNamespace(id=1, login="wutao", active=True, share=False),
            SimpleNamespace(id=2, login="demo_full", active=True, share=False),
            SimpleNamespace(id=3, login="demo_role_project_read", active=True, share=False),
        ]
        checked = []
        verify = function(
            "step_90_verify_demo.py",
            "_verify_demo_credentials",
            DEMO_USER_PASSWORD="123456",
            DEMO_PRINCIPAL_LOGINS=("wutao", "demo_full"),
            UserError=UserError,
            AccessDenied=AccessDenied,
            demo_user_records=lambda env: users,
            _check_user_credential=lambda env, user: checked.append(user.login),
        )
        verify(object())
        self.assertEqual(checked, ["wutao", "demo_full", "demo_role_project_read"])

    def test_demo_credentials_require_every_named_principal(self):
        class AccessDenied(Exception):
            pass

        class UserError(Exception):
            pass

        verify = function(
            "step_90_verify_demo.py",
            "_verify_demo_credentials",
            DEMO_USER_PASSWORD="123456",
            DEMO_PRINCIPAL_LOGINS=("wutao", "demo_full"),
            UserError=UserError,
            AccessDenied=AccessDenied,
            demo_user_records=lambda env: [
                SimpleNamespace(login="wutao", active=True, share=False),
            ],
            _check_user_credential=lambda env, user: None,
        )
        with self.assertRaisesRegex(UserError, "demo_full"):
            verify(object())

    def test_credentials_read_the_target_user_not_the_seed_principal(self):
        seen = []

        class Api:
            @staticmethod
            def Environment(cr, uid, context):
                return SimpleNamespace(
                    user=SimpleNamespace(
                        _check_credentials=lambda password, env: seen.append((uid, password))
                    )
                )

        check = function(
            "step_90_verify_demo.py",
            "_check_user_credential",
            api=Api,
            DEMO_USER_PASSWORD="123456",
        )
        check(SimpleNamespace(cr="cursor", context={"lang": "zh_CN"}), SimpleNamespace(id=42))
        self.assertEqual(seen, [(42, "123456")])

    def test_password_step_reapplies_the_password(self):
        events = []
        run = function(
            "step_85_demo_passwords.py",
            "run",
            apply_demo_user_passwords=lambda env: events.append(env),
        )
        env = object()
        run(env)
        self.assertEqual(events, [env])

    def test_demo_user_records_include_seed_only_principals(self):
        class Users(list):
            def __init__(self, items=(), seed_only=None):
                super().__init__(items)
                self.seed_only = seed_only

            def sudo(self):
                return self

            def with_context(self, **kwargs):
                return self

            def browse(self, ids):
                return Users(
                    [SimpleNamespace(id=i, login="xmlid-%s" % i) for i in ids],
                    self.seed_only,
                )

            def search(self, domain, limit=None):
                return Users([self.seed_only], self.seed_only)

            def exists(self):
                return self

            def __or__(self, other):
                return Users(list(self) + list(other), self.seed_only)

        seed_only = SimpleNamespace(id=60, login="demo_full")
        users = Users(seed_only=seed_only)
        env = {
            "ir.model.data": SimpleNamespace(
                sudo=lambda: SimpleNamespace(
                    search=lambda domain: SimpleNamespace(
                        exists=lambda: [SimpleNamespace(res_id=39)]
                    )
                )
            ),
            "res.users": users,
        }
        records = function_from(
            ROOT / "hooks.py",
            "demo_user_records",
            DEMO_DATA_MODULE="smart_construction_demo",
            DEMO_PRINCIPAL_LOGINS=("demo_full",),
        )(env)
        self.assertEqual([record.login for record in records], ["xmlid-39", "demo_full"])


class DemoWutaoBusinessConfigAdmin(unittest.TestCase):
    GROUP = "smart_construction_core.group_sc_role_business_admin"

    def _seed_calls(self, filename, **bindings):
        calls = []

        def ensure_user(_env, login, name, groups_xmlids, password, lang, tz):
            calls.append({
                "login": login,
                "name": name,
                "groups_xmlids": list(groups_xmlids),
                "password": password,
                "lang": lang,
                "tz": tz,
            })

        bindings.update(
            _ensure_user=ensure_user,
            _resolve_lang=lambda *args, **kwargs: "zh_CN",
            os=SimpleNamespace(getenv=lambda key, default: default),
            DEMO_USER_PASSWORD="123456",
            guard_demo_data_space=lambda env: None,
        )
        function(filename, "run", **bindings)(object())
        return {call["login"]: call for call in calls}

    def _xml_group_evals(self):
        tree = ElementTree.parse(ROOT / "data/demo/wutao_full_product_user.xml")
        return {
            record.get("id"): record.find("field[@name='groups_id']").get("eval", "")
            for record in tree.findall(".//record")
            if record.get("model") == "res.users"
        }

    def test_full_product_xml_declares_wutao_as_config_admin(self):
        groups = self._xml_group_evals()
        self.assertIn(self.GROUP, groups["user_wutao_full_product"])
        self.assertNotIn(
            "smart_construction_core.group_sc_cap_business_config_admin",
            groups["user_wutao_full_product"],
        )
        self.assertNotIn(self.GROUP, groups["user_demo_full"])

    def test_both_seed_paths_declare_wutao_as_config_admin(self):
        for filename in ("step_10_users_demo.py", "step_demo_users.py"):
            with self.subTest(filename=filename):
                calls = self._seed_calls(filename)
                self.assertEqual(calls["wutao"]["name"], "吴涛")
                self.assertIn(self.GROUP, calls["wutao"]["groups_xmlids"])
                self.assertIn(
                    "smart_construction_core.group_sc_business_full",
                    calls["wutao"]["groups_xmlids"],
                )
                self.assertNotIn(
                    "smart_construction_core.group_sc_cap_business_config_admin",
                    calls["wutao"]["groups_xmlids"],
                )
                self.assertNotIn(
                    self.GROUP,
                    next(
                        call["groups_xmlids"]
                        for login, call in calls.items()
                        if login in ("demo_full", "demo_pm")
                    ),
                )


class DemoAdminPassword(unittest.TestCase):
    """The published admin/123456 login is a demo-surface guarantee, not a hope."""

    @staticmethod
    def _admin(events, login="admin", active=True, share=False):
        admin = SimpleNamespace(id=2, login=login, active=active, share=share)
        admin.sudo = lambda: admin
        admin.write = lambda values: events.append(dict(values))
        return admin

    def test_admin_password_hook_writes_the_published_password(self):
        events, guards = [], []
        admin = self._admin(events)
        apply_admin = function_from(
            ROOT / "hooks.py",
            "apply_demo_admin_password",
            DEMO_ADMIN_LOGIN="admin",
            DEMO_USER_PASSWORD="123456",
            demo_admin_record=lambda env: admin,
            guard_demo_scope=lambda env: guards.append(env),
        )
        env = SimpleNamespace(ref=lambda xmlid, **kwargs: admin)
        self.assertIs(apply_admin(env), admin)
        self.assertEqual(events, [{"password": "123456"}])
        self.assertEqual(guards, [env])

    def test_admin_password_hook_fails_closed_outside_demo_scope(self):
        events = []

        def refuse(env):
            raise RuntimeError(
                "smart_construction_demo requires an authorized demo database")

        apply_admin = function_from(
            ROOT / "hooks.py",
            "apply_demo_admin_password",
            DEMO_ADMIN_LOGIN="admin",
            DEMO_USER_PASSWORD="123456",
            demo_admin_record=lambda env: self._admin(events),
            guard_demo_scope=refuse,
        )
        with self.assertRaisesRegex(RuntimeError, "authorized demo database"):
            apply_admin(object())
        self.assertEqual(events, [])

    def test_admin_password_hook_skips_a_renamed_login(self):
        events = []
        apply_admin = function_from(
            ROOT / "hooks.py",
            "apply_demo_admin_password",
            DEMO_ADMIN_LOGIN="admin",
            DEMO_USER_PASSWORD="123456",
            demo_admin_record=lambda env: self._admin(events, login="sysadmin"),
            guard_demo_scope=lambda env: None,
        )
        self.assertIsNone(apply_admin(object()))
        self.assertEqual(events, [])

    def test_admin_record_requires_the_published_login(self):
        record = function_from(
            ROOT / "hooks.py", "demo_admin_record", DEMO_ADMIN_LOGIN="admin")
        renamed = SimpleNamespace(ref=lambda xmlid, **kwargs: SimpleNamespace(login="sysadmin"))
        missing = SimpleNamespace(ref=lambda xmlid, **kwargs: None)
        published = SimpleNamespace(
            ref=lambda xmlid, **kwargs: SimpleNamespace(login="admin"))
        self.assertIsNone(record(renamed))
        self.assertIsNone(record(missing))
        self.assertEqual(record(published).login, "admin")

    def test_scope_guard_refuses_the_platform_database(self):
        guard = function_from(
            ROOT / "hooks.py",
            "guard_demo_scope",
            os=SimpleNamespace(environ={
                "SC_ENVIRONMENT": "demo",
                "SC_ALLOW_DEMO_DATA": "1",
                "SC_DEMO_USER_PASSWORD": "123456",
            }),
        )
        platform = SimpleNamespace(cr=SimpleNamespace(dbname="sc_platform_control"))
        with self.assertRaisesRegex(RuntimeError, "authorized demo database"):
            guard(platform)
        demo = SimpleNamespace(cr=SimpleNamespace(dbname="sc_demo"))
        self.assertIsNone(guard(demo))
        dev = SimpleNamespace(cr=SimpleNamespace(dbname="sc_dev_demo"))
        self.assertIsNone(guard(dev))

    def test_password_hook_always_applies_the_admin_password(self):
        calls = []
        apply_passwords = function_from(
            ROOT / "hooks.py",
            "apply_demo_user_passwords",
            DEMO_USER_PASSWORD="123456",
            guard_demo_scope=lambda env: None,
            guard_demo_data_space=lambda env: None,
            demo_user_records=lambda env: [],
            apply_demo_admin_password=lambda env: calls.append(env),
        )
        env = object()
        apply_passwords(env)
        self.assertEqual(calls, [env])

    def _verify(self, admin, checked):
        class AccessDenied(Exception):
            pass

        class UserError(Exception):
            pass

        return function(
            "step_90_verify_demo.py",
            "_verify_demo_admin_credential",
            DEMO_ADMIN_LOGIN="admin",
            UserError=UserError,
            AccessDenied=AccessDenied,
            demo_admin_record=lambda env: admin,
            _check_user_credential=lambda env, user: checked.append(user.login),
        ), UserError

    def test_seed_self_check_verifies_the_admin_credential(self):
        checked = []
        admin = SimpleNamespace(id=2, login="admin", active=True, share=False)
        verify, _ = self._verify(admin, checked)
        verify(object())
        self.assertEqual(checked, ["admin"])

    def test_seed_self_check_requires_the_admin_login(self):
        verify, UserError = self._verify(None, [])
        with self.assertRaisesRegex(UserError, "admin"):
            verify(object())

    def test_seed_self_check_rejects_an_inactive_admin(self):
        admin = SimpleNamespace(id=2, login="admin", active=False, share=False)
        verify, UserError = self._verify(admin, [])
        with self.assertRaisesRegex(UserError, "active internal user"):
            verify(object())

    def test_seed_self_check_rejects_a_portal_admin(self):
        admin = SimpleNamespace(id=2, login="admin", active=True, share=True)
        verify, UserError = self._verify(admin, [])
        with self.assertRaisesRegex(UserError, "active internal user"):
            verify(object())

    def test_seed_self_check_reports_the_password_failure(self):
        class AccessDenied(Exception):
            pass

        class UserError(Exception):
            pass

        def reject(env, user):
            raise AccessDenied("bad credentials")

        admin = SimpleNamespace(id=2, login="admin", active=True, share=False)
        verify = function(
            "step_90_verify_demo.py",
            "_verify_demo_admin_credential",
            DEMO_ADMIN_LOGIN="admin",
            UserError=UserError,
            AccessDenied=AccessDenied,
            demo_admin_record=lambda env: admin,
            _check_user_credential=reject,
        )
        with self.assertRaisesRegex(UserError, "authentication failed for admin"):
            verify(object())

    def test_seed_run_checks_the_admin_credential(self):
        tree = ast.parse((ROOT / "seed/steps/step_90_verify_demo.py").read_text())
        node = next(n for n in tree.body
                    if isinstance(n, ast.FunctionDef) and n.name == "run")
        called = [call.func.id for call in ast.walk(node)
                  if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)]
        self.assertIn("_verify_demo_admin_credential", called)
        self.assertIn("_verify_demo_credentials", called)


class AttachmentIdempotency(unittest.TestCase):
    class Attachments:
        def __init__(self, values):
            self.values = list(values)

        def filtered(self, predicate):
            return type(self)([value for value in self.values if predicate(value)])

        def __getitem__(self, index):
            if isinstance(index, slice):
                return type(self)(self.values[index])
            return self.values[index]

    def test_project_file_is_owned_by_its_saved_document(self):
        import base64
        from unittest.mock import MagicMock
        attachment = MagicMock()
        document = MagicMock(_name="sc.project.document", id=17, company_id=SimpleNamespace(id=3))
        document.env = {"ir.attachment": attachment}
        document.__getitem__.side_effect = document.env.__getitem__
        create = function("step_60_attachments_demo.py", "_create_attachment", base64=base64)
        create(document, "sample.txt", "sample")
        values = attachment.create.call_args.args[0]
        self.assertEqual((values["res_model"], values["res_id"], values["company_id"]),
                         (document._name, 17, 3))
        self.assertEqual(base64.b64decode(values["datas"]), b"sample")

    def test_existing_named_attachment_is_reused(self):
        wanted = SimpleNamespace(name="合同附件清单 · DEMO-PJ-EXEC.txt")
        other = SimpleNamespace(name="其他附件.txt")
        document = SimpleNamespace(
            attachment_ids=self.Attachments([other, wanted]),
        )
        find = function("step_60_attachments_demo.py", "_find_document_attachment")
        self.assertEqual(list(find(document, wanted.name)), [wanted])

    def test_missing_named_attachment_is_not_fabricated(self):
        document = SimpleNamespace(
            attachment_ids=self.Attachments(
                [SimpleNamespace(name="其他附件.txt")]
            ),
        )
        find = function("step_60_attachments_demo.py", "_find_document_attachment")
        self.assertEqual(list(find(document, "合同附件清单 · DEMO-PJ-EXEC.txt")), [])


class DemoFullPrincipalMigration(unittest.TestCase):
    class Cursor:
        def __init__(self, user_ids=(), existing=None):
            self.user_ids = user_ids
            self.existing = existing
            self.inserted = []
            self.result = []

        def execute(self, statement, params):
            if "FROM res_users" in statement:
                self.result = [(user_id,) for user_id in self.user_ids]
            elif "FROM ir_model_data" in statement:
                self.result = [self.existing] if self.existing else []
            elif statement.strip().startswith("INSERT"):
                self.inserted.append(params)
                self.result = []

        def fetchall(self):
            return self.result

        def fetchone(self):
            return self.result[0] if self.result else None

    def migrate(self):
        import runpy
        return runpy.run_path(str(ROOT / "migrations/0.3.1/pre-migration.py"))["migrate"]

    def test_existing_seed_principal_is_bound_to_the_managed_xmlid(self):
        cursor = self.Cursor(user_ids=(60,))
        self.migrate()(cursor, "0.3.0")
        self.assertEqual(cursor.inserted, [("smart_construction_demo", "user_demo_full", 60)])

    def test_fresh_install_needs_no_migration_write(self):
        cursor = self.Cursor()
        self.migrate()(cursor, "0.3.0")
        self.assertEqual(cursor.inserted, [])

    def test_existing_xmlid_is_not_rewritten(self):
        cursor = self.Cursor(user_ids=(60,), existing=(60,))
        self.migrate()(cursor, "0.3.0")
        self.assertEqual(cursor.inserted, [])

    def test_conflicting_xmlid_stops_the_upgrade(self):
        cursor = self.Cursor(user_ids=(60,), existing=(61,))
        with self.assertRaisesRegex(RuntimeError, "different user"):
            self.migrate()(cursor, "0.3.0")


class Opening:
    def __init__(self):
        self.id = 7
        self.present = False

    def __bool__(self):
        return self.present

    def __len__(self):
        return int(self.present)

    def search(self, domain):
        return self

    def create(self, values):
        self.__dict__.update(values)
        self.present = True
        return self


class Bid:
    def __init__(self, state="prepare"):
        self.state = state
        self.id = 3
        self.name = "TEST"
        self.open_date = "2026-10-15"
        self.bid_amount = 100
        self.award_confirmed_at = False
        self.calls = []
        self.opening = Opening()
        self.env = {"tender.opening": self.opening}

    def write(self, values):
        if "state" in values:
            raise AssertionError("seed attempted direct state write")
        self.__dict__.update(values)

    def action_to_submitted(self):
        self.calls.append("submit")
        self.state = "submitted"

    def action_to_waiting(self):
        self.calls.append("wait")
        self.state = "waiting"

    def action_mark_lost(self):
        self.calls.append("lose")
        self.state = "lost"

    def action_mark_won(self):
        assert self.award_opening_id == self.opening.id
        assert self.award_source_reference == self.opening.remark
        self.calls.append("win")
        self.state = "won"
        self.award_confirmed_at = "confirmed"


class SupplementalFlows(unittest.TestCase):
    def advance(self, bid, target):
        function("step_30_tenders_demo.py", "_advance_bid")(bid, target)

    def test_each_declared_path_uses_actions(self):
        for target, calls in (("prepare", []), ("submitted", ["submit"]),
                              ("waiting", ["submit", "wait"]),
                              ("lost", ["submit", "lose"]),
                              ("won", ["submit", "win"])):
            with self.subTest(target=target):
                bid = Bid()
                self.advance(bid, target)
                self.assertEqual(bid.calls, calls)
                self.assertEqual(bid.state, target)

    def test_confirmed_award_replay_does_not_repeat_actions(self):
        bid = Bid()
        self.advance(bid, "won")
        self.advance(bid, "won")
        self.assertEqual(bid.calls, ["submit", "win"])

    def test_unconfirmed_legacy_award_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "snapshot"):
            self.advance(Bid("won"), "won")

    def test_submitted_bid_can_complete_without_resubmission(self):
        for target, expected in [("waiting", ["wait"]), ("won", ["win"]), ("lost", ["lose"])]:
            bid = Bid("submitted")
            self.advance(bid, target)
            self.assertEqual(bid.calls, expected)
            self.assertEqual(bid.state, target)

    def test_pending_bid_cannot_rewind(self):
        with self.assertRaises(ValueError):
            self.advance(Bid("waiting"), "submitted")

    def test_existing_outcome_cannot_be_rewritten(self):
        with self.assertRaisesRegex(ValueError, "existing business outcome"):
            self.advance(Bid("lost"), "won")

    def test_unknown_target_fails_before_actions(self):
        bid = Bid()
        with self.assertRaisesRegex(ValueError, "Undeclared"):
            self.advance(bid, "invented")
        self.assertFalse(bid.calls)

    def test_conflicting_opening_is_rejected(self):
        bid = Bid()
        bid.opening.create({"result": "won", "win_price": 200})
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.advance(bid, "won")
        self.assertNotIn("win", bid.calls)

    def test_contract_creation_never_receives_terminal_state(self):
        captured = []
        model = SimpleNamespace(search=lambda *a, **k: False,
                                create=lambda values: captured.append(values) or values)
        env = {"construction.contract": model}
        ensure = function("step_40_contracts_demo.py", "_ensure_contract",
                          _demo_action_record=lambda *a: model)
        ensure(env, {"project_id": 1, "subject": "test", "state": "confirmed"})
        self.assertNotIn("state", captured[0])

    def test_contract_confirmation_waits_for_product_approval(self):
        calls = []
        contract = SimpleNamespace(state="draft", invalidate_recordset=lambda: None)
        contract.action_confirm = lambda: calls.append("submit")
        def approve(record):
            calls.append("review")
            record.state = "confirmed"
        confirm = function("step_40_contracts_demo.py", "_confirm_contract",
                           approve_tier_chain=approve, UserError=ValueError)
        confirm(contract)
        confirm(contract)
        self.assertEqual(calls, ["submit", "review"])

    def test_contract_incomplete_approval_is_not_treated_as_success(self):
        contract = SimpleNamespace(state="draft", invalidate_recordset=lambda: None,
                                   action_confirm=lambda: None)
        confirm = function("step_40_contracts_demo.py", "_confirm_contract",
                           approve_tier_chain=lambda record: False, UserError=ValueError)
        with self.assertRaises(ValueError):
            confirm(contract)

    def test_standard_contract_reviewer_has_explicit_demo_seat(self):
        tree = ast.parse((ROOT / "tools/scenario_loader.py").read_text())
        node = next(n for n in tree.body if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "_DEMO_APPROVAL_ACTORS"
                            for t in n.targets))
        seats = ast.literal_eval(node.value)
        self.assertEqual(seats["smart_construction_core.group_sc_cap_contract_manager"],
                         "smart_construction_demo.user_sc_contract_manager_cap")
        self.assertEqual(seats["smart_construction_core.group_sc_role_contract_admin"],
                         "smart_construction_demo.user_sc_contract_01")
        policy_path = ROOT.parents[1] / "addons/smart_construction_core/models/support/approval_policy.py"
        policy_tree = ast.parse(policy_path.read_text())
        assignments = {
            target.id: ast.literal_eval(node.value)
            for node in ast.walk(policy_tree) if isinstance(node, ast.Assign)
            for target in node.targets if isinstance(target, ast.Name)
            and target.id == "APPROVAL_SCOPE_GROUP_XMLIDS"
        }
        scopes = assignments["APPROVAL_SCOPE_GROUP_XMLIDS"]
        seed_path = (
            ROOT.parents[1]
            / "addons/smart_construction_core/data/approval_policy_seed.xml"
        )
        seed = ElementTree.parse(seed_path).getroot()
        for step in seed.findall(
            ".//record[@model='sc.approval.step']"
        ):
            scope_key = step.find(
                "field[@name='approval_scope_key']"
            ).text
            group_xmlid = scopes[scope_key]
            self.assertIn(
                group_xmlid,
                seats,
                (step.get("id"), scope_key),
            )

    def test_demo_revocation_keeps_submitter_clean_on_replay(self):
        from unittest.mock import Mock

        admin, submitter, witness = (SimpleNamespace(id=i) for i in (10, 11, 12))
        env, assignment = Mock(), Mock(state="draft")
        env.ref.side_effect = {
            "smart_construction_demo.user_wutao_full_product": admin,
            "smart_construction_demo.user_demo_role_project_a_member": submitter,
            "smart_construction_demo.user_sc_project_viewer_test": witness,
            "smart_construction_core.menu_sc_workbench_my_todo_fact": SimpleNamespace(id=3),
        }.__getitem__
        role, assignments = Mock(), Mock()
        role.search.return_value = SimpleNamespace(id=6)
        env.return_value = {"sc.business.role": role, "sc.user.role.assignment": assignments,
                            "ui.menu.config.policy": Mock()}
        assignments.search.side_effect = [False, assignment]
        assignments.create.return_value = assignment
        assignment.action_activate.side_effect = lambda: setattr(assignment, "state", "active")
        assignment.action_revoke.side_effect = lambda: setattr(assignment, "state", "revoked")
        seed = function("step_formal_product_surfaces.py", "_seed_administration_examples")
        for _ in range(2):
            seed(env, SimpleNamespace(id=1))
            self.assertEqual(assignment.state, "revoked")
            self.assertEqual(assignments.create.call_args.args[0]["user_id"], witness.id)
            self.assertIn(("user_id", "=", witness.id), assignments.search.call_args.args[0])
        assignments.create.assert_called_once()
        assignment.action_activate.assert_called_once()
        assignment.action_revoke.assert_called_once()
        self.assertNotIn("user_sc_project_viewer_test", (ROOT / "tools/scenario_loader.py").read_text())
        self.assertNotIn("user_sc_project_viewer_test", (ROOT / "seed/business_roles.py").read_text())

    def test_demo_payment_role_uses_another_admin_and_requires_activation(self):
        from unittest.mock import MagicMock, Mock

        admin = SimpleNamespace(id=23, active=True)
        principal = SimpleNamespace(id=25, active=True)
        assignment = Mock(state="draft")
        roles, assignments = Mock(), Mock()
        roles.search.return_value = MagicMock(id=37)
        roles.search.return_value.__len__.return_value = 1
        assignments.search.return_value = assignment
        api = Mock()
        api.Environment.return_value = {"sc.business.role": roles, "sc.user.role.assignment": assignments}
        payment = SimpleNamespace(company_id=SimpleNamespace(ids=[7], id=7), project_id=object())
        env = MagicMock(context={})
        refs = {
            "demo_company_second": object(), "sc_demo_payment_request_069_pay": payment,
            "user_wutao_full_product": principal, "user_sc_business_config_demo": principal,
        }
        env.ref.side_effect = lambda xmlid: refs[xmlid.split(".")[-1]]
        verify = Mock()
        run = function("step_company_membership.py", "_run", api=api, UserError=ValueError,
                       DEMO_COMPANY_SECOND_MEMBER_LOGINS=(), _demo_project_members=Mock(),
                       _verify_full_product_principal=verify, print=Mock())
        with patch.dict("sys.modules", {"odoo.addons.smart_core.security": Mock()}):
            with self.assertRaisesRegex(ValueError, "separate active"):
                run(env)
            refs["user_sc_business_config_demo"] = admin
            with self.assertRaisesRegex(ValueError, "not active"):
                run(env)
            api.Environment.assert_called_once_with(env.cr, 23, {"allowed_company_ids": [7]}, su=False)
            self.assertIn(("code", "=", "finance_user"), roles.search.call_args.args[0])
            verify.assert_not_called()
            assignment.state = "active"
            run(env)
        verify.assert_called_once_with(payment)
        assignment.action_activate.assert_called_once()
        assignments.create.assert_not_called()

    def _payment_sample(self):
        from unittest.mock import MagicMock, Mock

        env, main, other = MagicMock(context={}), MagicMock(id=1, ids=[1]), MagicMock(id=2, ids=[2])
        group = object()
        seats = {login: MagicMock(id=uid, active=True, share=False, company_ids={1, 2}, groups_id=[group])
                 for uid, login in enumerate(("wutao", "demo_full"), 20)}
        main.__or__.return_value = {1, 2}
        for seat in seats.values():
            seat.__len__.return_value = 1
        env["res.users"].sudo().search.side_effect = lambda domain: seats[domain[0][-1]]
        env.ref.side_effect = {
            "base.main_company": main, "smart_construction_demo.demo_company_second": other,
            "smart_construction_core.group_sc_business_full": group,
            "smart_construction_demo.user_wutao_full_product": seats["wutao"],
            "smart_construction_demo.user_demo_full": seats["demo_full"],
        }.__getitem__
        project = SimpleNamespace(id=12, _name="project.project", company_id=main)
        payment = SimpleNamespace(id=11, _name="payment.request", company_id=main, project_id=project, env=env)
        contexts = {}
        for login in seats:
            for company in (1, 2):
                acting = contexts[login, company] = MagicMock()
                acting.user._sc_authorized_company_ids.return_value = [1]
                acting.__getitem__.side_effect = {
                    name: Mock(search_count=Mock(return_value=int(company == 1)))
                    for name in (payment._name, project._name)
                }.__getitem__

        def acting_env(cr, uid, context, *, su):
            self.assertFalse(su)
            login = next(key for key in seats if seats[key].id == uid)
            company, = context["allowed_company_ids"]
            return contexts[login, company]

        verify = function("step_90_verify_demo.py", "_verify_full_product_principal", UserError=ValueError,
                          AccessError=PermissionError, api=SimpleNamespace(Environment=acting_env))
        return verify, payment, contexts

    def test_only_explicit_out_of_plan_secondary_denial_is_a_negative_result(self):
        verify, payment, contexts = self._payment_sample()
        result = verify(payment)
        for login in ("wutao", "demo_full"):
            for model, record_id in (("payment.request", 11), ("project.project", 12)):
                self.assertEqual(result[login]["main"][model], "visible")
                self.assertEqual(result[login]["second"][model], "not_visible")
                for company in (1, 2):
                    contexts[login, company][model].search_count.assert_called_once_with([("id", "=", record_id)])
        denied = PermissionError("PLATFORM_COMPANY_NOT_AUTHORIZED")
        secondary = contexts["demo_full", 2]
        search = secondary["payment.request"].search_count
        search.side_effect = denied
        self.assertEqual(verify(payment)["demo_full"]["second"]["payment.request"], "platform_denied")
        secondary.user._sc_authorized_company_ids.return_value = [1, 2]
        with self.assertRaises(PermissionError):
            verify(payment)
        secondary.user._sc_authorized_company_ids.return_value = [1]
        search.side_effect = PermissionError("unrelated")
        with self.assertRaisesRegex(PermissionError, "unrelated"):
            verify(payment)
        search.side_effect = None
        contexts["wutao", 1]["project.project"].search_count.side_effect = denied
        with self.assertRaises(PermissionError):
            verify(payment)

    def test_payment_access_rejects_missing_main_or_leaked_secondary_sample(self):
        for login in ("wutao", "demo_full"):
            for company in (1, 2):
                for model in ("payment.request", "project.project"):
                    verify, payment, contexts = self._payment_sample()
                    contexts[login, company][model].search_count.return_value = int(company == 2)
                    with self.subTest(login=login, company=company, model=model), self.assertRaisesRegex(ValueError, login):
                        verify(payment)

    def test_user_role_replacement_reenrolls_before_return(self):
        events = []
        fake_os = SimpleNamespace(environ={"SC_DEMO_USER_PASSWORD": "test-only"},
                                  getenv=lambda key, default: default)
        run = function("step_10_users_demo.py", "run", os=fake_os,
                       DEMO_USER_PASSWORD="123456",
                       _resolve_lang=lambda *args, **kwargs: "en_US",
                       _ensure_user=lambda *args, **kwargs: events.append(kwargs["login"]),
                       guard_demo_data_space=lambda env: events.append("native-enrollment"))
        run(object())
        self.assertEqual(events, ["demo_full", "wutao", "demo_pm", "demo_finance",
                                  "demo_cost", "demo_readonly", "native-enrollment"])

    def test_tender_guarantee_is_reviewed_before_native_confirmation(self):
        tree = ast.parse((ROOT / "tools/scenario_loader.py").read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_ensure_s86_tender_guarantee_lifecycle")
        events = []
        record = SimpleNamespace(state="draft", treasury_ledger_id=False)
        def approve(env, rec, actor):
            self.assertEqual(
                actor, "smart_construction_demo.user_sc_project_manager_cap"
            )
            events.append("public-submission-and-review")
            rec.state = "approved"
        def confirm():
            self.assertEqual(record.state, "approved")
            events.append("native-confirmation")
            record.state = "confirmed"
            record.treasury_ledger_id = 7
        record.action_confirm = confirm
        ns = {"_demo_drive_approval": approve, "_demo_action_record": lambda *args: record}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "guarantee", "exec"), ns)
        env = SimpleNamespace(ref=lambda xmlid: record)
        ns[node.name](env)
        ns[node.name](env)
        self.assertEqual(events, ["public-submission-and-review", "native-confirmation"])

    def test_base_seed_enrolls_declared_seats_before_commit(self):
        tree = ast.parse((ROOT / "tools/scenario_loader.py").read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "load_base_seed")
        declaration = next(n for n in tree.body if isinstance(n, ast.AnnAssign)
                           and getattr(n.target, "id", None) == "BASE_SEED_FILES")
        self.assertIn("data/demo/sc_demo_users.xml", ast.literal_eval(declaration.value))
        events = []
        namespace = {
            "guard_demo_scope": lambda env: events.append("scope"),
            "apply_demo_company_identity": lambda env: events.append("identity"),
            "BASE_SEED_FILES": ["declared-users.xml"], "file_path": lambda path: path,
            "convert": SimpleNamespace(convert_file=lambda *args, **kwargs: events.append("users")),
            "guard_demo_data_space": lambda env: events.append("enroll"),
        }
        exec(compile(ast.Module(body=[node], type_ignores=[]), "load_base_seed", "exec"), namespace)
        namespace["load_base_seed"](SimpleNamespace(cr=SimpleNamespace(commit=lambda: events.append("commit"))))
        self.assertEqual(events, ["scope", "identity", "users", "enroll", "commit"])

    def test_release_scenarios_declare_complete_project_participation(self):
        import re
        loader_path = ROOT / "tools/scenario_loader.py"
        tree = ast.parse(loader_path.read_text())
        declarations = {}
        wanted = {
            "SCENARIOS", "RELEASE_SCENARIOS", "_DEMO_SCENARIO_PROJECTS",
            "_DEMO_PROJECT_PARTICIPANT_SEATS", "_DEMO_LIFECYCLE_ACTION_ACTORS",
            "_DEMO_LIFECYCLE_REVIEWER", "_DEMO_APPROVAL_ACTORS",
            "_DEMO_DOCUMENT_SUBMITTER",
        }
        for node in tree.body:
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
            else:
                continue
            for target in targets:
                if getattr(target, "id", None) in wanted:
                    declarations[target.id] = ast.literal_eval(node.value)

        actual_projects = {}
        for scenario in declarations["RELEASE_SCENARIOS"]:
            spec = declarations["SCENARIOS"][scenario]
            files = spec["files"] if isinstance(spec, dict) else spec
            projects = set()
            for relative in files:
                root = ElementTree.parse(ROOT / relative).getroot()
                for record in root.iter("record"):
                    field = record.find("field[@name='project_id']")
                    if field is not None and field.get("ref"):
                        projects.add(field.get("ref").split(".")[-1])
            if projects:
                actual_projects[scenario] = tuple(sorted(projects))
        declared_projects = {
            scenario: tuple(sorted(projects))
            for scenario, projects in declarations["_DEMO_SCENARIO_PROJECTS"].items()
        }
        self.assertEqual(actual_projects, declared_projects)

        participant_seats = declarations["_DEMO_PROJECT_PARTICIPANT_SEATS"]
        self.assertEqual(len(participant_seats), len(set(participant_seats)))
        required_seats = set(declarations["_DEMO_LIFECYCLE_ACTION_ACTORS"].values())
        required_seats.update(
            value.split(".", 1)[-1]
            for value in declarations["_DEMO_LIFECYCLE_REVIEWER"].values()
        )
        required_seats.update(
            value.split(".", 1)[-1]
            for value in declarations["_DEMO_APPROVAL_ACTORS"].values()
        )
        required_seats.add(
            declarations["_DEMO_DOCUMENT_SUBMITTER"].split(".", 1)[-1]
        )
        roles_tree = ast.parse((ROOT / "seed/business_roles.py").read_text())
        model_seats = next(
            ast.literal_eval(node.value)
            for node in roles_tree.body
            if isinstance(node, ast.Assign)
            and any(
                getattr(target, "id", None) == "MODEL_SEATS"
                for target in node.targets
            )
        )
        required_seats.update(model_seats.values())
        self.assertFalse(required_seats - set(participant_seats))

        configured_users = {
            record.get("id")
            for path in (ROOT / "data").rglob("*.xml")
            for record in ElementTree.parse(path).getroot().iter("record")
            if record.get("model") == "res.users"
        }
        self.assertFalse(set(participant_seats) - configured_users)

        prepare_scope = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "_prepare_demo_project_scope"
        )
        observed = []
        namespace = {
            "_DEMO_PROJECT_PARTICIPANT_SEATS": participant_seats,
            "_demo_project_members": lambda env, project, seats: observed.append(
                (project, set(seats))
            ),
        }
        exec(
            compile(
                ast.Module(body=[prepare_scope], type_ignores=[]),
                "project-scope",
                "exec",
            ),
            namespace,
        )
        project = object()
        namespace["_prepare_demo_project_scope"](SimpleNamespace(), project)
        self.assertEqual(observed[0][0], project)
        self.assertEqual(
            observed[0][1],
            {
                "smart_construction_demo." + seat
                for seat in participant_seats
            },
        )

        prepare_scenario = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "_prepare_scenario_organization"
        )
        observed = []
        namespace = {
            "_DEMO_SCENARIO_PROJECTS": declarations["_DEMO_SCENARIO_PROJECTS"],
            "_prepare_demo_project_scope": lambda env, project: observed.append(
                project
            ),
        }
        exec(
            compile(
                ast.Module(body=[prepare_scenario], type_ignores=[]),
                "scenario-organization",
                "exec",
            ),
            namespace,
        )
        env = SimpleNamespace(
            ref=lambda xmlid, **kwargs: xmlid
        )
        for scenario, projects in declarations["_DEMO_SCENARIO_PROJECTS"].items():
            observed.clear()
            namespace["_prepare_scenario_organization"](env, scenario)
            self.assertEqual(
                set(observed),
                {
                    "smart_construction_demo." + project
                    for project in projects
                },
                scenario,
            )

        payroll_methods = ast.parse(
            (
                ROOT.parents[1]
                / "addons/smart_construction_core/models/core/hr_payroll_document.py"
            ).read_text()
        )
        method_groups = {}
        for method_name in ("_is_payroll_operator", "_is_payroll_manager"):
            method = next(
                node for node in ast.walk(payroll_methods)
                if isinstance(node, ast.FunctionDef) and node.name == method_name
            )
            method_groups[method_name] = {
                node.value
                for node in ast.walk(method)
                if isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and node.value.startswith("smart_construction_core.group_")
            }
        acl_groups = set()
        for line in (
            ROOT.parents[1]
            / "addons/smart_construction_core/security/ir.model.access.csv"
        ).read_text().splitlines():
            columns = line.split(",")
            if len(columns) > 3 and columns[2] == "model_sc_hr_payroll_document":
                acl_groups.add(columns[3])

        demo_users = {
            record.get("id"): set(re.findall(
                r"ref\('([^']+)'\)",
                record.find("field[@name='groups_id']").get("eval", ""),
            ))
            for path in (ROOT / "data").rglob("*.xml")
            for record in ElementTree.parse(path).getroot().iter("record")
            if record.get("model") == "res.users"
            and record.find("field[@name='groups_id']") is not None
        }
        reviewers = declarations["_DEMO_LIFECYCLE_REVIEWER"]
        cases = (
            ("salary", "action_submit", "_is_payroll_operator"),
            ("salary", "action_done", "_is_payroll_manager"),
            ("bonus", "action_submit", "_is_payroll_operator"),
            ("bonus", "action_done", "_is_payroll_manager"),
        )
        for kind, action, guard in cases:
            seat = reviewers[
                ("sc_demo_hr_payroll_085_" + kind, action)
            ].split(".", 1)[-1]
            with self.subTest(kind=kind, action=action):
                self.assertTrue(demo_users[seat] & method_groups[guard])
                self.assertTrue(demo_users[seat] & acl_groups)

        payroll_xml = ElementTree.parse(
            ROOT
            / "data/scenario/s85_admin_finance_surface/10_admin_finance_records.xml"
        ).getroot()
        payroll_records = {
            record.get("id"): record
            for record in payroll_xml.iter("record")
        }
        for kind in ("salary", "bonus"):
            record_id = "sc_demo_hr_payroll_085_" + kind
            requester = payroll_records[record_id].find(
                "field[@name='requester_id']"
            ).get("ref").split(".", 1)[-1]
            submitter = reviewers[(record_id, "action_submit")].split(
                ".", 1
            )[-1]
            self.assertEqual(
                submitter,
                requester,
                "submitter must match the native own-record payroll rule",
            )

        # Salary completion uses the project-manager rule; bonus completion
        # needs the same native record scope in addition to the business
        # configuration capability required by the action method.
        for record_id in (
            "sc_demo_hr_payroll_085_salary",
            "sc_demo_hr_payroll_085_bonus",
        ):
            seat = reviewers[(record_id, "action_done")].split(".", 1)[-1]
            self.assertIn(
                "smart_construction_core.group_sc_cap_project_manager",
                demo_users[seat],
            )

    def test_manager_gated_demo_actions_use_manager_capable_seat(self):
        tree = ast.parse((ROOT / "tools/scenario_loader.py").read_text())
        node = next(
            n for n in tree.body
            if (
                isinstance(n, ast.AnnAssign)
                and getattr(n.target, "id", None) == "_DEMO_LIFECYCLE_ACTION_ACTORS"
            )
            or (
                isinstance(n, ast.Assign)
                and any(
                    isinstance(target, ast.Name)
                    and target.id == "_DEMO_LIFECYCLE_ACTION_ACTORS"
                    for target in n.targets
                )
            )
        )
        actions = ast.literal_eval(node.value)
        for key in (
            ("sc.labor.usage", "action_confirm"),
            ("sc.equipment.usage", "action_confirm"),
            ("sc.subcontract.register", "action_register"),
        ):
            with self.subTest(key=key):
                self.assertEqual(actions[key], "user_demo_full")
        self.assertEqual(
            actions[("sc.equipment.usage", "action_submit")],
            "user_sc_equipment_user",
        )
        self.assertEqual(
            actions[("sc.subcontract.settlement", "action_submit")],
            "user_sc_subcontract_user",
        )
        chains = next(
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(
                getattr(target, "id", None) == "_DEMO_LIFECYCLE_CHAINS"
                for target in node.targets
            )
        )
        self.assertEqual(
            chains[("sc.equipment.usage", "confirmed")],
            ("action_submit", "action_confirm"),
        )
        self.assertEqual(
            chains[("sc.subcontract.settlement", "confirmed")],
            ("action_submit", "action_confirm"),
        )

    def test_group_gated_demo_actions_use_capable_demo_seats(self):
        import re
        tree = ast.parse((ROOT / "tools/scenario_loader.py").read_text())
        actions = next(
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(
                getattr(target, "id", None) == "_DEMO_LIFECYCLE_ACTION_ACTORS"
                for target in node.targets
            )
        )
        user_groups = {}
        for path in (ROOT / "data").rglob("*.xml"):
            for record in ElementTree.parse(path).getroot().iter("record"):
                field = record.find("field[@name='groups_id']")
                if record.get("model") != "res.users" or field is None:
                    continue
                user_groups[record.get("id")] = set(
                    re.findall(r"ref\('([^']+)'\)", field.get("eval", ""))
                )

        implied = {}
        security_root = (
            ROOT.parents[1] / "addons/smart_construction_core/security"
        )
        for path in security_root.glob("*.xml"):
            root = ElementTree.parse(path).getroot()
            for record in root.iter("record"):
                if record.get("model") != "res.groups":
                    continue
                group_xmlid = (
                    "smart_construction_core." + record.get("id")
                )
                for field in record.findall(
                    "field[@name='implied_ids']"
                ):
                    implied.setdefault(group_xmlid, set()).update(
                        re.findall(
                            r"ref\('([^']+)'\)",
                            field.get("eval", ""),
                        )
                    )

        def closure(groups):
            resolved = set(groups)
            pending = list(groups)
            while pending:
                for implied_group in implied.get(pending.pop(), ()):
                    if implied_group not in resolved:
                        resolved.add(implied_group)
                        pending.append(implied_group)
            return resolved

        requirements = {
            ("sc.subcontract.price", "action_activate"):
                "group_sc_cap_subcontract_user",
            ("sc.labor.price", "action_activate"):
                "group_sc_cap_labor_user",
            ("sc.equipment.price", "action_activate"):
                "group_sc_cap_equipment_user",
            ("sc.general.contract", "action_confirm"):
                "group_sc_cap_business_initiator",
            ("sc.general.contract", "action_signed"):
                "group_sc_cap_general_contract_manager",
            ("sc.tax.deduction.registration", "action_deduct"):
                "group_sc_cap_finance_manager",
            ("sc.subcontract.register", "action_register"):
                "group_sc_cap_project_manager",
            ("sc.invoice.registration", "action_register"):
                "group_sc_cap_finance_manager",
            ("sc.material.rental.settlement", "action_paid"):
                "group_sc_cap_project_funding_read",
            ("sc.payment.execution", "action_confirm"):
                "group_sc_cap_finance_user",
            ("sc.payment.execution", "action_paid"):
                "group_sc_cap_finance_manager",
            ("sc.receipt.income", "action_received"):
                "group_sc_cap_finance_manager",
            ("sc.labor.usage", "action_submit"):
                "group_sc_cap_labor_user",
            ("sc.labor.usage", "action_confirm"):
                "group_sc_cap_labor_manager",
            ("sc.expense.claim", "action_approve"):
                "group_sc_cap_finance_manager",
            ("sc.expense.claim", "action_done"):
                "group_sc_cap_finance_manager",
            ("project.funding.baseline", "action_activate"):
                "group_sc_cap_finance_manager",
            ("sc.equipment.usage", "action_submit"):
                "group_sc_cap_equipment_user",
            ("sc.equipment.usage", "action_confirm"):
                "group_sc_cap_equipment_manager",
        }
        for key, required_group in requirements.items():
            with self.subTest(key=key):
                seat = actions[key]
                self.assertIn(
                    "smart_construction_core." + required_group,
                    closure(user_groups[seat]),
                )

        field_scope_requirements = {
            "user_sc_contract_manager_cap":
                "group_sc_cap_project_operation_read",
            "user_sc_cost_manager_cap":
                "group_sc_cap_project_cost_profit_read",
            "user_sc_project_manager_cap":
                "group_sc_cap_project_operation_read",
            "user_demo_role_project_a_member":
                "group_sc_cap_project_funding_read",
            "user_sc_settlement_user_cap":
                "group_sc_cap_purchase_read",
        }
        for seat, required_group in field_scope_requirements.items():
            with self.subTest(field_scope=seat):
                self.assertIn(
                    "smart_construction_core." + required_group,
                    closure(user_groups[seat]),
                )

        contract_step = (
            ROOT / "seed/steps/step_40_contracts_demo.py"
        ).read_text()
        self.assertNotIn(
            'settlement.write({"purchase_order_ids"',
            contract_step,
        )
        self.assertNotIn("settlement.purchase_order_ids", contract_step)
        self.assertIn("po not in Settlement.purchase_order_ids", contract_step)
        self.assertEqual(
            contract_step.count(
                'Settlement.write({"purchase_order_ids"'
            ),
            2,
        )

        dictionary_read_groups = set()
        for line in (
            ROOT.parents[1]
            / "addons/smart_construction_core/security/ir.model.access.csv"
        ).read_text().splitlines():
            columns = line.split(",")
            if (
                len(columns) > 4
                and columns[2] == "model_sc_dictionary"
                and columns[4] == "1"
            ):
                dictionary_read_groups.add(columns[3])
        roles_tree = ast.parse(
            (ROOT / "seed/business_roles.py").read_text()
        )
        model_seats = next(
            ast.literal_eval(node.value)
            for node in roles_tree.body
            if isinstance(node, ast.Assign)
            and any(
                getattr(target, "id", None) == "MODEL_SEATS"
                for target in node.targets
            )
        )
        # One role must cover the operation and the price fields together.
        prefix = "smart_construction_core.group_sc_"
        for model, role, capability in (
            ("sc.settlement.order", "settlement_user", "settlement_user"),
            ("sc.settlement.order.line", "settlement_user", "settlement_user"),
            ("sc.site.variation", "project_manager", "site_variation_user"),
            ("sc.contract.change", "operation_user", "contract_change_user"),
        ):
            with self.subTest(pricing=model):
                groups = user_groups[model_seats[model]]
                role_id = prefix + "role_" + role
                self.assertIn(role_id, groups)
                self.assertTrue({
                    prefix + "cap_" + capability,
                    prefix + "cap_project_operation_read",
                    prefix + "cap_project_company_read",
                } <= closure({role_id}))
        general = closure(user_groups[model_seats["sc.site.variation"]])
        self.assertNotIn(prefix + "cap_subcontract_variation_user", general)

        dictionary_users = (
            set(actions.values()) | set(model_seats.values())
        )
        for seat in sorted(dictionary_users):
            with self.subTest(dictionary_read=seat):
                self.assertTrue(
                    closure(user_groups[seat]) & dictionary_read_groups,
                    "%s lacks an ACL group that can read sc.dictionary"
                    % seat,
                )

    def test_drive_seeded_record_resolves_declared_record_seats(self):
        tree = ast.parse((ROOT / "tools/scenario_loader.py").read_text())
        drive = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "drive_seeded_record"
        )
        lifecycle_names = {
            "_DEMO_LIFECYCLE_CHAINS",
            "_DEMO_LIFECYCLE_REVIEWER",
            "_DEMO_LIFECYCLE_BEYOND_TARGET",
            "_DEMO_LIFECYCLE_RESUME_ACTIONS",
        }
        declarations = [
            node for node in tree.body
            if isinstance(node, ast.Assign)
            and any(getattr(target, "id", None) in lifecycle_names for target in node.targets)
        ]
        calls = []

        class FakeRecord(dict):
            __getattr__ = dict.__getitem__

        record = FakeRecord(
            _name="sc.hr.payroll.document",
            _state_field="state",
            state="draft",
            id=7,
            ensure_one=lambda: None,
            get_external_id=lambda: {
                7: "smart_construction_demo.sc_demo_hr_payroll_085_salary"
            },
            invalidate_recordset=lambda: None,
        )

        def actor(env, current, method, seat):
            calls.append((method, seat))
            return SimpleNamespace(**{
                method: lambda: current.__setitem__(
                    "state",
                    "in_progress" if method == "action_submit" else "done",
                )
            })

        namespace = {
            "_demo_action_record": actor,
            "_demo_finish_reviews": lambda env, current: None,
        }
        exec(
            compile(
                ast.Module(body=[*declarations, drive], type_ignores=[]),
                "drive-record",
                "exec",
            ),
            namespace,
        )
        namespace["drive_seeded_record"](
            SimpleNamespace(), record, "done"
        )
        self.assertEqual(
            calls,
            [
                (
                    "action_submit",
                    "smart_construction_demo.user_sc_project_payroll_user",
                ),
                (
                    "action_done",
                    "smart_construction_demo.user_sc_project_manager_cap",
                ),
            ],
        )

        for model, current, target, remaining, xmlid in (
            ("sc.equipment.usage", "approved", "confirmed", "action_confirm", ""),
            ("sc.subcontract.settlement", "approved", "confirmed", "action_confirm", ""),
            ("sc.hr.payroll.document", "in_progress", "done", "action_done", "sc_demo_hr_payroll_085_salary"),
            ("sc.hr.payroll.document", "in_progress", "done", "action_done", "sc_demo_hr_payroll_085_bonus"),
        ):
            with self.subTest(model=model, current=current, xmlid=xmlid):
                calls.clear()
                record.update(_name=model, state=current)
                record["get_external_id"] = lambda: ({7: f"smart_construction_demo.{xmlid}"} if xmlid else {})

                def resume_actor(env, current, method, seat):
                    calls.append(method)
                    return SimpleNamespace(**{method: lambda: current.__setitem__("state", target)})

                namespace["_demo_action_record"] = resume_actor
                namespace["drive_seeded_record"](SimpleNamespace(), record, target)
                namespace["drive_seeded_record"](SimpleNamespace(), record, target)
                self.assertEqual(calls, [remaining])

    def test_demo01_actionable_draft_is_not_rewritten_on_replay(self):
        draft = SimpleNamespace(
            state="approved",
            note="DEMO-01 可操作草稿：第二期分包付款",
            write=lambda *args, **kwargs: self.fail(
                "repeat replay must not write an actionable draft"
            ),
        )
        # The helper lives with the other contract/payment helpers so both the
        # full profile and its source test share one implementation.
        ensure_draft = function(
            "step_40_contracts_demo.py",
            "_ensure_actionable_payment_draft",
            _bind_generated_demo_xmlid=lambda *args, **kwargs: self.fail(
                "already bound draft must not be rebound"
            ),
            _demo_action_record=lambda *args, **kwargs: self.fail(
                "already bound draft must not resolve a new actor"
            ),
            _DEMO_DOCUMENT_SUBMITTER="submitter",
            fields=SimpleNamespace(),
            UserError=RuntimeError,
        )
        env = SimpleNamespace(
            ref=lambda xmlid, **kwargs: draft,
        )
        self.assertIs(ensure_draft(env, object(), object(), object()), draft)

    def test_demo01_fixed_project_context_updates_only_changed_fields(self):
        class Project:
            start_date = date(2026, 1, 1)
            end_date = date(2027, 10, 18)
            description = "旧说明"

            def __getitem__(self, name):
                return getattr(self, name)

        project = Project()
        writes = []
        project.write = lambda values: writes.append(dict(values))
        ensure_context = function_from(
            ROOT / "seed/steps/step_demo_business_chain.py",
            "_ensure_project_context",
            fields=SimpleNamespace(
                Date=SimpleNamespace(to_date=date.fromisoformat)
            ),
        )
        ensure_context(project)
        self.assertEqual(
            writes,
            [
                {
                    "start_date": date(2026, 10, 19),
                    "description": (
                        "东环路城市快速路提升工程位于德阳经开区，建设内容包括道路拓宽、"
                        "桥梁结构、管网迁改及交通附属工程。当前处于在建阶段，项目资料、"
                        "WBS、清单、预算和成本事实共同支撑合同结算与付款执行演示。"
                    ),
                }
            ],
        )

    def test_contract_reconciliation_skips_new_ops_for_halted_projects(self):
        source = (ROOT / "seed/steps/step_40_contracts_demo.py").read_text()
        guard = source.index(
            'if project.lifecycle_state in ("paused", "warranty", "closed"):'
        )
        purchase = source.index(
            "_ensure_purchase_order(env, settlement, split_first_line=split_first)",
            guard,
        )
        self.assertLess(guard, purchase)
        self.assertIn(
            "product correctly rejects",
            source[guard:purchase],
        )

    def test_payment_rejected_reenters_public_submission(self):
        tree = ast.parse((ROOT / "tools/scenario_loader.py").read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_demo_drive_approval")
        for initial in ("draft", "rejected"):
            with self.subTest(initial=initial):
                calls = []
                record = SimpleNamespace(state=initial, invalidate_recordset=lambda: None)
                record.sudo = lambda: record
                def submit():
                    calls.append("submit")
                    record.state = "submit"
                record.action_submit = submit
                def actor(env, rec, action, seat):
                    self.assertEqual((action, seat), ("action_submit", "declared_initiator"))
                    return rec
                def review(env, rec):
                    self.assertEqual(rec.state, "submit")
                    calls.append("review")
                    rec.state = "approved"
                namespace = {"_demo_action_record": actor, "_demo_finish_reviews": review,
                             "_DEMO_DOCUMENT_SUBMITTER": "declared_initiator"}
                exec(compile(ast.Module(body=[node], type_ignores=[]), "driver", "exec"), namespace)
                namespace["_demo_drive_approval"](None, record)
                self.assertEqual(calls, ["submit", "review"])
                self.assertEqual(record.state, "approved")

    def test_business_seats_are_declared_demo_users(self):
        import xml.etree.ElementTree as ET
        tree = ast.parse((ROOT / "seed/business_roles.py").read_text())
        node = next(n for n in tree.body if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "MODEL_SEATS" for t in n.targets))
        seats = ast.literal_eval(node.value)
        users = {record.get("id") for path in (ROOT / "data").rglob("*.xml")
                 for record in ET.parse(path).iter("record")
                 if record.get("model") == "res.users"}
        self.assertTrue(seats)
        self.assertFalse(set(seats.values()) - users)
        self.assertNotIn("base.user_root", seats.values())

    def test_stage_reconciliation_has_no_external_writes(self):
        run = function("step_project_stage_sync.py", "run")
        result = run(None)
        self.assertEqual((result["updated"], result["archived"]), (0, 0))

    def test_supplemental_workflows_do_not_write_sql_or_private_projection(self):
        for name in ("step_20_projects_demo.py", "step_demo_showroom.py",
                     "step_50_boq_wbs_demo.py", "step_payment_request_floorplan_demo.py"):
            with self.subTest(name=name):
                source = (ROOT / "seed/steps" / name).read_text()
                self.assertNotIn(".execute(", source)
                self.assertNotIn("skip_cost_tree_sync", source)
                self.assertNotIn("._rebuild_cost_tree(", source)
                self.assertNotIn("allow_transition=True", source)
                self.assertNotIn("._ensure_initial_plan(", source)

    def test_cost_plan_uses_public_generation_and_keeps_analysis_link(self):
        calls = []
        version = SimpleNamespace(id=4)
        plan = SimpleNamespace(line_ids=[])
        def generate():
            calls.append("generate")
            plan.line_ids = [SimpleNamespace(analysis_id=9)]
        plan.action_generate_from_boq = generate
        models = {"project.boq.version": SimpleNamespace(search=lambda *a, **k: version),
                  "project.cost.plan": SimpleNamespace(search=lambda *a, **k: plan)}
        ensure = function("step_50_boq_wbs_demo.py", "_ensure_cost_plan",
                          business_model=lambda env, name: models[name])
        ensure(None, SimpleNamespace(id=3))
        ensure(None, SimpleNamespace(id=3))
        self.assertEqual(calls, ["generate"])
        plan.line_ids = [SimpleNamespace(analysis_id=False)]
        with self.assertRaisesRegex(ValueError, "real analysis source"):
            ensure(None, SimpleNamespace(id=3))

    def test_manual_analysis_is_not_backfilled_after_publication(self):
        tree = ast.parse((ROOT / "seed/business_roles.py").read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "ensure_manual_boq_analysis")
        created = []
        namespace = {"business_model": lambda *args: SimpleNamespace(create=lambda value: created.append(value))}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "manual-analysis", "exec"), namespace)
        ensure = namespace[node.name]
        line = SimpleNamespace(analysis_id=[], version_id=SimpleNamespace(state="published"))
        with self.assertRaisesRegex(ValueError, "rebuild rather than backfill"):
            ensure(None, line, 120)
        self.assertFalse(created)
        line.version_id.state = "draft"
        line.id = 1
        line.quantity = 10
        line.uom_id = SimpleNamespace(name="unit")
        ensure(None, line, 120)
        self.assertEqual(created[0]["source_unit_price"], 120)
        self.assertNotIn("import_batch_id", created[0])
        self.assertNotIn("source_sheet_name", created[0])

    def test_guidance_contract_does_not_copy_approved_business_state(self):
        source = (ROOT / "seed/steps/step_payment_request_floorplan_demo.py").read_text()
        tree = ast.parse(source)
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_guidance_fixture")
        calls = [n for n in ast.walk(node) if isinstance(n, ast.Call)]
        self.assertFalse(any(isinstance(c.func, ast.Attribute) and c.func.attr == "copy" for c in calls))
        self.assertTrue(any(isinstance(c.func, ast.Name) and c.func.id == "_confirm_contract" for c in calls))

    def test_unchanged_published_wbs_replay_does_not_write(self):
        tree = ast.parse((ROOT / "seed/business_roles.py").read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "write_if_changed")
        namespace = {}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "idempotent-input", "exec"), namespace)
        class Record(dict):
            _fields = {"name": SimpleNamespace(type="char")}
            def write(self, values):
                raise ValueError("published record rejects edits")
        record = Record(name="existing")
        namespace[node.name](record, {"name": "existing"})
        with self.assertRaisesRegex(ValueError, "rejects edits"):
            namespace[node.name](record, {"name": "changed"})


class StageFinalizationTests(unittest.TestCase):
    def drive(self, initial, target):
        calls = []
        project = SimpleNamespace(lifecycle_state=initial, env=object())
        def action(state):
            calls.append(state)
            project.lifecycle_state = state
        project.action_set_lifecycle_state = action
        def actor(env, record, action, xmlid):
            self.assertEqual(action, "action_set_lifecycle_state")
            self.assertEqual(xmlid, "smart_construction_demo.user_demo_project_manager")
            return record
        run = function("step_20_projects_demo.py", "_apply_lifecycle",
                       _demo_action_record=actor, UserError=ValueError,
                       ensure_project_initiation_approved=lambda p: calls.append("approval"))
        run(project, target)
        return calls, project.lifecycle_state

    def test_draft_approval_and_native_forward_actions(self):
        self.assertEqual(self.drive("draft", "warranty"),
                         (["approval", "in_progress", "done", "warranty"], "warranty"))

    def test_prepared_project_resumes_and_terminal_replay_is_noop(self):
        self.assertEqual(self.drive("in_progress", "closed"), (["closed"], "closed"))
        self.assertEqual(self.drive("closed", "closed"), ([], "closed"))

    def test_wrong_stage_never_silently_passes_or_reopens(self):
        for initial, target in [("closed", "in_progress"), ("paused", "warranty"), ("draft", "unknown")]:
            with self.subTest(initial=initial, target=target), self.assertRaises(ValueError):
                self.drive(initial, target)

    def test_stage_target_is_independent_of_preparation_state(self):
        resolve = function("step_20_projects_demo.py", "declared_stage",
                           STAGE_PROJECTS=[("sample", "name", "closed", "archive")])
        self.assertEqual(resolve(SimpleNamespace(project_code="sample", lifecycle_state="in_progress")), "closed")
        self.assertEqual(resolve(SimpleNamespace(project_code="other", lifecycle_state="paused")), "paused")

    def test_registered_finalizer_follows_business_facts(self):
        tree = ast.parse((ROOT / "seed/registry.py").read_text())
        profiles = next(ast.literal_eval(n.value) for n in tree.body
                        if isinstance(n, ast.AnnAssign) and n.target.id == "_PROFILES")
        steps = profiles["demo_full"]
        self.assertLess(steps.index("z_demo_full_my_work"), steps.index("demo_80_finalize_stages"))
        self.assertLess(steps.index("demo_80_finalize_stages"), steps.index("demo_90_verify"))


class DemoSeedReproducibility(unittest.TestCase):
    """The demo tenant must reproduce its identity and demo-only payload."""

    PROFILE = "demo_full"
    DEMO_ENV = {
        "SC_ENVIRONMENT": "demo",
        "SC_ALLOW_DEMO_DATA": "1",
        "SC_DEMO_USER_PASSWORD": "123456",
    }

    def registry(self):
        import runpy
        return runpy.run_path(str(ROOT / "seed/registry.py"))

    class Env(dict):
        def __init__(self, values=None, company=None):
            super().__init__(values or {})
            self.company = company or SimpleNamespace(id=1)

        def ref(self, xmlid, raise_if_not_found=False):
            return self.company

    def guarded(self, dbname, **overrides):
        registry = self.registry()
        values = dict(self.DEMO_ENV)
        values.update(overrides)
        with patch.dict(os.environ, values, clear=False):
            return registry["_guard_demo_scope"](SimpleNamespace(cr=SimpleNamespace(dbname=dbname)))

    def test_seed_guard_rejects_non_demo_databases(self):
        for dbname in ("production", "sc_production", "sc_dev_sample", ""):
            with self.subTest(dbname=dbname):
                with self.assertRaisesRegex(RuntimeError, "authorized demo database"):
                    self.guarded(dbname)

    def test_seed_guard_rejects_non_demo_environment(self):
        with self.assertRaisesRegex(RuntimeError, "SC_ENVIRONMENT"):
            self.guarded("sc_demo", SC_ENVIRONMENT="production")
        with self.assertRaisesRegex(RuntimeError, "SC_ALLOW_DEMO_DATA"):
            self.guarded("sc_demo", SC_ALLOW_DEMO_DATA="0")

    def test_seed_guard_rejects_missing_demo_password(self):
        with self.assertRaisesRegex(RuntimeError, "SC_DEMO_USER_PASSWORD"):
            self.guarded("sc_demo", SC_DEMO_USER_PASSWORD="")

    def test_seed_guard_accepts_declared_demo_databases(self):
        for dbname in ("sc_demo", "sc_dev_demo", "sc_demo_rehearsal"):
            with self.subTest(dbname=dbname):
                self.guarded(dbname)

    def test_profile_starts_with_identity_and_ends_with_verify(self):
        registry = self.registry()
        steps = registry["_PROFILES"][self.PROFILE]
        self.assertEqual(steps[0], "demo_company_identity")
        self.assertEqual(steps[-1], "demo_90_verify")
        self.assertLess(steps.index("demo_85_passwords"), steps.index("demo_90_verify"))

    def test_replaying_the_profile_repeats_each_step_once_in_order(self):
        registry = self.registry()
        executed = []
        registry["_REGISTRY"].update({
            name: registry["SeedStep"](name, name, lambda env, name=name: executed.append(name))
            for name in registry["_PROFILES"][self.PROFILE]
        })
        env = SimpleNamespace(cr=SimpleNamespace(dbname="sc_demo"))
        with patch.dict(os.environ, self.DEMO_ENV, clear=False):
            first = registry["run_steps"](env, "profile:" + self.PROFILE)
            second = registry["run_steps"](env, "profile:" + self.PROFILE)
        self.assertEqual(first, registry["_PROFILES"][self.PROFILE])
        self.assertEqual(second, first)
        self.assertEqual(executed, first + second)

    def test_reseed_entries_restore_company_identity_before_loading(self):
        source = (ROOT / "tools/scenario_loader.py").read_text()
        tree = ast.parse(source)
        for name in ("load_base_seed", "load_scenario"):
            with self.subTest(function=name):
                node = next(n for n in tree.body
                            if isinstance(n, ast.FunctionDef) and n.name == name)
                body = ast.get_source_segment(source, node)
                self.assertIn("apply_demo_company_identity(env)", body)
                self.assertLess(body.index("apply_demo_company_identity(env)"),
                                body.index("convert_file") if "convert_file" in body else len(body))

    def test_only_the_identity_step_writes_the_company_name(self):
        for path in sorted((ROOT / "seed/steps").glob("*.py")):
            source = path.read_text()
            if path.name == "step_company_identity.py":
                continue
            self.assertNotIn('{"name": "四川智汇某某建设集团有限公司"}', source, path.name)
            self.assertNotIn('company.write({"name"', source, path.name)

    def test_existing_user_is_updated_instead_of_duplicated(self):
        class Users:
            def __init__(self, existing):
                self.existing = existing
                self.created = []
                self.updated = []

            def sudo(self):
                return self

            def search(self, domain, limit=None):
                return self.existing

            def create(self, values):
                self.created.append(values)
                return SimpleNamespace(id=99)

        user = SimpleNamespace(write=lambda values: updated.append(values))
        updated = []
        users = Users(user)
        env = self.Env({"res.users": users})
        ensure = function("step_10_users_demo.py", "_ensure_user",
                          _resolve_groups=lambda env, xmlids: [])
        ensure(env, "demo_full", "Demo", [], "123456", "zh_CN", "Asia/Shanghai")
        self.assertEqual(users.created, [])
        self.assertEqual(len(updated), 1)
        self.assertEqual(updated[0]["password"], "123456")
        self.assertEqual(updated[0]["login"], "demo_full")
        self.assertEqual(users.search([("login", "=", "demo_full")], limit=1), user)

    def test_missing_user_is_created_with_the_demo_password(self):
        class Users:
            def __init__(self):
                self.created = []

            def sudo(self):
                return self

            def search(self, domain, limit=None):
                return False

            def create(self, values):
                self.created.append(values)
                return SimpleNamespace(id=100)

        users = Users()
        env = self.Env({"res.users": users})
        ensure = function("step_10_users_demo.py", "_ensure_user",
                          _resolve_groups=lambda env, xmlids: [])
        ensure(env, "demo_full", "Demo", [], "123456", "zh_CN", "Asia/Shanghai")
        self.assertEqual(len(users.created), 1)
        self.assertEqual(users.created[0]["password"], "123456")

    def test_existing_project_is_updated_instead_of_duplicated(self):
        company = SimpleNamespace(id=1)
        writes = []
        project = SimpleNamespace(
            id=7, company_id=company, project_code="DEMO-PJ-INIT",
            display_name="Demo", write=lambda values: writes.append(values),
        )
        created = []

        class Projects:
            @staticmethod
            def search(domain, limit=None):
                return project if domain[0] == ("project_code", "=", "DEMO-PJ-INIT") else False

            @staticmethod
            def create(values):
                created.append(values)
                return project

        env = self.Env(company=company)
        ensure = function("step_20_projects_demo.py", "_ensure_project",
                          business_model=lambda env, model: Projects,
                          prepare_project=lambda env, record: record,
                          UserError=ValueError)
        ensure(env, "DEMO-PJ-INIT", {"name": "Demo", "lifecycle_state": "closed"})
        self.assertEqual(created, [])
        self.assertEqual(len(writes), 1)
        self.assertNotIn("lifecycle_state", writes[0])
        self.assertEqual(writes[0]["project_code"], "DEMO-PJ-INIT")

    def test_new_project_enters_through_draft_lifecycle(self):
        company = SimpleNamespace(id=1)
        created = []
        project = SimpleNamespace(id=8, company_id=company, project_code="DEMO-PJ-NEW",
                                  display_name="Demo", write=lambda values: None)

        class Projects:
            @staticmethod
            def search(domain, limit=None):
                return False

            @staticmethod
            def create(values):
                created.append(values)
                return project

        env = self.Env(company=company)
        ensure = function("step_20_projects_demo.py", "_ensure_project",
                          business_model=lambda env, model: Projects,
                          prepare_project=lambda env, record: record,
                          UserError=ValueError)
        ensure(env, "DEMO-PJ-NEW", {"name": "Demo"})
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0]["lifecycle_state"], "draft")


class RealisticCoreChainSeed(unittest.TestCase):
    """R1-02 项目—合同—结算/付款种子：自然中文、不写计算/只读字段、关联一致。"""

    def _records(self, relative, model=None):
        import xml.etree.ElementTree as ET
        path = ROOT / relative
        return [record for record in ET.parse(path).iter("record")
                if model is None or record.get("model") == model]

    def _field(self, record, name):
        field = record.find("field[@name='%s']" % name)
        return field

    def _date(self, record, name):
        field = self._field(record, name)
        self.assertIsNotNone(field, "missing field %s in %s" % (name, record.get("id")))
        return date.fromisoformat(field.text.strip())

    def test_partner_names_are_complete_fictional_without_placeholders(self):
        import xml.etree.ElementTree as ET
        bad_tokens = ("某", "XX", "xx", "示例", "测试", "Demo-", "DEMO-")
        for relative in ("data/base/10_partners.xml", "data/base/15_seed_partners.xml"):
            for record in ET.parse(ROOT / relative).iter("record"):
                if record.get("model") != "res.partner":
                    continue
                name = self._field(record, "name")
                self.assertIsNotNone(name, "partner missing name in %s" % relative)
                for token in bad_tokens:
                    self.assertNotIn(token, name.text or "", "%s contains placeholder %r" % (record.get("id"), token))

    def test_settlement_orders_do_not_write_computed_or_readonly_fields(self):
        for relative in (
            "data/scenario/s20_settlement_clearing/30_settlement.xml",
            "data/scenario/s30_settlement_workflow/10_settlement_seed.xml",
            "data/scenario/s73_risk_settlement_surface/10_risk_settlement_records.xml",
        ):
            for record in self._records(relative, model="sc.settlement.order"):
                self.assertIsNone(self._field(record, "amount_total"), "amount_total is computed")
                self.assertIsNone(self._field(record, "payment_request_ids"), "payment_request_ids is readonly")

    def test_settlement_lines_do_not_write_computed_amount(self):
        for relative in (
            "data/scenario/s20_settlement_clearing/20_clearing.xml",
            "data/scenario/s30_settlement_workflow/20_settlement_actions.xml",
            "data/scenario/s73_risk_settlement_surface/10_risk_settlement_records.xml",
        ):
            for record in self._records(relative, model="sc.settlement.order.line"):
                self.assertIsNone(self._field(record, "amount"), "line amount is computed from qty x price_unit")

    def test_scenario_seed_never_creates_readonly_legacy_settlement(self):
        legacy_models = {"project.settlement", "project.settlement.line"}
        for path in (ROOT / "data/scenario").rglob("*.xml"):
            for record in self._records(path):
                self.assertNotIn(
                    record.get("model"),
                    legacy_models,
                    "scenario seed must use sc.settlement.order, not %s: %s"
                    % (record.get("model"), record.get("id")),
                )

    def test_settlement_draft_amounts_use_business_seats_before_separate_submission(self):
        from unittest.mock import Mock

        order, line = Mock(), Mock()
        order.search.return_value = line.search.return_value = False
        draft = order.create.return_value
        draft.state = "draft"
        models = {"sc.settlement.order": order, "sc.settlement.order.line": line}
        env = Mock()
        env.__getitem__ = Mock(side_effect=models.__getitem__)
        filename = "step_40_contracts_demo.py"
        ensure = function(
            filename, "_ensure_settlement",
            business_model=lambda current, model: current[model],
            _demo_action_record=lambda *args: self.fail("Draft pricing must use declared business seats"),
            _DEMO_DOCUMENT_SUBMITTER="project_member",
            fields=SimpleNamespace(Date=SimpleNamespace(context_today=lambda user: date(2026, 1, 1))),
        )
        result = ensure(env, SimpleNamespace(id=1), Mock(type="in"))
        self.assertIs(result, draft)
        self.assertEqual(line.create.call_count, 2)
        total = sum(call.args[0]["price_unit"] for call in line.create.call_args_list)
        draft.write.assert_called_once_with({
            "settlement_amount": total, "submitted_amount": total, "approved_amount": total,
        })
        advance = Mock()
        function(filename, "_approve_settlement", advance_settlement=advance,
                 _DEMO_DOCUMENT_SUBMITTER="project_member")(env, draft)
        advance.assert_called_once_with(draft, complete=False, submitter_xmlid="project_member")

    def test_terminal_stage_projects_complete_their_settlement(self):
        source = (
            ROOT / "seed/steps/step_40_contracts_demo.py"
        ).read_text(encoding="utf-8")
        self.assertIn(
            'complete=declared_stage(project) in ("warranty", "closed")',
            source,
        )

    def test_settlement_amount_matches_line_quantity_times_price(self):
        settlement_amount = float(
            next(r for r in self._records("data/scenario/s20_settlement_clearing/30_settlement.xml")
                 if r.get("id") == "sc_demo_settlement_020_001")
            .find("field[@name='settlement_amount']").text)
        lines = self._records("data/scenario/s20_settlement_clearing/20_clearing.xml")
        total = sum(
            float(line.find("field[@name='qty']").text) * float(line.find("field[@name='price_unit']").text)
            for line in lines)
        self.assertEqual(total, settlement_amount)

    def test_s20_payment_links_to_settlement_and_contract(self):
        payment = next(r for r in self._records("data/scenario/s20_settlement_clearing/10_payments.xml")
                       if r.get("id") == "sc_demo_payment_020_001")
        self.assertEqual(self._field(payment, "settlement_id").get("ref"),
                         "smart_construction_demo.sc_demo_settlement_020_001")
        self.assertEqual(self._field(payment, "contract_id").get("ref"),
                         "smart_construction_demo.sc_demo_contract_out_010")

    def test_s20_scenario_loads_settlement_before_payment(self):
        tree = ast.parse((ROOT / "tools/scenario_loader.py").read_text())
        node = next(n for n in tree.body if isinstance(n, ast.AnnAssign)
                    and getattr(n.target, "id", None) == "SCENARIOS")
        files = ast.literal_eval(node.value)["s20_settlement_clearing"]["files"]
        self.assertLess(files.index("data/scenario/s20_settlement_clearing/30_settlement.xml"),
                        files.index("data/scenario/s20_settlement_clearing/10_payments.xml"))

    def test_core_chain_contract_lines_are_self_consistent(self):
        lines = self._records("data/scenario/s10_contract_payment/10_contracts.xml",
                              model="construction.contract.line")
        self.assertGreaterEqual(len(lines), 2)
        for line in lines:
            self.assertTrue(line.find("field[@name='qty_contract']").text)
            self.assertTrue(line.find("field[@name='price_contract']").text)
            self.assertIsNone(self._field(line, "amount_contract"))

    def test_core_chain_contract_declares_responsible_schedule_and_currency(self):
        contract = next(
            r for r in self._records("data/scenario/s10_contract_payment/10_contracts.xml",
                                     model="construction.contract")
            if r.get("id") == "sc_demo_contract_out_010"
        )
        self.assertEqual(
            self._field(contract, "handler_id").get("ref"),
            "smart_construction_demo.user_sc_contract_01",
        )
        self.assertEqual(self._field(contract, "currency_id").get("ref"), "base.CNY")
        date_contract = self._date(contract, "date_contract")
        date_start = self._date(contract, "date_start")
        date_end = self._date(contract, "date_end")
        self.assertLessEqual(date_contract, date_start)
        self.assertLessEqual(date_start, date_end)
        self.assertTrue(self._field(contract, "note").text)
        self.assertIsNone(self._field(contract, "tax_id"), "tax resolved by default mechanism")

    def test_core_chain_settlements_declare_period_and_entry_user(self):
        contract = next(
            r for r in self._records("data/scenario/s10_contract_payment/10_contracts.xml",
                                     model="construction.contract")
            if r.get("id") == "sc_demo_contract_out_010"
        )
        date_start = self._date(contract, "date_start")
        for xmlid in ("sc_demo_settlement_020_001", "sc_demo_settlement_030_001"):
            settlement = next(
                r for r in self._records("data/scenario/s20_settlement_clearing/30_settlement.xml")
                + self._records("data/scenario/s30_settlement_workflow/10_settlement_seed.xml")
                if r.get("id") == xmlid
            )
            period_start = self._date(settlement, "settlement_period_start")
            period_end = self._date(settlement, "settlement_period_end")
            self.assertLessEqual(period_start, period_end)
            self.assertGreaterEqual(period_start, date_start)
            self.assertEqual(
                self._field(settlement, "entry_user_id").get("ref"),
                "smart_construction_demo.user_sc_settlement_user_cap",
            )

    def test_core_chain_dates_are_cross_record_consistent(self):
        contract = next(
            r for r in self._records("data/scenario/s10_contract_payment/10_contracts.xml",
                                     model="construction.contract")
            if r.get("id") == "sc_demo_contract_out_010"
        )
        date_contract = self._date(contract, "date_contract")
        date_start = self._date(contract, "date_start")
        date_end = self._date(contract, "date_end")
        self.assertLessEqual(date_contract, date_start)
        self.assertLessEqual(date_start, date_end)

        pay_req_010 = next(
            r for r in self._records("data/scenario/s10_contract_payment/20_payment_requests.xml")
            if r.get("id") == "sc_demo_pay_req_010_001"
        )
        self.assertGreaterEqual(self._date(pay_req_010, "date_request"), date_start)

        settlement_020 = next(
            r for r in self._records("data/scenario/s20_settlement_clearing/30_settlement.xml")
            if r.get("id") == "sc_demo_settlement_020_001"
        )
        s20_start = self._date(settlement_020, "settlement_period_start")
        s20_end = self._date(settlement_020, "settlement_period_end")
        s20_settled = self._date(settlement_020, "date_settlement")
        s20_doc = self._date(settlement_020, "document_date")
        self.assertGreaterEqual(s20_start, date_start)
        self.assertLessEqual(s20_start, s20_end)
        self.assertGreaterEqual(s20_settled, s20_end)
        self.assertGreaterEqual(s20_doc, s20_end)

        payment_020 = next(
            r for r in self._records("data/scenario/s20_settlement_clearing/10_payments.xml")
            if r.get("id") == "sc_demo_payment_020_001"
        )
        self.assertGreaterEqual(self._date(payment_020, "date_request"), s20_settled)

        settlement_030 = next(
            r for r in self._records("data/scenario/s30_settlement_workflow/10_settlement_seed.xml")
            if r.get("id") == "sc_demo_settlement_030_001"
        )
        s30_start = self._date(settlement_030, "settlement_period_start")
        s30_end = self._date(settlement_030, "settlement_period_end")
        s30_settled = self._date(settlement_030, "date_settlement")
        self.assertGreaterEqual(s30_start, s20_end)
        self.assertLessEqual(s30_start, s30_end)
        self.assertGreaterEqual(s30_settled, s30_end)

        pay_req_030 = next(
            r for r in self._records("data/scenario/s30_settlement_workflow/30_assert_state.xml")
            if r.get("id") == "sc_demo_pay_req_030_001"
        )
        self.assertGreaterEqual(self._date(pay_req_030, "date_request"), s30_settled)


if __name__ == "__main__":
    unittest.main()
