# -*- coding: utf-8 -*-
"""Product-layer contract normalizers for the construction industry module.

This layer owns two facts and nothing else:

* *what a field means* for the fields it declares (``FIELD_SEMANTIC_DECLARATIONS``);
* *the delivery vocabulary* its control hands to the frontend
  (``SEMANTIC_PRESENTATION_VOCABULARY``).

It never names a component.  ``contracts/registry/semantic.yaml`` plus
``contracts/registry/component.yaml`` are the only place a semantic turns into a
component key, and the contract runtime resolves it, so a new business field
needs one declaration line here and no new mapping code on either side.  A
declared semantic the registry does not carry is refused and logged instead of
being rendered as something else (FE-CONTRACT-RUNTIME-01).

Both tables are keyed by *meaning*: this module cannot name a renderer even by
accident, which is what its previous model+field branch did with a literal
component key.
"""
from __future__ import annotations

from typing import Any

from odoo.addons.smart_construction_core import core_extension_contract_helpers as _contract_helpers

_sc_text = _contract_helpers.sc_text
# ``model -> field code -> declared semantic``.  The product layer declares the
# meaning of a field the registry's derivation rules cannot read from its type
# alone; the registry names the component that renders that meaning.
FIELD_SEMANTIC_DECLARATIONS: dict[str, dict[str, str]] = {
    "payment.request": {
        # "从结算单引入明细" and an amount bound to the detail sum are product
        # decisions about this collection, not something ``one2many`` implies.
        "outflow_line_ids": "payment_settlement_detail_collection",
    },
}

ATTACHMENT_ROLE_DECLARATIONS: dict[tuple[str, str], tuple[str, str]] = {
    ("payment.request", "attachment_ids"): (
        "payment_request_evidence",
        "付款申请附件",
    ),
}
# ``semantic -> delivery vocabulary`` handed to that semantic's control.  Every
# word, payload key and server action identity the control uses is declared
# here; the frontend fails closed when one is missing instead of guessing.
SEMANTIC_PRESENTATION_VOCABULARY: dict[str, dict[str, Any]] = {
    "payment_settlement_detail_collection":     {
                    "fieldType": "one2many",
                    "introduceLabel": "从结算单引入",
                    "optionalDetails": {
                        "entryLabel": "按明细填写",
                        "populatedLabel": "付款申请明细",
                        "directAmountMessage": "可直接填写申请金额；添加有效明细后，申请金额按明细合计生成。",
                        "linkedAmountMessage": "申请金额由有效明细的“本次申请”合计生成。",
                        "lastRowRemovalActionLabel": "取消按明细填写",
                        "lastRowRemovalMessage": (
                            "删除最后一条明细后将切回直接填写申请金额；"
                            "最后一次明细合计会保留在申请金额中，请确认后继续。"
                        ),
                    },
                    "amountBinding": {
                        "mode": "sum_when_nonempty",
                        "sourceField": "current_pay_amount",
                        "targetField": "amount",
                        "activeField": "active",
                        "stateField": "amount_uses_details",
                        "rounding": "currency",
                        "emptyBehavior": "preserve_last_total",
                    },
                    "actionModel": "payment.request",
                    "actionMethods": {
                        "search": "action_search_settlement_sources",
                        "preview": "action_preview_settlement_source",
                        "introduce": "action_introduce_settlement_lines",
                    },
                    "introduceDialog": {
                        "purpose": "payment-settlement-introduce",
                        "title": "从结算单引入明细",
                        "description": "选择结算单，勾选结算行并设置申请金额，确认后引入为付款申请明细",
                        "searchPlaceholder": "搜索结算单号 / 名称",
                        "searchActionLabel": "搜索",
                        "searchLoadingLabel": "正在搜索结算单",
                        "searchEmptyLabel": "未找到结算单，请输入关键词搜索",
                        "resultContractLabel": "合同",
                        "resultAmountLabel": "金额",
                        "resultLineCountLabel": "明细",
                        "resultLineCountSuffix": "行",
                        "switchSourceLabel": "换一个结算单",
                        "selectAllLabel": "全选未完全申请的行",
                        "summarySelectedPrefix": "选中",
                        "summaryLineCountSuffix": "行",
                        "summarySettlementAmountLabel": "结算金额",
                        "summaryApplicableAmountLabel": "可申请",
                        "columnLabels": {
                            "name": "名称",
                            "contract": "合同",
                            "settlementAmount": "结算金额",
                            "applied": "已申请",
                            "remaining": "可申请",
                            "state": "状态",
                        },
                        "stateAppliedLabel": "已申请完",
                        "stateApplicableLabel": "可申请",
                        "allAppliedLabel": "该结算单所有明细均已申请完毕",
                        "historyTitle": "历史申请记录",
                        "historyCountSuffix": "笔",
                        "historyExpandLabel": "展开",
                        "historyCollapseLabel": "收起",
                        "ratioModeLabel": "按比例",
                        "amountModeLabel": "按总金额",
                        "ratioPlaceholder": "申请比例 %",
                        "totalPlaceholder": "总申请金额",
                        "ratioHint": "每行申请 = 可申请 * 比例",
                        "amountHint": "按各结算行可申请占比分配",
                        "applyTotalLabel": "本次申请合计",
                        "cancelLabel": "取消",
                        "confirmLabel": "确认引入",
                        "recordRequiredMessage": "请先保存付款申请后再引入明细",
                        "payloadFields": {
                            "record": "payment_request_id",
                            "source": "settlement_id",
                            "sourceLines": "settlement_line_ids",
                            "applyMode": "apply_mode",
                            "ratio": "ratio",
                            "totalAmount": "total_amount",
                            "searchKeyword": "keyword",
                        },
                    },
                },
}


def model_specific_form_contract_policy(payload: dict[str, Any] | None) -> dict[str, list[str]] | None:
    safe_payload = payload if isinstance(payload, dict) else {}
    model = _sc_text(safe_payload.get("model"))
    fields_map = safe_payload.get("fields") if isinstance(safe_payload.get("fields"), dict) else {}
    if model == "sc.general.contract" and "tax_id" in fields_map and "tax_rate" in fields_map:
        return {"remove_fields": ["tax_rate"]}
    return None

def form_field_aliases(payload: dict[str, Any] | None) -> dict[str, str] | None:
    safe_payload = payload if isinstance(payload, dict) else {}
    model = _sc_text(safe_payload.get("model"))
    source = safe_payload.get("source_contract") if isinstance(safe_payload.get("source_contract"), dict) else {}
    fields_map = source.get("fields") if isinstance(source.get("fields"), dict) else {}
    if model == "sc.general.contract" and "tax_id" in fields_map:
        return {"tax_rate": "tax_id"}
    return None
