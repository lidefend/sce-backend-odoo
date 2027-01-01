#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import line_budgets  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
CORE_EXTENSION = ROOT / "addons/smart_construction_core/core_extension.py"
ROWS = ROOT / "addons/smart_construction_core/core_extension_system_init_rows.py"
DICTIONARY_MODEL = ROOT / "addons/smart_construction_core/models/support/base_dictionary.py"
CI = ROOT / "make/ci.mk"



def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""


def _install_odoo_stub() -> None:
    """Stub just enough of the Odoo package tree to import the rows module.

    The rows module consumes the single dictionary scope vocabulary from
    ``smart_core.core.dictionary_scope_projection``; that leaf module is loaded
    for real (it is pure Python) so this guard checks the real decision instead
    of a re-declared copy.
    """
    if "odoo" in sys.modules:
        return
    odoo = types.ModuleType("odoo")
    fields_module = types.SimpleNamespace(Datetime=types.SimpleNamespace(now=lambda: "2026-07-14 00:00:00"))
    odoo.fields = fields_module
    exceptions = types.ModuleType("odoo.exceptions")
    exceptions.AccessError = type("AccessError", (Exception,), {})
    sys.modules["odoo"] = odoo
    sys.modules["odoo.exceptions"] = exceptions

    projection_path = ROOT / "addons" / "smart_core" / "core" / "dictionary_scope_projection.py"
    spec = importlib.util.spec_from_file_location(
        "odoo.addons.smart_core.core.dictionary_scope_projection", projection_path
    )
    assert spec is not None and spec.loader is not None
    projection = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = projection
    spec.loader.exec_module(projection)

    for package_name in (
        "odoo.addons",
        "odoo.addons.smart_core",
        "odoo.addons.smart_core.core",
        "odoo.addons.smart_construction_core",
        "odoo.addons.smart_construction_core.services",
    ):
        package = types.ModuleType(package_name)
        package.__path__ = []
        sys.modules[package_name] = package
    odoo.addons = sys.modules["odoo.addons"]
    sys.modules["odoo.addons.smart_core"].core = sys.modules["odoo.addons.smart_core.core"]
    sys.modules["odoo.addons.smart_core.core"].dictionary_scope_projection = projection
    sys.modules["odoo.addons.smart_construction_core.services"].__path__ = [
        str(ROOT / "addons/smart_construction_core/services"),
    ]


def _load(path: Path, name: str):
    _install_odoo_stub()
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"unable to load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeCompany:
    id = 7
    name = "示例企业"


class _FakeUser:
    id = 11
    company_id = _FakeCompany()


class _FakeModel:
    def __init__(self, fields: set[str], rows: list[dict]):
        self._fields = fields
        self._rows = rows

    def sudo(self):
        return self

    def search_read(self, domain, fields, limit=6, order=None):
        del order
        operators = {"|", "&"}

        def parse(index):
            token = domain[index]
            if isinstance(token, str) and token in operators:
                left, next_index = parse(index + 1)
                right, next_index = parse(next_index)
                return (token, left, right), next_index
            return token, index + 1

        expressions = []
        index = 0
        while index < len(domain):
            expression, index = parse(index)
            expressions.append(expression)

        def matches(row, expression):
            if expression[0] == "|":
                return matches(row, expression[1]) or matches(row, expression[2])
            if expression[0] == "&":
                return matches(row, expression[1]) and matches(row, expression[2])
            field_name, operator, expected = expression
            actual = row.get(field_name)
            if (
                isinstance(actual, (list, tuple))
                and actual
                and isinstance(actual[0], int)
            ):
                actual = actual[0]
            if operator == "=":
                return actual == expected
            if operator == "in":
                return actual in expected
            return True

        rows = [
            row for row in self._rows
            if all(matches(row, expression) for expression in expressions)
        ]
        if limit is not None:
            rows = rows[:limit]
        return [
            {field: row.get(field) for field in fields if field in row}
            for row in rows
        ]


class _FakeEnv(dict):
    user = None


class _FakeAuthorityUser:
    """A principal whose company authority is the only delivery entitlement."""

    def __init__(self, company_ids):
        self._company_ids = list(company_ids)

    def _sc_data_company_ids(self):
        return list(self._company_ids)


def main() -> int:
    errors: list[str] = []
    core_text = _read(CORE_EXTENSION)
    rows_text = _read(ROWS)
    dictionary_model_text = _read(DICTIONARY_MODEL)
    ci_text = _read(CI)

    if not core_text:
        errors.append(f"missing core extension file: {CORE_EXTENSION.relative_to(ROOT)}")
    if not rows_text:
        errors.append(f"missing system init rows module: {ROWS.relative_to(ROOT)}")
    if not dictionary_model_text:
        errors.append(f"missing dictionary model: {DICTIONARY_MODEL.relative_to(ROOT)}")

    if core_text:
        line_count = len(core_text.splitlines())
        line_budgets.advise_size("addons/smart_construction_core/core_extension.py", line_count, label="core_extension.py")
        for token in [
            "core_extension_system_init_rows as _system_init_rows",
            "return _system_init_rows.as_text(value)",
            "return _system_init_rows.safe_search_read(env, model_name, domain, fields, limit=limit)",
            "return _system_init_rows.model_has_field(env, model_name, field_name)",
            "return _system_init_rows.build_enterprise_enablement_contract(env, user)",
            "return _system_init_rows.build_task_action_rows(env, user)",
            "return _system_init_rows.build_payment_action_rows(env)",
            "return _system_init_rows.build_risk_action_rows(env)",
            "return _system_init_rows.build_project_action_rows(env, user)",
            "return _system_init_rows.dictionary_fields(env)",
            "return _system_init_rows.build_role_entry_contract_rows(env)",
            "return _system_init_rows.build_home_block_contract_rows(env)",
            "return _system_init_rows.apply_system_init_profile_overrides(data)",
        ]:
            if token not in core_text:
                errors.append(f"core_extension.py missing system-init row split token: {token}")
        for forbidden in ("from odoo import fields", "from odoo.exceptions import AccessError"):
            if forbidden in core_text:
                errors.append(f"core_extension.py must not keep row-builder implementation import: {forbidden}")

    if rows_text:
        for token in [
            "def as_text(",
            "def safe_search_read(",
            "def model_has_field(",
            "def step_status_label(",
            "def build_enterprise_enablement_contract(",
            "def build_task_action_rows(",
            "def build_payment_action_rows(",
            "def build_risk_action_rows(",
            "def build_project_action_rows(",
            "def dictionary_fields(",
            "def build_role_entry_contract_rows(",
            "def build_home_block_contract_rows(",
            "def apply_system_init_profile_overrides(",
            '"brand_name": "智能施工企业管理平台"',
            '"build_urgent_capability_tokens"',
            "model.search_read(",
            "fields.Datetime.now()",
        ]:
            if token not in rows_text:
                errors.append(f"system init rows module missing token: {token}")
        for forbidden in (".write(", ".create(", ".unlink(", "requests.", "register_", "env.cr", "commit("):
            if forbidden in rows_text:
                errors.append(f"system init rows module must remain read-side row assembly; forbidden token: {forbidden}")

    if dictionary_model_text:
        for token in (
            "('role_entry', '角色入口配置')",
            "('home_block', '首页区块配置')",
            "scope_type = fields.Selection([",
            "scope_ref = fields.Char('范围标识', index=True)",
            "value_json = fields.Json('配置值', default=dict)",
        ):
            if token not in dictionary_model_text:
                errors.append(f"dictionary contract model missing token: {token}")

    if "python3 scripts/verify/construction_core_extension_system_init_rows_split_guard.py" not in ci_text:
        errors.append("ci.local.quick must run construction_core_extension_system_init_rows_split_guard.py")

    if not errors:
        rows = _load(ROWS, "construction_core_extension_system_init_rows_under_guard")
        if rows.as_text({"zh_CN": " 项目 "}) != "项目":
            errors.append("as_text must preserve localized text normalization")
        enterprise_env = _FakeEnv()
        enterprise_env.company = _FakeCompany()
        enterprise = rows.build_enterprise_enablement_contract(enterprise_env, _FakeUser())
        if enterprise.get("mainline", {}).get("current_company_id") != 7:
            errors.append("enterprise enablement rows must preserve company id")
        steps = enterprise.get("mainline", {}).get("steps") or []
        if not steps or any(
            step.get("load_mode") != "on_demand"
            or step.get("read_intent") != "enterprise.initialization.domain.get"
            for step in steps
        ):
            errors.append("enterprise enablement must declare on-demand diagnosis for all domains")
        env = _FakeEnv({
            "sc.dictionary": _FakeModel(
                {
                    "code", "name", "value_json", "sequence", "scope_type",
                    "scope_ref", "company_id",
                },
                [
                    {
                        "type": "role_entry", "active": True, "code": "role.menu",
                        "scope_type": "role", "scope_ref": "pm",
                        "company_id": [7, "示例企业"],
                        "value_json": {"entry_type": "menu"}, "sequence": 2,
                    },
                    {"type": "home_block", "active": True, "code": "home.block", "scope_type": "global", "value_json": {"is_enabled": True}, "sequence": 1},
                ],
            ),
            "project.task": _FakeModel(
                {"id", "name", "project_id", "sc_state", "date_deadline", "write_date", "user_id"},
                [{"id": 3, "name": "跟进", "project_id": [9, "项目A"], "sc_state": "in_progress"}],
            ),
            "payment.request": _FakeModel(
                {"id", "name", "project_id", "state", "amount", "date_request", "write_date"},
                [{"id": 4, "name": "付款", "project_id": [9, "项目A"], "state": "draft", "amount": 12}],
            ),
            "project.project": _FakeModel(
                {"id", "name", "health_state", "lifecycle_state", "write_date", "user_id", "manager_id"},
                [{"id": 5, "name": "项目A", "health_state": "risk", "lifecycle_state": "draft", "active": True}],
            ),
        })
        env.user = _FakeAuthorityUser([7])
        if not rows.build_task_action_rows(env, _FakeUser()):
            errors.append("task action rows must be built from read-side rows")
        if rows.build_payment_action_rows(env)[0].get("amount") != 12:
            errors.append("payment action rows must preserve amount")
        if rows.build_project_action_rows(env, _FakeUser())[0].get("status") != "urgent":
            errors.append("project action rows must preserve risk status")
        if rows.build_role_entry_contract_rows(env)[0].get("role_code") != "pm":
            errors.append("role entry rows must preserve role-scoped dictionary entries")
        if rows.build_home_block_contract_rows(env)[0].get("blocks") != ["home.block"]:
            errors.append("home block rows must preserve enabled global blocks")
        # A company-level row is delivered for the caller's authorized company
        # and withheld from everyone else; the bucket decision is not re-derived
        # from a scope name here.
        company_rows = [
            {
                "type": "role_entry",
                "active": True,
                "code": "company.menu",
                "scope_type": "company",
                "scope_ref": "7",
                "value_json": {"entry_type": "menu"},
                "sequence": 1,
            },
        ]
        company_fields = {
            "code", "name", "value_json", "sequence",
            "scope_type", "scope_ref", "company_id",
        }
        unauthorized_env = _FakeEnv({"sc.dictionary": _FakeModel(company_fields, company_rows)})
        if rows.build_role_entry_contract_rows(unauthorized_env):
            errors.append("company-scoped rows must not be delivered without company authority")
        authorized_env = _FakeEnv({"sc.dictionary": _FakeModel(company_fields, company_rows)})
        authorized_env.user = _FakeAuthorityUser([7])
        delivered_keys = [
            entry.get("entry_key")
            for group in rows.build_role_entry_contract_rows(authorized_env)
            for entry in (group.get("entries") or [])
        ]
        if delivered_keys != ["company.menu"]:
            errors.append("company-scoped rows must be delivered for the caller's authorized company")
        crowded_rows = [
            {
                "type": "role_entry",
                "active": True,
                "code": "foreign.%03d" % index,
                "scope_type": "role",
                "scope_ref": "pm",
                "company_id": [999, "其他企业"],
                "value_json": {"entry_type": "menu"},
                "sequence": 1,
            }
            for index in range(205)
        ] + [{
            "type": "role_entry",
            "active": True,
            "code": "company.menu",
            "scope_type": "role",
            "scope_ref": "pm",
            "company_id": [7, "示例企业"],
            "value_json": {"entry_type": "menu"},
            "sequence": 30,
        }]
        crowded_env = _FakeEnv({
            "sc.dictionary": _FakeModel(company_fields, crowded_rows),
        })
        crowded_env.user = _FakeAuthorityUser([7])
        crowded_keys = [
            entry.get("entry_key")
            for group in rows.build_role_entry_contract_rows(crowded_env)
            for entry in (group.get("entries") or [])
        ]
        if crowded_keys != ["company.menu"]:
            errors.append(
                "authorized delivery was starved by rows from unauthorized companies"
            )
        foreign_env = _FakeEnv({"sc.dictionary": _FakeModel(company_fields, company_rows)})
        foreign_env.user = _FakeAuthorityUser([999])
        if rows.build_role_entry_contract_rows(foreign_env):
            errors.append("company-scoped rows must never be delivered for another company")
        legacy_env = _FakeEnv({
            "sc.dictionary": _FakeModel(
                {"code", "name", "sequence"},
                [],
            ),
        })
        if rows.dictionary_fields(legacy_env) != ["code", "name", "sequence"]:
            errors.append("dictionary fields must remain compatible with a pre-contract dictionary registry")
        if rows.build_role_entry_contract_rows(legacy_env) or rows.build_home_block_contract_rows(legacy_env):
            errors.append("pre-contract dictionary registries must fail closed without synthetic role or home facts")
        data = rows.apply_system_init_profile_overrides({"ext_facts": {}})
        ext_facts = data.get("ext_facts") or {}
        workspace = ext_facts.get("workspace_keyword_overrides") or {}
        page_texts = (ext_facts.get("page_profile_overrides") or {}).get("page_texts") or {}
        if workspace.get("business_action_scene_labels", {}).get("finance.payment_requests") != "支付申请":
            errors.append("system init profile overrides must preserve payment scene label")
        if "risk" not in workspace.get("token_sets", {}).get("build_urgent_capability_tokens", []):
            errors.append("system init profile overrides must preserve urgent token sets")
        if page_texts.get("login", {}).get("brand_name") != "智能施工企业管理平台":
            errors.append("system init profile overrides must preserve login brand text")
        if page_texts.get("action", {}).get("primary_action_contract") != "处理合同待办":
            errors.append("system init profile overrides must preserve action page contract text")

    if errors:
        print("[construction_core_extension_system_init_rows_split_guard] FAIL")
        for error in errors:
            print(f"- {error}")
        return 1
    print("[construction_core_extension_system_init_rows_split_guard] PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
