# Enterprise Button Scene Identity 01

日期：2026-12-08

## 现象

demo 企业配置管理员在企业初始化页面点击“企业信息”后进入：

```text
/t/demo/f/res.company/1?action_id=965&view_id=2112...
```

该 URL 缺少来源 Scene `config.enterprise_initialization`，后续表单契约因此
无法证明当前请求属于已准入的 Scene。

## 根因

“企业信息”是原生 `type="action"` 按钮。后端已正确返回 action 965、view 2112
及 domain/context，但 `execute_button` 只把 `scene_key` 用于加载当前动作契约，
生成返回 `entry_target` 时没有继续携带该身份；Contract Form 的
`useActionResponseNavigation` 又只从当前 query 复制导航身份。企业初始化 Scene
身份位于 `/s/:sceneKey` 路径参数，不在 query，因此按钮响应导航丢失了
`scene_key`。

## 修复

`execute_button` 根据返回的原生 Action XMLID、Action ID 和 Menu ID 派生目标
native-delegate Scene 身份，并写入 `entry_target`。例如企业信息动作 965 得到
`entry.smart_construction_core.action_sc_enterprise_company`，而不是错误地沿用
来源 Scene。Contract Form 优先消费该目标身份；只有目标未声明 Scene 时，路由层
连续性兜底才继承当前已准入路由的 Scene，且不推导新的业务身份。

不修改原生 Action、view、domain、context、ACL、Record Rule 或 Scene admission。

## 验证

- `make verify.frontend.cross_model_action_navigation.unit`
- `make verify.execute_button.authority.unit`
- `make verify.backend.navigation_delivery.unit`
- `make ci.local.iteration`
- 受保护 PR 精确 HEAD 必需检查
- 部署后实际点击“企业初始化 → 企业信息”

远端精准选测同时登记 `execute_button` 和 `navigation_entry_target` 的运行输入，
分别由 `TestExecuteButtonServerActionBoundaries` 与
`TestNavigationEntryTarget` 承接，避免 planner 因新增身份字段再次出现选测缺口。
`pr.publish.preflight` 对含后端路径的候选自动回放
`verify.ci.backend_plan.exact`，使真实 diff 的 planner 结果成为发布前置条件，
不再依赖执行者记得单独运行静态选测单测。
同一预检同时执行 `verify.unified_page_contract.v2.assembler`，后端契约输入变化
若未同步重钉 `ASSEMBLED_CACHE_INPUTS_SHA256` 和缓存版本，将禁止推送。
