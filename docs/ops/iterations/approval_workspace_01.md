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

## 本地验证记录

代码提交 820a2b2c7。增量检查覆盖 64 项，13 项重跑，51 项复用。审批权限 22 例、前端动作契约 17 例、导航发布消费 246 例、类型检查和生产构建通过。原始日志和回执位置保存在本专题 run.json。提交钩子刷新了 5 份复杂度、组件和消费位置清单，不改变业务输入。

一次性隔离库只执行 TestScenarioDirectInitialization.test_installed_database_facts_match_contract。安装及安装后契约对账均匹配，覆盖 50 个场景与 146 个场景入口。未发布的隔离库通过已安装的维护数据核对无动作菜单、场景归属和生成路由。运行时仍只认已发布快照。

| 验证范围 | 结果 |
| --- | --- |
| 五类入口的原生配置与契约 | 5 个入口、10 个视图、11 个按钮，两个矩阵均无差异 |
| 一般合同 | 清单、角标计数、原单摘要和步骤身份一致。驳回后草稿重新提交，发起人看到两个轮次，审批人读回旧轮次，无历史操作。新轮同意后确认 |
| 合同变更 | 同意生效、驳回、重复执行拒绝、非审批人拒绝。此项不计入两类签证的办理验收 |
| 未覆盖 | 付款、工程签证、分包签证、授权调整的独立审批人实操，多级跨人流转，已发布导航，移动端与附件真机验证 |

## 使用边界与后续验收

清单按实际资格遍历，过滤后分页。大企业存量需测量摘要读取与历史归档扫描耗时。历史仅保留完整删除轮次的步骤，原单摘要和业务状态按当前权限、当前数据读取。已失去原单访问权时不再展示。原单展开与附件入口目前在待办详情中提供，意见输入沿用动作契约声明的原因参数。

尚未向练习租户、验收库或生产库写入。后续须按发布流程核对 smart_construction_core 升级和已发布场景快照，在获准环境中验证各角色入口、数量、跨企业切换、前序意见、附件和实际业务结果。未执行 PR、合并或部署。
