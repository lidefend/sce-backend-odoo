# Scene Form Identity Propagation 01

日期：2026-12-08

## 现象

平台管理员从“新建租户”进入 `/s/entry.smart_core.action_sc_platform_tenant_onboard_wizard`
后，`ui.contract.v2(action_open)` 已成功返回 native-delegate Scene。ActionView
随后将默认 form 目标转换为 `/f/sc.platform.tenant.onboard.wizard/new`，但该
form 请求没有携带 `scene_key`，后端按既有契约返回 `SCENE_ADMISSION_REQUIRED`，
前端显示“数据已发生变化”。

## 根因

`useActionViewNavigationRuntime.resolveCarryQuery()` 只从当前 query 复制导航身份。
Scene 身份位于 `/s/:sceneKey` 的路径参数中，不在 query，因此默认 form 重定向和
后续记录导航丢失了同一个 Scene key。

## 修复

ActionView 的统一 carry query 必须显式加入当前 Scene identity，使：

- `/s/<scene_key>` 的嵌入 Action 打开 form 时继续携带 `scene_key`；
- 行进入记录、列表状态同步和默认 form 重定向使用同一身份；
- 后端继续作为 Scene admission 和原生权限的唯一权威。

不新增 Scene 数据，不放宽 `SCENE_ADMISSION_REQUIRED`。

## 验证

- `make verify.frontend.collection_row_action_identity.unit`
- `make ci.local.iteration`
- 受保护 PR 精确 HEAD 必需检查
- 部署后实际点击“平台职责 → 新建租户”
