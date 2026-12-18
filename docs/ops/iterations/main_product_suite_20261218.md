# MAIN-PRODUCT-SUITE 后端产品闭环独立修复

## 范围

- P1 `smart_construction_core`：产品契约、测试夹具和产品回归测试。
- P4 `smart_construction_bundle` 验证：组合模块回归与自身旧断言。
- 基线：`3cfdf15cb2862f4dfea7a88682a5f8ee755e7759`（PR #1284 合并后的 main）。

## 目标

1. 从失败回执区分产品缺陷、声明漂移与过期验证。
2. 只在所属层修复 #1284 合入后暴露的产品后端回归。
3. 使精确候选的 `product` 后端闭环通过。

## 边界

- 不修改 PR #1286、付款金额权限修复或初始化诊断实现。
- 不新增角色、权限、菜单、场景入口机制或第二套规则。
- 不通过跳过测试、降低断言或忽略失败获得闭环。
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

未清理其他工作树的容器、网络或卷。完整安装态 Product 环将在精确提交推送后由
远端重新执行，不复制旧 HEAD 结果。
