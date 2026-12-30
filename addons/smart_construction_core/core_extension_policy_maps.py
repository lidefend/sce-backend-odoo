# -*- coding: utf-8 -*-
from __future__ import annotations

ROLE_SURFACE_OVERRIDES = {
    # Explicit accounting assignment publishes the existing accounting domain.
    # Never bind accounting_read capability: finance roles inherit it without
    # being assigned the accounting workspace.
    "accounting": {
        "label": "会计账务",
        "landing_scene_candidates": ["workspace.home"],
        "menu_xmlids": ["smart_construction_core.menu_sc_accounting_center"],
        "discover_installed_capabilities": True,
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
    },
    "experience": {
        "label": "体验用户",
        "exclusive_surface": True,
        "landing_scene_candidates": ["workspace.home"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
    },
    "restricted": {
        "label": "受限用户",
        "landing_scene_candidates": ["workspace.home"],
        "menu_xmlids": [],
        "deny_all_navigation": True,
    },
    "project_member": {
        "label": "项目成员",
        "landing_scene_candidates": ["workspace.home", "projects.list", "projects.ledger"],
        "menu_xmlids": [
            "smart_construction_core.menu_sc_project_center",
        ],
        "discover_installed_capabilities": True,
        "role_home_menu_xmlids": [
            "smart_construction_core.menu_sc_workspace_home",
        ],
        "contextual_menu_xmlids": [
            "smart_construction_core.menu_sc_site_documents",
            "smart_construction_core.menu_sc_project_wbs",
            "smart_construction_core.menu_sc_project_kanban",
            "smart_construction_core.menu_sc_quality_issue",
            "smart_construction_core.menu_sc_quality_rectification",
            "smart_construction_core.menu_sc_quality_recheck",
            "smart_construction_core.menu_sc_safety_issue",
            "smart_construction_core.menu_sc_safety_rectification",
            "smart_construction_core.menu_sc_safety_recheck",
        ],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [
            "smart_construction_core.menu_sc_finance_center",
            "smart_construction_core.menu_sc_settlement_center",
            "smart_construction_core.menu_sc_user_payment_apply",
            "smart_construction_core.menu_sc_tax_center",
            "smart_construction_core.menu_sc_hr_center",
            "smart_construction_core.menu_sc_tender_registration",
        ],
        "action_blocklist_xmlids": [
            "smart_construction_core.action_sc_tender_registration",
        ],
        "model_blocklist": [
            "payment.request",
            "sc.payment.execution",
            "sc.settlement.order",
        ],
        "model_prefix_blocklist": [
            "account.",
            "hr.",
            "payment.",
            "sc.finance.",
            "sc.payment.",
            "sc.settlement.",
            "sc.tax.",
        ],
        "group_key_blocklist": [
            "construction.财务中心",
            "construction.税务中心",
            "construction.人事行政",
        ],
        "contextual_action_authorities": [],
    },
    "business_full": {
        "label": "业务全功能",
        "exclusive_surface": True,
        "landing_scene_candidates": ["workspace.home", "projects.list"],
        "discover_installed_capabilities": True,
        "menu_xmlids": [
            "smart_construction_core.menu_sc_root",
        ],
        "role_home_menu_xmlids": [
            "smart_construction_core.menu_sc_workspace_home",
        ],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
        "contextual_action_authorities": [
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_current_account_v1",
                "action_xmlid": "smart_construction_core.action_sc_financing_loan_project_borrow_company",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_current_account_v1",
                "action_xmlid": "smart_construction_core.action_sc_expense_claim_project_repay_company",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_current_account_v1",
                "action_xmlid": "smart_construction_core.action_sc_financing_loan_contractor_project_borrow",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_current_account_v1",
                "action_xmlid": "smart_construction_core.action_sc_expense_claim_contractor_project_repay",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_current_account_v1",
                "action_xmlid": "smart_construction_core.action_sc_fund_account_between_user",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_company_project_refund_v1",
                "action_xmlid": "smart_construction_core.action_sc_expense_claim_deduction_paid_refund",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_company_project_refund_v1",
                "action_xmlid": "smart_construction_core.action_sc_bid_deposit_return",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_company_project_refund_v1",
                "action_xmlid": "smart_construction_core.action_sc_contract_deposit_return",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_company_project_refund_v1",
                "action_xmlid": "smart_construction_core.action_sc_self_funding_registration_refund",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_current_account_v1",
                "action_xmlid": "smart_construction_core.action_sc_finance_project_counterparty_position",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_ledger_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_company_project_refund_v1",
                "action_xmlid": "smart_construction_core.action_sc_finance_project_counterparty_position",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_ledger_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_team_loan_deduction_v1",
                "action_xmlid": "smart_construction_core.action_sc_financing_loan_contractor_project_borrow",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "project.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_team_loan_deduction_v1",
                "action_xmlid": "smart_construction_core.action_sc_expense_claim_deduction_bill",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "project.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_team_loan_deduction_v1",
                "action_xmlid": "smart_construction_core.action_sc_finance_project_counterparty_position",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "project.workspace_handling_route"
            },
        ],
    },
    "business_config_admin": {
        "label": "业务配置管理员",
        "exclusive_surface": False,
        "landing_scene_candidates": ["workspace.home", "enterprise.setup"],
        # Configuration administration is a composable role. Operational
        # handling comes only from independently assigned business roles.
        "discover_installed_capabilities": True,
        "menu_xmlids": [
            "smart_construction_core.menu_sc_root",
            "smart_construction_core.menu_sc_business_config_center",
        ],
        "discover_installed_capabilities": True,
        "role_home_menu_xmlids": [
            "smart_construction_core.menu_sc_workspace_home",
        ],
        "contextual_menu_xmlids": [
            "smart_construction_core.menu_user_role_assignment",
            "smart_construction_core.menu_business_role_change",
        ],
        "contextual_action_authorities": [],
        "admin_menu_xmlids": [
            "smart_construction_core.menu_sc_dictionary",
            "smart_construction_core.menu_sc_project_cost_code",
            "smart_construction_core.menu_sc_project_stage_requirement_items",
            "smart_construction_core.menu_sc_approval_scope",
            "smart_construction_core.menu_business_role",
            "smart_construction_core.menu_business_role_event",
            "smart_construction_core.menu_sc_product_scenario_business_config",
            "smart_construction_core.menu_sc_employee_management",
            "smart_construction_core.menu_sc_runtime_user_management",
            "smart_construction_core.menu_sc_business_config_workbench",
            "smart_construction_core.menu_ui_menu_config_policy_business_config",
            "smart_construction_core.menu_ui_form_field_policy_business_config",
            "smart_construction_core.menu_ui_form_custom_field_wizard_business_config",
            "smart_construction_core.menu_sc_approval_policy",
            "smart_construction_core.menu_sc_product_data_permission_v1",
            "smart_construction_core.menu_sc_product_system_parameter_v1",
            "smart_construction_core.menu_sc_product_numbering_rule_v1",
            "smart_construction_core.menu_sc_enterprise_initialization",
        ],
        "denied_menu_xmlids": [],
        "admin_action_authorities": [
            {
                "action_xmlid": "smart_construction_core.action_business_role_version",
                "menu_xmlid": "smart_construction_core.menu_business_role_version_config",
                "allowed_operation": "write",
                "required_capability": "business_config_admin",
                "context_requirements": {},
                "source": "business_config.role_version_editor",
            },
            {
                "action_xmlid": "smart_construction_core.action_sc_runtime_user_management",
                "menu_xmlid": "smart_construction_core.menu_sc_runtime_user_management",
                "allowed_operation": "write",
                "required_capability": "business_config_admin",
                "context_requirements": {},
                "source": "nav_policy_01.business_config_admin",
            },
            {
                "action_xmlid": "smart_construction_core.action_sc_employee_management",
                "menu_xmlid": "smart_construction_core.menu_sc_employee_management",
                "allowed_operation": "write",
                "required_capability": "business_config_admin",
                "context_requirements": {},
                "source": "nav_policy_01.business_config_admin.personnel",
            },
        ],
    },
    "system_admin": {
        "label": "系统管理员",
        "exclusive_surface": True,
        "landing_scene_candidates": ["workspace.home"],
        "discover_installed_capabilities": True,
        "system_configuration_visible": True,
        "deny_all_navigation": False,
        "menu_xmlids": [],
        "role_home_menu_xmlids": [
            "smart_construction_core.menu_sc_workspace_home",
        ],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [
            "smart_construction_core.menu_ui_menu_config_policy_business_config",
        ],
        "denied_menu_xmlids": [],
        "admin_action_authorities": [
            {
                "action_xmlid": "smart_construction_core.action_sc_runtime_user_management",
                "allowed_operation": "read",
                "required_capability": "platform_admin",
                "context_requirements": {},
                "source": "nav_policy_01.system_admin",
            },
            {
                "action_xmlid": "smart_construction_core.action_sc_employee_management",
                "allowed_operation": "read",
                "required_capability": "platform_admin",
                "context_requirements": {},
                "source": "nav_policy_01.system_admin.personnel",
            },
        ],
    },
    "owner": {
        "label": "企业负责人",
        "landing_scene_candidates": ["workspace.home", "projects.list"],
        "menu_xmlids": [
            "smart_construction_core.menu_sc_project_center",
            "smart_construction_core.menu_sc_contract_center",
        ],
        "discover_installed_capabilities": True,
        "role_home_menu_xmlids": [
            "smart_construction_core.menu_sc_workspace_home",
        ],
        "contextual_menu_xmlids": [
            "smart_construction_core.menu_sc_site_documents",
            "smart_construction_core.menu_sc_project_wbs",
            "smart_construction_core.menu_sc_project_documents",
            "smart_construction_core.menu_sc_contract_expense",
            "smart_construction_core.menu_sc_expense_contract_material",
            "smart_construction_core.menu_sc_expense_contract_normal",
            "smart_construction_core.menu_sc_expense_contract_labor",
            "smart_construction_core.menu_sc_expense_contract_rental",
            "smart_construction_core.menu_sc_expense_contract_subcontract",
            "smart_construction_core.menu_sc_expense_contract_other",
            "smart_construction_core.menu_sc_expense_contract_supplement",
            "smart_construction_core.menu_sc_expense_contract_execution",
            "smart_construction_core.menu_sc_contract_income",
            "smart_construction_core.menu_sc_project_income_contract",
            "smart_construction_core.menu_sc_contract_event",
        ],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [
            "smart_construction_core.menu_sc_tender_registration",
        ],
        "action_blocklist_xmlids": [
            "smart_construction_core.action_sc_tender_registration",
        ],
    },
    "pm": {
        "label": "项目经理",
        "landing_scene_candidates": [
            "workspace.home",
            "portal.dashboard",
            "projects.ledger",
            "projects.list",
            "project.management",
            "my_work.workspace",
        ],
        "menu_xmlids": [
            "smart_construction_core.menu_sc_project_center",
            "smart_construction_core.menu_sc_contract_center",
            "smart_construction_core.menu_sc_cost_center",
        ],
        "discover_installed_capabilities": True,
        "role_home_menu_xmlids": [
            "smart_construction_core.menu_sc_workspace_home",
        ],
        "contextual_menu_xmlids": [
            "smart_construction_core.menu_sc_contractor_project_borrow",
            "smart_construction_core.menu_sc_deduction_bill",
            "smart_construction_core.menu_sc_finance_project_counterparty_position",
            "smart_construction_core.menu_sc_project_wbs",
            "smart_construction_core.menu_sc_project_kanban",
            "smart_construction_core.menu_sc_site_documents",
            "smart_construction_core.menu_sc_contract_expense",
            "smart_construction_core.menu_sc_expense_contract_material",
            "smart_construction_core.menu_sc_expense_contract_normal",
            "smart_construction_core.menu_sc_expense_contract_labor",
            "smart_construction_core.menu_sc_expense_contract_rental",
            "smart_construction_core.menu_sc_expense_contract_subcontract",
            "smart_construction_core.menu_sc_expense_contract_other",
            "smart_construction_core.menu_sc_expense_contract_supplement",
            "smart_construction_core.menu_sc_expense_contract_execution",
            "smart_construction_core.menu_sc_contract_income",
        ],
        "denied_menu_xmlids": [],
        "contextual_action_authorities": [
            {
                "action_xmlid": "smart_construction_core.action_project_boq_import_wizard",
                "allowed_operation": "create",
                "required_capability": "cost_boq_import",
                "context_requirements": {},
                "source": "nav_policy_01.pm.boq_import_workbench_action",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_p1_project_budget",
                "action_xmlid": "smart_construction_core.action_project_cost_plan_line",
                "allowed_operation": "read",
                "required_capability": "cost_plan_line_read",
                "context_requirements": {},
                "source": "nav_policy_01.pm.cost_plan_detail_ledger_action",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_p1_project_budget",
                "action_xmlid": "smart_construction_core.action_project_cost_plan_node",
                "allowed_operation": "read",
                "required_capability": "cost_plan_line_read",
                "context_requirements": {},
                "source": "nav_policy_01.pm.cost_plan_compilation_tree_action",
            },
            {
                # 收入合同执行已并入合同中心“收入合同”发布面；关联跳转按发布动作授权。
                "action_xmlid": "smart_construction_core.action_construction_contract_income",
                "allowed_operation": "read",
                "required_capability": "contract_read",
                "context_requirements": {
                    "required_query": ["company_id", "project_id", "contract_id"],
                    "company_query": "company_id",
                    "selected_record_query": "project_id",
                    "record_query": "contract_id",
                    "record_model": "construction.contract",
                    "record_selected_context_field": "project_id",
                    "record_company_field": "company_id",
                },
                "source": "nav_policy_01.pm.contract_relation",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_team_loan_deduction_v1",
                "action_xmlid": "smart_construction_core.action_sc_financing_loan_contractor_project_borrow",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "project.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_team_loan_deduction_v1",
                "action_xmlid": "smart_construction_core.action_sc_expense_claim_deduction_bill",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "project.workspace_handling_route"
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_team_loan_deduction_v1",
                "action_xmlid": "smart_construction_core.action_sc_finance_project_counterparty_position",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "project.workspace_handling_route"
            },
        ],
        "menu_blocklist_xmlids": ["smart_construction_core.menu_sc_project_manage"],
    },
    "finance": {
        "label": "财务主管",
        "landing_scene_candidates": ["workspace.home", "finance.payment_requests", "projects.ledger", "projects.list"],
        "menu_xmlids": [
            "smart_construction_core.menu_sc_finance_center",
            "smart_construction_core.menu_sc_settlement_center",
            "smart_construction_core.menu_sc_user_payment_apply",
        ],
        "discover_installed_capabilities": True,
        "role_home_menu_xmlids": [
            "smart_construction_core.menu_sc_workspace_home",
        ],
        "contextual_menu_xmlids": [
            "smart_construction_core.menu_sc_invoice_output",
            "smart_construction_core.menu_sc_output_invoice_change_registration",
            "smart_construction_core.menu_sc_output_invoice_adjustment",
            "smart_construction_core.menu_receipt_invoice_line",
            "smart_construction_core.menu_sc_finance_business_project_summary",
            "smart_construction_core.menu_sc_interfund_movement_project_summary",
            "smart_construction_core.menu_sc_finance_business_fact",
            "smart_construction_core.menu_sc_interfund_movement_fact",
            "smart_construction_core.menu_sc_invoice_input_report_user",
            "smart_construction_core.menu_sc_funding_plan_declaration",
            "smart_construction_core.menu_sc_financing_loan_registration",
            "smart_construction_core.menu_sc_fund_transfer_out",
            "smart_construction_core.menu_sc_fund_transfer_between",
            "smart_construction_core.menu_sc_fund_balance_adjustment",
            "smart_construction_core.menu_sc_company_deduction",
            "smart_construction_core.menu_sc_company_income",
            "smart_construction_core.menu_sc_advance_fund",
            "smart_construction_core.menu_sc_borrowing_bill",
            "smart_construction_core.menu_sc_repayment_bill",
            "smart_construction_core.menu_sc_expense_reimbursement_group",
        ],
        "contextual_action_authorities": [
            {
                "menu_xmlid": "smart_construction_core.menu_sc_invoice_input_report_user",
                "action_xmlid": "smart_construction_core.action_sc_invoice_input_report_user",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.invoice_input_report_contextual_route",
            },
            # Handling routes belong to their released workspace carrier,
            # not to the unpublished standalone navigation leaf. Model ACLs and
            # the workspace publication gate still decide availability.
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_current_account_v1",
                "action_xmlid": "smart_construction_core.action_sc_financing_loan_project_borrow_company",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_current_account_v1",
                "action_xmlid": "smart_construction_core.action_sc_expense_claim_project_repay_company",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_current_account_v1",
                "action_xmlid": "smart_construction_core.action_sc_financing_loan_contractor_project_borrow",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_current_account_v1",
                "action_xmlid": "smart_construction_core.action_sc_expense_claim_contractor_project_repay",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_current_account_v1",
                "action_xmlid": "smart_construction_core.action_sc_fund_account_between_user",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_company_project_refund_v1",
                "action_xmlid": "smart_construction_core.action_sc_expense_claim_deduction_paid_refund",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_company_project_refund_v1",
                "action_xmlid": "smart_construction_core.action_sc_bid_deposit_return",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_company_project_refund_v1",
                "action_xmlid": "smart_construction_core.action_sc_contract_deposit_return",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_company_project_refund_v1",
                "action_xmlid": "smart_construction_core.action_sc_self_funding_registration_refund",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_handling_route",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_current_account_v1",
                "action_xmlid": "smart_construction_core.action_sc_finance_project_counterparty_position",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_ledger_route",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_sc_product_company_project_refund_v1",
                "action_xmlid": "smart_construction_core.action_sc_finance_project_counterparty_position",
                "allowed_operation": "read",
                "required_capability": "menu_action_read",
                "source": "finance.workspace_ledger_route",
            },
        ],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [
            "smart_construction_core.menu_sc_plan",
            "smart_construction_core.menu_sc_plan_report",
        ],
        "action_blocklist_xmlids": [
            "smart_construction_core.action_sc_plan",
            "smart_construction_core.action_sc_plan_report",
        ],
    },
    "tenant_owner": {
        "discover_installed_capabilities": True,
        "role_home_menu_xmlids": [
            "smart_construction_core.menu_sc_workspace_home",
        ],
    },
    "executive": {
        "label": "管理层",
        "landing_scene_candidates": [
            "workspace.home",
            "portal.dashboard",
            "project.management",
            "projects.list",
            "projects.ledger",
        ],
        "menu_xmlids": [
            "smart_construction_core.menu_sc_root",
            "smart_construction_core.menu_sc_projection_root",
            "smart_construction_core.menu_sc_workspace_center",
            "smart_construction_core.menu_sc_project_center",
            "smart_construction_core.menu_sc_finance_center",
            "smart_construction_core.menu_sc_data_center",
        ],
        "discover_installed_capabilities": True,
        "role_home_menu_xmlids": [
            "smart_construction_core.menu_sc_workspace_home",
        ],
    },
    # 成本组角色（group_sc_cap_cost_user / group_sc_cap_cost_manager /
    # group_sc_role_cost_user）：此前成本用户经 project_member 的
    # group_sc_cap_project_read 基础读权限兜底解析，顶栏「当前岗位」
    # 误显「项目成员」。本角色仅做标签区分（roleLabel 按成本组区分，
    # G3.3-B capture 发现的遗留项），导航暴露策略与 project_member
    # 完全一致（见 test_role_surface_cost_label.py 的 nav 不变性断言），
    # 不引入任何菜单/动作/模型暴露变化。
    "cost": {
        "label": "成本管理",
        "landing_scene_candidates": ["workspace.home", "projects.list", "projects.ledger"],
        "menu_xmlids": [
            "smart_construction_core.menu_sc_project_center",
            "smart_construction_core.menu_sc_contract_center",
        ],
        "discover_installed_capabilities": True,
        "role_home_menu_xmlids": [
            "smart_construction_core.menu_sc_workspace_home",
        ],
        "contextual_menu_xmlids": [
            "smart_construction_core.menu_sc_site_documents",
            "smart_construction_core.menu_sc_project_wbs",
            "smart_construction_core.menu_sc_project_kanban",
            "smart_construction_core.menu_sc_contract_expense",
            "smart_construction_core.menu_sc_contract_income",
            "smart_construction_core.menu_sc_quality_issue",
            "smart_construction_core.menu_sc_quality_rectification",
            "smart_construction_core.menu_sc_quality_recheck",
            "smart_construction_core.menu_sc_safety_issue",
            "smart_construction_core.menu_sc_safety_rectification",
            "smart_construction_core.menu_sc_safety_recheck",
        ],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [
            "smart_construction_core.menu_sc_finance_center",
            "smart_construction_core.menu_sc_settlement_center",
            "smart_construction_core.menu_sc_user_payment_apply",
            "smart_construction_core.menu_sc_tax_center",
            "smart_construction_core.menu_sc_hr_center",
            "smart_construction_core.menu_sc_tender_registration",
        ],
        "action_blocklist_xmlids": [
            "smart_construction_core.action_sc_tender_registration",
        ],
        "model_blocklist": [
            "payment.request",
            "sc.payment.execution",
            "sc.settlement.order",
        ],
        "model_prefix_blocklist": [
            "account.",
            "hr.",
            "payment.",
            "sc.finance.",
            "sc.payment.",
            "sc.settlement.",
            "sc.tax.",
        ],
        "group_key_blocklist": [
            "construction.财务中心",
            "construction.税务中心",
            "construction.人事行政",
        ],
    },
    "operation_user": {
        "label": "经营经办",
        "landing_scene_candidates": ["workspace.home", "projects.list", "projects.ledger"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
    "operation_manager": {
        "label": "经营主管",
        "landing_scene_candidates": ["workspace.home", "projects.list", "projects.ledger"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
    "contract_manager": {
        "label": "合同管理员",
        "landing_scene_candidates": ["workspace.home", "projects.list", "projects.ledger"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
    "purchase_user": {
        "label": "采购经办",
        "landing_scene_candidates": ["workspace.home", "projects.list"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
    "purchase_manager": {
        "label": "采购主管",
        "landing_scene_candidates": ["workspace.home", "projects.list"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
    "material_user": {
        "label": "物资经办",
        "landing_scene_candidates": ["workspace.home", "projects.list"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
    "material_manager": {
        "label": "物资主管",
        "landing_scene_candidates": ["workspace.home", "projects.list"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
    "settlement_user": {
        "label": "结算经办",
        "landing_scene_candidates": ["workspace.home", "projects.list", "projects.ledger"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
    "settlement_manager": {
        "label": "结算主管",
        "landing_scene_candidates": ["workspace.home", "projects.list", "projects.ledger"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
    "safety_quality_manager": {
        "label": "安全质量管理员",
        "landing_scene_candidates": ["workspace.home", "projects.list"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
    "office_admin": {
        "label": "行政管理员",
        "landing_scene_candidates": ["workspace.home"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
    "finance_user": {
        "label": "财务经办",
        "landing_scene_candidates": ["workspace.home", "finance.payment_requests", "projects.list"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
    "partner_manager": {
        "label": "客商资料管理员",
        "landing_scene_candidates": ["workspace.home"],
        "discover_installed_capabilities": True,
        "menu_xmlids": ["smart_construction_core.menu_sc_root"],
        "role_home_menu_xmlids": ["smart_construction_core.menu_sc_workspace_home"],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
        "menu_blocklist_xmlids": [],
        "action_blocklist_xmlids": [],
        "model_blocklist": [],
        "model_prefix_blocklist": [],
        "group_key_blocklist": [],
    },
}

ROLE_MANAGEMENT_CONTEXTUAL_MENUS = tuple(
    ROLE_SURFACE_OVERRIDES["business_config_admin"]["contextual_menu_xmlids"]
)

ROLE_GROUPS_EXPLICIT = {
    "restricted": {
        "smart_construction_core.group_sc_role_general_user",
    },
    "accounting": {
        "smart_construction_core.group_sc_role_accounting_read",
        "smart_construction_core.group_sc_role_accounting_user",
        "smart_construction_core.group_sc_role_accounting_manager",
    },
    "experience": {"smart_construction_core.group_sc_role_experience"},
    "system_admin": {
        "smart_core.group_smart_core_admin",
    },
    "business_full": {
        "smart_construction_core.group_sc_business_full",
    },
    "owner": {
        "smart_construction_core.group_sc_role_owner",
    },
    "project_member": {
        "smart_construction_core.group_sc_role_project_user",
    },
    "business_config_admin": {
        "smart_construction_core.group_sc_role_business_admin",
    },
    "executive": {
        "smart_construction_core.group_sc_role_executive",
    },
    "pm": {
        "smart_construction_core.group_sc_role_project_manager",
    },
    "operation_user": {
        "smart_construction_core.group_sc_role_operation_user",
    },
    "operation_manager": {
        "smart_construction_core.group_sc_role_operation_manager",
    },
    "contract_manager": {
        "smart_construction_core.group_sc_role_contract_admin",
    },
    "purchase_user": {
        "smart_construction_core.group_sc_role_purchase_user",
    },
    "purchase_manager": {
        "smart_construction_core.group_sc_role_purchase_manager",
    },
    "material_user": {
        "smart_construction_core.group_sc_role_material_user",
    },
    "material_manager": {
        "smart_construction_core.group_sc_role_material_manager",
    },
    "settlement_user": {
        "smart_construction_core.group_sc_role_settlement_user",
    },
    "settlement_manager": {
        "smart_construction_core.group_sc_role_settlement_manager",
    },
    "safety_quality_manager": {
        "smart_construction_core.group_sc_role_safety_quality_manager",
    },
    "office_admin": {
        "smart_construction_core.group_sc_role_office_admin",
    },
    "finance_user": {
        "smart_construction_core.group_sc_role_finance_user",
    },
    "partner_manager": {
        "smart_construction_core.group_sc_role_partner_manager",
    },
    "finance": {
        "smart_construction_core.group_sc_role_finance_manager",
    },
    # 成本身份只由角色组表达；cap 组仅作为能力兜底，不进入身份映射。
    "cost": {
        "smart_construction_core.group_sc_role_cost_user",
    },
}

ROLE_GROUPS_CAPABILITY_FALLBACK = {
    "business_config_admin": {
        "smart_construction_core.group_sc_cap_business_config_admin",
    },
    "pm": {
        "smart_construction_core.group_sc_cap_project_manager",
    },
    "finance": {
        "smart_construction_core.group_sc_cap_finance_manager",
    },
    "finance_user": {
        "smart_construction_core.group_sc_cap_finance_user",
    },
    "cost": {
        "smart_construction_core.group_sc_cap_cost_user",
        "smart_construction_core.group_sc_cap_cost_manager",
    },
    "project_member": {
        "smart_construction_core.group_sc_cap_project_read",
        "smart_construction_core.group_sc_cap_project_user",
    },
}

ROLE_PRECEDENCE = (
    "system_admin",
    "experience",
    "business_config_admin",
    "business_full",
    "tenant_owner",
    "executive",
    "owner",
    "pm",
    "operation_user",
    "operation_manager",
    "finance",
    "finance_user",
    "contract_manager",
    "purchase_user",
    "purchase_manager",
    "material_user",
    "material_manager",
    "settlement_user",
    "cost",
    "safety_quality_manager",
    "settlement_manager",
    "office_admin",
    "accounting",
    "project_member",
    "partner_manager",
)

NAV_MENU_SCENE_MAP = {}

NAV_ACTION_SCENE_MAP = {}

NAV_MODEL_VIEW_SCENE_MAP = {}

SERVER_ACTION_WINDOW_MAP = {
    "smart_construction_core.action_exec_structure_entry": "smart_construction_core.action_exec_structure_wbs",
}

FILE_ATTACHMENT_ALLOWED_MODEL_EXACT = {
    "payment.ledger",
    "payment.request",
    "payment.request.line",
}

FILE_ATTACHMENT_ALLOWED_MODEL_PREFIXES = ("construction.", "project.", "quota.", "sc.", "tender.")

FILE_ATTACHMENT_ALLOWED_LEGACY_MODEL_PREFIXES = ("sc.legacy.",)

FILE_ATTACHMENT_EXCLUDED_MODEL_PREFIXES = (
    "sc.legacy.",
    "sc.ops.",
    "sc.pack.",
    "sc.scene.",
    "sc.subscription.",
    "sc.usage.",
    "sc.workbench.",
    "ui.form.",
)

FILE_UPLOAD_ALLOWED_MODELS = ["project.project", "project.task", "payment.request", "res.partner"]

FILE_DOWNLOAD_ALLOWED_MODELS = ["project.project", "project.task", "payment.request", "res.partner"]

LEGACY_VISIBLE_BUSINESS_COLUMN_LABELS_BY_MODEL = {
    "project.project": {
        "name": "项目名称",
    },
    "res.partner": {
        "sc_business_role_label": "业务角色",
        "sc_business_fact_basis": "业务事实依据",
        "sc_source_project_name": "来源项目",
        "sc_source_receipt_amount": "来源收款金额",
        "sc_source_payment_amount": "来源付款金额",
        "sc_source_document_state": "来源单据状态",
        "sc_source_push_result": "来源推送结果",
        "sc_source_partner_code": "来源客商编码",
        "sc_source_cooperation_type": "来源合作类型",
        "sc_source_created_by": "来源创建人",
        "sc_source_created_at": "来源创建时间",
        "sc_source_fact_count": "关联业务数",
        "sc_source_fact_source": "业务来源",
    },
    "project.material.plan": {
        "legacy_visible_01": "单据状态",
        "legacy_visible_02": "单据编号",
        "legacy_visible_03": "单据日期",
        "legacy_visible_04": "到货时间",
        "legacy_visible_05": "采购材料名称",
        "legacy_visible_06": "规格型号",
        "legacy_visible_07": "单位",
        "legacy_visible_08": "数量",
        "legacy_visible_09": "材料别名(设计/清单)",
        "legacy_visible_10": "备注",
        "legacy_visible_11": "附件",
        "legacy_visible_12": "项目名称",
        "legacy_visible_13": "录入人",
        "legacy_visible_14": "录入时间",
        "source_created_by": "录入人",
        "source_created_at": "录入时间",
    },
    "sc.material.inbound": {
        "legacy_visible_01": "单据状态",
        "legacy_visible_02": "入库单号",
        "legacy_visible_03": "单据日期",
        "legacy_visible_04": "供应商名称",
        "legacy_visible_05": "材料名称",
        "legacy_visible_06": "规格型号",
        "legacy_visible_07": "数量",
        "legacy_visible_08": "单价",
        "legacy_visible_09": "税率",
        "legacy_visible_10": "含税金额",
        "legacy_visible_11": "入库总数量",
        "legacy_visible_12": "付款状态",
        "legacy_visible_13": "已付款金额",
        "legacy_visible_14": "未付款金额",
        "legacy_visible_15": "结算状态",
        "legacy_visible_16": "已结算金额",
        "legacy_visible_17": "项目名称",
        "legacy_visible_18": "备注",
        "legacy_visible_19": "附件",
        "legacy_visible_20": "录入人",
        "legacy_visible_21": "录入时间",
        "legacy_visible_22": "采购人",
        "source_created_by": "录入人",
        "source_created_at": "录入时间",
    },
}

BUSINESS_LIST_DEFAULT_VISIBILITY_BY_MODEL = {
    "payment.request": {
        # The payment handling list is a task surface, not a generic model
        # dump. These eight facts identify the request and its payment basis.
        # Next-action guidance is declared as interaction, not a fact column.
        # Keep facts ahead of audit and auxiliary
        # columns when the responsive width budget is applied.
        "visible": [
            "state",
            "name",
            "date_request",
            "project_name_display",
            "payee_unit_display",
            "payment_basis_type",
            "payee_account_completeness",
            "request_amount_display",
        ],
        "critical": [
            "state",
            "name",
            "date_request",
            "project_name_display",
            "payee_unit_display",
            "payment_basis_type",
            "payee_account_completeness",
            "request_amount_display",
        ],
        "hidden": [
            "actual_payee_unit_display",
            "payer_unit_display",
            "actual_paid_amount_display",
            "cost_type_display",
            "note_display",
            "payment_account_no_display",
            "amount_uppercase_display",
            "payee_account_name_display",
            "payee_bank_name_display",
            "payee_account_no_display",
            "attachment_ids",
        ],
        "roles": {
            "state": "status",
            "name": "identity",
            "date_request": "date",
            "project_name_display": "relation",
            "payee_unit_display": "relation",
            "payment_basis_type": "status",
            "payee_account_completeness": "status",
            "request_amount_display": "money",
            "actual_payee_unit_display": "relation",
            "payer_unit_display": "relation",
            "actual_paid_amount_display": "money",
            "cost_type_display": "status",
            "note_display": "description",
            "payment_account_no_display": "identity",
            "amount_uppercase_display": "text",
            "payee_account_name_display": "identity",
            "payee_bank_name_display": "identity",
            "payee_account_no_display": "identity",
            "attachment_ids": "actions",
        },
    },
    "project.project": {
        "critical": ["name", "project_code", "lifecycle_state", "user_id"],
        "roles": {
            "name": "description",
            "project_code": "identity",
            "lifecycle_state": "status",
            "user_id": "relation",
            "owner_id": "relation",
            "partner_id": "relation",
            "sc_partner_display_name": "relation",
            "operation_strategy": "status",
            "contract_amount": "money",
            "dashboard_progress_rate": "text",
            "date_start": "date",
            "date": "date",
            "write_date": "date",
        },
    },
    "sc.general.contract": {
        "critical": [
            "name",
            "contract_no",
            "contract_name",
            "state",
            "contract_date",
            "amount_total",
            "project_id",
        ],
        "roles": {
            "name": "identity",
            "contract_no": "identity",
            "contract_name": "description",
            "state": "status",
            "contract_date": "date",
            "amount_total": "money",
            "project_id": "relation",
            "partner_id": "relation",
        },
    },
    "construction.contract": {
        "critical": [
            "name",
            "state",
            "date_contract",
            "project_id",
            "partner_id",
            "amount_untaxed",
        ],
        "roles": {
            "name": "description",
            "contract_no": "identity",
            "state": "status",
            "date_contract": "date",
            "project_id": "relation",
            "partner_id": "relation",
            "amount_untaxed": "money",
        },
    },
    "res.partner": {
        "roles": {
            "name": "description",
            "company_type": "status",
            "state_id": "relation",
            "country_id": "relation",
            "user_id": "relation",
        },
        "hidden": [
            "sc_business_role_label",
            "sc_business_fact_basis",
            "sc_source_project_name",
            "sc_source_receipt_amount",
            "sc_source_payment_amount",
            "sc_source_document_state",
            "sc_source_push_result",
            "sc_source_partner_code",
            "sc_source_cooperation_type",
            "sc_source_created_by",
            "sc_source_created_at",
            "sc_source_fact_count",
            "sc_source_fact_source",
        ],
    },
}

API_DATA_MUTATION_POLICIES = {
}

DRAFT_DELETE_ALLOWED_STATES = ("cancel", "cancelled", "draft")

def _state_unlink_policy(
    model_name: str,
    business_label: str,
    allowed_states=DRAFT_DELETE_ALLOWED_STATES,
    state_field: str = "state",
):
    return {
        "allowed": True,
        "delete_mode": "unlink",
        "policy_kind": "state_limited_business_document",
        "state_field": state_field,
        "allowed_states": list(allowed_states),
        "reason_code": "DRAFT_BUSINESS_DOCUMENT_DELETE_ALLOWED",
        "message": f"允许删除未形成业务事实的{business_label}；仅限草稿/取消等未提交状态，并继续受模型 ACL 与记录规则约束。",
        "denied_reason_code": "BUSINESS_DOCUMENT_STATE_NOT_DELETABLE",
        "denied_message": f"该{business_label}已形成业务事实，仅未提交状态可删除。",
        "source": "smart_construction_core",
    }

API_DATA_DRAFT_UNLINK_POLICIES = {
    "construction.contract": _state_unlink_policy("construction.contract", "合同记录"),
    "construction.contract.income": _state_unlink_policy("construction.contract.income", "收入合同"),
    "construction.contract.expense": _state_unlink_policy("construction.contract.expense", "支出合同"),
    "payment.request": _state_unlink_policy("payment.request", "付款申请"),
    "sc.general.contract": _state_unlink_policy("sc.general.contract", "综合合同"),
    "sc.expense.claim": _state_unlink_policy("sc.expense.claim", "费用与保证金单据"),
    "sc.financing.loan": _state_unlink_policy("sc.financing.loan", "融资借款单据"),
    "sc.invoice.registration": _state_unlink_policy("sc.invoice.registration", "发票登记单据"),
    "sc.payment.execution": _state_unlink_policy("sc.payment.execution", "付款执行单"),
    "sc.receipt.income": _state_unlink_policy("sc.receipt.income", "收款收入登记"),
    "sc.fund.account.operation": _state_unlink_policy("sc.fund.account.operation", "资金账户操作单"),
    "sc.self.funding.registration": _state_unlink_policy("sc.self.funding.registration", "自筹资金登记"),
    "sc.tax.deduction.registration": _state_unlink_policy("sc.tax.deduction.registration", "税票抵扣登记"),
    "sc.settlement.order": _state_unlink_policy("sc.settlement.order", "结算单"),
    "sc.settlement.adjustment": _state_unlink_policy("sc.settlement.adjustment", "结算调整单"),
    "project.material.plan": _state_unlink_policy("project.material.plan", "材料计划"),
    "sc.material.purchase.request": _state_unlink_policy("sc.material.purchase.request", "材料采购申请"),
    "sc.material.acceptance": _state_unlink_policy("sc.material.acceptance", "材料验收单"),
    "sc.material.inbound": _state_unlink_policy("sc.material.inbound", "材料入库单"),
    "sc.material.outbound": _state_unlink_policy("sc.material.outbound", "材料出库单"),
    "sc.material.rfq": _state_unlink_policy("sc.material.rfq", "材料询比价"),
    "sc.material.settlement": _state_unlink_policy("sc.material.settlement", "材料结算单"),
    "sc.material.rental.plan": _state_unlink_policy("sc.material.rental.plan", "材料租赁计划"),
    "sc.material.rental.order": _state_unlink_policy("sc.material.rental.order", "材料租赁订单"),
    "sc.material.rental.settlement": _state_unlink_policy("sc.material.rental.settlement", "材料租赁结算"),
    "sc.labor.plan": _state_unlink_policy("sc.labor.plan", "劳务计划"),
    "sc.labor.request": _state_unlink_policy("sc.labor.request", "劳务申请"),
    "sc.labor.usage": _state_unlink_policy("sc.labor.usage", "劳务使用记录"),
    "sc.labor.settlement": _state_unlink_policy("sc.labor.settlement", "劳务结算"),
    "sc.labor.price": _state_unlink_policy("sc.labor.price", "劳务价格单"),
    "sc.equipment.plan": _state_unlink_policy("sc.equipment.plan", "设备计划"),
    "sc.equipment.request": _state_unlink_policy("sc.equipment.request", "设备申请"),
    "sc.equipment.usage": _state_unlink_policy("sc.equipment.usage", "设备使用记录"),
    "sc.equipment.settlement": _state_unlink_policy("sc.equipment.settlement", "设备结算"),
    "sc.equipment.price": _state_unlink_policy("sc.equipment.price", "设备价格单"),
    "sc.safety.plan": _state_unlink_policy("sc.safety.plan", "安全方案"),
    "sc.safety.disclosure": _state_unlink_policy("sc.safety.disclosure", "安全交底"),
    "sc.safety.issue": _state_unlink_policy("sc.safety.issue", "安全问题"),
    "sc.safety.patrol.task": _state_unlink_policy("sc.safety.patrol.task", "安全巡检任务"),
    "sc.quality.issue": _state_unlink_policy("sc.quality.issue", "质量问题"),
    "sc.quality.rectification": _state_unlink_policy(
        "sc.quality.rectification",
        "质量整改记录",
        ("submitted", "rectifying", "rechecking", "cancel"),
        state_field="issue_state",
    ),
    "sc.quality.recheck": _state_unlink_policy(
        "sc.quality.recheck",
        "质量复验记录",
        ("rectifying", "rechecking", "cancel"),
        state_field="issue_state",
    ),
    "sc.safety.rectification": _state_unlink_policy(
        "sc.safety.rectification",
        "安全整改记录",
        ("submitted", "rectifying", "rechecking", "cancel"),
        state_field="issue_state",
    ),
    "sc.safety.recheck": _state_unlink_policy(
        "sc.safety.recheck",
        "安全复验记录",
        ("rectifying", "rechecking", "cancel"),
        state_field="issue_state",
    ),
    "sc.construction.diary": _state_unlink_policy("sc.construction.diary", "施工日志"),
    "project.progress.entry": _state_unlink_policy("project.progress.entry", "进度填报"),
    "project.risk.action": _state_unlink_policy("project.risk.action", "风险措施"),
    "sc.plan": _state_unlink_policy("sc.plan", "项目计划"),
    "sc.plan.line": _state_unlink_policy("sc.plan.line", "项目计划明细"),
    "sc.plan.version": _state_unlink_policy("sc.plan.version", "计划版本"),
    "sc.plan.report": _state_unlink_policy("sc.plan.report", "计划上报"),
    "tender.bid": _state_unlink_policy("tender.bid", "投标主单", ("prepare", "estimating")),
    "tender.doc.purchase": _state_unlink_policy("tender.doc.purchase", "投标文件购买申请"),
    "tender.doc.review": _state_unlink_policy("tender.doc.review", "投标文件审查"),
    "tender.guarantee": _state_unlink_policy("tender.guarantee", "投标保证金"),
}

API_DATA_UNLINK_POLICIES = {
    "construction.contract": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理合同记录；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "construction.contract.income": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理收入合同记录；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "construction.contract.expense": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理支出合同记录；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "hr.department": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理组织部门；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "payment.request": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理付款申请；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "payment.request.line": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理付款申请明细；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "project.cost.code": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理成本科目；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "project.dictionary": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理业务字典；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "project.task": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许删除任务记录；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "project.tags": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "RELATION_MAINTENANCE_DELETE_ALLOWED",
        "message": "允许删除项目标签等关系维护数据；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "res.partner": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理客户/供应商资料；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "sc.approval.policy": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理审批策略；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "sc.approval.step": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理审批步骤；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "sc.document.admin.document": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理行政档案；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "sc.hr.payroll.document": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理薪酬档案；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "sc.office.admin.document": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理办公行政资料；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "sc.project.stage.requirement.item": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理阶段要求；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
    "sc.supplier.type": {
        "allowed": True,
        "delete_mode": "unlink",
        "reason_code": "DELETE_POLICY_ALLOWED",
        "message": "允许业务配置管理员整理供应商类型；仍受模型 ACL 与记录规则约束。",
        "source": "smart_construction_core",
    },
}

API_DATA_UNLINK_POLICIES.update(API_DATA_DRAFT_UNLINK_POLICIES)

API_DATA_UNLINK_ALLOWED_MODELS = list(API_DATA_UNLINK_POLICIES)

MODEL_CODE_MAPPING = {
    "project": "project.project",
    "task": "project.task",
}

CRITICAL_SCENE_TARGET_OVERRIDES = {"workspace.home"}

CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES = {}

INDUSTRY_CREATE_FIELD_FALLBACKS = {
    "project.project": {
        "selection_defaults": {
            "privacy_visibility": "followers",
            "rating_status": "stage",
            "last_update_status": "to_define",
            "rating_status_period": "monthly",
        }
    }
}
# Formal fields exposed to the generic API search surface.  This map is product
# policy: migration aliases and customer-specific projection names are forbidden.
API_DATA_FORMAL_SEARCH_FIELDS = {
    "payment.request": (
        "name", "project_id", "partner_id", "date_request", "amount",
        "amount_uppercase", "accepted_amount_uppercase", "note",
    ),
    "tender.guarantee": ("name", "project_id", "company_id", "remark"),
    "sc.settlement.order": (
        "name", "project_id", "settlement_unit_id", "source_created_by", "note",
    ),
}


# Fields whose ORM default must be applied by ``create()`` instead of being
# materialized into the create payload. ``project.task.sc_state`` is owned by
# the task state machine: transitions write it under ``allow_transition`` and
# the model guard refuses any other direct write. Resolving its ORM default
# into ``vals`` would fabricate the very direct write the guard must reject.
CREATE_DEFAULT_SKIP_FIELDS = {
    "project.task": ("sc_state",),
}
