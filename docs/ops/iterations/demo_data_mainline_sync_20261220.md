# Demo 数据主线同步

- Baseline: `b4de3026980f2befd9eb1905ec4ee92ce152f303`
- Branch: `fix/demo-data-mainline-sync-20261220`
- Layer: P1 `smart_construction_demo`
- Status: verification_pending

## 目标

让 Demo 种子执行席位、`demo_full` 组合和当前主线的能力组/原生 ACL 对齐，
使新装 Demo 能稳定生成当前正式产品面的示例数据。

## 范围

- Demo 执行席位及对应真实业务动作
- `demo_full` 对当前正式产品样例步骤的组合
- 当前 ACL 兼容性与种子组合回归

## 排除

- 不修改产品 ACL、角色继承或业务模型规则
- 不修改前端、契约协议和正式部署

## 证据

### 缺陷

当前主线的能力组已经按项目、劳资、设备、质量、安全、分包等职责拆分，
但 Demo 种子仍把多个领域动作交给项目经办账号，导致新装演示在
`tender.bid` 上被原生 ACL 拒绝，其他领域也存在同类隐患。`demo_full`
同时没有包含当前正式产品面的样例步骤。

### 修复

- 增加劳资、设备、质量、安全、分包、业务发起和行业配置的 Demo 独立席位。
- 按当前原生 ACL 更新生命周期动作、复审人、审批席位和业务模型创建席位。
- 质量/安全问题闭环改用对应领域经办与业务全功能审批席，不再借用项目角色。
- 投标动作从声明映射取得操作席位，不再硬编码项目经办账号。
- 将 `demo_formal_product_surfaces` 与 `demo_posted_journal` 纳入 `demo_full`。
- 增加当前 ACL 兼容性 ORM 回归和 `demo_full` 正式产品样例组合回归。
- 修复现有后端计划器对 Demo-only 变更的边界处理：当产品事实闭包声明
  `smart_construction_core` 唯一对账方法时，将该闭包方法纳入计划，而不要求
  被 product suite 排除的 Demo 模块本身属于 product impact modules。

### 验证

| 检查 | 状态 | 证据 |
| --- | --- | --- |
| Python/XML 语法 | passed | `py_compile` 与 `ElementTree.parse` |
| Demo 离线生命周期 | passed | `make verify.demo.lifecycle.unit`，150 tests |
| 后端精确选择计划器 | passed | `scripts.ci.test_backend_suite_plan` 99 tests；实际 focused plan 仅选择 `smart_construction_core:TestScenarioDirectInitialization.test_installed_database_facts_match_contract` |
| 静态组/ACL 同口径对账 | passed | 89 个动作、36 个模型、4 个复审、26 个审批席位，0 缺口 |
| 本地增量入口 | partial | `make ci.local.iteration` 的 4 个离线目标通过；唯一产品事实 ORM 因 Docker 地址池耗尽未执行 |
| local.dev 增量升级 | not_run / environment_defect | 持久开发库缺少既有 `smart_construction_core.cost_code_lab`，失败早于本次演示用户数据加载 |
| 本地 ORM 定向测试 | not_run / environment_defect | `local.test` 创建网络时报 `all predefined address pools have been fully subnetted` |
| 精确 PR 头远端检查 | pending | 提交发布后绑定当前 HEAD |

本轮未修改产品 ACL、权限继承、业务模型规则、前端或正式部署。

本地运行态测试受 Docker 地址池耗尽阻断后，保留原始环境错误，不清理共享网络、
不重建持久开发库，也不把未执行测试记为通过。下一步提交 clean 候选并取得精确
PR 头的远端必需检查。
