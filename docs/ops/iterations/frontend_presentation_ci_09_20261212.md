# 前端呈现候选 owned-logic 选测收敛 09

日期：2026-12-12

## 批次信息

- 批次：`FE-PRESENTATION-09`
- Goal：`FRONTEND-PRESENTATION-CI-09-20261212`
- Formal Product Layer：P4
- Layer Target：owned-logic backend target selection
- 目标：纯前端候选不再选择 Odoo 产品 ORM runtime

## 触发事实

PR #1243 的 `owned_logic_checks` 在纯前端/治理变更上执行了：

- `verify.p0_contract_producer.p0a.descriptor_conformance`
- `verify.ui_contract.v2.revalidation.orm`

其中 P0A descriptor conformance 在隔离测试载体中因 `_Model.get_view` 崩溃。
这不是本批次产品代码失败，而是验证计划越界。

## 边界

- 不修 ORM 测试载体或数据库环境；
- 不新增、不扩展任何 ORM selector；
- 不改变产品源码、契约、权限、数据或前端行为。

## 验证

实现：

- `owned_logic_validation_plan` 无论是否存在产品 fact closure，都从 backend channel 中剔除非
  `runtime` 目标；
- backend channel 只保留 8 个离线 contract/unit/static 目标；
- `verify.p0_contract_producer.p0a.descriptor_conformance` 和
  `verify.ui_contract.v2.revalidation.orm` 不再因纯前端/治理 diff 进入候选计划；
- 产品安装与安装后事实对账仍只能通过 `verify.product.fact_closure.orm` 的唯一 selector；
- 新增无 fact closure 的计划测试，直接断言 runtime 目标被剔除且计划非空。

验证：

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.owned_logic_validation.unit` | PASS | 9 个测试 |
| `verify.ci.workflow.contract` | PASS | 651 个测试；workflow 选测契约通过 |
| `verify.agent.ledger.unit` | PASS | 18 个测试；goals=643、runs=629、未闭合守卫残差保持 2 |

说明：

- CI/workflow 日志中的 `[orm-guard][FATAL]` 是既有负例测试的预期输出，命令最终退出 0；
  本批次没有执行真实 ORM。

未执行：

- 真实 Odoo ORM、数据库安装、产品 fact closure、浏览器矩阵或部署；
- 产品语义、权限、契约或数据变更。

## 影响与风险

- 影响模块：CI owned-logic 目标选择；
- 产品行为：否；
- Contract V2、数据库、启动链、路由、权限和数据：否；
- 风险 P2：纯前端候选仍执行 8 项离线 contract/unit/static baseline，但不执行 Odoo runtime；
  只有产品事实路径变化时才由 fact closure 车道执行唯一 ORM 证明。

## 产物

- planner 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-CI-09-20261212/owned_logic.log`
- workflow 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-CI-09-20261212/ci_workflow.log`
- ledger 最终日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-CI-09-20261212/agent_ledger-final.log`

## 回滚

撤回本批次提交即可恢复旧 planner 行为；不涉及产品数据、权限、数据库或部署回滚。

## 后续

提交后更新 PR #1243 的精确 HEAD。远端 `owned_logic_checks` 必须重新生成计划并证明只执行
8 个离线 backend 目标；若仍出现任何 Odoo runtime target，继续 fail-closed。
