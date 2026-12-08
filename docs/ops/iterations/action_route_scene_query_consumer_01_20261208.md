# Action Route Scene Query Consumer 01

日期：2026-12-08

## 现象

企业初始化页的“组织架构”按钮从后端动作结果打开：

```text
/a/804?...&scene_key=entry.smart_construction_core.action_sc_organization_department
```

但 ActionView 随后发出的 `ui.contract.v2 action_open` 没有携带
`scene_key`，后端按既有 Scene admission 契约返回 409
`SCENE_ADMISSION_REQUIRED`。此前“企业信息”只验证了 form 路由，不等于
action-backed 原生按钮链路已经统一。

## 根因

后端 `execute_button` 已为返回的原生 Action 声明目标 Scene 身份，路由器也已在
`/a` query 中保留该身份。`ActionView.sceneKey` 只消费 path param、route meta、
合同 envelope 和动作元数据，没有消费 route query，导致同一已声明身份在
Contract V2 请求前被丢弃。

这是单一前端消费者的遗漏，不是后端动作目标、Scene admission、ACL 或 Record
Rule 缺失，也不是需要新增前端 Scene 推导规则。

## 修复

将 ActionView 的 Scene 身份解析集中到一个函数，并固定优先级：

1. route meta；
2. path param；
3. query `scene_key` / `sceneKey` / `scene`；
4. 已加载合同 envelope；
5. 动作/菜单元数据。

原生动作结果携带的 `/a?scene_key=...` 因而原样进入 Contract V2 请求。测试同时
固定“已注册 Scene path 优先于 query hint”和“query 不被陈旧合同/动作元数据
覆盖”，避免把路由身份重新分叉成按按钮或按页面判断。

## 验证

- `make verify.frontend.cross_model_action_navigation.unit`
- `make verify.frontend.action_view_page_actions.unit`
- `make ci.local.iteration`
- 精确 HEAD 的远端必需检查
- 合并后主线部署
- 企业初始化页全部按钮逐个点击，读取实际 URL、Contract V2 请求与页面结果

## 基线证据缺口

首次 `ci.local.iteration` 发现 `verify.frontend.action_view_page_actions.unit`
仍要求已由 PR #1122 正式退役的业务分类选择器，并固定旧的 16 个
`ScButton` 投影。该断言属于验证工具基线漂移，不属于本次 Scene 身份消费缺陷。

处理方式是按退役后的真实产品面把精确投影数修正为 15，移除业务分类选择器
期望，并增加“该退役入口不得重新出现”的反向断言。没有恢复已删除的产品事实，
没有放宽 ActionView 的页面动作数量、组件类型或状态控制保护。

继续执行又发现覆盖层生命周期守卫仍要求 ActionView 包含同一个已退役
`ScDialog`。同样按 PR #1122 的退役事实修正：ActionView 不再登记为覆盖层
消费者，保留“不得重新出现业务分类覆盖层”的反向断言，并删除已无消费者的
废弃导入。附件预览、消息抽屉和移动导航的共享覆盖层生命周期约束保持不变。

## 动作入口与表单入口分叉的根因

后端没有动作事实与表单事实两套真相。两条前端路由最终都消费同一个
`ui.contract.v2` 归一化契约；`action_open` 与 `model` 只是请求入口方式。

当前分叉来自前端页面运行时的历史拆分：

1. `/a/:actionId` 进入 `ActionView`，先加载 action 契约。
2. 当契约声明 `pageInfo.viewType=form` 时，`ActionView` 不直接渲染，
   而是跳转到 `/f/:model/:id`。
3. `/f`、`/r` 进入 `ContractFormPage`，该页面再次加载 action 或 model 契约，
   并独立维护 Scene、导航及请求上下文。
4. action 结果直接声明 form 目标时，可从按钮导航直接进入 `/f`，绕过
   `ActionView`；action 结果声明列表目标时则停留在 `/a`。

因此“企业信息”与“组织架构”的差异不是后端事实不同，而是按钮结果分别命中
了 form 目标和 action 列表目标，随后由两个独立前端消费实现处理身份。修复
必须统一契约页面入口、请求上下文和 Scene 身份消费；collection 与 form
渲染器可以继续分开，但不能各自拥有第二套入口身份。
