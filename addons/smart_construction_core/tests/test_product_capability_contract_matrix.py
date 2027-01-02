# -*- coding: utf-8 -*-

import ast
import csv
import json
import traceback
from pathlib import Path
from types import SimpleNamespace
from lxml import etree

from odoo.modules.module import get_module_path
from odoo.tests.common import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval


class ProductCapabilityContractFacts(TransactionCase):
    """Bind every product handling entry to its native facts and Contract V2."""

    UI_ONLY_BUTTON_TYPES = {"edit", "close", "save", "cancel"}
    COLLABORATION_RELATION_FIELDS = {
        "message_follower_ids",
        "message_ids",
        "activity_ids",
    }

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.audit_user = cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Contract projection audit", "login": "contract-projection-audit",
            "groups_id": [(6, 0, [cls.env.ref(xmlid).id for xmlid in (
                "base.group_user", "base.group_system", "smart_core.group_smart_core_admin",
                "smart_core.group_smart_core_non_customer_data_user",
                "smart_construction_core.group_sc_super_admin",
            )])],
        })

    @staticmethod
    def _static_modifier_true(value):
        if value is True:
            return True
        if isinstance(value, str):
            token = value.strip().lower()
            if token in {"1", "true"}:
                return True
            if token.startswith("{"):
                try:
                    value = json.loads(token)
                except (TypeError, ValueError):
                    return False
        if isinstance(value, dict):
            return value.get("kind") == "static" and value.get("value") is True
        return False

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

    @classmethod
    def _matrix_rows(cls):
        matrix_path = cls._matrix_path()
        if not matrix_path:
            return None, []
        with matrix_path.open(encoding="utf-8", newline="") as handle:
            all_rows = list(csv.DictReader(handle))
        # Coverage is bound to declaration identities, never a fixed entry count
        # or an environment-only subset absent from the execution receipt.
        identities = [row.get("menu_xmlid", "") for row in all_rows]
        if not identities or any(not value for value in identities):
            raise AssertionError("product entry declarations must be nonempty")
        if len(set(identities)) != len(identities):
            raise AssertionError("duplicate product entry declarations")
        if any(not row.get("action_xmlid") or not row.get("model") for row in all_rows):
            raise AssertionError("product entry action/model declaration is missing")
        return all_rows, all_rows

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
        render_profile="readonly",
    ):
        from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
        from odoo.addons.smart_core.core.contract_version_negotiation import (
            WEB_CLIENT_CONTRACT_CAPABILITIES,
        )
        from odoo.addons.smart_core.delivery.scene_shell_compiler import (
            native_delegate_scene_key,
        )

        params = {
            "op": op,
            "view_type": view_type,
            "render_profile": render_profile,
            "delivery_profile": "full",
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        }
        if action or menu:
            action_xmlid = (
                action.get_external_id().get(action.id, "") if action else ""
            )
            menu_xmlid = menu.get_external_id().get(menu.id, "") if menu else ""
            params["scene_key"] = native_delegate_scene_key(
                menu_id=menu.id if menu else 0,
                action_id=action.id if action else 0,
                menu_xmlid=menu_xmlid,
                action_xmlid=action_xmlid,
            )
        if action:
            params["action_id"] = action.id
        if menu:
            params["menu_id"] = menu.id
        if model:
            params["model"] = model
        if record_id:
            params["record_id"] = record_id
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
    def _assert_contract_record_identity(
        contract,
        *,
        model,
        record_id,
        render_profile,
    ):
        page_info = contract.get("pageInfo") or {}
        main_data = (contract.get("dataContract") or {}).get("mainData") or {}
        bound_id = main_data.get("id")
        if page_info.get("model") != model:
            raise AssertionError(
                "%s contract model %r does not match %r"
                % (render_profile, page_info.get("model"), model)
            )
        if int(record_id or 0) > 0:
            if bound_id != int(record_id):
                raise AssertionError(
                    "%s contract did not bind record %s; mainData.id=%r"
                    % (render_profile, record_id, bound_id)
                )
        elif bound_id not in (None, False, 0):
            raise AssertionError(
                "create contract unexpectedly bound record %r" % bound_id
            )

    def _model_contract_for(self, env, model, *, view_type="form"):
        cache = getattr(self, "_model_contract_cache", {})
        cache_key = (model, view_type)
        contract = cache.get(cache_key)
        if contract is None:
            contract = self._contract_for(
                env,
                None,
                None,
                view_type,
                op="model",
                model=model,
                record_id=0,
            )
            cache[cache_key] = contract
            self._model_contract_cache = cache
        return contract

    @staticmethod
    def _native_view(env, action, view_type, *, record_id=0):
        canonical = lambda kind: "tree" if kind == "list" else kind
        view_id = next((int(row[0] or 0) for row in action.views
                        if row and len(row) >= 2 and canonical(row[1]) == canonical(view_type)), 0)
        if view_type == "search" and action.search_view_id:
            view_id = action.search_view_id.id
        namespace = {"uid": env.uid, "user": env.user, "active_model": action.res_model,
                     "active_id": record_id or False, "active_ids": [record_id] if record_id else [], "context": dict(env.context)}
        action_context = safe_eval(action.context, namespace) if isinstance(action.context, str) else action.context
        effective_context = {**dict(env.context), **(action_context or {})}
        scoped = env[action.res_model].with_context(**effective_context)
        native = scoped.get_view(view_id=view_id or False, view_type=view_type)
        visibility = {}
        for config in scoped.env["ui.business.config.contract"]._effective_view_orchestration_contracts(
                action.res_model, view_type=view_type, action_id=action.id,
                view_id=int(native.get("id") or native.get("view_id") or 0)):
            views = (config.contract_json.get("view_orchestration") or {}).get("views") or {}
            for row in (views.get(view_type) or {}).get("fields", []):
                if isinstance(row, dict) and "visible" in row:
                    visibility[row.get("name")] = row["visible"]
        root = etree.fromstring(native["arch"].encode())
        return SimpleNamespace(id=int(native.get("id") or native.get("view_id") or 0),
            model=action.res_model, type=view_type, configuration_visibility=visibility, _get_combined_arch=lambda: root)

    @staticmethod
    def _button_groups_allow(actor, groups):
        tokens = [
            token.strip()
            for token in str(groups or "").split(",")
            if token.strip()
        ]
        if not tokens:
            return True
        positives = [token for token in tokens if not token.startswith("!")]
        negatives = [token[1:] for token in tokens if token.startswith("!")]
        actor_groups = actor.user.groups_id

        def in_group(xmlid):
            group = actor.ref(xmlid, raise_if_not_found=False)
            return bool(group) and group in actor_groups

        return (
            (not positives or any(in_group(token) for token in positives))
            and not any(in_group(token) for token in negatives)
        )

    @staticmethod
    def _native_buttons(view, *, actor=None, record=None):
        if not view:
            return []
        rows = []
        for button in view._get_combined_arch().iter("button"):
            # Child-view buttons are checked against the child model and the
            # delivered embedded view, never evaluated on the parent record.
            parent = button.getparent()
            in_child = False
            while parent is not None:
                if parent.tag == "field":
                    in_child = True
                    break
                parent = parent.getparent()
            if in_child:
                continue
            if button.get("special"):
                continue
            if actor and not TestProductCapabilityContractMatrix._button_groups_allow(
                actor,
                button.get("groups"),
            ):
                continue
            invisible = str(button.get("invisible") or "").strip()
            if invisible and record:
                names = {
                    node.id
                    for node in ast.walk(ast.parse(invisible, mode="eval"))
                    if isinstance(node, ast.Name)
                }
                values = {
                    name: record[name]
                    for name in names
                    if name in record._fields
                }
                if "context" in names:
                    values["context"] = dict(record.env.context)
                for name, value in tuple(values.items()):
                    field = record._fields.get(name)
                    if field and field.type == "many2one":
                        values[name] = value.id or False
                if safe_eval(
                    invisible,
                    values,
                    {"true": True, "false": False, "none": None},
                ):
                    continue
            if (
                record
                and not record.id
                and "oe_stat_button" in str(button.get("class") or "")
            ):
                continue
            name = str(button.get("name") or "").strip()
            button_type = str(button.get("type") or "object").strip()
            if not name or button_type in TestProductCapabilityContractMatrix.UI_ONLY_BUTTON_TYPES:
                continue
            rows.append({
                "name": name[:-2] if name.endswith("()") else name,
                "type": button_type,
                "groups": str(button.get("groups") or "").strip(),
            })
        return rows

    @staticmethod
    def _contract_buttons(contract):
        rows = []
        for rule in (
            (contract.get("actionContract") or {}).get("actionRuleList") or []
        ):
            if not isinstance(rule, dict):
                continue
            button = rule.get("button") or rule.get("nativeIdentity")
            if not isinstance(button, dict):
                continue
            name = str(button.get("name") or "").strip()
            button_type = str(button.get("type") or "object").strip()
            if not name:
                continue
            rows.append({
                "name": name[:-2] if name.endswith("()") else name,
                "type": button_type,
                "rule": rule,
            })
        return rows

    @staticmethod
    def _assert_platform_persistence_alignment(
        model,
        contract,
        *,
        render_profile,
    ):
        operation = "create" if render_profile == "create" else "write"
        effective = (
            (contract.get("statusContract") or {})
            .get("globalStatus", {})
            .get("effectiveRecordCapabilities")
            or {}
        )
        expected_available = bool(
            effective.get(operation)
            and model.check_access_rights(operation, raise_exception=False)
        )
        rules = [
            rule
            for rule in (
                (contract.get("actionContract") or {}).get("actionRuleList")
                or []
            )
            if isinstance(rule, dict)
            and (
                rule.get("actionId") == "form.save"
                or rule.get("actionKey") == "form.save"
                or (
                    rule.get("sourceChannel") == "platform_form_action"
                    and (
                        (rule.get("actionSemantics") or {}).get("kind") == "persistence"
                        or (rule.get("actionSemantics") or {}).get("executor") == "record.save"
                    )
                )
            )
        ]
        if not expected_available:
            if rules:
                raise AssertionError(
                    "platform persistence action is present without %s authority"
                    % operation
                )
            return ""
        if len(rules) != 1:
            raise AssertionError(
                "platform persistence action count drifted: %s" % len(rules)
            )
        rule = rules[0]
        semantics = rule.get("actionSemantics") or {}
        purpose = str(semantics.get("purpose") or "").strip()
        if purpose not in {"save", "save_draft"}:
            raise AssertionError(
                "platform persistence purpose is undeclared: %r" % purpose
            )
        governance = (contract.get("runtimeContract") or {}).get("governance") or {}
        declaration = (governance.get("form_governance") or {}).get("primary_action_purpose")
        if declaration and purpose != declaration:
            raise AssertionError("persistence purpose %r disagrees with the effective form %r"
                                 % (purpose, declaration))
        if semantics.get("kind") != "persistence":
            raise AssertionError("platform persistence kind drifted")
        if semantics.get("executor") != "record.save":
            raise AssertionError("platform persistence executor drifted")
        if rule.get("intent") != "api.data":
            raise AssertionError("platform persistence intent drifted")
        target = rule.get("target") or {}
        if (
            target.get("model") != model._name
            or target.get("operation") != operation
        ):
            raise AssertionError(
                "platform persistence target drifted: %r" % target
            )
        if not str(rule.get("backendIdentity") or "").strip():
            raise AssertionError(
                "platform persistence action has no backend identity"
            )
        if not str(rule.get("label") or "").strip():
            raise AssertionError(
                "platform persistence action has no user-visible label"
            )
        status_rows = [
            row
            for row in (
                (contract.get("statusContract") or {}).get("buttonStatus")
                or []
            )
            if isinstance(row, dict)
            and row.get("backendIdentity") == rule.get("backendIdentity")
        ]
        if len(status_rows) != 1:
            raise AssertionError(
                "platform persistence button status count drifted: %s"
                % len(status_rows)
            )
        return purpose

    @classmethod
    def _assert_form_capability_alignment(
        cls,
        view,
        contract,
        *,
        render_profile,
    ):
        root = view._get_combined_arch()
        status = (contract.get("statusContract") or {}).get(
            "globalStatus"
        ) or {}
        effective = status.get("effectiveRecordCapabilities") or {}
        native_denials = {
            operation: str(root.get(attribute) or "").strip().lower()
            in {"0", "false"}
            for operation, attribute in (
                ("create", "create"),
                ("write", "edit"),
                ("unlink", "delete"),
            )
        }
        for operation, denied in native_denials.items():
            if denied and effective.get(operation) is not False:
                raise AssertionError(
                    "native form %s=false was not projected into effective record rights"
                    % ("edit" if operation == "write" else operation)
                )
        if (
            render_profile == "edit"
            and native_denials["write"]
            and status.get("effectiveRenderProfile") != "readonly"
        ):
            raise AssertionError(
                "native readonly form retained an editable effective render profile"
            )
        return {
            operation
            for operation, denied in native_denials.items()
            if denied
        }

    @staticmethod
    def _assert_contract_action_authority(contract):
        from odoo.addons.smart_core.core.action_semantics_vocabulary import (
            is_declared,
        )

        observed = {"native": 0, "non_native": 0, "channels": {}}
        for index, rule in enumerate(
            (contract.get("actionContract") or {}).get("actionRuleList") or []
        ):
            if not isinstance(rule, dict):
                raise AssertionError(
                    "actionRuleList[%s] is not an object" % index
                )
            for key in (
                "actionId",
                "actionKey",
                "sourceActionKey",
                "label",
                "intent",
                "sourceWidgetId",
                "triggerType",
                "targetScope",
                "sourceChannel",
            ):
                if not str(rule.get(key) or "").strip():
                    raise AssertionError(
                        "action rule %s omitted %s" % (index, key)
                    )
            if not str(rule.get("backendIdentity") or "").strip():
                raise AssertionError(
                    "action rule %s omitted backendIdentity" % index
                )
            source_channel = str(rule.get("sourceChannel") or "").strip()
            identity = rule.get("nativeIdentity") or {}
            native_identity = bool(
                identity.get("authoritative") is True
                and str(
                    identity.get("nativeLocator")
                    or identity.get("native_locator")
                    or ""
                ).strip()
                and int(
                    identity.get("occurrenceIndex")
                    or identity.get("occurrence_index")
                    or 0
                )
                > 0
            )
            target = rule.get("target") if isinstance(rule.get("target"), dict) else {}
            report_action_id = target.get("report_action_id")
            native_model_binding = bool(
                source_channel in {
                    "native_form_toolbar.header",
                    "native_tree_toolbar_action",
                }
                and rule.get("intent") == "file.download"
                and type(report_action_id) is int
                and report_action_id > 0
                and set(target) == {"report_action_id"}
                and rule.get("backendIdentity")
                == f"ir.actions.report:{report_action_id}"
            )
            if source_channel.startswith("native_"):
                if not native_identity and not native_model_binding:
                    raise AssertionError(
                        "native action %s lacks native occurrence or model-binding identity"
                        % rule.get("actionId")
                    )
                observed["native"] += 1
            else:
                traces = [
                    trace
                    for trace in rule.get("sourceTrace") or []
                    if isinstance(trace, dict)
                ]
                if not any(
                    str(trace.get("sourceChannel") or "").strip()
                    == source_channel
                    for trace in traces
                ):
                    raise AssertionError(
                        "non-native action %s lacks matching source trace"
                        % rule.get("actionId")
                    )
                button = rule.get("button") or {}
                button_type = str(button.get("type") or "").strip().lower()
                intent = str(rule.get("intent") or "").strip().lower()
                if (
                    str(button.get("name") or "").strip()
                    and button_type not in TestProductCapabilityContractMatrix.UI_ONLY_BUTTON_TYPES
                    and intent in {
                        "api.data",
                        "server.action",
                        "server.object",
                        "button.execute",
                    }
                    and not isinstance(rule.get("actionSemantics"), dict)
                ):
                    raise AssertionError(
                        "executable non-native action %s has no declared semantics"
                        % rule.get("actionId")
                    )
                semantics = rule.get("actionSemantics")
                if isinstance(semantics, dict):
                    if not is_declared(
                        semantics.get("kind"),
                        semantics.get("purpose"),
                        semantics.get("executor"),
                    ):
                        raise AssertionError(
                            "action %s declares undeclared semantics: %r"
                            % (rule.get("actionId"), semantics)
                        )
                observed["non_native"] += 1
                observed["channels"][source_channel] = (
                    observed["channels"].get(source_channel, 0) + 1
                )
        return observed

    @staticmethod
    def _contract_layout_nodes(contract):
        nodes = []

        def visit(rows):
            for node in rows if isinstance(rows, list) else []:
                if not isinstance(node, dict):
                    continue
                nodes.append(node)
                visit(node.get("children"))

        visit(
            (contract.get("layoutContract") or {}).get("containerTree") or []
        )
        return nodes

    @staticmethod
    def _subview_field_names(subview):
        names = []
        tree = subview.get("tree") if isinstance(subview, dict) else {}
        tree = tree if isinstance(tree, dict) else {}
        for carrier in ("column_occurrences", "columns_schema", "columns"):
            rows = tree.get(carrier)
            for row in rows if isinstance(rows, list) else []:
                name = str(
                    row.get("name") if isinstance(row, dict) else row
                ).strip()
                if name:
                    names.append(name)
        form = subview.get("form") if isinstance(subview, dict) else {}
        form = form if isinstance(form, dict) else {}

        def visit(rows):
            for node in rows if isinstance(rows, list) else []:
                if not isinstance(node, dict):
                    continue
                if str(node.get("type") or "").strip().lower() == "field":
                    name = str(node.get("name") or "").strip()
                    if name:
                        names.append(name)
                visit(node.get("children"))

        visit(form.get("layout"))
        return list(dict.fromkeys(names))

    def _assert_subview_relation_alignment(self, env, contract, native_view):
        observed = 0
        for node in self._contract_layout_nodes(contract):
            if str(node.get("type") or "").strip().lower() != "field":
                continue
            field_info = node.get("fieldInfo") or {}
            component = node.get("componentConfig") or {}
            entry = component.get("relationEntry") or {}
            relation_model = str(
                entry.get("model")
                or field_info.get("relation")
                or ""
            ).strip()
            subview = (
                field_info.get("subview")
                or component.get("subview")
                or {}
            )
            if (
                not relation_model
                or relation_model not in env
                or not isinstance(subview, dict)
                or not subview
            ):
                continue
            child_model = env[relation_model]
            host_name = node.get("name") or node.get("fieldCode")
            native_hosts = [row for row in native_view._get_combined_arch().iter("field")
                            if row.get("name") == host_name and not row.xpath("ancestor::field")]
            identity = node.get("nativeIdentity") or node.get("native_identity") or {}
            locator = node.get("native_locator") or identity.get("nativeLocator") or identity.get("native_locator")
            if len(native_hosts) > 1:
                if not locator:
                    raise AssertionError("repeated embedded host has no occurrence identity")
                def native_locator(element):
                    segments = []
                    while element is not None:
                        parent = element.getparent()
                        siblings = [row for row in parent if row.tag == element.tag] if parent is not None else [element]
                        segments.append("%s[%s]" % (element.tag, siblings.index(element) + 1))
                        element = parent
                    return "/" + "/".join(reversed(segments))
                native_hosts = [host for host in native_hosts if native_locator(host) == locator]
                if len(native_hosts) != 1:
                    raise AssertionError("embedded host occurrence cannot be bound to native facts")
            for host in native_hosts:
                for kind in ("tree", "form"):
                    native_child = host.find(kind)
                    if native_child is None:
                        continue
                    delivered = subview.get(kind) or {}
                    candidates = list(delivered.get("row_actions") or []) + list(delivered.get("header_buttons") or [])
                    def collect_actions(rows):
                        for child in rows if isinstance(rows, list) else []:
                            if not isinstance(child, dict):
                                continue
                            if child.get("type") == "button":
                                candidates.append(child.get("action") or child)
                            if child.get("type") != "field":
                                collect_actions(child.get("children"))
                    collect_actions(delivered.get("layout"))
                    identities = {(str((row.get("native_identity") or {}).get("type") or row.get("type") or "object"),
                                   str((row.get("native_identity") or {}).get("name") or row.get("name") or ""))
                                  for row in candidates if isinstance(row, dict)}
                    for button in self._native_buttons(SimpleNamespace(_get_combined_arch=lambda: etree.fromstring(etree.tostring(native_child))), actor=env):
                        if (button["type"], button["name"]) not in identities:
                            raise AssertionError("embedded %s.%s %s button %s is missing"
                                                 % (relation_model, host_name, kind, button["name"]))
                        if button["type"] == "object" and not callable(getattr(child_model, button["name"], None)):
                            raise AssertionError("embedded object action has no child-model method")
            subview_fields = (
                subview.get("fields")
                if isinstance(subview.get("fields"), dict)
                else {}
            )
            for child_name in self._subview_field_names(subview):
                child_field = child_model._fields.get(child_name)
                if (
                    not child_field
                    or child_field.type
                    not in {"many2one", "one2many", "many2many"}
                    or child_name in self.COLLABORATION_RELATION_FIELDS
                ):
                    continue
                descriptor = subview_fields.get(child_name)
                if not isinstance(descriptor, dict):
                    raise AssertionError(
                        "subview relation %s.%s has no field descriptor"
                        % (relation_model, child_name)
                    )
                expected_model = str(child_field.comodel_name or "").strip()
                if (
                    str(descriptor.get("relation") or "").strip()
                    != expected_model
                ):
                    raise AssertionError(
                        "subview relation %s.%s target drifted: %r != %s"
                        % (
                            relation_model,
                            child_name,
                            descriptor.get("relation"),
                            expected_model,
                        )
                    )
                child_entry = descriptor.get("relationEntry")
                if not isinstance(child_entry, dict):
                    raise AssertionError("embedded relation %s.%s has no occurrence-bound relation entry"
                                         % (relation_model, child_name))
                if child_entry.get("model") != expected_model:
                    raise AssertionError("embedded relation %s.%s owner drifted" % (relation_model, child_name))
                if child_name not in child_model.fields_get([child_name]):
                    raise AssertionError("embedded relation field exceeds actor field authority")
                target = env[expected_model]
                target_can_read = bool(
                    target.check_access_rights("read", raise_exception=False)
                )
                if child_entry.get("can_read") is not target_can_read:
                    raise AssertionError(
                        "subview relation %s.%s read authority drifted"
                        % (relation_model, child_name)
                    )
                child_readonly = self._static_modifier_true(descriptor.get("readonly"))
                if child_entry.get("can_create") is True and (
                    child_readonly
                    or not target.check_access_rights(
                        "create", raise_exception=False
                    )
                ):
                    raise AssertionError(
                        "subview relation %s.%s create authority exceeds facts"
                        % (relation_model, child_name)
                    )
                observed += 1
        return observed

    @staticmethod
    def _assert_embedded_widget_alignment(view, contract):
        from odoo.addons.smart_core.core.contract_runtime.native_widget_contract import (
            project_native_embedded_widget_contract,
        )

        native_widgets = [
            str(widget.get("name") or "").strip()
            for widget in view._get_combined_arch().iter("widget")
            if str(widget.get("name") or "").strip()
        ]
        contract_widgets = [
            node
            for node in TestProductCapabilityContractMatrix._contract_layout_nodes(
                contract
            )
            if str(node.get("type") or "").strip().lower() == "widget"
        ]
        if len(native_widgets) != len(contract_widgets):
            raise AssertionError(
                "embedded widget count drifted: native=%s contract=%s"
                % (native_widgets, [
                    str(
                        (node.get("componentConfig") or {}).get("nativeWidget")
                        or node.get("name")
                        or ""
                    )
                    for node in contract_widgets
                ])
            )
        for index, native_widget in enumerate(native_widgets):
            node = contract_widgets[index]
            expected = project_native_embedded_widget_contract(native_widget)
            config = node.get("componentConfig") or {}
            identity = node.get("nativeIdentity") or {}
            actual_widget = str(config.get("nativeWidget") or "").strip()
            if actual_widget != native_widget:
                raise AssertionError(
                    "embedded widget identity %s drifted: %r"
                    % (native_widget, actual_widget)
                )
            if identity.get("kind") != "widget" or not str(
                identity.get("occurrenceKey") or ""
            ).strip():
                raise AssertionError(
                    "embedded widget %s has incomplete occurrence identity: %r"
                    % (native_widget, identity)
                )
            if node.get("semanticType") != expected["semanticType"]:
                raise AssertionError(
                    "embedded widget %s semantic drift: %r != %r"
                    % (
                        native_widget,
                        node.get("semanticType"),
                        expected["semanticType"],
                    )
                )
            if "fieldCode" in node or "fieldDescriptor" in node:
                raise AssertionError(
                    "embedded widget %s leaked field identity" % native_widget
                )
            if "optionsResolution" not in config:
                raise AssertionError(
                    "embedded widget %s omitted options resolution" % native_widget
                )
            if expected["payloadRequired"]:
                if config.get("payloadSchema") != expected["payloadSchema"]:
                    raise AssertionError(
                        "embedded widget %s payload schema drifted: %r != %r"
                        % (
                            native_widget,
                            config.get("payloadSchema"),
                            expected["payloadSchema"],
                        )
                    )
                if not isinstance(config.get("payload"), dict):
                    raise AssertionError(
                        "embedded widget %s has no authoritative payload" % native_widget
                    )
                if not isinstance(config.get("payloadSourceAuthority"), dict):
                    raise AssertionError(
                        "embedded widget %s has no payload source authority"
                        % native_widget
                    )
            elif (
                expected["widgetStatus"] == "ready"
                and config.get("widgetStatus") != "ready"
            ):
                raise AssertionError(
                    "embedded widget %s is not ready: %r"
                    % (native_widget, config)
                )
        return native_widgets

    @staticmethod
    def _assert_native_search_alignment(env, action, contract):
        search_view = TestProductCapabilityContractMatrix._native_view(env, action, "search")
        search_contract = contract.get("searchContract") or {}
        search_identity = search_contract.get("nativeIdentity") or {}
        if int(search_identity.get("viewId") or 0) != search_view.id:
            raise AssertionError("contract search identity disagrees with actor effective search view")
        arch = search_view._get_combined_arch()
        native_fields = {
            str(field.get("name") or "").strip()
            for field in arch.findall("./field")
            if str(field.get("name") or "").strip()
        }
        for group in arch.findall("./group"):
            native_fields.update(
                str(field.get("name") or "").strip()
                for field in group.findall("./field")
                if str(field.get("name") or "").strip()
            )
        contract_fields = {
            str(field.get("name") or "").strip()
            for field in search_contract.get("fields") or []
            if isinstance(field, dict)
        }
        missing_fields = sorted(native_fields - contract_fields)
        if missing_fields:
            raise AssertionError(
                "contract omits native search fields: %s" % missing_fields
            )

        native_filters = set()
        native_group_by = set()
        for filter_node in arch.findall(".//filter"):
            name = str(filter_node.get("name") or "").strip()
            if not name:
                continue
            context = str(filter_node.get("context") or "")
            domain = str(filter_node.get("domain") or "")
            if "group_by" in context and not domain:
                try:
                    declared_context = ast.literal_eval(context)
                except (SyntaxError, ValueError):
                    declared_context = {}
                grouped = declared_context.get("group_by") if isinstance(
                    declared_context, dict
                ) else None
                if isinstance(grouped, str):
                    native_group_by.add(grouped)
                elif isinstance(grouped, (list, tuple)):
                    native_group_by.update(
                        str(field).strip()
                        for field in grouped
                        if str(field).strip()
                    )
            else:
                native_filters.add(name)
        contract_filters = {
            str(row.get("key") or row.get("name") or "").strip()
            for row in search_contract.get("filters") or []
            if isinstance(row, dict)
        }
        contract_group_by = {
            str(row.get("field") or row.get("key") or "").strip()
            for row in search_contract.get("group_by") or []
            if isinstance(row, dict)
        }
        missing_filters = sorted(native_filters - contract_filters)
        if missing_filters:
            raise AssertionError(
                "contract omits native search filters: %s" % missing_filters
            )
        missing_group_by = sorted(native_group_by - contract_group_by)
        if missing_group_by:
            raise AssertionError(
                "contract omits native search group-by fields: %s" % missing_group_by
            )

    @staticmethod
    def _assert_collection_alignment(
        env,
        action,
        model,
        view,
        contract,
        *,
        render_profile,
    ):
        if render_profile != "readonly":
            raise AssertionError(
                "collection contract must use display semantics, got %r"
                % render_profile
            )
        try:
            context = ast.literal_eval(str(action.context or "{}"))
        except (SyntaxError, ValueError):
            context = {}
        if not isinstance(context, dict):
            context = {}
        view_root = view._get_combined_arch()
        view_denials = {
            operation: str(view_root.get(operation) or "").strip().lower()
            in {"0", "false"}
            for operation in ("create", "edit", "delete")
        }
        effective = (
            (contract.get("statusContract") or {})
            .get("globalStatus", {})
            .get("effectiveRecordCapabilities")
            or {}
        )
        global_status = (
            (contract.get("statusContract") or {}).get("globalStatus") or {}
        )
        source_context = (
            (contract.get("dataContract") or {}).get("dataMeta") or {}
        ).get("sourceContext") or {}
        delivered_profile = str(
            source_context.get("renderProfile")
            or source_context.get("render_profile")
            or ""
        ).strip().lower()
        if delivered_profile and delivered_profile != "readonly":
            raise AssertionError(
                "collection contract delivered render profile %r"
                % delivered_profile
            )
        expected = {
            "read": bool(model.check_access_rights("read", raise_exception=False)),
            "create": bool(
                model.check_access_rights("create", raise_exception=False)
                and context.get("create") is not False
                and context.get("no_create") is not True
                and not view_denials["create"]
            ),
            "write": bool(
                model.check_access_rights("write", raise_exception=False)
                and context.get("edit") is not False
                and not view_denials["edit"]
            ),
            "unlink": bool(
                model.check_access_rights("unlink", raise_exception=False)
                and context.get("delete") is not False
                and not view_denials["delete"]
            ),
        }
        if expected["read"] and (
            global_status.get("pageVisible") is False
            or global_status.get("pageAuth") == "none"
            or global_status.get("reasonCode") == "FORM_CREATE_NOT_ALLOWED"
        ):
            raise AssertionError(
                "collection page was closed by a form-create denial: %r"
                % global_status
            )
        for operation, value in expected.items():
            if value is False and effective.get(operation) is not False:
                raise AssertionError(
                    "collection %s capability %r violates denied database/config fact; context=%r viewAttrs=%r"
                    % (
                        operation,
                        effective.get(operation),
                        context,
                        {
                            "create": view_root.get("create"),
                            "edit": view_root.get("edit"),
                            "delete": view_root.get("delete"),
                        },
                    )
                )
        policies = (
            (contract.get("actionContract") or {}).get("surfacePolicies") or {}
        )
        collection = policies.get("collection_capabilities") or {}
        available_actions = {
            str(row.get("action") or "")
            for row in collection.get("actions") or []
            if isinstance(row, dict) and row.get("available") is True
        }
        if not expected["create"] and "import" in available_actions:
            raise AssertionError(
                "collection import remains available when create authority is denied"
            )

    @staticmethod
    def _assert_collaboration_alignment(model, contract):
        collaboration = (
            (contract.get("runtimeContract") or {}).get("collaboration") or {}
        )
        chatter_enabled = bool(
            (collaboration.get("chatter") or {}).get("enabled")
        )
        attachments_enabled = bool(
            (collaboration.get("attachments") or {}).get("enabled")
        )
        has_mail_thread = "message_ids" in model._fields
        if has_mail_thread and not (chatter_enabled or attachments_enabled):
            raise AssertionError(
                "mail.thread model does not publish collaboration capability"
            )
        if not has_mail_thread and chatter_enabled:
            raise AssertionError(
                "chatter is enabled for a model without native mail.thread facts"
            )
        if attachments_enabled and "ir.attachment" not in model.env:
            raise AssertionError(
                "attachments are enabled without the native attachment model"
            )

    @staticmethod
    def _assert_relation_alignment(env, model, view, contract):
        native_fields = {}
        for field_node in view._get_combined_arch().iter("field"):
            name = str(field_node.get("name") or "").strip()
            field = model._fields.get(name) if name else None
            parent = field_node.getparent()
            in_x2many = False
            while parent is not None:
                if parent.tag == "field":
                    parent_name = str(parent.get("name") or "").strip()
                    parent_field = model._fields.get(parent_name)
                    if (
                        parent_field
                        and parent_field.type in {"one2many", "many2many"}
                    ):
                        in_x2many = True
                        break
                parent = parent.getparent()
            modifiers = (
                field_node.get("modifiers")
                if isinstance(field_node.get("modifiers"), dict)
                else {}
            )
            invisible = (
                TestProductCapabilityContractMatrix._static_modifier_true(
                    field_node.get("invisible")
                )
                or TestProductCapabilityContractMatrix._static_modifier_true(
                    modifiers.get("invisible")
                )
            )
            if (
                field
                and field.type in {"many2one", "one2many", "many2many"}
                and name not in (
                    TestProductCapabilityContractMatrix.COLLABORATION_RELATION_FIELDS
                )
                and not invisible
                and getattr(view, "configuration_visibility", {}).get(name) is not False
                and not in_x2many
            ):
                readonly = (
                    TestProductCapabilityContractMatrix._static_modifier_true(
                        field_node.get("readonly")
                    )
                    or TestProductCapabilityContractMatrix._static_modifier_true(
                        modifiers.get("readonly")
                    )
                )
                native_fields.setdefault(name, []).append({
                    "field": field,
                    "domain": str(field_node.get("domain") or "").strip(),
                    "context": str(field_node.get("context") or "").strip(),
                    "readonly": readonly,
                    "options": str(field_node.get("options") or ""),
                })
        contract_fields = {}

        def collect(nodes):
            for node in nodes or []:
                if not isinstance(node, dict):
                    continue
                if node.get("type") == "field":
                    field_info = node.get("fieldInfo") or {}
                    modifiers = node.get("modifiers") or {}
                    name = str(
                        node.get("name")
                        or node.get("fieldCode")
                        or field_info.get("name")
                        or ""
                    ).strip()
                    component = node.get("componentConfig") or {}
                    relation_entry = component.get("relationEntry")
                    invisible = (
                        TestProductCapabilityContractMatrix._static_modifier_true(
                            node.get("invisible")
                        )
                        or TestProductCapabilityContractMatrix._static_modifier_true(
                            modifiers.get("invisible")
                        )
                        or TestProductCapabilityContractMatrix._static_modifier_true(
                            (field_info.get("modifiers") or {}).get("invisible")
                        )
                    )
                    if (
                        name
                        and isinstance(relation_entry, dict)
                        and not invisible
                    ):
                        contract_fields.setdefault(name, []).append({
                            "fieldInfo": field_info,
                            "relationEntry": relation_entry,
                            "readonly": (
                                TestProductCapabilityContractMatrix._static_modifier_true(
                                    node.get("readonly")
                                )
                                or TestProductCapabilityContractMatrix._static_modifier_true(
                                    modifiers.get("readonly")
                                )
                                or TestProductCapabilityContractMatrix._static_modifier_true(
                                    (field_info.get("modifiers") or {}).get(
                                        "readonly"
                                    )
                                )
                            ),
                        })
                collect(node.get("children"))

        collect(
            (contract.get("layoutContract") or {}).get("containerTree") or []
        )
        for name, visible in getattr(view, "configuration_visibility", {}).items():
            if visible is False and name in contract_fields:
                raise AssertionError("configured hidden field %s is still exposed" % name)
        observed = 0
        for name, native_occurrences in native_fields.items():
            contract_occurrences = contract_fields.get(name)
            if not contract_occurrences:
                raise AssertionError(
                    "native relation field %s has no Contract V2 relation entry; fieldPresent=%r"
                    % (name, name in contract_fields)
                )
            if len(native_occurrences) != len(contract_occurrences):
                raise AssertionError(
                    "native relation field %s occurrence count drifted: native=%s contract=%s"
                    % (name, len(native_occurrences), len(contract_occurrences))
                )
            for occurrence_index, (native, contract_field) in enumerate(
                zip(native_occurrences, contract_occurrences)
            ):
                field = native["field"]
                relation_model = str(field.comodel_name or "").strip()
                if relation_model not in env:
                    raise AssertionError(
                        "native relation target %s for %s is not registered"
                        % (relation_model, name)
                    )
                field_info = contract_field["fieldInfo"]
                entry = contract_field["relationEntry"]
                if (
                    str(field_info.get("relation") or "").strip()
                    != relation_model
                    or str(entry.get("model") or "").strip() != relation_model
                ):
                    raise AssertionError(
                        "relation identity %s[%s] drifted: fieldInfo=%r relationEntry=%r expected=%s"
                        % (
                            name,
                            occurrence_index,
                            field_info.get("relation"),
                            entry.get("model"),
                            relation_model,
                        )
                    )
                target = env[relation_model]
                target_can_read = bool(
                    target.check_access_rights("read", raise_exception=False)
                )
                if entry.get("can_read") is not target_can_read:
                    raise AssertionError(
                        "relation read capability %s[%s]=%r != target ACL %r"
                        % (
                            name,
                            occurrence_index,
                            entry.get("can_read"),
                            target_can_read,
                        )
                    )
                if entry.get("can_create") is True:
                    if not target.check_access_rights(
                        "create", raise_exception=False
                    ):
                        raise AssertionError(
                            "relation create capability %s[%s] exceeds target ACL"
                            % (name, occurrence_index)
                        )
                    if native["readonly"] or contract_field["readonly"]:
                        raise AssertionError(
                            "readonly relation occurrence %s[%s] advertises create capability"
                            % (name, occurrence_index)
                        )
                if native["domain"] and not isinstance(entry.get("domain"), list):
                    raise AssertionError(
                        "relation field %s[%s] native domain is not projected"
                        % (name, occurrence_index)
                    )
                observed += 1
        return observed

    @staticmethod
    def _assert_native_action_alignment(env, contract, action, menu, model):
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
        if menu:
            if not any(
                row.get("kind") == "menu"
                and row.get("menuId") == menu.id
                and row.get("menuXmlId") == menu.get_external_id().get(menu.id, "")
                for row in entry_refs
                if isinstance(row, dict)
            ):
                raise AssertionError(
                    "contract does not carry the requested menu entry"
                )
        view_set = native.get("viewSet") or {}
        ordered_views = view_set.get("orderedViews") or []
        if not ordered_views:
            raise AssertionError("contract has no ordered native views")
        contract_views = {}
        contract_view_types = set()
        for row in ordered_views:
            view_type = str(row.get("viewType") or "")
            view_id = int(row.get("viewId") or 0)
            if not view_type:
                raise AssertionError("contract view type is missing: %r" % row)
            view = (env["ir.ui.view"].browse(view_id).exists() if view_id
                    else TestProductCapabilityContractMatrix._native_view(env, action, view_type))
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
        expected_order = ["tree" if row[1] == "list" else row[1] for row in action.views]
        if [row.get("viewType") for row in ordered_views] != expected_order:
            raise AssertionError("contract view order/set disagrees with effective action views")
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

    def _audit_native_context_regression_entries(self):
        actor = self.env(user=self.audit_user.id, su=False)
        for action_xmlid in ("smart_construction_core.action_sc_my_work",
                             "smart_construction_core.action_project_dashboard",
                             "account.action_move_journal_line",
                             "smart_construction_core.action_sc_customer_partner",
                             "smart_construction_core.action_sc_supplier_partner"):
            action = actor.ref(action_xmlid)
            with self.subTest(action=action_xmlid):
                try:
                    contract = self._contract_for(actor, action, None, "form")
                    if action.res_model == "res.partner":
                        native = self._native_view(actor, action, "form")
                        self._assert_relation_alignment(actor, actor[action.res_model], native, contract)
                except AssertionError as exc:
                    native = self._native_view(actor, action, "form")
                    contexts = [(node.get("name"), node.get("context")) for node in native._get_combined_arch().iter("field") if node.get("context")]
                    raise AssertionError("%s; native configuration contexts=%r" % (exc, contexts)) from exc

    def _audit_all_product_handling_capabilities_align_with_contract_facts(self):
        all_rows, rows = self._matrix_rows()
        self.assertTrue(all_rows, "formal product entry matrix is unavailable")

        actor = self.env(user=self.audit_user.id)
        issues = []
        observed = []
        for row in rows:
            entry = row["menu_xmlid"]
            menu_declared = not entry.startswith("action:")
            try:
                menu = (
                    actor.ref(entry, raise_if_not_found=False)
                    if menu_declared
                    else False
                )
                if menu_declared and (
                    not menu or menu._name != "ir.ui.menu"
                ):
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
                if menu and menu.action != action:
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
                    menu_id=menu.id if menu else 0,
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
                        or int(refs.get("menu_id") or 0) != (menu.id if menu else 0)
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
                            or int(refs.get("menu_id") or 0) != (menu.id if menu else 0)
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
                    "menu_id": menu.id if menu else 0,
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
                    "scope_count": len(all_rows),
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
        self.assertEqual(
            {item["entry"] for item in observed},
            {row["menu_xmlid"] for row in rows},
        )

    def _audit_all_product_action_controls_align_with_native_contract_facts(self):
        all_rows, rows = self._matrix_rows()
        self.assertTrue(all_rows, "formal product entry matrix is unavailable")

        actor = self.env(user=self.audit_user.id)
        issues = []
        observed_entries = []
        observed_buttons = 0
        observed_button_types = {}
        observed_views = 0
        observed_view_types = {}
        observed_relations = 0
        observed_subview_relations = 0
        observed_embedded_widget_names = set()
        observed_search_contracts = 0
        observed_persistence_purposes = {}
        observed_persistence_actions = {}
        observed_native_form_denials = {}
        observed_native_form_denials_by_entry = {}
        observed_action_authority = {
            "native": 0,
            "non_native": 0,
            "channels": {},
        }
        for row in rows:
            entry = row["menu_xmlid"]
            menu_declared = not entry.startswith("action:")
            try:
                menu = (
                    actor.ref(entry, raise_if_not_found=False)
                    if menu_declared
                    else False
                )
                action = actor.ref(
                    row["action_xmlid"], raise_if_not_found=False
                )
                if (menu_declared and not menu) or not action:
                    raise AssertionError("menu or action is missing")
                if menu and menu.action != action:
                    raise AssertionError("menu is not bound to the declared action")
                model = actor[action.res_model]
                from odoo.addons.smart_core.core.navigation_entry_target import (
                    ADMIN_SURFACE_ROUTES,
                    build_web_surface_entry_target,
                )

                declared_target = build_web_surface_entry_target(
                    action.context,
                    menu_id=menu.id if menu else 0,
                    action_id=action.id,
                    model=action.res_model,
                    view_modes=action.view_mode,
                )
                if declared_target.get("type") == "admin_surface":
                    surface = str(declared_target.get("surface") or "").strip()
                    refs = declared_target.get("compatibility_refs") or {}
                    if (
                        not surface
                        or declared_target.get("route")
                        != ADMIN_SURFACE_ROUTES.get(surface)
                        or refs.get("action_id") != action.id
                        or int(refs.get("menu_id") or 0) != (menu.id if menu else 0)
                        or refs.get("model") != action.res_model
                    ):
                        raise AssertionError(
                            "admin surface identity or compatibility refs drifted"
                        )
                    observed_entries.append(entry)
                    continue
                checked_search = False
                # Odoo's effective declarations own the scope, including
                # view types contributed by newly installed native modules.
                view_types = list(dict.fromkeys(
                    "tree" if str(item[1]).strip() == "list" else str(item[1]).strip()
                    for item in action.views if item and len(item) >= 2 and str(item[1]).strip()
                ))
                if not view_types:
                    raise AssertionError("native action has no effective view declarations")
                for view_type in view_types:
                    record = model.with_context(active_test=False).search(
                        [], limit=1
                    ) if view_type == "form" else model.browse()
                    render_profile = (
                        "create"
                        if view_type == "form" and not record
                        else "readonly"
                    )
                    contract = self._contract_for(
                        actor,
                        action,
                        menu,
                        view_type,
                        op="action_open",
                        record_id=record.id if record else 0,
                        render_profile=render_profile,
                    )
                    if view_type == "form":
                        self._assert_contract_record_identity(
                            contract,
                            model=action.res_model,
                            record_id=record.id if record else 0,
                            render_profile=render_profile,
                        )
                    action_authority = self._assert_contract_action_authority(
                        contract
                    )
                    observed_action_authority["native"] += action_authority[
                        "native"
                    ]
                    observed_action_authority["non_native"] += (
                        action_authority["non_native"]
                    )
                    for channel, count in action_authority[
                        "channels"
                    ].items():
                        observed_action_authority["channels"][channel] = (
                            observed_action_authority["channels"].get(
                                channel, 0
                            )
                            + count
                        )
                    native_contract = contract.get("nativeActionContract")
                    if not native_contract:
                        continue
                    ordered_views = (
                        (native_contract.get("viewSet") or {}).get(
                            "orderedViews"
                        )
                        or []
                    )
                    declared_view = next(
                        (
                            item
                            for item in ordered_views
                            if item.get("viewType") == view_type
                        ),
                        None,
                    )
                    view = self._native_view(actor, action, view_type, record_id=record.id if record else 0)
                    if not declared_view or int(declared_view.get("viewId") or 0) != view.id:
                        raise AssertionError("contract %s view identity disagrees with effective Odoo view %s"
                                             % (view_type, view.id))
                    if not checked_search and view_type in {"tree", "kanban"}:
                        self._assert_native_search_alignment(
                            actor, action, contract
                        )
                        checked_search = True
                        observed_search_contracts += 1
                    if view_type == "tree":
                        self._assert_collection_alignment(
                            actor,
                            action,
                            model,
                            view,
                            contract,
                            render_profile=render_profile,
                        )
                    if view_type == "form":
                        render_profile = "edit" if record else "create"
                        editable_contract = self._contract_for(
                            actor,
                            action,
                            menu,
                            view_type,
                            op="action_open",
                            record_id=record.id if record else 0,
                            render_profile=render_profile,
                        )
                        self._assert_contract_record_identity(
                            editable_contract,
                            model=action.res_model,
                            record_id=record.id if record else 0,
                            render_profile=render_profile,
                        )
                        native_form_denials = (
                            self._assert_form_capability_alignment(
                                view,
                                editable_contract,
                                render_profile=render_profile,
                            )
                        )
                        for operation in native_form_denials:
                            observed_native_form_denials[
                                operation
                            ] = (
                                observed_native_form_denials.get(
                                    operation, 0
                                )
                                + 1
                            )
                        if native_form_denials:
                            observed_native_form_denials_by_entry[entry] = (
                                sorted(native_form_denials)
                            )
                        editable_action_authority = (
                            self._assert_contract_action_authority(
                                editable_contract
                            )
                        )
                        observed_action_authority["native"] += (
                            editable_action_authority["native"]
                        )
                        observed_action_authority["non_native"] += (
                            editable_action_authority["non_native"]
                        )
                        for channel, count in editable_action_authority[
                            "channels"
                        ].items():
                            observed_action_authority["channels"][channel] = (
                                observed_action_authority["channels"].get(
                                    channel, 0
                                )
                                + count
                            )
                        persistence_purpose = (
                            self._assert_platform_persistence_alignment(
                                model,
                                editable_contract,
                                render_profile=render_profile,
                            )
                        )
                        if persistence_purpose:
                            observed_persistence_purposes[
                                persistence_purpose
                            ] = (
                                observed_persistence_purposes.get(
                                    persistence_purpose, 0
                                )
                                + 1
                            )
                            persistence_rule = next(
                                rule
                                for rule in (
                                    (editable_contract.get("actionContract") or {}).get(
                                        "actionRuleList"
                                    )
                                    or []
                                )
                                if isinstance(rule, dict)
                                and rule.get("actionId") == "form.save"
                            )
                            observed_persistence_actions[entry] = {
                                "profile": render_profile,
                                "purpose": persistence_purpose,
                                "label": persistence_rule.get("label"),
                                "backend_identity": persistence_rule.get(
                                    "backendIdentity"
                                ),
                            }
                        self._assert_collaboration_alignment(model, contract)
                        observed_relations += self._assert_relation_alignment(
                            actor, model, view, contract
                        )
                        observed_subview_relations += (
                            self._assert_subview_relation_alignment(
                                actor, contract, view
                            )
                        )
                        observed_embedded_widget_names.update(
                            self._assert_embedded_widget_alignment(
                                view, contract
                            )
                        )
                    native_record = (record or model.new({})) if view_type == "form" else None
                    if native_record is not None and model._name == "sc.user.role.assignment" and action.context:
                        native_record = native_record.with_context(**safe_eval(
                            action.context,
                            {
                                "uid": actor.uid,
                                "context": dict(actor.context),
                                "active_id": record.id if record else False,
                                "active_ids": record.ids if record else [],
                                "active_model": model._name,
                            },
                        ))
                    native_buttons = self._native_buttons(view, actor=actor, record=native_record)
                    contract_buttons = self._contract_buttons(contract)
                    contract_by_identity = {
                        (button["type"], button["name"]): button
                        for button in contract_buttons
                    }
                    for button in native_buttons:
                        observed_buttons += 1
                        observed_button_types[button["type"]] = (
                            observed_button_types.get(button["type"], 0) + 1
                        )
                        key = (button["type"], button["name"])
                        contract_button = contract_by_identity.get(key)
                        if not contract_button:
                            raise AssertionError(
                                "%s:%s native button %s:%s is missing from Contract V2; contract identities=%s"
                                % (
                                    entry,
                                    view_type,
                                    button["type"],
                                    button["name"],
                                    sorted({
                                        str(row["rule"].get("backendIdentity") or "")
                                        for row in contract_buttons
                                    }),
                                )
                            )
                        rule = contract_button["rule"]
                        if not str(rule.get("backendIdentity") or "").strip():
                            raise AssertionError(
                                "%s:%s button %s has no backend identity"
                                % (entry, view_type, button["name"])
                            )
                        if button["type"] == "object":
                            method = button["name"]
                            if not callable(getattr(model, method, None)):
                                raise AssertionError(
                                    "%s:%s object button %s is not callable"
                                    % (entry, view_type, method)
                                )
                        elif button["type"] == "action":
                            reference = button["name"]
                            target_action = (actor["ir.actions.actions"].browse(int(reference)).exists()
                                             if reference.isdigit() else actor.ref(reference, raise_if_not_found=False))
                            target_action_id = target_action.id if target_action else 0
                            if not target_action:
                                raise AssertionError(
                                    "%s:%s target action %s is missing"
                                    % (entry, view_type, target_action_id)
                                )
                            target = rule.get("target") or {}
                            target_ref = str(target.get("action_id") or target.get("actionId")
                                             or target.get("action_ref") or target.get("xml_id") or "")
                            resolved = actor.ref(target_ref, raise_if_not_found=False) if target_ref and not target_ref.isdigit() else None
                            contract_target_id = int(target_ref) if target_ref.isdigit() else resolved.id if resolved else 0
                            if contract_target_id != target_action.id:
                                raise AssertionError(
                                    "%s:%s button %s target identity drifted: %r"
                                    % (
                                        entry,
                                        view_type,
                                        button["name"],
                                        target,
                                    )
                                )
                        else:
                            raise AssertionError(
                                "%s:%s unsupported native button type %s"
                                % (entry, view_type, button["type"])
                            )
                    observed_views += 1
                    observed_view_types[view_type] = (
                        observed_view_types.get(view_type, 0) + 1
                    )
                observed_entries.append(entry)
            except Exception as error:
                issue = {
                    "entry": entry,
                    "action_xmlid": row.get("action_xmlid", ""),
                    "reason": str(error),
                }
                if not issues:
                    issue["traceback"] = traceback.format_exc()
                issues.append(issue)
        print(
            "PRODUCT_ACTION_CONTROL_MATRIX="
            + json.dumps(
                {
                    "row_count": len(rows),
                    "scope_count": len(all_rows),
                    "declared_entries": sorted(row["menu_xmlid"] for row in all_rows),
                    "observed_entries": sorted(observed_entries),
                    "coverage_kind": "configured_administrator_native_projection",
                    "excludes": ["role_state_matrix", "business_action_execution"],
                    "view_count": observed_views,
                    "view_types": observed_view_types,
                    "button_count": observed_buttons,
                    "button_types": observed_button_types,
                    "search_contract_count": observed_search_contracts,
                    "persistence_action_purposes": (
                        observed_persistence_purposes
                    ),
                    "persistence_actions": observed_persistence_actions,
                    "native_form_denials": observed_native_form_denials,
                    "native_form_denials_by_entry": (
                        observed_native_form_denials_by_entry
                    ),
                    "action_authority": observed_action_authority,
                    "relation_field_count": observed_relations,
                    "subview_relation_field_count": observed_subview_relations,
                    "embedded_widget_count": len(
                        observed_embedded_widget_names
                    ),
                    "embedded_widgets": sorted(
                        observed_embedded_widget_names
                    ),
                    "issue_count": len(issues),
                    "issues": issues,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        self.assertFalse(
            issues,
            "product action-control contract alignment failed for %s issue(s):\n%s"
            % (len(issues), json.dumps(issues, ensure_ascii=False, indent=2)),
        )
        self.assertEqual(set(observed_entries), {row["menu_xmlid"] for row in rows})
        self.assertGreater(observed_views, 0, "no native views were verified")
        if getattr(self, 'fact_scope', None):
            return
        self.assertGreater(
            len(observed_embedded_widget_names),
            0,
            "representative product matrix did not exercise an embedded native widget",
        )
        self.assertGreater(
            observed_subview_relations,
            0,
            "representative product matrix did not exercise a subview relation field",
        )
        self.assertGreater(
            observed_persistence_purposes.get("save_draft", 0),
            0,
            "representative product matrix did not exercise save_draft",
        )


@tagged("post_install", "-at_install", "sc_gate", "product_capability_contract")
class TestProductCapabilityContractMatrix(ProductCapabilityContractFacts):
    def test_all_product_handling_capabilities_align_with_contract_facts(self):
        self._audit_all_product_handling_capabilities_align_with_contract_facts()

    def test_all_product_action_controls_align_with_native_contract_facts(self):
        self._audit_all_product_action_controls_align_with_native_contract_facts()


@tagged("post_install", "-at_install", "native_context_configuration")
class TestNativeContextConfigurationRegression(ProductCapabilityContractFacts):
    def test_native_context_regression_entries(self):
        self._audit_native_context_regression_entries()
