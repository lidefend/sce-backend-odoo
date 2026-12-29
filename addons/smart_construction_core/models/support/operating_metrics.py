# -*- coding: utf-8 -*-
from typing import Dict, Iterable, Optional, Sequence

from odoo import _
from odoo.exceptions import ValidationError


RESERVED_STATES: Sequence[str] = ("submit", "approve", "approved", "done")
# Compatibility aliases: existing callers and public fields historically call
# the reservation amount "paid". New code must use the explicit reserved name.
PAID_STATES: Sequence[str] = RESERVED_STATES
# 已申请口径：包含草稿在内的所有有效申请（不含驳回/取消），用于结算单侧"资金执行"展示。
APPLIED_STATES: Sequence[str] = ("draft", "submit", "approve", "approved", "done")
INVALID_APPLIED_STATES: Sequence[str] = ("rejected", "cancel", "cancelled")


def get_applied_states() -> Sequence[str]:
    """Payment-request states counted as "applied" for settlement fund-tracing display."""
    return APPLIED_STATES


def get_reserved_states() -> Sequence[str]:
    """Payment-request states that reserve settlement capacity."""
    return RESERVED_STATES


def get_paid_states() -> Sequence[str]:
    """Compatibility alias for the historical reservation-state API."""
    return get_reserved_states()


def settlement_reserved_amount_map(
    env,
    settlement_ids: Iterable[int],
    reserved_states: Optional[Sequence[str]] = None,
) -> Dict[int, float]:
    """Aggregate valid payment-request reservations by settlement.

    主表关联按付款申请金额统计；历史多结算单付款申请没有主表结算单，
    需按明细上的本次申请金额分摊到各结算单。
    """
    ids = list(settlement_ids)
    if not ids:
        return {}
    states = tuple(reserved_states or RESERVED_STATES)
    Payment = env["payment.request"].sudo()
    rows = Payment.read_group(
        [
            ("settlement_id", "in", ids),
            ("type", "=", "pay"),
            ("state", "in", states),
        ],
        ["amount:sum"],
        ["settlement_id"],
    )
    res: Dict[int, float] = {}
    for r in rows:
        sid = r.get("settlement_id")
        if sid and isinstance(sid, (list, tuple)) and sid[0]:
            # read_group returns the aggregated field as "amount" (17.0) but some
            # addons expect "amount_sum" style; keep both for compatibility.
            res[sid[0]] = (r.get("amount_sum") or r.get("amount") or 0.0)
    Line = env["payment.request.line"].sudo()
    line_rows = Line.read_group(
        [
            ("settlement_id", "in", ids),
            ("request_id.settlement_id", "=", False),
            ("request_id.type", "=", "pay"),
            ("request_id.state", "in", states),
            ("current_pay_amount", "!=", 0),
        ],
        ["current_pay_amount:sum"],
        ["settlement_id"],
    )
    for r in line_rows:
        sid = r.get("settlement_id")
        if sid and isinstance(sid, (list, tuple)) and sid[0]:
            res[sid[0]] = res.get(sid[0], 0.0) + (
                r.get("current_pay_amount_sum") or r.get("current_pay_amount") or 0.0
            )
    return res


def settlement_paid_map(
    env,
    settlement_ids: Iterable[int],
    paid_states: Optional[Sequence[str]] = None,
) -> Dict[int, float]:
    """Compatibility alias: historical "paid" fields represent reservation."""
    return settlement_reserved_amount_map(env, settlement_ids, reserved_states=paid_states)


def settlement_line_reserved_amount_map(
    env,
    line_ids: Iterable[int],
    reserved_states: Optional[Sequence[str]] = None,
) -> Dict[int, float]:
    """Aggregate payment-request reservations by settlement order line.

    结算行级资金占用：按 payment.request.line.settlement_line_id 汇总本次申请金额
    （current_pay_amount）。仅统计付款类、处于占用状态（submit/approve/approved/done）的申请。
    """
    ids = list(line_ids)
    if not ids:
        return {}
    states = tuple(reserved_states or RESERVED_STATES)
    Line = env["payment.request.line"].sudo()
    rows = Line.read_group(
        [
            ("settlement_line_id", "in", ids),
            ("request_id.type", "=", "pay"),
            ("request_id.state", "in", states),
            ("current_pay_amount", "!=", 0),
        ],
        ["current_pay_amount:sum"],
        ["settlement_line_id"],
    )
    res: Dict[int, float] = {}
    for r in rows:
        sid = r.get("settlement_line_id")
        if sid and isinstance(sid, (list, tuple)) and sid[0]:
            res[sid[0]] = (r.get("current_pay_amount_sum") or r.get("current_pay_amount") or 0.0)
    return res


def settlement_line_applied_amount_map(
    env,
    line_ids: Iterable[int],
    applied_states: Optional[Sequence[str]] = None,
) -> Dict[int, float]:
    """Aggregate applied payment-request amounts by settlement line (includes draft).

    结算行级已申请金额（资金执行展示口径）：含草稿在内的所有有效付款申请，
    不含驳回/取消。用户引入到草稿付款申请后即可在结算单侧看到已申请占用。
    """
    ids = list(line_ids)
    if not ids:
        return {}
    states = tuple(applied_states or APPLIED_STATES)
    Line = env["payment.request.line"].sudo()
    rows = Line.read_group(
        [
            ("settlement_line_id", "in", ids),
            ("request_id.type", "=", "pay"),
            ("request_id.state", "in", states),
            ("current_pay_amount", "!=", 0),
        ],
        ["current_pay_amount:sum"],
        ["settlement_line_id"],
    )
    res: Dict[int, float] = {}
    for r in rows:
        sid = r.get("settlement_line_id")
        if sid and isinstance(sid, (list, tuple)) and sid[0]:
            res[sid[0]] = (r.get("current_pay_amount_sum") or r.get("current_pay_amount") or 0.0)
    return res


def settlement_line_remaining_amount(line) -> float:
    """Remaining reservable capacity of a settlement line, never negative."""
    reserved = settlement_line_reserved_amount_map(line.env, line.ids).get(line.id, 0.0)
    remaining = (line.amount or 0.0) - (reserved or 0.0)
    return max(_currency_round(line.currency_id, remaining), 0.0)


def _currency_rounding(currency) -> float:
    precision = currency.rounding if currency else 0.01
    return precision if precision and precision > 0 else 0.01


def _currency_round(currency, amount: float) -> float:
    return currency.round(amount) if currency else amount


def ensure_payment_settlement_currency_consistency(payment_rec, settlement) -> None:
    """Reject capacity checks when no explicit same-currency fact exists."""
    if not settlement:
        return
    settlement_currency = settlement.currency_id
    payment_currency = payment_rec.currency_id
    if not settlement_currency or not payment_currency or payment_currency != settlement_currency:
        raise ValidationError(_("付款申请币种必须与结算单币种一致；当前流程不提供自动汇率换算。"))

    contracts = payment_rec.contract_id | settlement.contract_id
    mismatched = contracts.filtered(lambda contract: contract.currency_id != settlement_currency)
    if mismatched:
        raise ValidationError(_("合同币种必须与结算单币种一致；当前流程不提供自动汇率换算。"))

    if payment_rec.company_id and settlement.company_id and payment_rec.company_id != settlement.company_id:
        raise ValidationError(_("付款申请公司必须与结算单公司一致。"))


def settlement_payable_base(settlement) -> float:
    """Confirmed-adjustment payment ceiling, rounded in settlement currency."""
    amount = (
        settlement.amount_after_adjustment
        if "amount_after_adjustment" in settlement._fields
        else settlement.amount_total
    )
    return max(_currency_round(settlement.currency_id, amount or 0.0), 0.0)


def settlement_remaining_reservable_amount(settlement, reserved_amount: Optional[float] = None) -> float:
    """Remaining request capacity, never negative, in settlement currency."""
    if reserved_amount is None:
        reserved_amount = settlement_reserved_amount_map(settlement.env, settlement.ids).get(settlement.id, 0.0)
    remaining = settlement_payable_base(settlement) - (reserved_amount or 0.0)
    return max(_currency_round(settlement.currency_id, remaining), 0.0)


def compute_settlement_reservable_excluding_request(
    payment_rec, settlement, current_amount: float, *, evaluation_cache=None
):
    """Return reservation metrics while excluding the request being edited."""
    ensure_payment_settlement_currency_consistency(payment_rec, settlement)
    reserved_states = get_reserved_states()
    # The caller may share a private cache for one read-only evaluation pass.
    # Cache the total reservation, never the request-specific subtraction.
    # Executing native checks without that cache always re-reads current facts.
    cache = evaluation_cache if isinstance(evaluation_cache, dict) else None
    env = payment_rec.env
    key = ("settlement_reserved_total", env.cr, env.uid, env.su,
           tuple(env.context.get("allowed_company_ids") or ()),
           settlement.id, tuple(reserved_states))
    if cache is not None and key in cache:
        reserved = cache[key]
    else:
        reserved = settlement_reserved_amount_map(
            env, [settlement.id], reserved_states=reserved_states,
        ).get(settlement.id, 0.0)
        if cache is not None:
            cache[key] = reserved
    if payment_rec.state in reserved_states:
        reserved -= current_amount or 0.0
    reserved = max(_currency_round(settlement.currency_id, reserved), 0.0)
    return {
        "reserved": reserved,
        "payable_base": settlement_payable_base(settlement),
        "payable": settlement_remaining_reservable_amount(settlement, reserved),
        "precision": _currency_rounding(settlement.currency_id),
    }


def settlement_actual_paid_amount_map(env, settlement_ids: Iterable[int]) -> Dict[int, float]:
    """Aggregate immutable settlement allocations backed by canonical cash facts."""
    ids = list(dict.fromkeys(settlement_ids))
    if not ids:
        return {}
    env["payment.ledger.allocation"].flush_model(
        [
            "settlement_id", "ledger_id", "allocated_amount", "allocation_state",
            "project_id", "company_id", "currency_id", "normalization_state",
        ]
    )
    env["payment.ledger"].flush_model(
        ["state", "project_id", "company_id", "currency_id", "normalization_state"]
    )
    env["sc.settlement.order"].flush_model(
        ["project_id", "company_id", "currency_id"]
    )
    env.cr.execute(
        """
        SELECT allocation.settlement_id, SUM(allocation.allocated_amount)
          FROM payment_ledger_allocation allocation
          JOIN payment_ledger ledger ON ledger.id = allocation.ledger_id
          JOIN sc_settlement_order settlement ON settlement.id = allocation.settlement_id
         WHERE allocation.settlement_id IN %s
           AND allocation.allocation_state = 'allocated'
           AND allocation.normalization_state IN ('normalized', 'legacy_observed_identity')
           AND ledger.state = 'posted'
           AND ledger.normalization_state IN ('normalized', 'legacy_observed_identity')
           AND allocation.project_id = ledger.project_id
           AND allocation.company_id = ledger.company_id
           AND allocation.currency_id = ledger.currency_id
           AND allocation.project_id = settlement.project_id
           AND allocation.company_id = settlement.company_id
           AND allocation.currency_id = settlement.currency_id
         GROUP BY allocation.settlement_id
        """,
        [tuple(ids)],
    )
    return {settlement_id: amount or 0.0 for settlement_id, amount in env.cr.fetchall()}


def contract_actual_paid_amount_map(env, contract_ids: Iterable[int]) -> Dict[int, float]:
    """Aggregate posted actual-payment allocations on their frozen identity slice."""
    ids = list(dict.fromkeys(contract_ids))
    if not ids:
        return {}
    env["payment.ledger.allocation"].flush_model(
        [
            "ledger_id",
            "contract_id",
            "project_id",
            "company_id",
            "currency_id",
            "allocated_amount",
            "allocation_state",
            "normalization_state",
        ]
    )
    env["payment.ledger"].flush_model(
        ["state", "normalization_state", "project_id", "company_id", "currency_id"]
    )
    env["construction.contract"].flush_model(
        ["project_id", "company_id", "currency_id"]
    )
    env.cr.execute(
        """
        SELECT allocation.contract_id, SUM(allocation.allocated_amount)::numeric
          FROM payment_ledger_allocation allocation
          JOIN payment_ledger ledger ON ledger.id = allocation.ledger_id
          JOIN construction_contract contract ON contract.id = allocation.contract_id
         WHERE allocation.contract_id = ANY(%s)
           AND allocation.allocation_state = 'allocated'
           AND allocation.normalization_state IN ('normalized', 'legacy_observed_identity')
           AND ledger.state = 'posted'
           AND ledger.normalization_state IN ('normalized', 'legacy_observed_identity')
           AND allocation.project_id = contract.project_id
           AND allocation.company_id = contract.company_id
           AND allocation.currency_id = contract.currency_id
           AND ledger.project_id = contract.project_id
           AND ledger.company_id = contract.company_id
           AND ledger.currency_id = contract.currency_id
         GROUP BY allocation.contract_id
        """,
        (ids,),
    )
    return {contract_id: amount or 0.0 for contract_id, amount in env.cr.fetchall()}


def contract_actual_received_position_map(env, contract_ids: Iterable[int]) -> Dict[int, Dict[str, float]]:
    """Aggregate income cash only from identity-matched posted treasury facts."""
    ids = list(dict.fromkeys(contract_ids))
    if not ids:
        return {}
    env["sc.treasury.ledger"].flush_model(
        [
            "payment_request_id",
            "state",
            "direction",
            "normalization_state",
            "source_model",
            "source_res_id",
            "project_id",
            "company_id",
            "currency_id",
            "partner_id",
            "amount",
        ]
    )
    env["payment.request"].flush_model(
        [
            "contract_id",
            "project_id",
            "company_id",
            "currency_id",
            "partner_id",
            "terminal_cash_source_model",
            "terminal_cash_source_res_id",
        ]
    )
    env["construction.contract"].flush_model(
        ["project_id", "company_id", "currency_id", "partner_id"]
    )
    env["sc.receipt.income"].flush_model(
        [
            "payment_request_id",
            "treasury_ledger_id",
            "contract_id",
            "state",
            "finance_identity_state",
            "project_id",
            "company_id",
            "currency_id",
            "partner_id",
        ]
    )
    env.cr.execute(
        """
        SELECT request.contract_id,
               SUM(ledger.amount)::numeric AS amount,
               COUNT(ledger.id)::integer AS evidence_count
          FROM sc_treasury_ledger ledger
          JOIN payment_request request ON request.id = ledger.payment_request_id
          JOIN construction_contract contract ON contract.id = request.contract_id
          JOIN sc_receipt_income receipt
            ON receipt.payment_request_id = request.id
           AND receipt.treasury_ledger_id = ledger.id
         WHERE request.contract_id = ANY(%s)
           AND ledger.state = 'posted'
           AND ledger.direction = 'in'
           AND ledger.normalization_state IN ('normalized', 'legacy_observed_identity')
           AND ledger.source_model = 'payment.request'
           AND ledger.source_res_id = request.id
           AND ledger.project_id = contract.project_id
           AND ledger.company_id = contract.company_id
           AND ledger.currency_id = contract.currency_id
           AND ledger.partner_id = contract.partner_id
           AND request.project_id = contract.project_id
           AND request.company_id = contract.company_id
           AND request.currency_id = contract.currency_id
           AND request.partner_id = contract.partner_id
           AND request.terminal_cash_source_model = 'sc.receipt.income'
           AND request.terminal_cash_source_res_id = receipt.id
           AND receipt.contract_id = contract.id
           AND receipt.state IN ('received', 'legacy_confirmed')
           AND receipt.finance_identity_state IN ('normalized', 'legacy_observed_identity')
           AND receipt.project_id = contract.project_id
           AND receipt.company_id = contract.company_id
           AND receipt.currency_id = contract.currency_id
           AND receipt.partner_id = contract.partner_id
         GROUP BY request.contract_id
        """,
        (ids,),
    )
    return {
        contract_id: {"amount": amount or 0.0, "evidence_count": evidence_count or 0}
        for contract_id, amount, evidence_count in env.cr.fetchall()
    }


def contract_execution_position_map(env, contract_ids: Iterable[int]) -> Dict[int, Dict[str, float]]:
    """Return one authoritative execution position for a contract batch."""
    ids = list(dict.fromkeys(contract_ids))
    if not ids:
        return {}
    result = {
        contract_id: {
            "settled": 0.0,
            "invoiced_input": 0.0,
            "invoiced_output": 0.0,
            "received": 0.0,
            "received_evidence_count": 0,
            "paid": 0.0,
        }
        for contract_id in ids
    }

    settlement_rows = env["sc.settlement.order.line"].sudo().read_group(
        [
            ("contract_id", "in", ids),
            ("settlement_id.state", "in", ["approve", "done"]),
        ],
        ["amount:sum"],
        ["contract_id"],
    )
    for row in settlement_rows:
        contract = row.get("contract_id")
        if contract:
            result[contract[0]]["settled"] += row.get("amount_sum", row.get("amount", 0.0)) or 0.0

    adjustment_rows = env["sc.settlement.adjustment"].sudo().read_group(
        [
            ("contract_id", "in", ids),
            ("state", "in", ["confirmed", "legacy_confirmed"]),
            ("active", "=", True),
        ],
        ["signed_amount:sum"],
        ["contract_id"],
    )
    for row in adjustment_rows:
        contract = row.get("contract_id")
        if contract:
            result[contract[0]]["settled"] += row.get(
                "signed_amount_sum", row.get("signed_amount", 0.0)
            ) or 0.0

    invoice_rows = env["sc.invoice.registration"].sudo().read_group(
        [
            ("contract_id", "in", ids),
            ("state", "in", ["registered", "legacy_confirmed"]),
            ("active", "=", True),
        ],
        ["amount_total:sum"],
        ["contract_id", "direction"],
        lazy=False,
    )
    for row in invoice_rows:
        contract = row.get("contract_id")
        direction = row.get("direction")
        if contract and direction in ("input", "output"):
            result[contract[0]][f"invoiced_{direction}"] += row.get(
                "amount_total_sum", row.get("amount_total", 0.0)
            ) or 0.0

    for contract_id, received in contract_actual_received_position_map(env, ids).items():
        result[contract_id]["received"] = received["amount"]
        result[contract_id]["received_evidence_count"] = received["evidence_count"]

    for contract_id, amount in contract_actual_paid_amount_map(env, ids).items():
        result[contract_id]["paid"] = amount
    return result


def settlement_paid_payable_map(env, settlement_ids: Iterable[int], amount_total_map: Optional[Dict[int, float]] = None, paid_states: Optional[Sequence[str]] = None) -> Dict[int, Dict[str, float]]:
    """Compatibility response: ``paid`` is reserved payment-request amount."""
    ids = list(settlement_ids)
    if not ids:
        return {}
    paid_map = settlement_reserved_amount_map(env, ids, reserved_states=paid_states)
    amount_total_map = amount_total_map or {}
    if not amount_total_map:
        totals = env["sc.settlement.order"].sudo().browse(ids)
        amount_total_map = {rec.id: settlement_payable_base(rec) for rec in totals}

    res: Dict[int, Dict[str, float]] = {}
    for sid in ids:
        paid = paid_map.get(sid, 0.0)
        total = amount_total_map.get(sid, 0.0) or 0.0
        res[sid] = {"paid": paid, "payable": max(total - paid, 0.0)}
    return res


def compute_payment_payable_excluding_self(payment_rec, *, evaluation_cache=None):
    """
    计算当前付款申请所在结算单的已付/可付口径，排除自身，避免自我误伤。
    返回 {'paid': x, 'payable': y, 'precision': rounding}
    """
    settle = payment_rec.settlement_id.sudo()
    if not settle:
        return {"paid": 0.0, "reserved": 0.0, "payable": 0.0, "precision": 0.01}

    metrics = compute_settlement_reservable_excluding_request(
        payment_rec,
        settle,
        payment_rec.amount or 0.0,
        evaluation_cache=evaluation_cache,
    )
    metrics["paid"] = metrics["reserved"]
    return metrics
