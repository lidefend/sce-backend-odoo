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

根因是平台职责投射绕开了普通原生入口使用的 `SceneShellCompiler`：
前者直接生成 `/a/<id>?scene_key=...`，后者生成 request-level
native-delegate Scene。随后前端被迫根据“Scene 是否注册”猜测路由类型，
形成入口生产与消费的双重分叉。

每个 Action-backed 平台职责必须显式声明唯一的 Scene key：

```text
entry.<action_xmlid>
```

平台职责的原生 Action 不再绕过场景交付链。职责投影生成统一的
`/s/<scene_key>`，并由同一个 `SceneShellCompiler` 为 authority-only
Action 生成 native-delegate scene-ready shell。缺少身份或出现 `/a` 平行
路由时在投影阶段 fail-closed。

前端不推导 Scene 身份，只消费平台职责契约中的 route 和显式
`entry_target.type=scene`。

平台 Action 的 Scene key 是原生 Action shell 的稳定委派身份，不创建
`sc.scene` 业务事实。平台职责与普通 native-delegate 入口共用同一编译器、
同一 `/s/<scene_key>` 载体和同一 Contract V2 准入。`/a` 仅保留给显式原生
Action 轨，不因携带 `scene_key` 被前端升级为 Scene。

## 验证

- `make verify.platform.duty.contract.unit`
- `make verify.scene.shell_compiler.unit`
- `make verify.frontend.typecheck.strict`
- `make ci.local.iteration`
- 受保护 PR 精确 HEAD 必需检查
- 主线部署后以平台管理员从平台职责入口实际打开“新建租户”

`effective_delivery_service.py` 的原运行时映射仍指向已在 e4c8f1185
删除的 `TestReleaseGateFailClosed`，本地增量执行因此得到 0 项测试并
fail-closed。该文件当前的同源运行态覆盖位于
`smart_construction_scene:tests/test_company_route_scope_cache.py`，映射已改为
`verify.scene.company_route_scope_cache.orm`；这不是降低门禁，而是把旧标签
改到当前真实测试所有者，并退役已无实现的旧 target。

远端 `backend_impact_suite / plan` 同时暴露了 `system_init_identity_payload.py`
与 `effective_delivery_service.py` 未登记为运行输入的问题。两项均加入
`ProjectionAndRouteTests` 的 `runtime_inputs`，由同一个非零精准契约审计承接。
