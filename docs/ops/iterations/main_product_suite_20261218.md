# MAIN-PRODUCT-SUITE 后端产品闭环独立修复

## 首板发布口径调整

本轮不再尝试让所有历史开发过程测试继续通过，也不为旧接口或旧断言保留兼容：

- 生产代码只修当前生效契约中的确定性缺陷。
- 当前生效契约、已安装事实和产品运行时行为是测试预期来源，不再复制另一套工单
  阶段状态、旧角色组合或旧提示文案。
- 仅因中间实现阶段形成的过程稿测试不再改造迁移；后续应从产品验证范围退场。
- 只有直接调用本次变更契约内部接口、需要机械接线更新的守卫测试随生产变更修正。

本轮已将 13 个中间阶段 Odoo 回归测试文件的迁就性修改全部恢复到基线，不再让
workspace、角色、审批、付款和页面字段的旧夹具继续改变本候选。当前只保留 4 个
直接调用本次生产接口的守卫接线，历史全量 Product 失败不再触发后续整改。

## 范围

- P0 `smart_core`：场景声明、路由身份和 Contract V2 动作规则生产。
- P1 `smart_construction_core`：当前权限组下的项目上下文、付款动作和企业配置写入。
- P4：仅保留与上述内部契约接口直接耦合的守卫接线。
- 基线：`3cfdf15cb2862f4dfea7a88682a5f8ee755e7759`（PR #1284 合并后的 main）。

## 目标

1. 修复当前生效契约中的真实产品缺陷。
2. 增加或保留能直接验证该核心契约的生产守卫。
3. 以精确 HEAD 的受影响验证和 PR 必需检查收口，不把历史测试漂移纳入候选。

## 边界

- 不修改 PR #1286、付款金额权限修复或初始化诊断实现。
- 不新增角色、权限、菜单、场景入口机制或第二套规则。
- 不通过修改角色、ACL、路由或断言迁就过期过程稿测试。
- 不对已退役的过程接口保留默认参数、状态别名或历史分支。
- 不部署、不修改真实租户数据。

## 当前证据

PR #1286 的 Product run `50188190668` 在 shard 3 暴露了主线 #1284 之后的多组
既有失败，包括 workspace 路由、标准角色回归、材料视图字段及权限夹具。候选源码
相对 main 不包含这些失败路径的改动，因此在本独立分支处理。

完整失败回执分布在 3 个 Product 分片，共暴露两类真实产品问题和一组已经落后的
验证夹具。

### 产品问题

- `project.project._compute_dashboard_overview` 只检查了模型读取权限，却在本公司
  缺少 `group_sc_cap_project_funding_read` 时仍查询 `payment.request.amount`。
  结果是无付款金额查看权限的项目成员无法渲染项目台账表单。现仅在具备该字段组时
  汇总付款申请金额；无权时保持受保护字段不可见且不触发聚合查询。
- 工作流运行数据 Action 在 #1266 后已指向平台管理员与产品超级管理员，但对
  `sc.workflow.instance`、`sc.workflow.workitem`、`sc.workflow.log` 的 ACL
  没有随目标角色同步，导致所有普通账号看到入口后仍无法访问。现只补回与既有
  Action 授权一致的平台管理员及产品超级管理员 ACL，不授予企业业务配置管理员。

### 过程测试退出

- 撤回 3 个工作台 Odoo 测试、10 个行业核心 Odoo 测试在首轮提交中的夹具和断言改造。
- 这些旧用例不再作为本候选通过条件；候选不再为了它们修改角色、ACL、路由或页面行为。
- 只保留 `test_material_form_scene_admission.py`、`test_platform_minimum_nav_contract.py`、
  `test_menu_metadata_batch.py` 和装配器缓存守卫对当前内部接口的机械接线。
- 当前产品迭代按仓库最高优先规则，只以安装后的生效事实和生成契约对账作为 ORM
  产品证明；完整历史 Product 套件不重新派发。

### 本地验证

| 入口 | 结果 | 说明 |
|---|---|---|
| 改动文件 `py_compile` + `git diff --check` | PASS | 全部 Python 语法与补丁格式通过 |
| `ci.generated_reports.guard` | PASS | complexity/split plan queue 已按撤回后的范围刷新 |
| `verify.unified_page_contract.v2.action` | PASS | 7 项动作守卫通过 |
| `verify.unified_page_contract.v2.assembler` | PASS | sources=4 |
| `verify.product.menu.metadata_batch.unit` | PASS | 10 项 |
| `verify.backend.navigation_delivery.unit` | PASS | 含当前最小导航契约 |
| `verify.role_capability_group_authority.unit` | PASS，13 项 | 角色与能力组边界未扩面 |
| `verify.role_surface.landing.contract.unit` | PASS，35 项 | 角色落地面及声明一致 |
| `verify.business_capability.authorization.unit` | PASS，13 项 | 能力授权一致性通过 |
| `verify.test.coverage.registry` | PASS，21 项 | 测试组登记完整 |
| `verify.agent.ledger.unit` | PASS，18 项 | run/goal 绑定一致 |
| `verify.agent.resume.unit` | PASS，7 项 | 续跑入口有效 |
| `verify.baseline.iteration.execution.policy` | PASS，70 项 | 增量执行策略有效 |
| `ci.local.iteration` | `not_run + environment_defect` | 隔离容器启动前 Docker 地址池耗尽：`all predefined address pools have been fully subnetted` |

未清理其他工作树的容器、网络或卷。全量 Product 环中的历史过程测试不再作为本批
整改目标，也不重新派发；推送后只核对精确 HEAD 的必需 PR 检查。
