# Enterprise Action Target Scene Identity 02

日期：2026-12-08

企业信息按钮真实执行显示：来源 Scene 与目标 Action 的准入身份不同。

- 来源：`entry.smart_construction_core.menu_sc_enterprise_initialization`
- 目标 Action 965：`entry.smart_construction_core.action_sc_enterprise_company`

因此后端不能把来源 Scene 原样写入返回的 `entry_target`。正确所有权是：

1. `execute_button` 从返回 Action 的 XMLID、Action ID 和 Menu ID 生成目标
   native-delegate Scene 身份。
2. 前端优先消费 `entry_target.scene_key`。
3. 只有目标未声明 Scene 时，路由连续性兜底才继承当前来源 Scene。

本次同时更新 assembled contract cache version 与输入 SHA，防止旧契约缓存继续服务。
