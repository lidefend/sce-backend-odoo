# APPROVAL-WORKSPACE-01 全系统统一审批工作台

基于 87bb1b03bab93d7aa0b69aed00c98c196933def5，独立于 #1441。设计依据为所有者 2026-12-29 三页 PDF，示例人物、金额、下一步和附件不进入运行数据。

P1 smart_construction_core 负责行业审批内容。P0 Vue 复用 my.work.summary、Contract V2 只读表单、动作身份和执行器。普通工作项无法表达当前可审步骤，保持旧菜单停用。范围包括审批查询、原单、意见、轮次、工作台入口。排除业务状态机替换、加转签、委托、批量办理、权限扩张、持久库和发布。

A01 审计见 approval_policy.py、approval_reviewer_guard.py 和 OCA tier_validation.py。A02 按实际资格去重分页。A03 按用户读取摘要和原单。A04 桌面分栏、移动详情。A05 仅真实申请人和实际决策人可查询对应历史。A06 工作台入口联动。A07 需核对五类业务、跨域、撤权、多级、驳回重提、无规则和取消。

## A01 静态结果及复用决定

用 scripts/audit/approval_authority_audit.py 的 parse_policy_constants、parse_approval_xml、build_policy_facts、parse_model_facts、build_business_inventory 读取本基线。73 个候选中 52 个接入 tier.validation，其中 15 个初始化策略默认关闭，37 个无初始化策略。另 21 个为其他专业办理或平台流程。租户启用情况不可从 XML 推断。

| 业务 | 事实与核对点 |
| --- | --- |
| payment.request | 原付款决策及必填驳回原因，审批通过与实际付款分列 |
| sc.general.contract | 公司合同、相对方、付款条件，独立审批人只读 |
| sc.site.variation | variation_scope 区分工程与分包，按现有费用归属和项目范围显示 |
| sc.business.role.change | 角色影响预览，实际执行结果由业务回调决定 |

OCA 将 requested_by、done_by、reviewed_date、comment 写在步骤上。restart_validation、状态写回和 _start_submission_review 都有删除路径。付款审计和授权完成/取消文本无法覆盖其他业务。沿用 sc.audit.log 在步骤删除事务中保留已发生事实，不能重建此前已删除的意见。历史不给动作身份。摘要用独立低优先级原生只读视图，读取时仍执行当前用户字段权限、金额过滤、记录规则。普通工作与审批复用同一实际步骤及授权函数。

验证计划 L1/L2 步骤与分页边界 → ReviewAuthorityTests → make verify.general_contract.review_authority.unit。动作身份与意见 → approval_contract_closure_test.ts → make verify.frontend.approval_contract.closure.unit。工作项守卫、严格类型及构建。L3 仅 make verify.product.fact_closure.orm。L4/L5 未冻结，暂不执行浏览器矩阵、发布、练习库写入。回退本分支差异，不删除审计数据。
