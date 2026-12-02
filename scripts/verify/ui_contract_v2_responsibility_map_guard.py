#!/usr/bin/env python3
from __future__ import annotations

import ast
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import line_budgets  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs/engineering_convergence/ui_contract_v2_responsibility_map.md"
HANDLER = ROOT / "addons/smart_core/handlers/ui_contract_v2.py"
ADAPTERS = ROOT / "addons/smart_core/handlers/ui_contract_v2_adapters.py"
PROJECTION = ROOT / "addons/smart_core/handlers/ui_contract_v2_projection.py"
AUTHORITY = ROOT / "addons/smart_core/handlers/ui_contract_v2_authority.py"
FORM_STRUCTURE = ROOT / "addons/smart_core/handlers/ui_contract_v2_form_structure.py"
CONSTANTS = ROOT / "addons/smart_core/handlers/ui_contract_v2_constants.py"
CI = ROOT / "make/ci.mk"

REQUIRED_METHODS = [
    "handle",
    "_handle_contract",
    "_dispatch_native_surface_source",
    "_inject_action_window_contract",
    "_inject_business_category_form_policy",
    "_form_structure_governance",
    "_merge_business_list_profile",
    "_hydrate_record_snapshot",
    "_inject_native_group_layout_columns",
    "_handle_scene_contract",
]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""


def _class_method_names(source: str) -> set[str]:
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "UiContractV2Handler":
            return {
                item.name
                for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
    return set()


def main() -> int:
    errors: list[str] = []
    doc = _read(DOC)
    handler = _read(HANDLER)
    adapters = _read(ADAPTERS)
    projection = _read(PROJECTION)
    authority = _read(AUTHORITY)
    form_structure = _read(FORM_STRUCTURE)
    constants = _read(CONSTANTS)
    ci = _read(CI)

    if not doc:
        errors.append(f"missing responsibility map: {DOC.relative_to(ROOT)}")
    if not handler:
        errors.append(f"missing handler: {HANDLER.relative_to(ROOT)}")
    if not adapters:
        errors.append(f"missing adapters: {ADAPTERS.relative_to(ROOT)}")
    if not projection:
        errors.append(f"missing projection helpers: {PROJECTION.relative_to(ROOT)}")
    if not authority:
        errors.append(f"missing authority helpers: {AUTHORITY.relative_to(ROOT)}")
    if not constants:
        errors.append(f"missing constants module: {CONSTANTS.relative_to(ROOT)}")
    if not form_structure:
        errors.append(f"missing form structure builder: {FORM_STRUCTURE.relative_to(ROOT)}")

    for token in [
        "UI Contract V2 Responsibility Map",
        "Current size: 4,871 lines",
        "Stage 3 form layout governance helper split",
        "Stage 6 native source dispatch",
        "Stage 5 Form Structure Builder Split",
        "Stage 6 Native Source Dispatch",
        "## Public Entry Points",
        "## Responsibility Bands",
        "## Current Side-Effect Boundaries",
        "## Do Not Move Yet",
        "## Stage 1 Target",
        "## Stage 2 Target",
        "## Stage 3 Target",
        "## Stage 4 Candidate",
        "## Stage 4 Complete",
        "## Verification Gaps",
        "## Invariants",
        "`UiContractV2Handler.handle`",
        "`ui_contract_v2.py` is locked at `<=3440` lines",
        "`ui_contract_v2.py` is locked at `<=3475` lines",
        "`ui_contract_v2_adapters.py` owns request/result adapters",
        "`ui_contract_v2_adapters.py` also owns pure value builders",
        "`ui_contract_v2_projection.py` owns pure v2 mutation helpers",
        "`ui_contract_v2_projection.py` also owns pure policy/status projection",
        "`ui_contract_v2_projection.py` also owns pure form layout governance helpers",
        "`ui_contract_v2_authority.py` owns contract authority projections",
        "`ui_contract_v2_form_structure.py` owns form structure contract assembly",
        "`ui_contract_v2.py` is locked at `<=4086` lines",
        "Do not move these responsibilities before behavior coverage exists",
        "UiContractV2Handler._handle_contract",
        "`_dispatch_native_surface_source`",
        "PageAssembler",
        "record snapshot hydration",
        "view XML parsing",
        "scene contract source loading",
        "projection-only",
        "must not become the source of business truth",
    ]:
        if token not in doc:
            errors.append(f"responsibility map missing token: {token}")

    if handler:
        line_count = handler.count("\n") + (0 if handler.endswith("\n") else 1)
        # Size is a hint, not a gate: an over-budget handler still passes and
        # only prints where the next extraction should start.
        line_budgets.advise_size(
            "addons/smart_core/handlers/ui_contract_v2.py",
            line_count,
            label="ui_contract_v2.py",
        )
        methods = _class_method_names(handler)
        for name in REQUIRED_METHODS:
            if name not in methods:
                errors.append(f"UiContractV2Handler missing method: {name}")
        for token in [
            "result = self._handle_contract(payload, ctx)",
            "assemble_unified_page_contract_v2(",
            "trim_unified_page_contract_v2(",
            "call_extension_hook_first(",
            "load_scenes_from_db_or_fallback(",
            "class UiContractV2Handler(BaseIntentHandler):",
            "from . import ui_contract_v2_adapters as _adapters",
            "from . import ui_contract_v2_projection as _projection",
            "from . import ui_contract_v2_authority as _authority",
            "from .ui_contract_v2_constants import (",
            "return _adapters.params_from_payload(payload, self.params)",
            "return _adapters.headers_from_request(self.request, _logger)",
            "return _adapters.trim_limit_params(params)",
            "return _adapters.ui_contract_params(params)",
            "_dispatch_native_surface_source(",
            "return _adapters.error_result(",
            "return _adapters.safe_eval_action_value(value, default)",
            "return _adapters.allowed_models_from_hook(env, hook_name)",
            "return _adapters.standard_chatter_actions(",
            "_projection.set_v2_container_tree(contract, container_tree)",
            "_projection.set_v2_widget_status(contract, widget_status)",
            "_projection.set_v2_data_meta(contract, patch)",
            "_projection.replace_v2_contract_content(contract, replacement)",
            "_projection.set_v2_governance_patch(contract, key, patch)",
            "_projection.project_v2_source_policies(",
            "_projection.apply_field_policies_to_v2_status(contract_v2, source_contract)",
            "_projection.ensure_native_layout_widget_status_visible(contract_v2)",
            "return _projection.form_layout_governance(source_contract)",
            "return _projection.form_layout_governance_columns(source_contract, title)",
            "return _projection.form_layout_columns_from_governance(governance, title)",
            "return _projection.form_layout_group_visible_from_governance(governance, title)",
            "_projection.apply_form_layout_governance_to_group(",
            "from . import ui_contract_v2_form_structure as _form_structure",
            "return _form_structure.build_form_structure_contract(",
        ]:
            if token not in handler:
                errors.append(f"ui_contract_v2.py missing orchestration token: {token}")
        # The stored personal list preference is applied exactly once, by the
        # frontend consumer, against the declared preference_policy. The V2
        # handler must stay declaration-only and never reorder the contract
        # with a user's stored choice.
        for forbidden in ["sc.user.view.preference", "user.view.preference"]:
            if forbidden in handler:
                errors.append(
                    "ui_contract_v2.py must not read stored user preferences; "
                    f"found: {forbidden}"
                )

    if adapters:
        for token in [
            "def params_from_payload(",
            "def headers_from_request(",
            "def trim_limit_params(",
            "def ui_contract_params(",
            "def envelope(",
            "def error_result(",
            "def safe_eval_action_value(",
            "def allowed_models_from_hook(",
            "def standard_chatter_actions(",
            "def v2_policy_projection_source_authority(",
            "def v2_policy_projection(",
            "parse_positive_int(",
            "IntentExecutionResult(",
            "call_extension_hook_first(",
        ]:
            if token not in adapters:
                errors.append(f"ui_contract_v2_adapters.py missing token: {token}")

    if projection:
        forbidden_tokens = [
            "from odoo",
            "self.env",
            "call_extension_hook_first",
            ".search(",
            ".browse(",
            "PageAssembler",
            "UiContractHandler",
        ]
        for token in forbidden_tokens:
            if token in projection:
                errors.append(f"ui_contract_v2_projection.py must remain pure; found: {token}")
        for token in [
            "def set_v2_container_tree(",
            "def set_v2_widget_status(",
            "def set_v2_data_meta(",
            "def replace_v2_contract_content(",
            "def set_v2_governance_patch(",
            "def project_v2_source_policies(",
            "def apply_field_policies_to_v2_status(",
            "def ensure_native_layout_widget_status_visible(",
            "def form_layout_governance(",
            "def form_layout_governance_columns(",
            "def form_layout_columns_from_governance(",
            "def form_layout_group_visible_from_governance(",
            "def apply_form_layout_governance_to_group(",
            "_adapters.v2_policy_projection(",
            "set_v2_widget_status(contract_v2, widget_status)",
        ]:
            if token not in projection:
                errors.append(f"ui_contract_v2_projection.py missing token: {token}")

    if authority:
        for token in [
            "def project_action_group_entitlements(",
            "def validate_scene_action_binding(",
            "def resolve_trace_id(",
            "def seal_runtime_contract(",
            "seal_unified_page_contract(",
            "REASON_ACTION_GROUP_ACCESS_DENIED",
            "REASON_SCENE_ACTION_BINDING_INVALID",
        ]:
            if token not in authority:
                errors.append(f"ui_contract_v2_authority.py missing token: {token}")

    if constants:
        for token in [
            "BUSINESS_OPERATION_FIELD_PRIORITY = (",
            "BUSINESS_FORM_STRUCTURE_INTERNAL_FIELDS = {",
            "LEGACY_VISIBLE_BUSINESS_COLUMN_LABELS_BY_MODEL = {",
            "STANDARD_LOWCODE_COLUMN_LABELS = {",
        ]:
            if token not in constants:
                errors.append(f"ui_contract_v2_constants.py missing token: {token}")

    if form_structure:
        for token in [
            "def build_form_structure_contract(",
            "form_structure_common_fields",
            "form_structure_detail_fields",
            "form_structure_presentation_mode",
            "governed_form_structure",
        ]:
            if token not in form_structure:
                errors.append(f"ui_contract_v2_form_structure.py missing token: {token}")
        for forbidden in ["self.env", "call_extension_hook_first", ".search(", ".browse(", "PageAssembler", "registry["]:
            if forbidden in form_structure:
                errors.append(f"ui_contract_v2_form_structure.py must remain projection-only; found: {forbidden}")

    ci_token = "python3 scripts/verify/ui_contract_v2_responsibility_map_guard.py"
    if ci_token not in ci:
        errors.append("ci.local.quick must run ui_contract_v2_responsibility_map_guard.py")

    if errors:
        print("[ui_contract_v2_responsibility_map_guard] FAIL")
        for error in errors:
            print(f"- {error}")
        return 1
    print("[ui_contract_v2_responsibility_map_guard] PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
