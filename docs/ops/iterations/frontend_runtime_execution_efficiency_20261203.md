# 自定义前端契约运行时执行效率专项（2026-12-03）

## 批次身份与边界

- 基线：`main@552f8bf1f2914f4377d3e9caf2d3ce7078fdeda0`
- 分支：`refactor/frontend-runtime-execution-efficiency-20261203`
- 正式产品层：P0 通用契约消费与前端运行时
- 层级目标：Contract V2 派生选择器、modifier 投影、表单 Presenter 与 Native Layout 热路径
- 标准归属：平台工程标准，不包含行业或客户业务语义
- 排除：后端契约生产、模型、权限、动作、状态、数据库、夹具、部署、发布和产品验收

## 排查事实

1. `resolveContractV2FormFieldMap`、字段状态、按钮状态和 selector 状态均从同一 normalized store 重复派生；多个消费者存在重复读取机会，但 `store.ts` 属于协作权威的纯导入闭包，不能持有模块级缓存。
2. 表单页已生成带 one2many 投影的 modifier 值，但 Presenter 与 Native Layout 仍再次执行 mainData 合并和 native binding；Native Layout 的 occurrence 路径还会按节点重复求值。
3. `ContractForm` Presenter 对每个字段重新构建 form-structure 字段顺序，并对每个动作扫描按钮状态数组，形成可避免的重复遍历。
4. `ContractFormNativeCanvas` 已有 `layoutVisibilityRevision` 显式失效信号，却同时对整个 layout tree 使用 deep watch；`usePublishedPageIdentity` 对 computed identity 也使用 deep watch。

## 实施原则

- 缓存只保存单次表单装配可复用的纯派生索引，不保存记录值、权限裁决、业务动作结果或可变表单状态。
- `store.ts` 保持纯函数/类型模块；不在协作权威导入闭包内引入 Vue 运行时或模块级状态。
- modifier 值仍由同一权威函数从 mainData、live form values 和 contract modifier context 生成，每个响应式表单状态只解析一次；Presenter、动作面和 Native Layout 复用该结果。
- 不新增契约字段、默认值、模型特判、权限判断、业务文案或性能阈值。

## 本轮实现

- `app/presentation/contractFormPresenter.ts`：form-structure 标签与字段顺序改为一次构建、按结构身份复用；按钮 backendIdentity 分组只构建一次；selector 在单次页面装配中建立精确/通配索引，并保持契约行顺序；已解析 modifier 值直接消费，不再二次合并。
- `ContractFormPage.vue`、`useRecordActionPresentation.ts`、`useRecordFormLayout.ts`、`canonicalFormRenderState.ts`：统一 `resolvedModifierValues` 载体，一个响应式状态只解析一次。
- `ContractFormNativeCanvas.vue`：保留显式 `layoutVisibilityRevision` 失效，移除对整棵布局树的 deep watch。
- `usePublishedPageIdentity.ts`：直接监听已解析 identity，移除 deep watch 和重复 identity 解析。

## 验证责任

| 层 | 状态 | 入口 |
| --- | --- | --- |
| 本地精准 | passed | `make ci.local.iteration` 与声明的非零前端目标 |
| 远端 PR | not_run | 尚未发布；精确 PR HEAD 必需 CI 仍待执行 |
| 定时发布 | excluded | 本批次不主张主线发布资格 |

## 验证结果

| 检查 | 结果 | 数量 |
| --- | --- | ---: |
| `verify.frontend.contract_shape_projection.unit` | passed | 103 |
| `verify.frontend.canonical_form_presenter.unit` | passed | 250 |
| `verify.frontend.contract_v2_occurrence_authority.unit` | passed | 56 |
| `verify.frontend.professional_relation_lifecycle.unit` | passed | 75 |
| `verify.frontend.contract_basis.unit` | passed | 15 |
| `verify.frontend.native_form_structure_responsibility.unit` | passed | 18 |
| `verify.frontend.form_canvas_layout.unit` | passed | 125 |
| `verify.frontend.startup_performance.unit` | passed | 55 |
| `verify.frontend.page_identity` | passed | 79 |
| `verify.frontend.scene_component_bridge.guard` | passed | 14 |

契约台账：45 个声明绑定、9 个传输/渲染机制豁免、3 个已登记逻辑站点、0 个未闭合契约缺陷。

`make ci.local.iteration` 通过：15 个变更路径，frontend/governance 两层，22 个受影响目标退出码均为 0，包含 lint、strict typecheck、契约守卫和本地增量 receipt：

- `.runtime/agent-runs/FRONTEND-RUNTIME-EXECUTION-EFFICIENCY-20261203/ci-local-iteration-page-identity-fix-final-2.log`
- `.runtime/frontend-dev-validation/executions/20261202T203730Z-2373349-181926790/receipt.json`

lint 仅保留既有 3 条测试文件 `vue/one-component-per-file` warning；新增/修改文件无 lint error。现有体积 advisory 未由本批次扩大范围处理。

## 远端首轮失败与纠正

PR #1106 首轮 `frontend_release_gate` 在 `verify.frontend.scene_component_bridge.guard` 失败，首个有效根因是
`contracts/v2/store.ts` 作为协作权威的导入闭包新增了 Vue 运行时导入和模块级缓存。该变更违反纯导入闭包约束，
`merge_policy_gate` 随后因依赖事实检查失败而联动失败。

纠正措施：撤销 `store.ts` 和对应缓存测试变更，保持该模块纯度；selector 索引改在 Presenter 的单次装配内构建。
两项相关本地守卫重新通过，待新精确 HEAD 远端检查确认。

## 评审身份发布回归修复

独立评审在 `438692e03` 发现 P1 产品回归：`usePublishedPageIdentity` 将已解析的
`ProductPageIdentity` 传给仍要求 `PageIdentityInput` 的发布入口，coordinator 二次解析后
把正常业务页的全局标题、浏览器标题和面包屑退回“工作台”。

定点修复保留 computed identity 与浅监听，只将发布参数恢复为 `input.value`；`onTitle`
继续复用第一次解析结果。新增回归直接经过
`usePublishedPageIdentity → pageIdentityRuntime → coordinator`，覆盖：

- 首次列表和详情发布时，全局 `title/documentTitle/breadcrumbs/source` 与 composable 结果一致；
- 响应式记录标题和面包屑变化后同步刷新；
- 失活期间不发布，重新激活发布最新身份；
- 路由切换后的新身份发布，以及旧路由发布被拒绝。

`verify.frontend.page_identity` 通过 79 个 assertion；相关错误在修复前可稳定复现。

## 证据边界

- 本轮消除的是重复派生、重复 modifier 合并、O(n²) 结构顺序查找和重复深监听；没有进行浏览器 A/B，因此不宣称端到端点击时延或产品验收通过。
- PR #1106 已创建；`438692e03` 的远端门禁曾全绿，但独立评审发现的身份发布回归必须由新的
  HEAD 重新取得四项必需检查，旧绿灯不能承接。
- 未改数据库、权限、业务数据、运行环境或部署配置。

## 回退

回退本分支的前端运行时、测试和登记变更即可；不存在 schema、fixture、权限或持久数据迁移。
