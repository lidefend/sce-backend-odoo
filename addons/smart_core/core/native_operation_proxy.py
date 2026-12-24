"""Single native-operation proxy for generic intent execution.

This module owns mechanism, never product authorization policy. It resolves the
target model and delegates authorization to Odoo ACLs and record rules executed
in the current user environment.
"""
from __future__ import annotations

from typing import Any, Iterable

from odoo.exceptions import MissingError

from .intent_operation_policy import access_mode_for_operation
from .native_tax_totals import validate_native_tax_total_inputs


SOURCE_KIND = "odoo_native_operation_proxy"
SOURCE_AUTHORITIES = ("odoo.orm", "ir.model.access", "ir.rule", "ir.model.fields")
NO_BUSINESS_FACT_AUTHORITY = True

# Closed public surface for generic native execution. Projection, configuration,
# collaboration, file and domain-command intents are deliberately not members.
GENERIC_EXECUTION_INTENTS = frozenset({
    "api.data",
    "api.data.create",
    "api.data.write",
    "api.data.unlink",
    "api.data.batch",
    "api.onchange",
    "execute_button",
})

GENERIC_EXECUTION_SOURCE_KINDS = frozenset({
    "odoo_orm_proxy",
    "odoo_orm_write_proxy",
    "odoo_orm_unlink_proxy",
    "odoo_orm_batch_write_proxy",
    "odoo_onchange_proxy",
    "odoo_model_button_proxy",
})


def source_authority_contract() -> dict[str, Any]:
    return {
        "kind": SOURCE_KIND,
        "authorities": list(SOURCE_AUTHORITIES),
        "projection_only": False,
        "write_proxy": True,
        "native_permission_authority": True,
        "no_business_fact_authority": NO_BUSINESS_FACT_AUTHORITY,
    }


class NativeOperationProxy:
    """Execute generic operations through the caller's native Odoo environment."""

    def __init__(self, env):
        self.env = env

    def resolve_model(self, model_name: str):
        model = str(model_name or "").strip()
        if not model:
            raise MissingError("缺少模型")
        if model not in self.env:
            raise MissingError(f"模型 {model} 不存在")
        return self.env[model]

    def require_model_access(self, model, operation: str) -> None:
        model.check_access_rights(access_mode_for_operation(operation))

    def require_record_access(self, records, operation: str) -> None:
        records.check_access_rule(access_mode_for_operation(operation))

    def resolve_records(
        self,
        model,
        record_ids: Iterable[int],
        operation: str,
        *,
        check_model: bool = True,
    ):
        ids = list(dict.fromkeys(int(record_id) for record_id in record_ids))
        if check_model:
            self.require_model_access(model, operation)
        records = model.browse(ids).exists()
        if set(records.ids) != set(ids):
            raise MissingError("记录不存在")
        self.require_record_access(records, operation)
        return records

    def create(
        self,
        model,
        values: dict[str, Any],
        *,
        dry_run: bool = False,
        check_model: bool = True,
    ):
        if check_model:
            self.require_model_access(model, "create")
        native_values = dict(values or {})
        validate_native_tax_total_inputs(model, native_values, creating=True)
        return None if dry_run else model.create(native_values)

    def write(
        self,
        records,
        values: dict[str, Any],
        *,
        dry_run: bool = False,
        check_model: bool = True,
    ):
        if check_model:
            self.require_model_access(records, "write")
        self.require_record_access(records, "write")
        native_values = dict(values or {})
        validate_native_tax_total_inputs(records, native_values)
        if not dry_run:
            records.write(native_values)
        return records

    def unlink(
        self,
        records,
        *,
        dry_run: bool = False,
        check_model: bool = True,
    ):
        if check_model:
            self.require_model_access(records, "unlink")
        self.require_record_access(records, "unlink")
        if not dry_run:
            records.unlink()
