#!/usr/bin/env python3
"""Static architecture guard for FE-B05's authoritative work workspace."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "addons/smart_construction_core/services/payment_request_work_item_service.py"
COMPONENT = ROOT / "frontend/apps/web/src/components/business/MyWorkApprovalWorkspace.vue"
FORM = ROOT / "frontend/apps/web/src/pages/ContractFormPage.vue"
CONTRACT = ROOT / "addons/smart_construction_core/services/financial_workspace_contract.py"
PROBE = ROOT / "scripts/verify/frontend_my_work_approval_browser.mjs"


def require(text: str, needles: list[str], label: str) -> None:
    missing = [needle for needle in needles if needle not in text]
    if missing:
        raise SystemExit(f"[FAIL] {label}: missing {missing}")


def main() -> int:
    service = SERVICE.read_text(encoding="utf-8")
    component = COMPONENT.read_text(encoding="utf-8")
    form = FORM.read_text(encoding="utf-8")
    contract = CONTRACT.read_text(encoding="utf-8")
    probe = PROBE.read_text(encoding="utf-8")
    if ".sudo(" in service:
        raise SystemExit("[FAIL] payment work projection must not use sudo")
    require(
        service,
        [
            '"todo": "待我处理"',
            '"initiated": "我发起的"',
            "check_access_rights(\"read\"",
            "record.check_access_rule(\"read\")",
            "actor_matches_required_role",
            'return [("company_id", "=", self._active_company_id())]',
        ],
        "payment work projection",
    )
    handler = (ROOT / "addons/smart_construction_core/handlers/my_work_summary.py").read_text(encoding="utf-8")
    require(handler, ['if bool(params.get("product_workspace")):', '"items": []'], "network-safe product workspace branch")
    require(
        component,
        [
            "item.business_type",
            "item.record.label",
            "item.state.label",
            'data-primary-fact-key',
            'data-supplementary-fact-key',
            'data-work-item-full-identity',
            '<dd data-work-item-full-identity>{{ item.record.label }}</dd>',
            "partitionProductMyWorkFacts(item.facts, 1, timeZone.value)",
            "formatProductMyWorkFact(fact, timeZone.value)",
            "ScDisclosure",
            "workspace.presentation.search_placeholder",
            "workspace.presentation.sort_options",
            "prepareProductMyWorkAction",
            "dialogOpen.value = true",
            "executeProjectionRefresh",
            ".work-section { display: grid; gap: 10px; }",
            ".business-type { white-space: nowrap; }",
            "flex: 1; gap: 3px 16px;",
            ".work-card dl.work-card__summary { grid-area: summary; grid-template-columns: minmax(0, 1fr); }",
            "grid-template-areas: 'identity identity' 'title summary' 'disclosure disclosure';",
            ".work-card :deep(.work-card__body) { grid-template-columns: minmax(0, 1fr) auto; align-items: end; }",
            ".work-card__actions { display: flex; max-width: 100%; flex-wrap: wrap; align-self: end; justify-self: end; gap: 8px; }",
            "@media (min-width: 641px) and (max-width: 1200px)",
            ".work-card :deep(.work-card__body) { gap: 12px 16px; }",
            ".work-card__actions { justify-self: start; }",
        ],
        "My Work product component",
    )
    if "executePaymentRequestAction" in component:
        raise SystemExit("[FAIL] product work component must execute the contract-provided intent")
    forbidden_business_fields = ["item.project", "item.contract", "item.settlement", "item.partner", "item.amount"]
    leaked_fields = [field for field in forbidden_business_fields if field in component]
    if leaked_fields:
        raise SystemExit(f"[FAIL] shared product work component reads industry fields directly: {leaked_fields}")
    require(
        contract,
        [
            '"key": "create_payment_request"',
            "check_access_rights(\"create\"",
            'has_group("smart_construction_core.group_sc_cap_finance_user")',
            '"smart_construction_core.menu_sc_user_payment_apply"',
            '"menu_id": int(payment_menu.id)',
            '"default_settlement_id"',
        ],
        "settlement form entry contract",
    )
    if "model === 'payment.request'" in form or 'model === "payment.request"' in form:
        raise SystemExit("[FAIL] generic form contains a payment-request title/render special case")
    require(
        probe,
        [
            "smart_construction_core.menu_sc_my_work",
            "contentKind === 'designed_scene'",
            "new URL(route, BASE_URL).pathname === '/s/my_work.workspace'",
            "data-semantic-component=\"MyWorkView\"",
            "data-my-work-renderer=\"product-workspace\"",
            "data-semantic-component=\"ActionView\"",
            "designed My Work scene rendered through ActionView",
        ],
        "My Work designed scene browser consumption",
    )
    if "page.goto(`${BASE_URL}/my-work`" in probe:
        raise SystemExit("[FAIL] My Work acceptance must enter through the released scene route, not /my-work")
    print("[OK] FE-B05 authoritative work/form/approval guard")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
