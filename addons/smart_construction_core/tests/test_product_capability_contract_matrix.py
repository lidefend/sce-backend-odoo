# -*- coding: utf-8 -*-

import csv
import json
import traceback
from pathlib import Path

from odoo.modules.module import get_module_path
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "product_capability_contract")
class TestProductCapabilityContractMatrix(TransactionCase):
    """Bind every product handling entry to its native facts and Contract V2."""

    @classmethod
    def _matrix_path(cls):
        module_path = Path(get_module_path("smart_construction_core") or "")
        candidates = (
            module_path.parent.parent
            / "docs"
            / "product"
            / "frontend_business_entry_acceptance_v1.csv",
            Path("/mnt/docs/product/frontend_business_entry_acceptance_v1.csv"),
        )
        return next((path for path in candidates if path.is_file()), None)

    def _contract_for(
        self,
        env,
        action,
        menu,
        view_type,
        *,
        op="action_open",
        model=None,
        record_id=0,
    ):
        from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
        from odoo.addons.smart_core.core.contract_version_negotiation import (
            WEB_CLIENT_CONTRACT_CAPABILITIES,
        )

        params = {
            "op": op,
            "view_type": view_type,
            "render_profile": "readonly",
            "action_id": action.id,
            "menu_id": menu.id,
            "delivery_profile": "full",
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        }
        if model:
            params.update({
                "model": model,
                "record_id": record_id,
            })
        result = UiContractV2Handler(
            env=env,
            su_env=self.env,
            context={"allowed_company_ids": [env.company.id]},
            payload={"params": params},
        ).handle()
        envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        if not isinstance(envelope, dict) or envelope.get("ok") is not True:
            raise AssertionError(json.dumps(envelope, ensure_ascii=False, default=str)[:2000])
        contract = envelope.get("data")
        if not isinstance(contract, dict):
            raise AssertionError("contract payload is missing")
        return contract

    @staticmethod
    def _assert_native_action_alignment(env, contract, action, menu, model):
        supported_view_types = {
            "tree",
            "form",
            "kanban",
            "pivot",
            "graph",
            "calendar",
            "gantt",
            "hierarchy",
            "activity",
            "dashboard",
        }
        native = contract.get("nativeActionContract")
        if not isinstance(native, dict):
            raise AssertionError("nativeActionContract is missing")
        identity = native.get("identity") or {}
        expected_identity = {
            "actionType": "ir.actions.act_window",
            "actionId": action.id,
            "model": model,
        }
        for key, expected in expected_identity.items():
            if identity.get(key) != expected:
                raise AssertionError(
                    "native action identity mismatch %s: %r != %r"
                    % (key, identity.get(key), expected)
                )
        action_xmlid = action.get_external_id().get(action.id, "")
        if action_xmlid and identity.get("actionXmlId") != action_xmlid:
            raise AssertionError(
                "native action xmlid mismatch: %r != %r"
                % (identity.get("actionXmlId"), action_xmlid)
            )
        entry_refs = native.get("entryRefs") or []
        if not any(
            row.get("kind") == "menu"
            and row.get("menuId") == menu.id
            and row.get("menuXmlId") == menu.get_external_id().get(menu.id, "")
            for row in entry_refs
            if isinstance(row, dict)
        ):
            raise AssertionError("contract does not carry the requested menu entry")
        view_set = native.get("viewSet") or {}
        ordered_views = view_set.get("orderedViews") or []
        if not ordered_views:
            raise AssertionError("contract has no ordered native views")
        contract_views = {}
        contract_view_types = set()
        for row in ordered_views:
            view_type = str(row.get("viewType") or "")
            view_id = int(row.get("viewId") or 0)
            if not view_type or not view_id:
                raise AssertionError("contract view identity is incomplete: %r" % row)
            view = env["ir.ui.view"].browse(view_id).exists()
            if not view or view.model != model or view.type != view_type:
                raise AssertionError(
                    "contract view %s:%s does not match the model registry"
                    % (view_type, view_id)
                )
            contract_views[view_id] = view_type
            contract_view_types.add(view_type)
        declared_view_types = {
            "tree" if str(value).strip().lower() == "list"
            else str(value).strip().lower()
            for value in str(action.view_mode or "").split(",")
            if str(value).strip()
        }
        unsupported = sorted(declared_view_types - supported_view_types)
        if unsupported:
            raise AssertionError(
                "action declares unsupported native view types: %s" % unsupported
            )
        missing_view_types = sorted(declared_view_types - contract_view_types)
        if missing_view_types:
            raise AssertionError(
                "contract omits declared native view types: %s" % missing_view_types
            )
        for action_view in action.view_ids:
            view = action_view.view_id
            if not view:
                continue
            if contract_views.get(view.id) != action_view.view_mode:
                raise AssertionError(
                    "contract omits action view %s:%s"
                    % (action_view.view_mode, view.id)
                )
        if action.search_view_id:
            search = native.get("search") or {}
            if int(search.get("viewId") or 0) != action.search_view_id.id:
                raise AssertionError(
                    "contract search view %r != action search view %s"
                    % (search.get("viewId"), action.search_view_id.id)
                )
            if (
                action.search_view_id.model != model
                or action.search_view_id.type != "search"
            ):
                raise AssertionError(
                    "action search view does not match the model registry"
                )
        readiness = native.get("readiness") or {}
        backend = readiness.get("backendContract") or {}
        if backend.get("status") != "ready":
            raise AssertionError("backend contract readiness is %r" % backend)

    def test_all_product_handling_capabilities_align_with_contract_facts(self):
        matrix_path = self._matrix_path()
        self.assertTrue(matrix_path, "formal product entry matrix is unavailable")
        with matrix_path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 142, "formal product capability scope drifted")

        root = self.env.ref("base.user_root")
        actor = self.env(user=root.id)
        issues = []
        observed = []
        for row in rows:
            entry = row["menu_xmlid"]
            try:
                menu = actor.ref(entry, raise_if_not_found=False)
                if not menu or menu._name != "ir.ui.menu":
                    raise AssertionError("menu is missing")
                action = actor.ref(
                    row["action_xmlid"], raise_if_not_found=False
                )
                if not action:
                    raise AssertionError("action is missing")
                if action._name != "ir.actions.act_window":
                    raise AssertionError(
                        "window capability family expected, got %s" % action._name
                    )
                if menu.action != action:
                    raise AssertionError("menu is not bound to the declared action")
                if not action.res_model or action.res_model != row["model"]:
                    raise AssertionError(
                        "action model %r != declared %r"
                        % (action.res_model, row["model"])
                    )
                if action.res_model not in actor:
                    raise AssertionError("model is not registered")
                model = actor[action.res_model]
                module = actor["ir.module.module"].sudo().search(
                    [("name", "=", getattr(model, "_module", ""))], limit=1
                )
                if not module or module.state != "installed":
                    raise AssertionError("owning module is not installed")
                if not model.check_access_rights("read", raise_exception=False):
                    raise AssertionError("model read ACL is not admitted")
                if not action.view_mode:
                    raise AssertionError("action declares no view modes")

                default_view_type = str(action.view_mode).split(",")[0].strip()
                if default_view_type == "list":
                    default_view_type = "tree"
                from odoo.addons.smart_core.core.navigation_entry_target import (
                    ADMIN_SURFACE_ROUTES,
                    build_web_surface_entry_target,
                )

                target = build_web_surface_entry_target(
                    action.context,
                    menu_id=menu.id,
                    action_id=action.id,
                    model=action.res_model,
                    view_modes=action.view_mode,
                )
                surface = str(target.get("surface") or "").strip()
                if target.get("type") == "admin_surface":
                    if target.get("type") != "admin_surface":
                        raise AssertionError("admin surface target type is missing")
                    if target.get("surface") != surface:
                        raise AssertionError("admin surface identity drifted")
                    if target.get("route") != ADMIN_SURFACE_ROUTES.get(surface):
                        raise AssertionError("admin surface route is not derivable")
                    refs = target.get("compatibility_refs") or {}
                    if (
                        refs.get("action_id") != action.id
                        or refs.get("menu_id") != menu.id
                        or refs.get("model") != action.res_model
                    ):
                        raise AssertionError(
                            "admin surface compatibility identity drifted"
                        )
                    contract = None
                else:
                    if target and target.get("type") != "compatibility":
                        raise AssertionError(
                            "unsupported product entry target %r"
                            % target.get("type")
                        )
                    if target:
                        refs = target.get("compatibility_refs") or {}
                        if (
                            refs.get("action_id") != action.id
                            or refs.get("menu_id") != menu.id
                            or refs.get("model") != action.res_model
                        ):
                            raise AssertionError(
                                "compatibility entry target identity drifted"
                            )
                    contract = self._contract_for(
                        actor, action, menu, default_view_type
                    )
                    if not contract.get("nativeActionContract"):
                        if default_view_type != "form":
                            raise AssertionError("nativeActionContract is missing")
                        record = actor[action.res_model].with_context(
                            active_test=False
                        ).search([], limit=1)
                        contract = self._contract_for(
                            actor,
                            action,
                            menu,
                            "form",
                            op="model",
                            model=action.res_model,
                            record_id=record.id if record else 0,
                        )
                    self._assert_native_action_alignment(
                        actor, contract, action, menu, action.res_model
                    )
                observed.append({
                    "entry": entry,
                    "action_xmlid": row["action_xmlid"],
                    "action_id": action.id,
                    "menu_id": menu.id,
                    "model": action.res_model,
                    "view_modes": list(action.view_mode.split(",")),
                    "contract_view": (
                        "admin_surface"
                        if contract is None
                        else contract.get("nativeActionContract", {})
                        .get("viewSet", {})
                        .get("activeViewType")
                    ),
                    "backend_contract": (
                        "admin_surface"
                        if contract is None
                        else contract.get("nativeActionContract", {})
                        .get("readiness", {})
                        .get("backendContract", {})
                        .get("status")
                    ),
                })
            except Exception as error:  # collect all product surfaces in one run
                issue = {
                    "entry": entry,
                    "action_xmlid": row.get("action_xmlid", ""),
                    "reason": str(error),
                }
                if not issues:
                    issue["traceback"] = traceback.format_exc()
                issues.append(issue)

        print(
            "PRODUCT_CAPABILITY_MATRIX="
            + json.dumps(
                {
                    "row_count": len(rows),
                    "aligned_count": len(observed),
                    "issue_count": len(issues),
                    "issues": issues,
                    "aligned": observed,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        self.assertFalse(
            issues,
            "product capability contract alignment failed for %s/%s entries:\n%s"
            % (len(issues), len(rows), json.dumps(issues, ensure_ascii=False, indent=2)),
        )
        self.assertEqual(len(observed), len(rows))
