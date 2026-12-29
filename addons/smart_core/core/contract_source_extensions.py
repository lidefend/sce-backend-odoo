"""P0 compiles source content policies without industry model branches."""
from copy import deepcopy

from .form_configuration_compiler import FormConfigurationError
from .contract_content_extensions import _mapping, _shape
from .native_subview_descriptors import owner_field_nodes

SCHEMA = "contract-source-content/v1"
COLUMN_BINDING = {key: str for key in (
    "display_field", "value_field", "aggregation_field", "data_type", "currency_field",
    "aggregate", "aggregate_label", "sort_field", "filter_field", "export_field",
)}


def validate_source_content(content):
    _mapping(content, {"schema", "authority", "relation_restrictions", "formal_list"}, "source_content")
    if content.get("schema") != SCHEMA or not isinstance(content.get("authority"), str) or not content["authority"].strip():
        raise ValueError("CONTRACT_SOURCE_CONTENT_AUTHORITY_REQUIRED")
    if "relation_restrictions" in content:
        _shape(content["relation_restrictions"], [{"owner_model": str, "field": str, "allow_create": bool, "allow_unlink": bool, "reason_code": str}], "relation_restrictions")
        for row in content["relation_restrictions"]:
            if not row.get("owner_model") or not row.get("field") or type(row.get("allow_create")) is not bool or type(row.get("allow_unlink")) is not bool or not row.get("reason_code"):
                raise ValueError("CONTRACT_SOURCE_CONTENT_INVALID:relation_restrictions")
    if "formal_list" in content:
        policy = content["formal_list"]
        _shape(policy, {"column_value_bindings": dict, "preferences": {"allow_visibility": bool, "allow_order": bool, "allow_width": bool}}, "formal_list")
        if set(policy.get("preferences", {})) != {"allow_visibility", "allow_order", "allow_width"}:
            raise ValueError("CONTRACT_SOURCE_CONTENT_INVALID:preferences")
        for field, binding in policy.get("column_value_bindings", {}).items():
            if not isinstance(field, str) or not field:
                raise ValueError("CONTRACT_SOURCE_CONTENT_INVALID:column_identity")
            _shape(binding, COLUMN_BINDING, "column_value_binding")
            if binding.get("display_field") != field:
                raise ValueError("CONTRACT_SOURCE_CONTENT_INVALID:display_field")


def _restrict_relation(env, source, declaration):
    owner = declaration["owner_model"]
    model = source.get("model") or (source.get("head") or {}).get("model")
    field_name = declaration["field"]
    if model != owner:
        raise FormConfigurationError("CONTRACT_RELATION_OWNER_MISMATCH", field_name)
    field = env[owner]._fields.get(field_name)
    if field is None or field.type not in {"one2many", "many2many"}:
        raise FormConfigurationError("CONTRACT_RELATION_FIELD_MISMATCH", field_name)

    form = (source.get("views") or {}).get("form") or {}
    subviews = form.get("subviews") or {}
    if not isinstance(subviews, dict):
        raise FormConfigurationError("CONTRACT_RELATION_POLICY_GAP", field_name)
    # The V2 assembler binds an occurrence to this form's subview by field name.
    # An absent inline copy is valid. An explicit broken copy is not.
    targets = [subviews[field_name]] if field_name in subviews else []
    for node in owner_field_nodes(form.get("layout")):
        if node.get("name") != field_name:
            continue
        local = []
        for info in (node, node.get("fieldInfo"), node.get("field_info")):
            if info is None:
                continue
            if not isinstance(info, dict):
                raise FormConfigurationError("CONTRACT_RELATION_POLICY_GAP", field_name)
            if info.get("relation") and info["relation"] != field.comodel_name:
                raise FormConfigurationError("CONTRACT_RELATION_OWNER_MISMATCH", field_name)
            if "subview" in info:
                local.append(info["subview"])
        if not local and field_name not in subviews:
            raise FormConfigurationError("CONTRACT_RELATION_POLICY_GAP", field_name)
        targets.extend(local)

    # Field metadata can be more restrictive. It never supplies a missing view.
    descriptor = (source.get("fields") or {}).get(field_name) or {}
    if descriptor.get("relation") and descriptor["relation"] != field.comodel_name:
        raise FormConfigurationError("CONTRACT_RELATION_OWNER_MISMATCH", field_name)
    view_count = len(targets)
    if descriptor.get("subview") is not None:
        targets.append(descriptor["subview"])

    # Validate before tightening so a locked state cannot hide a conflict.
    keys = (("can_create", "allow_create"), ("can_unlink", "allow_unlink"))
    policies_by_view = []
    for target in targets:
        policies = target.get("policies") if isinstance(target, dict) else None
        if not isinstance(policies, dict) or any(type(policies.get(k)) is not bool for k, _ in keys):
            raise FormConfigurationError("CONTRACT_RELATION_POLICY_GAP", field_name)
        policies_by_view.append(policies)
    if len({(p["can_create"], p["can_unlink"]) for p in policies_by_view[:view_count]}) > 1:
        raise FormConfigurationError("CONTRACT_RELATION_POLICY_GAP", field_name)
    for policies in policies_by_view:
        for key, allowed in keys:
            policies[key] = policies[key] and declaration[allowed]
        if not declaration["allow_create"] or not declaration["allow_unlink"]:
            policies["reason_code"] = declaration["reason_code"]


def apply_source_content(env, source, content):
    try:
        validate_source_content(content)
    except ValueError as exc:
        raise FormConfigurationError("CONTRACT_SOURCE_CONTENT_INVALID", "industry_content") from exc
    out = deepcopy(source)
    for declaration in content.get("relation_restrictions", []):
        _restrict_relation(env, out, declaration)
    if "formal_list" in content:
        out = _formal_list(env, out, content["formal_list"])
    return out


def _formal_list(env, data, policy):
    head = data.get("head") if isinstance(data.get("head"), dict) else {}
    try:
        action_id = int(data.get("action_id") or head.get("action_id") or 0)
    except Exception:
        action_id = 0
    list_profile = data.get("list_profile") if isinstance(data.get("list_profile"), dict) else {}
    column_policy = list_profile.get("column_policy") if isinstance(list_profile.get("column_policy"), dict) else {}
    configured_columns = (
        list(list_profile.get("fact_columns") or list_profile.get("columns") or [])
        if str(column_policy.get("reason") or "").strip() == "business_list_config_contract_authoritative"
        else None
    )
    if not action_id:
        raise FormConfigurationError("NATIVE_LIST_ACTION_REQUIRED", "formal_list")
    action = env["ir.actions.act_window"].sudo().browse(action_id)
    if not action.exists() or not action.res_model:
        raise FormConfigurationError("NATIVE_LIST_ACTION_UNAVAILABLE", "formal_list")
    source_model = data.get("model") or head.get("model")
    if source_model != action.res_model:
        raise FormConfigurationError("CONTRACT_SOURCE_MODEL_MISMATCH", "formal_list")
    views = data.get("views") or {}
    surface_carriers = [
        views[key]
        for key in ("tree", "list")
        if isinstance(views.get(key), dict)
    ]
    # The root view_id is the active page surface and may legitimately point to
    # the sibling form while the list family is assembled. Validate the list
    # contract against its own carriers; use the root only when no list carrier
    # exists (for example an explicit native view projection).
    carriers = surface_carriers or [data]
    identities = []
    view_values = []
    for carrier in carriers:
        view_values.extend([carrier.get("view_id"), carrier.get("viewId")])
        for holder in (carrier, carrier.get("meta") or {}, carrier.get("meta_info") or {}):
            identity = holder.get("projection_identity") or {}
            identities.append(identity)
            view_values.append(identity.get("source_view_id"))
    for identity in identities:
        if identity.get("action_id") and int(identity["action_id"]) != action_id:
            raise FormConfigurationError("CONTRACT_SOURCE_ACTION_MISMATCH", "formal_list")
        if identity.get("model") and identity["model"] != source_model:
            raise FormConfigurationError("CONTRACT_SOURCE_MODEL_MISMATCH", "formal_list")
    view_ids = {int(value) for value in view_values if value}
    if len(view_ids) > 1 or any(value <= 0 for value in view_ids):
        raise FormConfigurationError("CONTRACT_SOURCE_VIEW_MISMATCH", "formal_list")
    view_context = {"contract_view_id": next(iter(view_ids))} if view_ids else {}
    try:
        config = env["app.view.config"].with_user(env.user).with_context(
            contract_action_id=action_id, contract_projection_readonly=True, **view_context,
        )
        native = config._safe_get_view_data(action.res_model, "tree")
        if not isinstance(native, dict):
            raise FormConfigurationError("NATIVE_LIST_FACTS_UNAVAILABLE", "formal_list")
        view_contract = config._generate_from_fields_view_get(
            action.res_model, "tree", view_data=native,
        ).with_user(env.user).with_context(
            contract_action_id=action_id, contract_projection_readonly=True,
        ).get_contract_api(filter_runtime=True, check_model_acl=True)
    except Exception as exc:
        raise FormConfigurationError("NATIVE_LIST_CONTRACT_UNAVAILABLE", "formal_list") from exc
    if not isinstance(view_contract, dict):
        raise FormConfigurationError("NATIVE_LIST_CONTRACT_UNAVAILABLE", "formal_list")
    try:
        import xml.etree.ElementTree as ET

        arch = native.get("arch") or ""
        root = ET.fromstring(arch) if arch else None
        if root is None or root.tag not in ("tree", "list"):
            raise FormConfigurationError("NATIVE_LIST_FACTS_UNAVAILABLE", "formal_list")
        fields_get = env[action.res_model].fields_get()
        locked_columns = []
        locked_schema = []
        locked_order = ""
        if root is not None and root.tag in ("tree", "list"):
            locked_order = str(root.get("default_order") or "").strip()
            for node in root.findall("./field[@name]"):
                name = str(node.get("name") or "").strip()
                if not name:
                    continue
                if str(node.get("column_invisible") or "").strip() in {"1", "True", "true"}:
                    continue
                meta = fields_get.get(name)
                if not isinstance(meta, dict) or not meta.get("type"):
                    raise FormConfigurationError("CONTRACT_FIELD_PROJECTION_GAP", name)
                label = str(node.get("string") or meta.get("string") or name)
                locked_columns.append(name)
                locked_schema.append({
                    "name": name,
                    "label": label,
                    "string": label,
                    "type": meta["type"],
                    "widget": node.get("widget") or "",
                    "optional": node.get("optional") or "",
                    "sum": node.get("sum") or "",
                })
                binding = policy.get("column_value_bindings", {}).get(name)
                if binding:
                    for key in ("value_field", "aggregation_field", "currency_field", "sort_field", "filter_field", "export_field"):
                        reference = binding.get(key)
                        if reference and reference not in fields_get:
                            raise FormConfigurationError("CONTRACT_FIELD_BINDING_GAP", name, binding=key)
                    locked_schema[-1].update(binding)
    except FormConfigurationError:
        raise
    except Exception as exc:
        raise FormConfigurationError("NATIVE_LIST_FACTS_UNAVAILABLE", "formal_list") from exc

    locked = dict(data)
    views = dict(locked.get("views") if isinstance(locked.get("views"), dict) else {})
    tree = dict(view_contract)
    if locked_columns:
        tree["columns"] = locked_columns
        tree["columns_schema"] = locked_schema
    if locked_order:
        tree["order"] = locked_order
        tree["default_order"] = locked_order
    if configured_columns is not None:
        # Reapply only declared display changes over the formal native baseline.
        # The existing P0 orchestration remains the configuration interpreter.
        from odoo.addons.smart_core.core.view_orchestrator import ViewOrchestrator

        native_names = {row.get("name") for row in tree.get("columns_schema") or [] if isinstance(row, dict)}
        prior_tree = views.get("tree") or views.get("list") or {}
        tree["columns_schema"] = list(tree.get("columns_schema") or []) + [
            dict(row) for row in prior_tree.get("columns_schema") or []
            if isinstance(row, dict) and row.get("name") in configured_columns and row.get("name") not in native_names
        ]
        declared_names = {row.get("name") for row in tree.get("columns_schema") or [] if isinstance(row, dict)}
        for name in configured_columns:
            if name in declared_names:
                continue
            descriptor = fields_get.get(name)
            if isinstance(descriptor, dict) and descriptor.get("type"):
                tree["columns_schema"].append({**descriptor, "name": name,
                    "label": descriptor.get("string") or name})
                declared_names.add(name)
        missing = [name for name in configured_columns if name not in declared_names]
        if missing:
            raise FormConfigurationError(
                "CONTRACT_COLUMN_PROJECTION_GAP", "formal_list", missing_columns=missing,
            )
        tree = ViewOrchestrator(env).compose(
            tree, model_name=action.res_model, view_type="tree", action_id=action_id,
        )
        schema_by_name = {
            str(row.get("name") or ""): row
            for row in tree.get("columns_schema") or [] if isinstance(row, dict)
        }
        missing = [name for name in configured_columns if name not in schema_by_name]
        if missing:
            raise FormConfigurationError(
                "CONTRACT_COLUMN_PROJECTION_GAP", "formal_list", missing_columns=missing,
            )
        tree["columns"] = configured_columns
        tree["columns_schema"] = [schema_by_name[name] for name in configured_columns]
    governance = dict(tree.get("governance") if isinstance(tree.get("governance"), dict) else {})
    governance["user_confirmed_formal_list_lock"] = {
        "applied": True,
        "action_id": action_id,
        "source": "action_bound_tree_view",
    }
    tree["governance"] = governance
    views["tree"] = tree
    locked["views"] = views

    fields_map = dict(locked.get("fields") if isinstance(locked.get("fields"), dict) else {})
    for row in tree.get("columns_schema") or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        descriptor = dict(fields_map.get(name) if isinstance(fields_map.get(name), dict) else {})
        label = str(row.get("label") or row.get("string") or descriptor.get("string") or name)
        descriptor.update({
            "name": name,
            "string": label,
            "label": label,
            "type": row.get("type") or descriptor.get("type") or "char",
        })
        fields_map[name] = descriptor
    locked["fields"] = fields_map

    columns = [str(col or "").strip() for col in tree.get("columns") or [] if str(col or "").strip()]
    if columns:
        locked["list_profile"] = {
            **(locked.get("list_profile") if isinstance(locked.get("list_profile"), dict) else {}),
            "columns": columns,
            "column_labels": {
                str(row.get("name") or ""): str(row.get("label") or row.get("string") or row.get("name") or "")
                for row in tree.get("columns_schema") or []
                if isinstance(row, dict) and str(row.get("name") or "").strip()
            },
            "preference_policy": {
                "allow_visibility": policy["preferences"]["allow_visibility"],
                "allow_order": policy["preferences"]["allow_order"],
                "allow_width": policy["preferences"]["allow_width"],
                "locked_columns": columns,
                "must_request_columns": columns,
            },
        }
    return locked
