# 企业场景启用范围与个人菜单授权表达整改（2026-12-25）

## 架构定位

- Formal Product Layer：P1 施工行业标准产品
- Layer Target：企业业务场景配置投影与已授权产品导航消费
- Affected Modules：`smart_construction_scene`、共享产品前端壳
- Standard vs User-Specific：行业标准产品
- Why Here：企业启用范围与正式业务中心名称由场景目录投影持有；业务侧栏只消费后端已经授权的 canonical navigation。
- Why Not Elsewhere：不修改 Odoo ACL、企业角色或数据权限，不在前端从企业启停状态推导个人访问能力，不新增配置键、模型或平行状态。

## 本次范围

- 配置页统一使用“本企业已启用/本企业已停用”表达企业配置范围。
- 菜单与场景计数改为“已启用”口径。
- 跨中心说明使用正式中文业务中心名称，不以技术编码兜底。
- 业务侧栏不再根据企业场景目录追加未授权占位节点，只展示已授权正式导航。

## 明确排除

- Odoo 权限组、业务角色、字段访问和记录规则。
- 场景启停存储值与业务启停语义。
- 发布编排 PR #1366、练习租户快照、数据库迁移与部署。

## 收敛结果

- 场景配置投影继续持有企业启用事实，中心名称优先读取正式发布中心定义。
- 配置页的摘要、计数、回读和状态统一使用企业启用口径，不再用“已生效”暗示当前账号权限。
- 共享业务侧栏只消费后端已授权的 canonical navigation；原企业目录补节点文件和未授权占位状态已删除。
- 共享侧栏不再读取 `scenario.activation.catalog.get`，个人无权场景只保留在企业配置页。
- 未修改 ACL、企业角色、字段访问、记录规则或权限裁决器。
- 渲染清单同步收敛到侧栏的新职责，并将三个既有设计系统复合组件登记回原归属批次，不新增渲染机制。

## 本地验证

| 检查入口 | 结果 | 测试数 |
|---|---|---:|
| `make verify.navigation.publication_consumers.unit` | PASS | 245 |
| `make verify.frontend.navigation_shell.unit` | PASS | 296 |
| `make verify.frontend.workspace_scenario_lifecycle.unit` | PASS | 480 |
| `make verify.frontend.rendering_detail_state.unit` | PASS | 82 |
| `make verify.product.fact_closure.orm` | PASS / VERIFIED | 1 |

`make ci.local.iteration` 执行到 16 个目标后被既有基线问题阻断：
未修改的 `frontend/apps/web/src/components/template/One2ManyCellEditor.vue`
仍混用 Unicode 图标，触发 `verify.frontend.style_system.guard`。该文件由
主线既有提交 `cea41b0d7` 引入，本分支未修改，分类为
`baseline_evidence_defect`，不纳入本次产品整改。

该失败点之后的直接相关目标已通过精确入口补跑：

- `verify.frontend.system_init.contract.unit`
- `verify.frontend.systemic.convergence.static`
- `verify.intent.execution_boundary.guard`
- `verify.scenario.center_projection.guard`
- `verify.system_init.contract.schema.guard`
- `verify.test.coverage.registry`

精确 HEAD 必需 CI 留待远端 PR 执行。
