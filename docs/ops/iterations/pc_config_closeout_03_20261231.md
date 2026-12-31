# PC-CONFIG-CLOSEOUT-03：企业业务范围与场景启用正式入口收敛

## 当前身份

- 初始基线：`e0dc2dd98ecd0276f77c2a506d335d71ff01b4ca`
- 同步后的主线：`72ecded90c2c78b2b3def115cc2598b173229168`
- 分支：`fix/pc-config-closeout-03-20261231`
- 产品层：P1 施工产品配置；验证登记属于 P4
- 模块：`smart_construction_core`、`smart_construction_scene`

## 目标

保留现有产品场景定义、企业启用存储、导航准入和权限机制，仅收敛正式入口与发布事实：

- 产品场景结构由产品场景定义动作维护；
- 企业业务范围由 `smart_construction_scene` 已有的企业启用动作维护；
- 消除重复菜单 XMLID 声明；
- 验证启停写入、缓存刷新、导航回读和直接访问拒绝；
- 不为本批新增平行模型、Action、路由、配置键或授权事实。

## 非目标

- 不整改 PC-04 至 PC-07。
- 不重构场景运行时、角色授权、ACL、Record Rule 或公司/项目范围。
- 不改前端，不部署，不写入持久数据库或企业业务数据。

## 验证结果

| 层 | 入口 | 结果 |
| --- | --- | --- |
| 页面边界 | `make verify.frontend.page_contract_boundary.guard` | PASS；唯一声明、目标 Action 与历史隐藏入口均通过 |
| 产品中心策略 | `make verify.product_center.policy.unit` | PASS；23 项，含重复声明及历史入口重开反例 |
| 菜单事实 | `make verify.product.menu.contract_v1.guard` | PASS；9 项 |
| 场景组织 | `make verify.product.scenario.organization.unit` | PASS；20 项 |
| 发布清单 | `make verify.product.menu.release_manifest_v2.guard` | PASS；26 项，149 个正式产品菜单 |
| 选测器 | `make verify.ci.precise_selection.unit` | PASS；266 项 |
| 本地精准 | `make ci.local.iteration` | PASS；9 个目标、168 项测试，receipt 见下 |
| 产品事实 | `make verify.product.fact_closure.orm` | PASS；1/1，安装事实与产品契约一致 |
| 企业初始化旅程 | `make verify.enterprise.initialization.journey.orm` | PASS；3/3，含菜单回读、历史入口隐藏与启停链路 |
| 远端集成 | 精确 PR HEAD 的四项必需 CI | 待发布 |
| 定时主线发布 | 不适用；本批不声明主线发布资格 | excluded |

## 实施边界判定

- `smart_construction_core` 的
  `action_sc_product_scenario_business_scope` 是发布菜单使用的原生导航投影，
  负责把正式产品入口交给统一的 `enterprise_business_scope` 前端承载。
- `smart_construction_scene` 的
  `action_sc_enterprise_scenario_activation` 继续承载场景模块自己的原生办理窗口
  与企业启停能力，不反向要求 core 依赖 scene。
- `menu_sc_product_scenario_business_config` 仅在完整产品菜单事实源中声明一次，
  且始终指向企业业务范围投影；产品场景定义
  `action_sc_product_scenario` 与 `tree,form` 维护视图保持独立。
- `smart_construction_scene.action_sc_enterprise_scenario_activation` 继续承载
  场景模块自己的原生办理窗口与企业启停能力，不反向要求 core 依赖 scene。
- 历史 `smart_construction_scene.menu_sc_enterprise_business_scope` 保留 XMLID 与
  Action 关系，但设为不可见，不再与正式产品菜单形成第二个人工入口。

该结果依赖单一正式菜单身份和单向依赖：产品发布事实只引用 core 中可安装、
可版本化的导航投影 Action，场景模块保留原生执行 Action 与 View，前端由同一
`enterprise_business_scope` 契约进入。没有新增平行模型、Action、路由、配置键或
授权事实。

## 原始证据

- 最终 `ci.local.iteration`：
  `.runtime/frontend-dev-validation/executions/20261231T100333Z-1187205-667463577/receipt.json`
- 最终产品事实：
  `.runtime/test-baseline/1798711476574069486/receipt.json`
- 最终企业初始化旅程：
  `.runtime/test-baseline/1798711682155807362/receipt.json`

## 独立终审补证

独立终审指出，原候选主要证明正式菜单与 scene Action 分别存在，还未从唯一
正式菜单出发证明真实办理落点。本轮补证不新增菜单、Action 或映射，验证以下
现有单向链路：

- 业务配置管理员确实能看到
  `smart_construction_core.menu_sc_product_scenario_business_config`，且看不到
  已停用的历史菜单。
- 正式产品发布路由权威只返回该菜单与
  `smart_construction_core.action_sc_product_scenario_business_scope` 的一个
  组合，并投影到 `enterprise_business_scope` 的
  `/admin/enterprise-initialization/business-scope`。
- 页面链路守卫证明该路由进入 `EnterpriseInitializationView`，渲染
  `ScenarioActivationPanel`，并由 `useScenarioActivation` 发起
  `scenario.activation.set`。
- ORM 旅程从该正式入口调用现有 scene `ScenarioActivationSetHandler`，核对
  `ir.config_parameter` 权威存储、缓存刷新后的读取结果和恢复值。
- 企业业务配置管理员仍不能修改产品场景定义；撤权后菜单不可见，
  `authorize_intent` 与直接模型办理均以后端 `AccessError` 拒绝。

补证验证结果：

- `make verify.changed_tests.orm`：PASS，4/4；回执
  `.runtime/test-baseline/1798719845379881530/receipt.json`
- `make ci.local.iteration`：PASS，只执行产品和覆盖登记 2 个目标；回执
  `.runtime/frontend-dev-validation/executions/20261231T123925Z-3178796-559344505/receipt.json`
- 唯一产品事实闭环：PASS，1/1；回执
  `.runtime/test-baseline/1798720767746478826/receipt.json`

未把 core Action 强行绑定到 scene 原生 View：仓库整改门禁明确拒绝在 `fix/*`
分支新增 XML 记录，且 core 不能反向依赖 scene。实际产品入口由现有
`enterprise_business_scope` 路由进入场景启停面板，并调用 scene Handler 完成
写入与回读；这一链路由上述静态守卫和安装态旅程共同证明。

最终测试前的三次失败均发生在产品事实选测器，不是安装或业务断言：

1. 选测器无法证明前置重复声明已被后置完整声明覆盖；
2. 扩展跨文档检查时误把任意清单 XML 均当作纯原生配置文档；
3. `menuitem.groups` 与 `ir.ui.menu.groups_id` 的同义权限字段未归一。

所属层均为 P4 验证工具，已按 PIT-173 修复并加入正反例；失败日志保留在：

- `.runtime/test-baseline/1798710135707613571/receipt.json`
- `.runtime/test-baseline/1798710862463547837/receipt.json`
- `.runtime/test-baseline/1798711167820350187/receipt.json`

补证提交已进入原 Draft PR 分支；尚未合并或部署。

## 主线同步

远端 main 在本批验证期间推进到
`72ecded90c2c78b2b3def115cc2598b173229168`。通过受管
`workspace.branch.merge-main` 保留已发布提交历史并形成普通双亲同步提交，
仅 `.agent/EXECUTION_PITFALLS.md` 的追加编号发生冲突：保留 main 已占用的
PIT-172，本批条目归为 PIT-173。合并后运行基线更新为精确 main，不重写此前
已批准或已审查的提交。
