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

## 独立评审 R1 收口

独立评审在原有两项产品语义整改之外发现：

- 操作成功回执只读取保存开关，部分保存成功但未生效的组合仍显示“本企业已启用”。
- 上游中心名称缺失且与中心 key 相同时，跨中心说明仍可能显示技术编码；正常跨中心
  场景还会重复显示两次相同的“本企业已启用”。

整改后：

- 场景/菜单回执分别消费既有 `configured_enabled` 与 `effective_enabled`：
  生效时显示实际启用状态，停用时显示实际停用状态；保存成功但未生效时显示对应
  业务中心、场景或菜单状态原因。
- 回执固定说明“本次操作不改变用户授权”，不再从单次企业场景操作推导用户已有授权。
- 场景目录投影省略“原维护中心”信息；中心显示名与中心 key 相同时回退为
  “未命名业务中心”，不再把技术编码送上页面。
- 跨中心场景只在场景状态与当前归属中心状态不同时追加场景级状态，消除重复的
  “本企业已启用”。
- 导航刷新会重载 `system.init` 并短暂卸载配置路由。既有 scenario composable 现仅在
  同账号、同公司、导航刷新期间保留本次已校验的瞬态回执，下次挂载消费；权限、
  场景事实和导航刷新机制均未改变。
- 变更的 `business_scene_enablement.py` 属于既有 Contract V2 装配缓存输入，
  缓存版本推进到 `v328` 并重新绑定输入摘要 `ab6ef3dd...5a4d`。

## R1 验证

| 检查入口 | 结果 |
|---|---|
| `make verify.navigation.publication_consumers.unit` | PASS |
| `make verify.frontend.workspace_scenario_lifecycle.unit` | PASS |
| `make verify.frontend.typecheck.strict` | PASS |
| `make verify.frontend.lint.src` | PASS（仅有既有 warning） |
| `make verify.frontend.build` | PASS |
| `make verify.frontend.component_driver_takeover.unit` | PASS |
| `make verify.frontend.rendering_detail_state.unit` | PASS / 82 |
| `make verify.unified_page_contract.v2.assembler` | PASS |
| `make verify.product.fact_closure.orm` | PASS / VERIFIED / 1 |

隔离浏览器验收入口为一次性 `sc-local-clean/sc_clean`（`/t/clean`），绑定当前
HEAD `17b5b8cbc8e46d7e8295611c8de3d5185d5eb955` 与 clean 前端构建摘要
`67bf2ea9ce4b8303edbfcb4181e96e1a19a06a69e60da18deb6f4cb51cc90ada`，共
54 项断言全部通过：

- 有权账号完成正常启停、全部菜单停用、所属业务中心停用三类回执反例，验证实际
  生效状态、具体原因和“本次操作不改变用户授权”。
- 跨中心说明为“已按实际导航归属到 工作台；场景开关影响该入口”，不含维护中心
  技术编码，跨中心标题不重复“本企业已启用”。
- 无权财务账号没有“业务中心维护”导航入口；直达配置页仅只读、所有开关禁用；
  带真实会话令牌的 `scenario.activation.set` 请求返回 `403 PERMISSION_DENIED`。
- 全部临时开关变更均恢复，结束时配置摘要与开始时一致。
- 浏览器原始回执：
  `.runtime/agent-runs/ENTERPRISE-SCENARIO-SCOPE-LANGUAGE-20261225/browser/receipt.json`。

最终 `make ci.local.iteration` 已通过整改范围和生成证据守卫；仍仅在未修改的
`One2ManyCellEditor.vue` 既有 Unicode 图标基线上停止，分类为
`baseline_evidence_defect`。远端精确 HEAD CI 与独立复审仍待完成；本轮不合并、
不部署。

## 当前候选失败点与补跑记录

- 当前候选：`2bcdc900941480af2c5ecb86669516575fa47cc2`。
- `make ci.local.iteration` 复跑仍在前两个已执行目标中的
  `verify.frontend.style_system.guard` 停止，根因仍是未修改的
  `One2ManyCellEditor.vue` Unicode 图标，分类 `baseline_evidence_defect`；
  该主线问题由独立 PR #1368（STYLE-01）处理，不混入 #1367。
- 原始失败记录完整保留在
  `.runtime/agent-runs/ENTERPRISE-SCENARIO-SCOPE-LANGUAGE-20261225/ci-local-iteration-r1-final-failure.log`，
  执行回执为
  `.runtime/frontend-dev-validation/executions/20261225T053518Z-441704-553080208/receipt.json`。
- 失败点之后与本轮 R1-01/R1-02 直接相关的登记目标已显式补跑并通过：
  `verify.frontend.system_init.contract.unit`、
  `verify.frontend.systemic.convergence.static`、
  `verify.intent.execution_boundary.guard`、
  `verify.scenario.center_projection.guard`、
  `verify.system_init.contract.schema.guard`、
  `verify.test.coverage.registry`；原始日志为
  `.runtime/agent-runs/ENTERPRISE-SCENARIO-SCOPE-LANGUAGE-20261225/r1-post-failure-gates.log`。

## 主线同步与 R1-01/R1-02 最终收口

- #1368 已合入主线 `3add18c391e370181339f699b0016e4d918abe9d`。本分支通过受管
  `workspace.branch.merge-main` 保留已发布历史，形成普通双亲同步提交
  `97cc9e4f0d2cdc1d3202a991f9eae48148418e95`，没有 rebase、强推或修改远端主线。
- 同步冲突严格收敛为三份源码及其生成清单：
  `EnterpriseSidebarCatalog.vue` 保留 #1367 的后端授权 `navigation` 消费，并采用
  #1368 的 `menu-search-nodes` / `has-navigation` 短横线规范；
  `generate_frontend_rendering_detail_inventory.py` 与对应测试同步使用短横线绑定，
  保留两项 camelCase 严格拒绝反例；三个受影响渲染清单由既有生成器重建。
- 导航刷新瞬态回执已绑定生产方上下文 epoch、会话令牌、公司身份和操作 actor。
  公司身份未确定、令牌变化、公司变化、epoch 失效或目录返回的 actor 不一致时不恢复
  历史回执；目录返回后再次核对公司和目录归属。场景/菜单回执与中心回执统一处理。
- 生命周期反例覆盖：公司未知时的场景、菜单和中心回执；场景和中心在 epoch 变化后的
  旧回执；目录 actor 与操作 actor 不一致。原“同账号同公司保留、切公司和换令牌清除”
  正例继续通过。

同步后实现候选 `342c0c25282c33f2df513a972b1aa9815c66997e` 的本地结果：

| 检查入口 | 结果 | 原始证据 |
|---|---|---|
| `make ci.local.iteration` | PASS / 31 个目标 | `.runtime/agent-runs/ENTERPRISE-SCENARIO-SCOPE-LANGUAGE-20261225/final-ci-local-iteration-342c0c2-exact.log` |
| `make verify.frontend.rendering_detail_state.unit` | PASS / 82 项，渲染缺口 0 | 同上 |
| `make verify.product.fact_closure.orm` | VERIFIED / 1 项 | `.runtime/test-baseline/1798180376779781931/receipt.json` |
| `make verify.frontend.workspace_scenario_lifecycle.unit` | PASS / 14 个场景组件用例 | 同上 |

上轮记录中绑定 `17b5b8cbc` 的 54 项浏览器证据与当前候选存在产品代码差异，已明确失效，
不作为本候选通过证明。最终提交后的精确 HEAD 必须重新绑定源码修订和 clean 前端构建
摘要，完成有权/无权账号的隔离浏览器对照；四项远端必需 CI 也只接受该精确 HEAD。

## 独立评审 R3-01 回执一致性收口

独立复现表明：目录重新加载后，历史回执虽仍属于同一公司、账号和上下文 epoch，
但其保存的启用结论可能已经落后于最新目录；面板随后把旧结论与最新原因组合，形成
“已保存启用，但尚未生效：本企业已启用”等矛盾。

本轮只在前端既有目录加载消费处收敛回执：

- 场景/菜单回执在每次目录返回后核对目标最新 `configured_enabled` 与
  `effective_enabled`；任一项变化即清除历史回执，由最新目录直接表达事实。
- 中心回执核对最新选中的中心集合、全部生效场景集合、受影响中心配置值及
  `enabled_scene_count`；任一项变化即清除历史回执。
- 回执身份、当前公司和目录归属不变且上述事实一致时，正常回执继续保留。
- 不修改权限引擎、启停机制、后端契约、数据库或持久化存储。

生命周期专项新增并实际通过：

- 中心停用时保存启用场景，另一会话随后启用中心，清除旧场景回执。
- 中心停用时保存启用菜单，另一会话随后启用中心，清除旧菜单回执。
- 原本生效的场景，另一会话随后停用所属中心，清除旧生效回执。
- 中心选择不变但另一会话停用所属场景，清除旧中心回执。
- 额外覆盖：仅未受影响中心的选择集合变化时，也清除旧中心回执。
- 组件级验证：目录事实变化后，页面不再渲染带“本次操作不改变用户授权”的旧回执。

本轮本地登记专项均已通过：`verify.frontend.workspace_scenario_lifecycle.unit`、
`verify.frontend.typecheck.strict`、`verify.frontend.lint.src`、
`verify.frontend.lint.scripts` 和
`verify.frontend.component_driver_takeover.unit`。受影响 component-driver 清单已由
生成器刷新；渲染详情清单不扫描本次修改的 `.ts`/`.mjs` 文件，按输入依赖保持不变。
