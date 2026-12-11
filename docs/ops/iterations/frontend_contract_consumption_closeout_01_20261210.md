# Frontend Contract Consumption Closeout 01

日期：2026-12-10

## 目标

前端产品页面只消费 `system.init` 导航事实和 `ui.contract.v2`，不再读取
SceneReady 页面实现、`native_delegate` / `designed_scene` 实现标签或第二次
`system.init(scene_ready_mode=full)` 补抓。

## 边界

- 本轮只修改前端消费、对应单测、静态守卫和批次记录。
- 不修改后端契约、schema、原生 Action、Menu、ACL、Record Rule 或数据库。
- 不重复验证 Odoo 原生机制。
- 不部署，不热修。

## 状态

候选身份：

- branch：`refactor/frontend-contract-consumption-closeout-20261210`
- baseline：`967618442bda0cc2bfb6fefb102c14fb225742b6`

批次实现、受保护主线集成和日常开发部署均已完成。独立真实租户用户验收不在本 run
的完成范围内。

## 消费边界

- `system.init` 只负责启动和导航：会话直接使用 `scenes`、`navigation`、
  `route_authority`、`default_route`、`role_surface`、`capabilities` 等启动事实。
- `scene_ready_contract` 只在初始化契约解码器中做结构校验，不再写入会话作为产品页面第二事实源。
- `/p/:sceneKey` 只通过一次 `ui.contract.v2` 请求获得页面字段、验证、动作、布局、权限和身份。
- 创建后的落点使用当前 Contract V2 的 `pageInfo.sceneKey`，不再消费 `next_scene_key/route`。

## 本轮变更

- 删除前端 SceneReady 页面消费：`sceneReadyResolver`、`SceneBlocksRenderer`、
  `sceneBlockAction`、`actionViewStrictContract`、`contractStrictMode`。
- 删除 ActionView、ContractFormPage 中的第二次 `system.init(scene_ready_mode=full)`
  补抓、`native_delegate/designed_scene` 标签判断和旧 strict 投影分支。
- Scene 注册表只保留 `system.init.scenes` 的导航事实，不再合并
  `scene_ready_contract.scenes`。
- Contract V2 必填字段统一包含 `runtimeContract.validationRules`、字段状态与提交策略。
- 集合页动作与表单动作只使用 Contract V2 action rule、button status、presentation
  tier 和 `actionSemantics`；集合页不消费仅供表单当前记录状态裁定的
  `actionContract.primaryResolution`。
- 更新初始化契约消费者声明：`scene_ready_contract` 的实际消费者是初始化解码器，
  不是 Session 页面运行时。
- 静态守卫新增产品页实现词和第二 SceneReady 源扫描，发现即 FAIL。

## 契约表达的系统判断

本轮不采用“页面看起来能打开”作为契约表达证明，而使用三层可审计判据：

1. **契约根语义完整分类**
   - `contract_v2_render_authority_matrix.py` 从 schema 根属性递归收集契约域。
   - 每个根域必须登记为 `rendered_or_interaction_authority`、
     `validated_non_visual_authority` 或显式 gap。
   - 新增未分类根域直接 FAIL；当前结果：16 个根域、447 个 schema 字段、
     `unclassified=0`、`decoded_runtime_authority_gap=0`。
2. **关键语义真实消费**
   - `frontend_contract_basis_ledger.json` 为关键语义绑定声明站点、消费符号、
     缺失停机行为、回归守卫和行为测试。
   - 当前 48 条绑定，`scene_implementation_sites=0`、`open_defects=0`。
3. **可判别行为反例**
   - 契约字段缺失、非法或集合为空时必须有对应行为断言。
   - 仅构建成功、文本命中或静态字符串扫描不能证明语义已表达。

本轮通过该系统判据发现并修复了多处真实缺口：

- 列表指标只有运行时 `metric_fields`，schema 未正式声明；同时前端还保留了无契约承载的
  summary/overview 指标条。现已正式声明并消费 `metric_fields`，显式 `[]` 表示无指标，
  缺失则 `ContractGapError`；无契约的 summary/overview 指标条已删除。
- 集合页不存在脱离呈现层级的单一“主动作”业务语义。此前前端按
  `actions_primary_max` 对前 N 条动作切片，属于无契约依据的排序判断；本轮改为只认
  `actionRuleList[].presentation.tier=primary` 的呈现层级，按
  `presentationPriority` 排序。`actions_primary_max` 只约束该呈现层级的数量，超限停机；
  无 primary tier 声明时该槽为空。表单的 `actionContract.primaryResolution`
  仍只负责当前记录状态下唯一有效主操作的裁定，不被集合页借用或重新推导。
- 动作与筛选预算的缺失路径已改为真实契约路径
  `actionContract.surfacePolicies.*`，不再沿用无 `actionContract` 前缀的
  `surface_policies.*` 漂移口径。
- 将“presentation tier 被误当成单一主动作业务语义”登记为 `PIT-137`，后续集合页
  只能按呈现层级消费，并通过真实契约路径和声明归属守卫防止回归。
- 契约 schema 字节变化后同步重钉统一页面契约装配缓存输入
  `ASSEMBLED_CACHE_INPUTS_SHA256=627c604e...46407`，并把
  `ASSEMBLED_CONTRACT_CACHE_VERSION` 提升到 `v223`，避免继续服务旧装配结果。
- 列表 surface intent 此前在无契约声明时仍生成“业务列表 / 去我的工作”默认入口，属于
  无契约依据的产品语义。现无 `surfacePolicies.intent_profile` 时整段 focus intent 不展示，
  empty-state 主按钮也必须同时具备契约声明的 label 和 target。
- `list_project.json` 示例仍使用 `columnLabels`，与实际契约和消费端的 `column_labels`
  不一致；已纠正示例，schema 对 `listProfile` 顶层字段由开放对象收紧为显式字段集合。

## 验证

- `make verify.frontend.typecheck.strict`：PASS。
- `make verify.frontend.lint.src`：PASS。
- `make verify.frontend.lint.scripts`：PASS。
- `make verify.frontend.scene_entry_contract.unit`：PASS，128 个测试/断言计数；回执日志
  `.runtime/agent-runs/FRONTEND-CONTRACT-CONSUMPTION-CLOSEOUT-01-20261210/scene_entry_contract.log`。
- `make verify.frontend.scene_shell_contract.unit`：PASS，1 个测试；回执日志
  `.runtime/agent-runs/FRONTEND-CONTRACT-CONSUMPTION-CLOSEOUT-01-20261210/scene_shell_contract.log`。
- `make verify.frontend.contract_basis.unit`：PASS，25 个测试；回执日志
  `.runtime/agent-runs/FRONTEND-CONTRACT-CONSUMPTION-CLOSEOUT-01-20261210/contract_basis.log`。
- `make verify.frontend.contract_basis.enforce`：PASS，`scene_implementation_sites=0`、
  `open_defects=0`。
- `make verify.unified_page_contract.v2.schema`：PASS。
- `make verify.frontend.contract_v2_render_authority.unit`：PASS，16 个根契约域、
  447 个 schema 字段、`unclassified=0`。
- `make verify.frontend.contract_shape_projection.unit`：PASS，110 个测试/断言计数；
  `metric_fields` 的缺失/空集合、primary presentation tier、priority、预算超限及
  无声明空槽均有正反例。
- `make verify.frontend.action_view_page_actions.unit`：PASS，8 个守卫测试和 11 个动作
  权限用例；空态按钮同时要求声明的 label 与 target。
- `make verify.list.surface.clean`：PASS。
- `make verify.frontend.contract_header_action.unit`：PASS，真实动作构建链、通知导航、
  保存草稿语义和提交语义均通过。
- `make verify.frontend.contract_form_save_failure_recovery.unit`：PASS，创建后上传恢复、
  创建后提交交接和权限拒绝路径通过。
- `make verify.frontend.list_surface_search_contract.unit`：PASS，26 个测试。
- `make verify.frontend.standard_preview.unit`：PASS，146 个测试。
- `make verify.frontend.localized_display.unit`：PASS。
- `make verify.system_init.contract.schema.guard`：PASS。
- `make verify.product.fact_closure.orm`：PASS，1 个真实 ORM 测试；仅验证产品事实到契约闭包，
  不重复验证 Odoo 原生机制。
- `make verify.frontend.build`：PASS，构建指纹
  `6b0b08e70c0156444bd3e94baa443e7b0c5d740b222c057e1787ecd724d2b0d1`。
- `make ci.local.iteration`：PASS；最终增量回执
  `.runtime/frontend-dev-validation/executions/20261210T155558Z-1688407-412388949/receipt.json`。
- `make ci.delivery.freeze.prepare`：PASS；生成证据已刷新并通过 preflight，当前候选等待提交冻结。

## 收口与部署

- PR #1205 的精确 HEAD `2e0d2e9aa8c2ef8313e2c567586f373e9d4df40d` 通过
  `public_guard`、`merge_policy_gate`、`professional_quality_gate` 和
  `frontend_release_gate` 后合并；合并提交为
  `2b5cc55fe41c518eaea16576f1cd1af5042729b3`，合并时间
  `2026-12-10T16:12:02Z`。
- 日常开发运行时发布报告
  `.runtime/final-acceptance/daily-deployed/release/main/2b5cc55fe41c518eaea16576f1cd1af5042729b3/release.json`
  为 `PASS`，覆盖 bundle 同步、产品版本准备、前端构建、duty refresh/upgrade、
  demo/platform 服务身份对齐、发布产品面收敛、入口校验和构建身份回读。
- 日常开发环境 `demo/sc_demo` 已服务源版本
  `2b5cc55fe41c518eaea16576f1cd1af5042729b3`、产品版本 `1.0.0-rc.99`，
  前端构建指纹为
  `36c597a40bd39a17d155a880a82a733ad17d08d80e541197e54a56d7b6e64fc4`。
  部署回执记录 `deployed_at=2026-12-10T16:21:36.267Z`，demo 与
  platform-control 服务均为 healthy，运行版本 API 回读一致。
- 日常 duty 的只读客户扩展挂载守卫为 `PASS`：`/mnt/customer-addons` 以只读方式
  挂载，daily demo 明确不安装客户模块。运行入口守卫和构建身份回读复跑均通过。

## 未执行

- 真实租户用户验收尚未执行；该状态与批次、主线集成和日常开发部署分开报告。

## 回滚

回退本批次前端契约消费收口提交。未修改数据库、Scene 数据、ACL、Record Rule 或原生
Action/Menu。
