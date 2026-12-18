# MAIN-PRODUCT-SUITE 后端产品闭环独立修复

## 首板发布口径调整

本轮不再尝试让所有历史开发过程测试继续通过，也不为旧接口或旧断言保留兼容：

- 生产代码只修当前生效契约中的确定性缺陷。
- 当前生效契约、已安装事实和产品运行时行为是测试预期来源，不再复制另一套工单
  阶段状态、旧角色组合或旧提示文案。
- 仅因中间实现阶段形成的过程稿测试不再改造迁移；后续应从产品验证范围退场。
- 只有直接调用本次变更契约内部接口、需要机械接线更新的守卫测试随生产变更修正。

此前对 28 个外围业务测试夹具的迁就性修改已撤回，不再扩大为此类全量测试债清理。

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

### 验证夹具收敛

- 工作区操作人使用正式企业角色组并明确当前公司成员关系，不再以单个能力组冒充
  路由身份；团队借扣款使用项目经理角色。
- 审批策略安全整改后，财务资金测试显式创建启用状态的合成审批人，并使用具备跨域
  读取能力的业务全功能测试身份。
- 删除已由 #1237 退役的 `sc.approval.policy.processing_advisory` 断言；材料原生产
  品绑定只在现行表单中断言。
- 业务角色测试改按现行版本化写入、业务能力行、配置场景路由和导入幂等键契约；
  工作流菜单/动作与平台管理员范围保持一致。
- 付款工作项测试将“由财务审批的申请”与“财务本人发起的申请”分开，符合申请人
  不得自审的运行时边界。
- source-bounded 数据空间测试改用拥有两类业务模型读取能力的完整测试身份，继续
  验证公司用途隔离本身。

### 本地验证

| 入口 | 结果 | 说明 |
|---|---|---|
| 改动文件 `py_compile` + `git diff --check` | PASS | 全部 Python 语法与补丁格式通过 |
| `verify.role_capability_group_authority.unit` | PASS，13 项 | 角色与能力组边界未扩面 |
| `verify.role_surface.landing.contract.unit` | PASS，35 项 | 角色落地面及声明一致 |
| `verify.business_capability.authorization.unit` | PASS，13 项 | 能力授权一致性通过 |
| `verify.test.coverage.registry` | PASS，21 项 | 测试组登记完整 |
| `verify.agent.ledger.unit` | PASS，18 项 | run/goal 绑定一致 |
| `verify.agent.resume.unit` | PASS，7 项 | 续跑入口有效 |
| `verify.baseline.iteration.execution.policy` | PASS，70 项 | 增量执行策略有效 |
| `ci.local.iteration` | `not_run + environment_defect` | 隔离容器启动前 Docker 地址池耗尽：`all predefined address pools have been fully subnetted` |

首板口径收窄后的本地守卫：

| 入口 | 结果 |
|---|---|
| `verify.unified_page_contract.v2.action` | PASS |
| `verify.unified_page_contract.v2.assembler` | PASS，sources=4 |
| `verify.product.menu.metadata_batch.unit` | PASS，10 项 |
| `verify.backend.navigation_delivery.unit` | PASS |
| `verify.role_surface.landing.contract.unit` | PASS，35 项 |
| `verify.role_capability_group_authority.unit` | PASS，13 项 |
| `verify.business_capability.authorization.unit` | PASS，13 项 |

未清理其他工作树的容器、网络或卷。全量 Product 环中的历史过程测试不再作为本批
整改目标，也不重新派发；推送后只核对精确 HEAD 的必需 PR 检查。
