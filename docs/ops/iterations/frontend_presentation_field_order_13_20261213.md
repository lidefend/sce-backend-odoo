# 字段治理动作顺序收敛 13

日期：2026-12-13

## 批次信息

- 批次：`FE-PRESENTATION-13`
- Goal：`FRONTEND-PRESENTATION-FIELD-ORDER-13-20261213`
- Formal Product Layer：P0
- Layer Target：Contract field governance actions
- 目标：字段治理动作保持契约声明顺序

## 契约与消费范围

- 涉及契约：`ui.contract.v2` 字段来源动作规则及顺序；
- schema/store：不修改；
- 页面：表单配置字段治理动作；
- 不做：显示/隐藏值、权限、执行或标签变更。

## 边界

- 不修改 Contract V2、后端或数据库；
- 不执行 ORM、浏览器矩阵或部署；
- 本批次与 FE-PRESENTATION-12 共用同一个 PR。

## 验证

实现：

- 字段治理规则投影提取为 `buildContractModeFieldGovernanceRows` 纯函数；
- 同一字段的动作严格保持 Contract V2 规则声明顺序；
- 删除 show/hide 本地顺序和 label `localeCompare` 二次排序；
- 新增 label 逆序但声明顺序保持不变的断言。

验证：

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.frontend.form_designer_actions.unit` | PASS | 8 个表单设计器动作用例 |
| `verify.frontend.typecheck.strict` | PASS | TypeScript strict typecheck 通过 |
| `verify.frontend.lint.src` | PASS | 0 errors；4 个既有 warning 位于未修改的 `BatchFailureResult.vue` |
| `verify.agent.ledger.unit` | PASS | 18 个测试；goals=647、runs=633、未闭合守卫残差保持 2 |

未执行：

- ORM、数据库升级、安装后事实对账；
- 浏览器矩阵、运行态、部署或用户验收。

## 影响与风险

- 影响模块：表单配置字段治理动作；
- 启动链、Contract V2、schema、后端和数据库：否；
- 动作标签、显示/隐藏值、权限和执行：否；
- 风险 P2：此前依赖本地 show/hide 或 label 顺序的表面将恢复契约声明顺序，
  这是本批次期望的单一权威行为。

## 产物

- form designer 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-ORDER-13-20261213/form_designer_actions.log`
- typecheck 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-ORDER-13-20261213/typecheck.log`
- lint 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-ORDER-13-20261213/lint.log`
- ledger 最终日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-ORDER-13-20261213/agent_ledger-final.log`

## 回滚

撤回本批次提交即可恢复旧的 show/hide 和 label 排序；不涉及契约、数据、权限、数据库或部署回滚。

## 后续

本批次与 FE-PRESENTATION-12 在同一分支中提交，随后只创建一个 PR、执行一次精确 HEAD CI 和一次受保护合并。
