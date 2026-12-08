# Platform Duty Action Scene 01

日期：2026-12-08

## 问题

平台管理员从平台职责列表点击“新建租户”后进入裸路由 `/a/102`：

```text
SCENE_ADMISSION_REQUIRED:
action/menu page delivery requires scene_key
```

前端把该 409 显示为“数据已发生变化”。平台职责已声明 Action XMLID，
但其投影路由没有携带该原生 Action 的稳定 Scene 身份。

## 修复边界

每个 Action-backed 平台职责必须显式声明唯一的 Scene key：

```text
entry.<action_xmlid>
```

平台职责投影将 `scene_key` 查询参数附加到 `/a/<id>` 路由，并继续在
surface 中声明同一个 `scene_key`。缺少声明的 Action 职责在投影阶段
fail-closed，不允许生成裸 Action 路由。

前端不推导 Scene 身份，只消费平台职责契约中的 route 和 scene_key。

平台 Action 的 Scene key 是原生 Action shell 的稳定委派身份，不是已注册的
数据库 Scene。路由守卫仅在 Scene 已注册时把 Action 路由规范化为 `/s/<key>`；
没有注册 Scene 时保留 `/a/<id>?scene_key=<entry-key>`，由 Contract V2
验证 Menu/Action 身份后直接交付原生 Action 页面。

## 验证

- `make verify.platform.duty.contract.unit`
- `make ci.local.iteration`
- 受保护 PR 精确 HEAD 必需检查
- 主线部署后以平台管理员从平台职责入口实际打开“新建租户”
