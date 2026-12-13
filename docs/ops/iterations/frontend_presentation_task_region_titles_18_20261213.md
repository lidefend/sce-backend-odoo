# Task region title authority 18

日期：2026-12-13

## 批次信息

- 批次：`FE-PRESENTATION-18`
- Goal：`FRONTEND-PRESENTATION-TASK-REGION-TITLES-18-20261213`
- Formal Product Layer：P0
- Layer Target：任务页区域标题与区块导航
- 目标：区域标题和导航只消费 floorplan 中唯一可追溯的声明标题

## 契约与消费范围

- `CanonicalFormNode.title` 是区域标题唯一输入；
- 同一区域存在多个不同标题时不生成业务标题；
- `ObjectTaskPage` 不再硬编码“概览/关键金额/基本信息/办理条件/关系明细”等标题；
- 区域导航仅在存在唯一声明标题时生成合成区域入口。

## 边界

- 不修改后端装配、schema、字段、动作、权限或值；
- 不修改任务页布局与视觉样式；
- 不执行 ORM、浏览器矩阵或部署。

## 计划

1. floorplan 发布 summary/decision/core/condition/context/risk/relation/subordinate 标题；
2. DriverHost 将标题映射传入 ObjectTaskPage；
3. ObjectTaskPage 的 aria/data/title/section links 全部消费该映射；
4. 移除平台自带中文业务标题；
5. 增加唯一标题、多标题冲突和静态反例；
6. 执行离线定向验证。

## 验证

- 身份：本地候选 `ef507bbd16deb6a7085e7280bcb4e55c5334891f` + 本批次未提交改动。
- 环境：离线静态与前端单元检查，不涉及 ORM、数据库、浏览器权限矩阵或部署。
- 日志目录：`.runtime/agent-runs/FRONTEND-PRESENTATION-TASK-REGION-TITLES-18-20261213/`

| 检查 | 入口 | 结果 | 证据 |
| --- | --- | --- | --- |
| 表单区域标题投影 | `make verify.frontend.canonical_form_presenter.unit` | PASS | `canonical_form_presenter-final.log`；唯一标题采用、冲突标题清空及既有 presenter 非零断言通过 |
| 产品页面结构守卫 | `make verify.frontend.product_page_pattern.unit` | PASS, 6 tests | `product_page_pattern-final.log`；12 个模型断言与 6 个守卫测试通过 |
| 原生表单结构责任 | `make verify.frontend.native_form_structure_responsibility.unit` | PASS, 18 cases | `native_form_structure-final.log` |
| 契约基座 | `make verify.frontend.contract_basis.unit` | PASS, 26 tests | `contract_basis-final.log`；投影权威 8 tests、契约基座 18 tests；`bindings=48 exemptions=9 open_defects=0` |
| 前端增量选择 | `make verify.frontend.dev.incremental.unit` | PASS, 386 tests | `dev_incremental-final.log`；selected target `verify.docs.links` 实际执行 |
| 严格类型 | `make verify.frontend.typecheck.strict` | PASS | `typecheck-final.log` |
| 源码 lint | `make verify.frontend.lint.src` | PASS, 0 errors；4 个既有 warning | `lint-final.log`；warning 位于未修改的 `BatchFailureResult.vue` |
| Agent 台账 | `make verify.agent.ledger.unit` | PASS, 18 tests | `agent_ledger-final.log`；goals、runs、binding 与开放项一致 |

三层责任状态：

- `local_targeted`：上述离线检查为当前候选的受影响表层证据。
- `remote_integration`：待精确 HEAD PR CI 执行，不能由本地结果替代。
- `scheduled_release`：排除；本批次未选择可部署版本，不触发定时主线发布资格。

## 回滚

撤回本批次提交即可恢复旧平台标题；无数据、权限或部署回滚。
