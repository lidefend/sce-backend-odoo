# Scene Contract Single Path 01

日期：2026-12-08

## 目标

前端产品页面只消费已生效的场景契约：`scene_key -> Scene Contract V2 -> renderer`。
禁止根据 `action/menu/model` 在 `SceneView`、`ActionView`、`ContractFormPage`
之间建立产品入口分支。

## 边界

- 本轮只修改前端。
- 后端契约、原生 Action/Menu/ACL 不修改。
- 缺少生效场景身份的产品入口必须报契约缺口。
- 发布运维中的业务场景维护属于 P4 管理工具，不纳入产品页面导航。

## 当前状态

本地候选已实现并通过受影响验证，尚未推送和合入主线。

## 唯一产品入口

```text
scene_key
  -> /p/:sceneKey
  -> Scene Contract V2
  -> ContractPageRoute
  -> collection / form renderer
```

产品页面身份只来自 `scene_key`。`action_id`、`menu_id`、`view_id` 是后端原生事实或内部执行信息，
不得进入产品 URL、前端选页条件或验收断言。`record_id` 和 `render_profile` 只表达已打开页面的记录上下文。

## 本轮修正

- 页面入口统一通过 `pageEntry` 构造 `/p/:sceneKey`。
- `/p` query 由同一 sanitizer 清除旧场景与原生技术身份。
- 动作响应返回的原生 Action 只参与内部执行匹配，不再回填到产品 URL。
- ActionView 的契约 bootstrap 不再要求 query 中的数字 Action 与契约 Action 相同。
- 平台 duty 有 `scene_key` 时统一进入 `/p/:sceneKey`；API duty 仍只允许 inline 消费。
- 旧路由守卫改为锁定唯一 `/p/:sceneKey` 入口，并禁止 `/a`、`/f`、`/r` 和通用 `/s/:sceneKey` 回归。

## 本地验证

- `make verify.frontend.typecheck.strict`：通过。
- `make verify.frontend.lint.src`：通过。
- `make verify.frontend.cross_model_action_navigation.unit`：通过，覆盖 `/p` query 去身份与动作响应入口。
- `make verify.platform.duty.contract.unit`：通过，31 项 Python 合同测试、8 个辅助测试、4 项 TypeScript duty 测试。
- `make verify.frontend.contract_route.guard`：通过，锁定 `/p/:sceneKey` 且禁止旧产品路由。
- `make verify.action_view_runtime_smoke.behavior`：通过。
- `make ci.local.iteration`：通过，受影响 130 个路径；最新回执
  `.runtime/frontend-dev-validation/executions/20261208T160546Z-549081-821040480/receipt.json`。
- `make verify.frontend.build`：通过，构建指纹
  `0397bb9b13e2bdf876c80082ac7bb531cbc2efb89b7bbd44e994b97bd26ecb60`。
- `make ci.delivery.freeze.prepare`：通过，生成证据已刷新并等待提交冻结。
- `git diff --check`：通过。

发布预检发现验收路径分类配置未登记精确控制面归属。已把它纳入既有产品配置事实所有者类别，
并验证其选择 `verify.acceptance.evolution.binding.unit`，不扩大后端运行测试。相关
路径所有权、验收演进和影响规划测试共 155 项通过；映射修复后的受影响迭代回执为
`.runtime/frontend-dev-validation/executions/20261208T161510Z-636424-474594716/receipt.json`。

精确后端规划还把前端旧文件删除误判为后端运行态删除。已把 focused 阻断条件收紧为
仅后端删除路径，并增加回归测试，避免无关前端删除迫使后端扩大到完整模块集。
后端规划测试 94 项通过；修复后的受影响迭代回执为
`.runtime/frontend-dev-validation/executions/20261208T164929Z-1031462-95476490/receipt.json`。

主线同步后的浏览器回归暴露两个验证缺口：dialog 调用方重新传入了会覆盖 primitive
`open/closed` 状态的 `data-state="interactive"`，以及渲染详情 harness 缺少当前
`one2manyColumnInputValue` adapter 方法。已分别移除状态覆盖并补齐 harness 契约；
确认框浏览器测试 21 项断言已恢复通过。

主线已从 `cea1d429` 重放到当前分支基线，使用受管 branch sync 生成恢复 bundle，并将
本轮起始基线更新为重放后的前序责任提交 `b8042873`。最终受影响迭代通过 37 个目标，
当前构建指纹为
`b61306a4febe7c3e82b2ac66b54660f310b56da54941380b2890932e730e7cb9`。

精确 PR 的全量前端测试入口曾发现工作台场景仍有 `/s/...` 期望和缺少 `scene_key`
的快捷入口夹具。已按唯一 Scene 页面契约改为 `/p/...` 并补齐场景身份；完整的
`pnpm -C frontend/apps/web test` 已通过。

## 未执行

- 精确 HEAD 远端 PR CI 尚未执行。
- PR 合并、主线部署和真实租户用户验收尚未执行。

## 下一步

生成交付准备证据，提交并冻结当前候选，推送精确 HEAD 后执行远端必需 CI。
