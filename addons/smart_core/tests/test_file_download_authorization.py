"""Actor authorization must precede privileged derived-attachment writes."""
import base64
from unittest.mock import patch

from odoo.tests import TransactionCase, tagged

from odoo.addons.smart_core.handlers.file_download import FileDownloadHandler


@tagged("post_install", "-at_install")
class TestFileDownloadAuthorization(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.actor = cls.env["res.users"].create({
            "name": "Download authority actor",
            "login": "test_download_authority_actor",
            "company_id": cls.env.company.id,
            "company_ids": [(6, 0, cls.env.company.ids)],
            "groups_id": [(6, 0, [cls.env.ref("base.group_user").id])],
        })
        cls.subject = cls.env["res.partner"].create({
            "name": "Download authority subject", "company_id": cls.env.company.id,
        })
        cls.window = cls.env["ir.actions.act_window"].create({
            "name": "Download partners", "res_model": "res.partner", "view_mode": "tree,form",
        })
        cls.menu = cls.env["ir.ui.menu"].create({
            "name": "Download partners", "action": f"ir.actions.act_window,{cls.window.id}",
        })
        cls.report_template = cls.env["ir.ui.view"].create({
            "name": "File download authorized report",
            "type": "qweb",
            "key": "smart_core.file_download_authorized_report",
            "arch": (
                '<t t-name="smart_core.file_download_authorized_report">'
                '<t t-foreach="docs" t-as="o"><span t-out="o.name"/><span t-out="o.env.uid"/></t>'
                "</t>"
            ),
        })
        cls.report_action = cls.env["ir.actions.report"].create({
            "name": "Authorized partner report",
            "model": "res.partner",
            "report_type": "qweb-html",
            "report_name": "smart_core.file_download_authorized_report",
            "binding_model_id": cls.env["ir.model"]._get_id("res.partner"),
            "binding_view_types": "form",
        })

    def _download(self):
        url = "legacy-file://authority-test-%s.pdf" % self.subject.id
        payload = {"intent": "file.download", "params": {
            "model": "res.partner", "res_id": self.subject.id, "url": url,
        }}
        handler = FileDownloadHandler(self.env(user=self.actor.id), payload=payload)
        # File bytes and external legacy storage are unrelated to actor admission.
        with patch.object(FileDownloadHandler, "_read_legacy_file", return_value={}):
            result = handler.run(payload=payload)
        attachments = self.env["ir.attachment"].sudo().search([("url", "=", url)])
        return result, attachments

    def _download_report(self, report, *, entry_changes=None, **overrides):
        params = {
            "report_action_id": report.id,
            "scene_key": "entry.test.partners",
            "action_id": self.window.id,
            "menu_id": self.menu.id,
            "model": "res.partner",
            "res_id": self.subject.id,
            "view_type": "form",
        }
        params.update(overrides)
        payload = {"intent": "file.download", "params": params}
        handler = FileDownloadHandler(self.env(user=self.actor.id), payload=payload)
        entry = {
            "scene_key": "entry.test.partners", "action_model": self.window._name,
            "model": self.window.res_model, "action_id": self.window.id, "menu_id": self.menu.id,
            "view_modes": self.window.view_mode.split(","), "allowed_operation": "read",
            "domain": self.window.domain, "context": self.window.context,
            **(entry_changes or {}),
        }
        authority = {"principal_scope": {"company_id": self.actor.company_id.id}, "primary_actions": [entry]}
        with patch.object(type(self.env["sc.product.policy"]), "published_route_authority", return_value=authority):
            return handler.run(payload=payload)

    def test_scene_contract_print_action_round_trip(self):
        from types import SimpleNamespace
        from odoo.addons.smart_core.delivery.runtime_route_authority import index_published_scene_targets
        from odoo.addons.smart_core.delivery.scene_shell_compiler import native_delegate_scene_key
        from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
        from odoo.addons.smart_core.core.contract_lifecycle import verify_unified_page_contract_integrity
        from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES

        scene_key = native_delegate_scene_key(menu_id=self.menu.id, action_id=self.window.id)
        entry = {
            "scene_key": scene_key, "action_model": self.window._name, "model": self.window.res_model,
            "action_id": self.window.id, "menu_id": self.menu.id, "allowed_operation": "read",
            "view_modes": self.window.view_mode.split(","), "domain": self.window.domain,
        }
        facts = {"principal_scope": {"company_id": self.actor.company_id.id}, "primary_actions": [entry]}
        actor = self.env(user=self.actor.id)
        self.report_action.binding_view_types = "list,form"
        with patch.object(type(self.env["sc.product.policy"]), "_published_route_snapshot",
                          return_value=(facts, index_published_scene_targets(facts))):
            issued = {}
            for view, template_available in (("tree", True), ("form", True), ("tree", False), ("form", False)):
                if not template_available:
                    self.report_template.active = False
                params = {
                    "source_type": "scene_contract", "scene_key": scene_key, "view_type": view,
                    "client_type": "web_pc", "accepted_contract_versions": ["2.7.x"],
                    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
                }
                if view == "form":
                    params["record_id"] = self.subject.id
                handler = UiContractV2Handler(actor, su_env=self.env["ir.model"].sudo().env,
                                              request=SimpleNamespace(httprequest=SimpleNamespace(headers={})))
                response = handler.handle({"intent": "ui.contract.v2", "params": params}).to_legacy_dict()
                self.assertTrue(response.get("ok"), response.get("error"))
                contract = response["data"]
                self.assertEqual(verify_unified_page_contract_integrity(contract), (True, "ok"))
                rules = [r for r in contract["actionContract"]["actionRuleList"]
                         if r.get("target", {}).get("report_action_id") == self.report_action.id]
                local = [r for r in contract["actionContract"]["actionRuleList"] if r["intent"] == "window.print"]
                self.assertEqual(len(local), int(view == "form"))
                if local:
                    self.assertEqual(local[0]["dispatchMode"], "local")
                    self.assertEqual(local[0]["target"], {})
                if not template_available:
                    self.assertFalse(rules)
                    payload = issued[view]
                    with patch.object(type(self.report_action), "_render_qweb_html") as render:
                        denied = FileDownloadHandler(actor, payload=payload).run(payload=payload)
                        self.assertEqual(denied["code"], 403, denied)
                        render.assert_not_called()
                    continue
                self.assertEqual(len(rules), 1, contract["sceneEnvelope"])
                rule = rules[0]
                self.assertEqual(rule["intent"], "file.download")
                self.assertEqual(rule["selection"], "none" if view == "form" else "multi")
                self.assertEqual(rule["target"], {"report_action_id": self.report_action.id})
                target = contract["sceneEnvelope"]["nativeTarget"]
                payload = {"params": {
                    **rule["target"], "model": target["model"], "scene_key": scene_key,
                    "action_id": target["actionId"], "menu_id": target["menuId"], "view_type": view,
                    "res_ids": [self.subject.id],
                }}
                issued[view] = payload
                result = FileDownloadHandler(actor, payload=payload).run(payload=payload)
                self.assertTrue(result["ok"], result)
                self.assertIn(self.subject.name, base64.b64decode(result["data"]["datas"]).decode())

            self.report_template.active = True
            for view, payload in issued.items():
                with self.subTest(restored=view):
                    restored = FileDownloadHandler(actor, payload=payload).run(payload=payload)
                    self.assertTrue(restored["ok"], restored)
                    self.assertIn(self.subject.name, base64.b64decode(restored["data"]["datas"]).decode())

    def test_missing_and_non_qweb_templates_fail_before_render(self):
        for name in ("smart_core.missing_print_template", "base.view_partner_form"):
            with self.subTest(name=name), patch.object(type(self.report_action), "_render_qweb_html") as render:
                self.report_action.report_name = name
                result = self._download_report(self.report_action)
                self.assertEqual(result["code"], 403, result)
                render.assert_not_called()

    def test_native_pdf_requires_real_rendered_document(self):
        self.report_action.report_type = "qweb-pdf"
        self.report_template.arch = (
            '<t t-name="smart_core.file_download_authorized_report">'
            '<html><body><main><div class="page" t-foreach="docs" t-as="o">'
            '<span t-out="o.name"/></div></main></body></html></t>'
        )
        # The native test runner normally substitutes HTML for PDF. Only the
        # trusted window context may opt into real wkhtmltopdf rendering.
        fallback = self._download_report(self.report_action, context={"force_report_rendering": True})
        self.assertEqual(fallback["code"], 500, fallback)
        self.assertNotIn("data", fallback)
        self.window.context = "{'force_report_rendering': True}"
        result = self._download_report(self.report_action)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["data"]["mimetype"], "application/pdf")
        pdf = base64.b64decode(result["data"]["datas"])
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertTrue(pdf.rstrip().endswith(b"%%EOF"))

    def test_authorized_native_report_renders_under_current_actor(self):
        result = self._download_report(self.report_action)

        self.assertTrue(result["ok"], result)
        data = result["data"]
        self.assertEqual(data["type"], "report")
        self.assertEqual(data["mimetype"], "text/html")
        self.assertEqual(data["report_action_id"], self.report_action.id)
        self.assertEqual(data["report_type"], "qweb-html")
        self.assertEqual(data["res_ids"], [self.subject.id])
        html = base64.b64decode(data["datas"]).decode("utf-8")
        self.assertIn(self.subject.name, html)
        self.assertIn(f"<span>{self.actor.id}</span>", html)
        self.assertEqual(
            result["meta"]["source_authority"]["kind"],
            "odoo_native_report_execution",
        )

    def test_native_report_rejects_unbound_view_and_report_group(self):
        wrong_view = self._download_report(self.report_action, view_type="list")
        self.assertFalse(wrong_view["ok"])
        self.assertEqual(wrong_view["code"], 403)

        restricted_group = self.env["res.groups"].create({
            "name": "Restricted report group",
        })
        restricted = self.report_action.copy({
            "groups_id": [(6, 0, [restricted_group.id])],
        })
        group_denied = self._download_report(restricted)
        self.assertFalse(group_denied["ok"])
        self.assertEqual(group_denied["code"], 403)

    def test_native_report_rejects_unpublished_or_mismatched_origin(self):
        for changes in (
            {"current_project_id": 42},
            {"scene_key": ""}, {"scene_key": "entry.other"}, {"action_id": self.window.id + 1},
            {"menu_id": self.menu.id + 1}, {"company_id": self.actor.company_id.id + 1},
            {"entry_changes": {"allowed": False}}, {"entry_changes": {"view_modes": ["tree"]}},
            {"entry_changes": {"context_requirements": ["project_id"]}},
        ):
            with self.subTest(changes=changes), patch.object(type(self.report_action), "_render_qweb_html") as render:
                result = self._download_report(self.report_action, **changes)
                self.assertEqual(result["code"], 403, result)
                render.assert_not_called()

    def test_native_report_enforces_action_domain_on_entire_batch(self):
        second = self.subject.copy({"name": "Second partner"})
        report = self.report_action.copy({"binding_view_types": "list", "multi": True})
        params = {"view_type": "tree", "res_id": None, "res_ids": [self.subject.id, second.id]}
        allowed = self._download_report(report, **params)
        self.assertTrue(allowed["ok"], allowed)
        self.assertIn(second.name, base64.b64decode(allowed["data"]["datas"]).decode())
        self.window.domain = repr([("id", "!=", second.id)])
        with patch.object(type(report), "_render_qweb_html") as render:
            denied = self._download_report(report, domain=[], **params)
            self.assertEqual(denied["code"], 403, denied)
            render.assert_not_called()

    def test_native_report_missing_from_effective_toolbar_is_denied(self):
        model = type(self.subject)
        original = model.get_views

        def without_print(records, *args, **kwargs):
            result = original(records, *args, **kwargs)
            result["views"]["form"]["toolbar"] = {"print": []}
            return result

        with patch.object(model, "get_views", without_print), patch.object(
            type(self.report_action), "_render_qweb_html"
        ) as render:
            result = self._download_report(self.report_action)
            self.assertEqual(result["code"], 403, result)
            render.assert_not_called()

    def test_native_report_rejects_reused_output(self):
        self.report_action.attachment_use = True
        result = self._download_report(self.report_action)
        self.assertEqual(result["code"], 403, result)

    def test_native_report_restricted_field_cannot_reach_output(self):
        self.subject.comment = "private report text"
        self.report_template.arch = (
            '<t t-name="smart_core.file_download_authorized_report">'
            '<span t-foreach="docs" t-as="o" t-out="o.comment"/></t>'
        )
        self.subject.invalidate_recordset(["comment"])
        with patch.object(self.subject._fields["comment"], "groups", "base.group_system"):
            result = self._download_report(self.report_action)
        self.assertEqual(result["code"], 403, result)
        self.assertNotIn("data", result)
        self.assertNotIn("private report text", str(result))

    def test_native_report_requires_print_binding(self):
        for values in ({"binding_model_id": False}, {"binding_type": "action"}):
            with self.subTest(values=values):
                report = self.report_action.copy(values)
                result = self._download_report(report)
                self.assertEqual(result["code"], 403, result)

    def test_native_report_denies_mixed_company_batch_before_render(self):
        other = self.env["res.company"].create({"name": "Other report company"})
        foreign = self.env["res.partner"].create({
            "name": "Outside actor company", "company_id": other.id,
        })
        report = self.report_action.copy({"binding_view_types": "list", "multi": True})
        with patch.object(type(report), "_render_qweb_html") as render:
            result = self._download_report(
                report, view_type="list", res_id=None, res_ids=[self.subject.id, foreign.id],
            )
            self.assertEqual(result["code"], 403, result)
            render.assert_not_called()

    def test_native_report_rejects_model_mismatch(self):
        result = self._download_report(
            self.report_action,
            model="res.company",
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["message"], "报表与业务模型不匹配")

    def test_native_report_checks_record_rule_before_rendering(self):
        self.env["ir.rule"].create({
            "name": "Deny native report subject",
            "model_id": self.env["ir.model"]._get_id("res.partner"),
            "domain_force": "[('id', '!=', %s)]" % self.subject.id,
            "perm_read": True,
        })
        result = self._download_report(self.report_action)
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)

    def test_record_rule_denial_creates_no_attachment(self):
        self.env["ir.rule"].create({
            "name": "Deny the download test subject",
            "model_id": self.env["ir.model"]._get_id("res.partner"),
            "domain_force": "[('id', '!=', %s)]" % self.subject.id,
            "perm_read": True,
        })
        result, attachments = self._download()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertFalse(attachments, "denial must precede sudo create, without an HTTP rollback")

    def test_native_acl_denial_creates_no_attachment(self):
        self.env["ir.model.access"].search([
            ("model_id.model", "=", "res.partner"), ("perm_read", "=", True),
        ]).write({"perm_read": False})
        result, attachments = self._download()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertFalse(attachments)

    def test_allowed_actor_materializes_attachment_for_authorized_subject(self):
        result, attachments = self._download()
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(attachments), 1)
        self.assertEqual(attachments.res_model, "res.partner")
        self.assertEqual(attachments.res_id, self.subject.id)
        self.assertEqual(result["data"]["id"], attachments.id)
