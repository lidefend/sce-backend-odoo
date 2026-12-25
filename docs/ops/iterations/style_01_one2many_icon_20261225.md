# One2ManyCellEditor 图标设计系统收敛（STYLE-01，2026-12-25）

## 架构定位

- Formal Product Layer：P0 平台内核产品
- Layer Target：共享 One2Many 单元格编辑器呈现
- Affected Module：共享前端表单组件
- Standard vs User-Specific：标准产品
- Why Here：`One2ManyCellEditor.vue` 持有移除标签按钮的图标呈现，并已消费设计系统组件；设计系统也已提供正式关闭图标。
- Why Not Elsewhere：样式守卫的判断正确，业务逻辑和交互事件无需发生变化；不应修改守卫、增加豁免、复制图标实现或在业务层补偿。

## 范围与约束

- 仅将移除标签按钮中的 Unicode `×` 替换为现有 `ScIcon` 关闭图标。
- 将主从关系集合的创建命令收敛为一个受守卫约束的 `ScButton` 模板节点，保留按声明生成多个分节创建按钮或回退到默认创建按钮的既有行为。
- 消除 `verify.frontend.lint.src` 在主线已存在的 41 条属性顺序、属性换行和规范属性名警告；只做机械样式收敛，不修改 ESLint 配置或规则。
- 修正关系字段组件夹具对 `X2ManyRelationRenderer` 已合法导入的真实组件分类，继续对未登记或未知组件 fail-closed。
- 保留按钮元素、现有无障碍标签、点击处理及标签自动保存交互。
- 不修改守卫、图标适配器、白名单、业务行为、后端契约、权限或数据。

## 验证责任

| 层 | 入口 | 责任 |
|---|---|---|
| 本地精准验证 | `make ci.local.iteration` 与已登记定向目标 | 证明样式守卫、正式图标资源、关系动作原语和原生嵌入控件行为均通过 |
| 远端 PR 集成 | 精确 HEAD 必需检查 | 对当前目标基线验证独立候选 |
| 定时发布资格 | 合入后的主线定时检查 | 本独立 PR 不主张发布资格 |

## 主线缺陷与警告收敛

- `verify.frontend.style_system.guard` 原先在未修改的 `One2ManyCellEditor.vue` 上失败，现已改用正式 `ScIcon`。
- `verify.frontend.relational_action_primitives.unit` 在未修改的 `X2ManyRelationRenderer.vue` 上发现的模式与命令计数漂移，已通过单一受约束创建按钮模板收敛；未改守卫。
- `verify.frontend.professional_relation_field.unit` 将既有的真实 `NativeColorPicker.vue` 依赖误归为附件桩；夹具按精确路径补正为真实依赖，并新增未知组件负例，继续 fail-closed。
- `verify.frontend.lint.src` 在主线已有的 41 条属性顺序、换行和规范属性名警告已清零；未改 ESLint 规则或配置。

`verify.frontend.style_system.guard` 仍会报告 5 条既有结构体积 `size-advisory`。它们是显式非阻断的拆分建议，消除它们需要新增/重排运行时模块并转入 `refactor/*`，不属于本次整改，也不通过修改预算、守卫或豁免隐藏。

## 验证结果

| 检查入口 | 结果 | 证据 |
|---|---|---|
| `verify.frontend.style_system.guard` | PASS，20 tests | `.runtime/agent-runs/STYLE-01-MAINLINE-ICON-20261225/style-system-final.log` |
| `verify.frontend.official_icon.unit` | PASS，56 tests | `.runtime/agent-runs/STYLE-01-MAINLINE-ICON-20261225/official-icon-final.log` |
| `verify.frontend.relational_action_primitives.unit` | PASS，12 tests | `.runtime/agent-runs/STYLE-01-MAINLINE-ICON-20261225/relational-action-primitives-final.log` |
| `verify.frontend.professional_relation_field.unit` | PASS，151 tests | `.runtime/agent-runs/STYLE-01-MAINLINE-ICON-20261225/professional-relation-field-r2.log` |
| `verify.frontend.native_embedded_widget.browser` | PASS，1 browser run | `.runtime/agent-runs/STYLE-01-MAINLINE-ICON-20261225/native-embedded-widget-final.log` |
| `verify.frontend.lint.src` | PASS，0 warnings | `.runtime/agent-runs/STYLE-01-MAINLINE-ICON-20261225/frontend-lint.final.log` |
| `make ci.local.iteration` | PASS，41/41 targets，0 not_run | `.runtime/agent-runs/STYLE-01-MAINLINE-ICON-20261225/ci-local-iteration-r2.log` |

第一次增量执行在 `verify.frontend.professional_relation_field.unit` 第 25 个目标失败，
完整失败日志保留在 `.runtime/agent-runs/STYLE-01-MAINLINE-ICON-20261225/ci-local-iteration.log`。
修复夹具后从同一候选续跑，复用了未变化的已通过目标，最终 41/41 目标全部通过。
精确 HEAD 的远端必需 CI 仍待提交推送后执行。

## 独立终审 R1-01 收口

- `scripts/audit/generate_frontend_rendering_detail_inventory.py` 的
  `EnterpriseSidebarCatalog.vue` 绑定检查已同步为规范短横线属性
  `:menu-search-nodes` 与 `:has-navigation`；新增反例继续严格拒绝旧的 camelCase
  属性，不扩大匹配集合或增加豁免。
- 已通过受管生成入口 `make refresh.frontend.rendering_detail.inventory` 重新生成
  三份受影响清单。
- 增量选择已补充
  `EnterpriseSidebarCatalog.vue` 与
  `component-professionalization-inventory-v1.json` 到
  `verify.frontend.rendering_detail_state.unit` 的依赖关系。

R1-01 核验结果：

- `test_navigation_hierarchy_sources_have_machine_proven_completion`：PASS。
- 新增的 camelCase 属性反例测试：PASS，严格匹配保持。
- `verify.frontend.dev.incremental.unit`：PASS，386 tests。
- 三份渲染清单的 `--check`：PASS，生成结果 deterministic/current。
- `frontend_rendering_detail_state_guard.py`：PASS。

完整执行
`verify.frontend.rendering_detail_state.unit` 仍被主线既有的 3 个未归属渲染缺口阻断
（`NativeRelationBarcodeScan.vue`、`NativeColorPicker.vue`、
`KanbanRecordActivities.vue`），因此该目标保持真实的 FAILED 记录，不记为通过；
本轮 R1-01 未扩大范围去处理这些与样式整改无关的既有基线缺口。
完整前后日志位于
`.runtime/agent-runs/STYLE-01-MAINLINE-ICON-20261225/rendering-detail-r1-before.log`
与
`.runtime/agent-runs/STYLE-01-MAINLINE-ICON-20261225/rendering-detail-r1-after.log`。
