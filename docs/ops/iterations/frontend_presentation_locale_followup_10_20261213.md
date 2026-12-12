# 通用数字与配置时间 locale 收敛 10

日期：2026-12-13

## 批次信息

- 批次：`FE-PRESENTATION-10`
- Goal：`FRONTEND-PRESENTATION-LOCALE-FOLLOWUP-10-20261213`
- Formal Product Layer：P0
- Layer Target：共享数字字段呈现与表单配置操作时间
- 目标：清除剩余固定 `zh-CN` 的通用显示格式

## 契约与消费范围

- 涉及契约：`ui.contract` 派生字段类型、digits 和操作时间；
- schema/store：不修改；
- 页面：层次表格数值列、表单配置操作日志；
- 不做：权限、字段可见性、数值精度、时间来源、排序、写入或模型特判。

## 边界

- 不修改 Contract V2、后端或数据库；
- 不执行 ORM、浏览器矩阵或部署；
- 业务事实仍来自契约，前端只调整 locale 表达。

## 验证

实现：

- `formatNumericFieldValue` 默认消费运行 locale，不再固定 `zh-CN`；
- 调用方仍可显式传 locale，声明类型和 digits 继续决定精度；
- `HierarchicalWorksheet` 的精确小数列改走 `formatNumericFieldValue`，不再维护页面私有数字格式化；
- `formatFormConfigOperationTime` 默认消费运行 locale，时间来源和非法值回退不变；
- 新增 `de-DE` 数字、`ar-EG` 时间数字以及非法时间断言。
- 因 Vue 渲染源变化，刷新 component-professionalization 与 visual-projection 清单；
  两份清单只更新内容摘要，不改变表面、归属或缺口。

验证：

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.frontend.business_semantics.unit` | PASS | localized display contract、15 个集合状态用例、40 个守卫测试 |
| `verify.frontend.hierarchical_worksheet.unit` | PASS | 50 个层次表格检查 |
| `verify.frontend.bound_form_configuration.unit` | PASS | 23 个配置与 locale 检查 |
| `verify.frontend.rendering_detail_state.unit` | PASS | 79 个测试；196 个表面、gap=0；visual projection 与 official design PASS |
| `verify.frontend.typecheck.strict` | PASS | TypeScript strict typecheck 通过 |
| `verify.frontend.lint.src` | PASS | 0 errors；4 个既有 warning 位于未修改的 `BatchFailureResult.vue` |
| `verify.agent.ledger.unit` | PASS | 18 个测试；goals=644、runs=630、未闭合守卫残差保持 2 |

未执行：

- ORM、数据库升级、安装后事实对账；
- 浏览器矩阵、运行态、部署或用户验收。

## 影响与风险

- 影响模块：共享字段语义、层次表格和表单配置操作日志；
- 启动链：否；
- Contract V2 / schema / store：否；
- 字段类型、精度、排序、时间来源、权限或写行为：否；
- 风险 P2：分组符、小数符和时间数字会随运行 locale 变化，这是预期显示行为；
  原始值和写入形状保持不变。

## 产物

- business semantics 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-FOLLOWUP-10-20261213/business_semantics.log`
- worksheet 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-FOLLOWUP-10-20261213/hierarchical_worksheet.log`
- form configuration 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-FOLLOWUP-10-20261213/bound_form_configuration.log`
- rendering 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-FOLLOWUP-10-20261213/rendering_detail.log`
- typecheck 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-FOLLOWUP-10-20261213/typecheck.log`
- lint 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-FOLLOWUP-10-20261213/lint.log`
- ledger 最终日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-FOLLOWUP-10-20261213/agent_ledger-final-r2.log`

## 回滚

撤回本批次提交即可恢复固定 `zh-CN` 的显示格式；不涉及契约、数据、权限、数据库或部署回滚。

## 后续

提交后发布精确 HEAD，由远端必需检查验证前端呈现候选；合并、部署和用户验收分别判定。
