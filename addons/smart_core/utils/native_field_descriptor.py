# -*- coding: utf-8 -*-
"""Pure canonical projection for Odoo field metadata used by native contracts."""


def project_declared_field_temporal(field_type):
    normalized = str(field_type or "").strip().lower()
    if normalized == "date":
        return {"kind": "date", "timezoneAuthority": "not_applicable"}
    if normalized == "datetime":
        return {"kind": "datetime", "timezoneAuthority": "user"}
    return None


def project_native_field_descriptor(
    field_name,
    metadata=None,
    *,
    label=None,
    widget=None,
    preserve_extra=False,
):
    meta = metadata if isinstance(metadata, dict) else {}
    field_type = str(meta.get("type") or meta.get("ttype") or "char").strip().lower()
    resolved_label = str(label or meta.get("string") or meta.get("label") or field_name).strip()
    resolved_widget = str(meta.get("widget") or "" if widget is None else widget).strip()
    out = dict(meta) if preserve_extra else {}
    out.update({
        "name": str(field_name or "").strip(),
        "label": resolved_label,
        "type": field_type,
        "required": bool(meta.get("required", False)),
        "readonly": bool(meta.get("readonly", False)),
        "invisible": bool(meta.get("invisible", False)),
        "help": str(meta.get("help") or ""),
        "sc_ui_usage": meta.get("sc_ui_usage", "fact"),
        "widget": resolved_widget,
        "domain": meta.get("domain", []),
        "context": meta.get("context", {}),
        "selection": meta.get("selection", []),
        "colspan": int(meta.get("col", 1)) if str(meta.get("col", "")).isdigit() else 1,
    })
    if meta.get("relation"):
        out["relation"] = meta.get("relation")
    if meta.get("relation_field"):
        out["relation_field"] = meta.get("relation_field")
    if field_type == "many2one_reference":
        model_field = str(meta.get("model_field") or "").strip()
        if model_field:
            out["model_field"] = model_field
        else:
            out.pop("model_field", None)
    if field_type in {"float", "monetary"}:
        digits = meta.get("digits")
        if isinstance(digits, (list, tuple)) and len(digits) == 2:
            out["digits"] = list(digits)
        else:
            out.pop("digits", None)
    if field_type == "monetary":
        out["currency_field"] = str(meta.get("currency_field") or "currency_id").strip()
    temporal = project_declared_field_temporal(field_type)
    if temporal:
        out["temporal"] = temporal
    for key in (
        "change_default",
        "definition_record",
        "definition_record_field",
        "group_operator",
        "searchable",
        "sortable",
        "store",
        "translate",
        "trim",
    ):
        if key in meta:
            out[key] = meta.get(key)
    related = meta.get("related")
    if isinstance(related, (list, tuple)):
        related = [str(item).strip() for item in related if str(item).strip()]
    elif isinstance(related, str) and related.strip():
        related = [related.strip()]
    else:
        related = []
    if related:
        out["related"] = related
    size = meta.get("size")
    if isinstance(size, int) and size > 0:
        out["size"] = size
    return out
