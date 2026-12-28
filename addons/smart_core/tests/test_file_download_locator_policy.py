# -*- coding: utf-8 -*-
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock


class _BaseIntentHandler:
    def __init__(self, env=None, params=None, context=None):
        self.env = env or {}
        self.params = params or {}
        self.context = context or {}


class _Env(dict):
    def __init__(self):
        super().__init__()
        self.attachment_lookup_count = 0

    def __getitem__(self, key):
        if key == "ir.attachment":
            self.attachment_lookup_count += 1
        return super().__getitem__(key)


def _load_handler():
    root = Path(__file__).resolve().parents[1]
    odoo_mod = types.ModuleType("odoo")
    exc_mod = types.ModuleType("odoo.exceptions")
    exc_mod.AccessError = type("AccessError", (Exception,), {})
    odoo_mod.exceptions = exc_mod

    addons_mod = types.ModuleType("odoo.addons")
    smart_core_mod = types.ModuleType("odoo.addons.smart_core")
    handlers_mod = types.ModuleType("odoo.addons.smart_core.handlers")
    core_mod = types.ModuleType("odoo.addons.smart_core.core")
    utils_mod = types.ModuleType("odoo.addons.smart_core.utils")
    smart_core_mod.__path__ = [str(root)]
    handlers_mod.__path__ = [str(root / "handlers")]
    core_mod.__path__ = [str(root / "core")]
    utils_mod.__path__ = [str(root / "utils")]

    base_mod = types.ModuleType("odoo.addons.smart_core.core.base_handler")
    base_mod.BaseIntentHandler = _BaseIntentHandler
    project_mod = types.ModuleType("odoo.addons.smart_core.core.project_context")
    project_mod.record_scope_denied_response = lambda meta, message="": {"ok": False, "meta": meta, "message": message}
    project_mod.project_scope_denied_response = lambda meta: {"ok": False, "meta": meta}
    project_mod.record_in_business_scope = lambda model, record_id, params=None, context=None: (True, {"applied": False})
    project_mod.record_in_project_scope = lambda model, record_id, project_id: (True, {"applied": False})
    project_mod.selected_record_context_id_from_context = lambda params, context: None
    project_mod.selected_project_id_from_context = lambda params, context: None
    hooks_mod = types.ModuleType("odoo.addons.smart_core.utils.extension_hooks")
    hooks_mod.call_extension_hook_first = lambda *args, **kwargs: None

    sys.modules.update(
        {
            "odoo": odoo_mod,
            "odoo.exceptions": exc_mod,
            "odoo.addons": addons_mod,
            "odoo.addons.smart_core": smart_core_mod,
            "odoo.addons.smart_core.handlers": handlers_mod,
            "odoo.addons.smart_core.core": core_mod,
            "odoo.addons.smart_core.utils": utils_mod,
            "odoo.addons.smart_core.core.base_handler": base_mod,
            "odoo.addons.smart_core.core.project_context": project_mod,
            "odoo.addons.smart_core.utils.extension_hooks": hooks_mod,
        }
    )

    module_name = "odoo.addons.smart_core.handlers.file_download"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "handlers" / "file_download.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class TestFileDownloadLocatorPolicy(unittest.TestCase):
    def test_native_report_rechecks_template_before_render(self):
        module = _load_handler()
        reports, actions, views = Mock(), Mock(), Mock()
        report = types.SimpleNamespace(
            id=7, model="res.partner", binding_model_id=types.SimpleNamespace(model="res.partner"),
            binding_type="report", binding_view_types="form", multi=False, attachment_use=False,
            report_type="qweb-pdf", report_name="example.document",
        )
        reports.sudo.return_value.browse.return_value.exists.return_value = report
        actions.get_bindings.return_value = {"report": [{"id": report.id}]}
        handler = module.FileDownloadHandler(env={
            "ir.actions.report": reports, "ir.actions.actions": actions,
            "ir.ui.view": views, report.model: Mock(),
        })
        handler._report_scene_context = Mock(return_value=({}, [{"id": report.id}]))
        handler._authorize_subject = Mock(return_value=(None, {}))
        lookup = views.sudo.return_value._get
        for template in (types.SimpleNamespace(type="qweb", active=False),
                         types.SimpleNamespace(type="form", active=True), None):
            with self.subTest(template=template):
                lookup.return_value.exists.return_value = template
                result = handler._handle_native_report({
                    "report_action_id": report.id, "model": report.model, "view_type": "form", "res_ids": [1],
                })
                reports.with_context.return_value._render_qweb_pdf.assert_not_called()
                self.assertEqual(result["code"], 403)
                lookup.assert_called_with(report.report_name)

    def test_native_report_request_uses_controlled_subject_mutation_policy(self):
        module = _load_handler()
        policy = module.FileDownloadHandler.execution_policy_for({
            "params": {
                "report_action_id": 7,
                "model": "payment.request",
                "res_id": 8,
                "view_type": "form",
            },
        })
        self.assertEqual(policy, "read_subject_mutation")

    def test_attachment_and_report_locators_cannot_be_mixed(self):
        module = _load_handler()
        env = _Env()
        handler = module.FileDownloadHandler(
            env=env,
            params={"report_action_id": 7, "id": 19},
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "附件与报表下载参数不能混用")
        self.assertEqual(env.attachment_lookup_count, 0)

    def test_native_report_source_authority_is_report_specific(self):
        module = _load_handler()
        source = module.native_report_source_authority_contract()
        self.assertEqual(source["kind"], "odoo_native_report_execution")
        self.assertIn("ir.actions.report", source["authorities"])
        self.assertIn("odoo.qweb", source["authorities"])
        self.assertTrue(source["no_business_fact_authority"])

    def test_denied_subject_never_reaches_privileged_attachment_locator(self):
        for denial in ("acl", "rule", "scope", "missing"):
            for url in ("", "legacy-file://private.pdf"):
                with self.subTest(denial=denial, url=url):
                    module = _load_handler()
                    class Subject:
                        id = 7
                        def check_access_rights(self, mode):
                            if denial == "acl":
                                raise module.AccessError("denied")
                        def browse(self, record_id):
                            return self
                        def exists(self):
                            return None if denial == "missing" else self
                        def check_access_rule(self, mode):
                            if denial == "rule":
                                raise module.AccessError("denied")
                    module.record_in_business_scope = lambda *a: (denial != "scope", {"scope": denial})
                    env = _Env()
                    env["res.partner"] = Subject()
                    handler = module.FileDownloadHandler(env=env, params={"model": "res.partner", "res_id": 7, "url": url})
                    result = handler.handle()
                    self.assertFalse(result["ok"])
                    self.assertEqual(env.attachment_lookup_count, 0)

    def test_allowed_subject_is_checked_before_derived_attachment_creation(self):
        module = _load_handler()
        events = []
        class Subject:
            id = 7
            def check_access_rights(self, mode):
                events.append("acl:" + mode)
            def browse(self, record_id):
                return self
            def exists(self):
                return self
            def check_access_rule(self, mode):
                events.append("rule:" + mode)
        class Attachments:
            def sudo(self):
                return self
            def search(self, *args, **kwargs):
                return None
            def create(self, values):
                self_outer.assertIn("acl:read", events)
                self_outer.assertIn("rule:read", events)
                events.append("create")
                return types.SimpleNamespace(id=19, datas="", **values)
        self_outer = self
        env = _Env()
        env["res.partner"] = Subject()
        env["ir.attachment"] = Attachments()
        handler = module.FileDownloadHandler(env=env, params={"model": "res.partner", "res_id": 7, "url": "legacy-file://allowed.pdf"})
        handler._read_legacy_file = lambda attachment: {}
        result = handler.handle()
        self.assertTrue(result["ok"])
        self.assertEqual(events.count("create"), 1)
        self.assertEqual(result["data"]["res_id"], 7)

    def test_download_auth_subject_uses_only_valid_positive_override(self):
        module = _load_handler()
        attachment = types.SimpleNamespace(res_model="ir.attachment", res_id=9)
        old_hook = module.call_extension_hook_first
        try:
            module.call_extension_hook_first = lambda *args, **kwargs: {
                "model": "payment.request", "res_id": "17",
            }
            self.assertEqual(
                module.resolve_file_download_auth_subject(_Env(), attachment),
                ("payment.request", 17),
            )
            module.call_extension_hook_first = lambda *args, **kwargs: {
                "model": "payment.request", "res_id": 0,
            }
            self.assertEqual(
                module.resolve_file_download_auth_subject(_Env(), attachment),
                ("ir.attachment", 9),
            )
        finally:
            module.call_extension_hook_first = old_hook

    def test_extension_allowed_models_are_union_with_base_policy(self):
        module = _load_handler()
        old_hook = module.call_extension_hook_first
        module.call_extension_hook_first = lambda *args, **kwargs: ["payment.request"]
        try:
            handler = module.FileDownloadHandler(env=_Env())

            self.assertIn("res.partner", handler._allowed_models())
            self.assertIn("payment.request", handler._allowed_models())
        finally:
            module.call_extension_hook_first = old_hook

    def test_fallback_locator_rejects_disallowed_model_before_attachment_lookup(self):
        module = _load_handler()
        env = _Env()
        handler = module.FileDownloadHandler(
            env=env,
            params={"model": "project.task", "res_id": 7, "name": "secret.pdf"},
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(env.attachment_lookup_count, 0)

    def test_non_positive_attachment_id_returns_bad_request(self):
        module = _load_handler()
        handler = module.FileDownloadHandler(env=_Env(), params={"id": 0})

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "id 无效")

    def test_fallback_locator_rejects_non_positive_res_id(self):
        module = _load_handler()
        env = _Env()
        env["res.partner"] = object()
        handler = module.FileDownloadHandler(env=env, params={"model": "res.partner", "res_id": 0})

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "res_id 无效")

    def test_resolves_legacy_uploadfile_path_from_configured_root(self):
        module = _load_handler()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "UploadFile" / "OldSystem" / "File_New" / "a.pdf"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"x")
            old_value = os.environ.get("SC_LEGACY_FILE_ROOTS")
            os.environ["SC_LEGACY_FILE_ROOTS"] = tmpdir
            try:
                self.assertEqual(
                    module._resolve_legacy_file_path("UploadFile/OldSystem/File_New/a.pdf"),
                    target.resolve(),
                )
            finally:
                if old_value is None:
                    os.environ.pop("SC_LEGACY_FILE_ROOTS", None)
                else:
                    os.environ["SC_LEGACY_FILE_ROOTS"] = old_value

    def test_splits_legacy_file_id_links_from_display_text(self):
        module = _load_handler()

        refs = module._split_legacy_refs("历史附件 | legacy-file-id://abc123 other; legacy-file://ignored/path")

        self.assertIn("abc123", refs)
        self.assertIn("other", refs)
        self.assertNotIn("legacy-file://ignored/path", refs)

    def test_extracts_inline_legacy_attachment_ref_from_raw_payload(self):
        module = _load_handler()

        refs = module._legacy_inline_attachment_refs(
            '{"f_FDWB":"228e3e4f51e8713919fecb4f08b4a485","f_FDWB_FJ":"附件(1)","other_FJ":"not-an-attachment"}'
        )

        self.assertEqual(refs, ["228e3e4f51e8713919fecb4f08b4a485"])

    def test_uses_legacy_carrier_fields_as_attachment_refs(self):
        module = _load_handler()

        class _Record:
            _fields = {
                "legacy_pid": object(),
                "legacy_contract_id": object(),
                "contract_no": object(),
                "document_no": object(),
                "raw_payload": object(),
            }
            legacy_pid = "17799398042030000"
            legacy_contract_id = "7508903432694e2897fe74484e2236e6"
            contract_no = "GYSHT-20210926-003"
            document_no = "202109170844-1"
            raw_payload = ""

        handler = module.FileDownloadHandler(env=_Env())

        refs = handler._legacy_attachment_refs(_Record())

        self.assertIn("17799398042030000", refs.secondary)
        self.assertIn("7508903432694e2897fe74484e2236e6", refs.secondary)
        self.assertIn("GYSHT-20210926-003", refs.secondary)
        self.assertIn("202109170844-1", refs.secondary)

    def test_uses_attachment_ref_as_primary_legacy_ref(self):
        module = _load_handler()

        class _Record:
            _fields = {
                "attachment_ref": object(),
                "legacy_record_id": object(),
                "raw_payload": object(),
            }
            attachment_ref = "9612cd3fe152f68af8e08aa486c82128"
            legacy_record_id = "2"
            raw_payload = ""

        handler = module.FileDownloadHandler(env=_Env())

        refs = handler._legacy_attachment_refs(_Record())

        self.assertEqual(refs.primary, ["9612cd3fe152f68af8e08aa486c82128"])
        self.assertEqual(refs.secondary, ["2"])

    def test_uses_construction_diary_line_attachment_ref_as_primary_legacy_ref(self):
        module = _load_handler()

        class _Record:
            _fields = {
                "legacy_attachment_ref": object(),
                "legacy_line_attachment_ref": object(),
                "raw_payload": object(),
            }
            legacy_attachment_ref = "header-ref"
            legacy_line_attachment_ref = "line-ref"
            raw_payload = ""

        handler = module.FileDownloadHandler(env=_Env())

        refs = handler._legacy_attachment_refs(_Record())

        self.assertEqual(refs.primary, ["header-ref", "line-ref"])

    def test_legacy_file_id_reports_online_file_missing_when_index_and_old_service_miss(self):
        module = _load_handler()

        class _Attachment:
            id = 98332
            type = "url"
            url = "legacy-file-id://808100ee91b3945c376c09278beb9cc1"
            name = "历史附件"
            mimetype = ""

        old_fetch = module._fetch_online_legacy_file_by_bill_id
        module._fetch_online_legacy_file_by_bill_id = lambda *_args, **_kwargs: None
        try:
            result = module.FileDownloadHandler(env=_Env())._read_legacy_file(_Attachment())
        finally:
            module._fetch_online_legacy_file_by_bill_id = old_fetch

        self.assertTrue(result["error"])
        self.assertEqual(result["code"], 404)
        self.assertEqual(result["message"], "旧系统未返回该历史附件文件")

    def test_online_legacy_attachment_fallback_can_be_disabled(self):
        module = _load_handler()
        old_value = os.environ.get(module.LEGACY_ONLINE_ATTACHMENT_FALLBACK_ENV)
        os.environ[module.LEGACY_ONLINE_ATTACHMENT_FALLBACK_ENV] = "0"
        try:
            self.assertFalse(module._online_legacy_attachment_fallback_enabled())
        finally:
            if old_value is None:
                os.environ.pop(module.LEGACY_ONLINE_ATTACHMENT_FALLBACK_ENV, None)
            else:
                os.environ[module.LEGACY_ONLINE_ATTACHMENT_FALLBACK_ENV] = old_value

    def test_resolves_legacy_userfile_path_when_url_keeps_uploadfile_prefix(self):
        module = _load_handler()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "UserFile" / "2023" / "a.png"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"x")
            old_value = os.environ.get("SC_LEGACY_FILE_ROOTS")
            os.environ["SC_LEGACY_FILE_ROOTS"] = tmpdir
            try:
                self.assertEqual(
                    module._resolve_legacy_file_path("UploadFile/UserFile/2023/a.png"),
                    target.resolve(),
                )
            finally:
                if old_value is None:
                    os.environ.pop("SC_LEGACY_FILE_ROOTS", None)
                else:
                    os.environ["SC_LEGACY_FILE_ROOTS"] = old_value

    def test_resolves_legacy_home_file_new_path_to_oldsystem_uploadfile(self):
        module = _load_handler()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "UploadFile" / "OldSystem" / "File_New" / "PaymentApply" / "a.png"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"x")
            old_value = os.environ.get("SC_LEGACY_FILE_ROOTS")
            os.environ["SC_LEGACY_FILE_ROOTS"] = tmpdir
            try:
                self.assertEqual(
                    module._resolve_legacy_file_path("~/File_New/PaymentApply/a.png"),
                    target.resolve(),
                )
            finally:
                if old_value is None:
                    os.environ.pop("SC_LEGACY_FILE_ROOTS", None)
                else:
                    os.environ["SC_LEGACY_FILE_ROOTS"] = old_value

    def test_file_index_path_falls_back_when_preview_file_missing(self):
        module = _load_handler()

        class _FileIndex:
            preview_path = "UploadFile/UserFile/2026/missing-preview.html"
            file_path = "UploadFile/UserFile/2026/source.pdf"

        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "UserFile" / "2026" / "source.pdf"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"x")
            old_value = os.environ.get("SC_LEGACY_FILE_ROOTS")
            os.environ["SC_LEGACY_FILE_ROOTS"] = tmpdir
            try:
                self.assertEqual(
                    module._legacy_file_index_relative_path(_FileIndex()),
                    "UploadFile/UserFile/2026/source.pdf",
                )
            finally:
                if old_value is None:
                    os.environ.pop("SC_LEGACY_FILE_ROOTS", None)
                else:
                    os.environ["SC_LEGACY_FILE_ROOTS"] = old_value

    def test_rejects_legacy_path_traversal(self):
        module = _load_handler()

        self.assertIsNone(module._resolve_legacy_file_path("../secret.pdf"))

    def test_reads_remote_legacy_file_when_configured(self):
        module = _load_handler()

        class _Response:
            headers = None

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b"remote"

        seen = {}
        old_base = os.environ.get("SC_LEGACY_FILE_HTTP_BASE")
        old_urlopen = module.urlopen
        os.environ["SC_LEGACY_FILE_HTTP_BASE"] = "https://files.example/legacy/"
        module.urlopen = lambda request, timeout=0: seen.setdefault("url", request.full_url) and _Response()
        try:
            result = module._read_remote_legacy_file_path("UploadFile/UserFile/2026/a b.pdf")
        finally:
            module.urlopen = old_urlopen
            if old_base is None:
                os.environ.pop("SC_LEGACY_FILE_HTTP_BASE", None)
            else:
                os.environ["SC_LEGACY_FILE_HTTP_BASE"] = old_base

        self.assertEqual(seen["url"], "https://files.example/legacy/UploadFile/UserFile/2026/a%20b.pdf")
        self.assertEqual(result["datas"], "cmVtb3Rl")

    def test_remote_legacy_file_has_no_customer_specific_default_base(self):
        module = _load_handler()
        seen = []
        old_base = os.environ.get("SC_LEGACY_FILE_HTTP_BASE")
        old_urlopen = module.urlopen
        os.environ.pop("SC_LEGACY_FILE_HTTP_BASE", None)
        module.urlopen = lambda request, timeout=0: seen.append(request.full_url)
        try:
            result = module._read_remote_legacy_file_path("UploadFile/UserFile/2026/a.pdf")
        finally:
            module.urlopen = old_urlopen
            if old_base is not None:
                os.environ["SC_LEGACY_FILE_HTTP_BASE"] = old_base

        self.assertEqual(seen, [])
        self.assertTrue(result["error"])

    def test_reads_remote_legacy_home_file_new_path_from_oldsystem_base(self):
        module = _load_handler()

        class _Response:
            headers = None

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b"remote"

        seen = []
        old_base = os.environ.get("SC_LEGACY_FILE_HTTP_BASE")
        old_urlopen = module.urlopen
        os.environ["SC_LEGACY_FILE_HTTP_BASE"] = "https://files.example/legacy"

        def _urlopen(request, timeout=0):
            seen.append(request.full_url)
            if request.full_url.endswith("/UploadFile/OldSystem/File_New/SignalPic/a.jpg"):
                return _Response()
            raise OSError("missing")

        module.urlopen = _urlopen
        try:
            result = module._read_remote_legacy_file_path("~/File_New/SignalPic/a.jpg")
        finally:
            module.urlopen = old_urlopen
            if old_base is None:
                os.environ.pop("SC_LEGACY_FILE_HTTP_BASE", None)
            else:
                os.environ["SC_LEGACY_FILE_HTTP_BASE"] = old_base

        self.assertIn(
            "https://files.example/legacy/UploadFile/OldSystem/File_New/SignalPic/a.jpg",
            seen,
        )
        self.assertEqual(result["datas"], "cmVtb3Rl")


if __name__ == "__main__":
    unittest.main()
