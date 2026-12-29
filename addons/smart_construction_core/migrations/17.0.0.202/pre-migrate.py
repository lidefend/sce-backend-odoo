"""Prevent the native group update from invalidating live grants.

Changing an implied edge invalidates provenance on *every* holder, including
holders with a second source for the same effective capability. Their approved
transition must be reconciled before this module upgrade, never inferred.
"""
from odoo.exceptions import UserError


def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        SELECT count(DISTINCT membership.uid)
          FROM ir_model_data AS root
          JOIN res_groups_users_rel AS membership ON membership.gid = root.res_id
          JOIN res_groups_implied_rel AS edge ON edge.gid = root.res_id
          JOIN ir_model_data AS target ON target.res_id = edge.hid
         WHERE root.module = 'smart_construction_core' AND root.model = 'res.groups'
           AND target.module = root.module AND target.model = root.model
           AND (root.name, target.name) IN (
                ('group_sc_cap_contract_user', 'group_sc_cap_settlement_user'),
                ('group_sc_cap_contract_manager', 'group_sc_cap_settlement_manager')
           )
    """)
    affected, = cr.fetchone()
    if affected:
        raise UserError(
            "合同与结算职责拆分涉及 %s 个已有账号。请先核对原生授权来源和有效角色版本，"
            "按审批流程完成人员授权调整后再升级。未自动变更授权。" % affected
        )
