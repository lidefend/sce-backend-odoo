# P0-CONTRACT-PERSISTED-COMPILATION-01 P0-04

日期：2027-01-01
分支：`audit/p0-contract-persisted-compilation-01-p0-04`
基线：`4a0b47accc72197921bb2abb37b7d3cb492c27d9`
状态：P0-04、G1、S7 ownership、S8 真实语义/失效对账和 S9 收益裁决完成；持久化最终契约实现未批准。

## 目标

在与当前源码精确绑定的现有 `local.test` 一次性载体中，对项目台账、合同办理、结算办理、
付款申请和审批页面执行 Contract V2 交付观察，分别记录原生源生产、进程热复用以及清除进程热缓存
后的数据库源恢复。

## 边界

- 不修复或升级 `sc_dev_demo`。
- 不修改 Contract V2 生产者、缓存身份、授权或业务模型。
- 不建立新的环境、端口、卷或凭据。
- 只有一次性测试库可写；测量代码不改变正式交付路径。

## 环境判断

- `sc-local-dev`：Source revision `3cadeead…`，且数据库缺少当前源码要求的字段。
- `sc-local-clean`：Source revision `907ab3cf…`，且数据库同样缺少该字段。
- 本 worktree 的 `local.test` 容器由现有受管测试入口拥有；模板身份由运行器和源码树共同校验。
- 初轮曾只验证“清除进程内热缓存后从数据库恢复”；随后已补做同一 attempt 数据库上的第二
  Odoo 进程，不能用初轮结果冒充最终重启证据。

## 首次成功采样

已通过 `make verify.changed_tests.orm` 在现有 worktree 专属 `local.test` 载体执行：

- 源码：`4a0b47accc72197921bb2abb37b7d3cb492c27d9`。
- attempt 数据库：`sc_test_0b1290501e7a_d77e14ff03a9`。
- 模板身份：运行器检测到旧模板身份变化后按当前源码重建，随后在身份一致的模板上克隆 attempt。
- 测试结果：`1/1 PASS`，非零执行。
- 原始 Odoo 日志：`.runtime/test-baseline/1798737897951910113/odoo.log`。
- 结构化报告：`.runtime/p0-04-contract-compilation-report-final-complete.json`。

完整数据和分析见
`docs/research/p0_contract_persisted_compilation_01/05-p0-04-current-main-contract-probe.md`。

## 结果边界

- 第二进程从同一个 attempt 数据库命中 `runtime_source_asset_hit`，逐页语义摘要与第一进程一致。
- 第二进程已单列进程总墙钟和每页路由解析；尚未测量真实 HTTP/浏览器启动到首屏的完整用户等待。
- 已完成三个项目角色、A/B 公司、企业字段策略发布失效和带真实待审批项的审批工作台样本。
- 第二进程总墙钟 8.24 s，路由解析 1.5～1,478.8 ms；这些用户路径成本与页面 dispatch 分开统计。
- 五类样本中，“审批”采用可进入 Contract V2 的原生审批策略配置页。
  `my_approval.workspace` 是无原生 Action 的专用 Scene，当前 `ui.contract.v2` 明确返回
  `SCENE_NATIVE_TARGET_INVALID`；它必须由 Scene 专用消费路径另行测量，不能混入本表。

## G1 路径分类追加结果

已在同一 probe 中完成真实 Contract V2 路径 inventory：

- 修正夹具缓存污染后，项目页三角色并集 4,185 条路径，共同路径 4,038 条，部分角色存在 147 条。
- 共同路径中 3,905 条值相同、133 条值不同；角色变化集中在授权/动作可得性、布局列与 widget、
  View/data 字段顺序和 status。
- A/B 公司并集 4,141 条，共同 4,114 条，结构全部同形；仅 5 个公司上下文路径改值。
- 当前角色最终数组本身存在大量节点增删和索引移动，不能作为跨角色稳定资产；必须以稳定 key、
  occurrence identity 和表达式重新寻址。
- 阴影程序抽取未发现容器/widget/动作身份缺失；15 个 widget 中 14 个、3 个动作全部、
  18 个状态 key 中 16 个可跨三角色寻址。
- 干净样本的稳定白名单没有同 key 冲突；运行期 `actionId/actionKey/sourceActionKey` 仍须
  作为本次绑定，同 key 不能直接对应完整最终声明。
- A/B 公司的页面、容器、15 个 widget、3 个动作和 18 个状态身份全部一致且无声明冲突。
- 扩展 `nativeActionContract`、动作 target/input schema、搜索声明、非记录型数据源骨架、
  `runtimeContract`、`fieldOwnership` 和 `pageComposition` 后，干净三角色程序包含 1,619 个
  稳定叶；overlay 为 owner 2,554、项目经理 2,600、项目普通成员 2,489，roundtrip 全部相等。
- 初轮的最小 119 / 扩展 1,631 / 项目经理 overlay 966 等数字受脏夹具四列契约污染，已经撤销。
- 该结果只验证无损表示能力；overlay 由最终契约反向抽取，不能作为运行期生产技术实现。
- 下一门槛是把 overlay 从最终契约反向抽取改为从现有权威事实独立生成，并量化真正跳过的计算。
- 已为所有 overlay 语义叶值标记现有权威，三角色 unknown 均为 0；主要剩余成本是有效 View/企业
  呈现、主体安全和运行期动作状态。
- `sceneEnvelope` 已由当前发布路由、原始请求参数和公司上下文独立生成，三角色及 A/B 公司均与
  最终契约逐值一致；其余 overlay 类别只有权威标签，尚不代表可独立生成或已获得计算收益。
- 有效 View 的 list widget 稳定身份已独立生成：owner、项目经理、普通成员和 A/B 公司都得到
  与最终契约一致的 widget ID/顺序；三者的数量分别为 15、15、14。
- 共同 widget 的稳定身份字段一致，但完整对象因呈现/状态动态字段不同；本轮仍调用原生源投影，
  尚未量化跳过的生产工作。

完整分类见
`docs/research/p0_contract_persisted_compilation_01/06-g1-stable-path-classification.md`。

## 降级 source 持久化边界

初轮项目经理四列与 fresh 十五列差异已经定位并纠正：

- 第一次 tree view 1518 原生读取触发 Odoo
  `AssertionError: Could not find all values of payment.request(1,) to flush them`；
- 根因是验证夹具混用裸 SQL 与 ORM，留下未稳定的环境缓存，归为
  `validation_tool_defect`；
- PageAssembler 把读取异常降级为无列 tree，业务操作投影生成四列；
- 修复夹具 flush/invalidate 后，项目经理首次请求、持久化命中和同身份 fresh bypass 都是
  十五列，语义同为 `6aa295be18544601…`；
- owner 与普通成员的同身份对照也全部一致。

随后只在测试进程内让项目经理 tree view 1518 的第一次原生读取失败一次，得到受控结果：

- 首次请求以 `asset_not_found` 降级为四列，并写入 active `runtime_source`；
- 下一次同身份请求命中 `runtime_source_asset_hit`，继续交付四列；
- 同身份健康 bypass 得到十五列，但已有持久化 source 会遮蔽该健康结果；
- 三段 identity/source token 完全相同，累计失败仅注入 1 次。

测试侧影子录取门槛已用两类 source 验证：

- 一次性失败 source 因 `degraded`、`view_contract_fallback`、树列/schema/occurrence 缺失
  被拒绝；
- 干净 source 因 15 列、15 个 schema 和 15 个 occurrence 一致被接受；
- 干净 source 中与关系访问相关的 `access_policy` warning 未被误判成原生 tree 故障。

该门槛只存在于研究探针，不接入正式缓存写入器。最新原始日志为
`.runtime/test-baseline/1798759923568918969/odoo.log`。

## 原生 Odoo 参照与统一承载定位

后续核对明确以 Odoo 原生结果为唯一参照，而不是以自定义投影函数互相自证：

- 当前用户环境中的 `ir.actions.act_window` 有效 View；
- `Model.get_views` 合成并按用户组处理后的 View arch；
- Odoo 模型字段元数据与 View 显式 label/widget/modifier；
- 运行时 ACL、Record Rule、公司上下文和记录事实。

项目台账三角色结果：

| 角色 | 原生列 | 原生耗时 / SQL | Contract 列/顺序 | 显式声明差异 |
| --- | ---: | --- | --- | ---: |
| owner | 15 | 17.03 ms / 20 | 完全一致 | 0 |
| 项目经理 | 15 | 18.74 ms / 20 | 完全一致 | 0 |
| 项目普通成员 | 14 | 15.79 ms / 20 | 完全一致 | 0 |

完整 Contract 冷载体为 1,159～1,500 ms、914～1,010 SQL，但还包含动作、权限、搜索、状态、
数据源等其他原生事实，不能把相对单次 `get_views` 的差值全部算成载体整理成本。

因此 Contract V2 的定位是 Odoo 原生事实的统一承载、校验与交付，不是第二套业务处理权威。
现有业务操作、状态和字段描述投影只作为待对账的载体实现；后续必须逐 section 映射到原生事实，
再按原生事实切片测量预编译收益。

## 原生切片成本与作用域分区

项目台账原生切片分别清 Registry 后测得：

- Action 声明：6.5～8.4 ms / 11 SQL。
- 模型字段元数据：18.0～23.1 ms / 21 SQL。
- 当前用户有效 View：16.3～19.8 ms / 20 SQL。
- ACL：3.3～4.0 ms / 4 SQL。
- Record Rule domain：11.7～16.9 ms / 21～22 SQL。

三角色哈希分区：

- Action 声明相同，是当前唯一通过的跨角色稳定载体候选。
- 模型元数据 2 个哈希；普通成员得到 202 个字段，owner/PM 得到 239 个。
- 用户有效 View 3 个哈希，随角色不同。
- ACL 2 个哈希。
- Record Rule 3 个哈希。

同一 owner 的 A/B 公司：

- Action、模型元数据、有效 View 和 ACL 相同。
- Record Rule domain 不同。
- 样本没有差异化企业页面配置，公司相同结果不代表企业配置可以共享。

因此用户有效 View、模型元数据、ACL 和 Record Rule 都必须保留各自原生作用域；预编译载体
不能替代运行时 Odoo 授权和记录规则。

## Contract section 承载与载体读取影子

三角色整体相同的 section 为 `fieldOwnership`、`nativeActionContract`、`pageComposition`、
`pageInfo`、`runtimeContract`、`sceneEnvelope`、`searchContract`；随角色变化的是
`layoutContract`、`statusContract`、`actionContract`、`dataContract`。同一 owner 跨公司时
`nativeActionContract` 和 `sceneEnvelope` 也不同。

影子读取承载 `pageInfo`、用户作用域 `layoutContract`、`nativeActionContract`、
`runtimeContract`、`fieldOwnership` 和 `pageComposition`：

- 载体大小 57,241～59,105 bytes。
- 读回并执行当前 Odoo 用户组、Action/模型 ACL、公司和 Record Rule：18.06～26.17 ms / 26 SQL。
- 完整重建：1,144.11～1,430.63 ms / 914～1,010 SQL。
- 标称潜在节省：约 1.13～1.40 s / 888～984 SQL。

该结果只是下界：影子路径尚未重新组装运行时 status/action/data/search section，也没有证明
View、模型、Action 或代码版本变化的立即失效边界。不能登记为正式收益，更不能借此跳过
运行时原生授权。

## 完整最终 Contract 影子交付

载体 section 与当前生产器提供的 `status/action/data/search/sceneEnvelope` 合并后，三角色
规范语义与完整重建全部相同：

- owner：4,132 条共同路径，全部同形同值。
- 项目经理：4,169 条共同路径，全部同形同值。
- 项目普通成员：4,063 条共同路径，全部同形同值。

首次出现的 27 条 tuple/list 差异在统一 API JSON 规范化后归零，属于传输容器形态，不是契约
语义差异。

完整语义已经闭合，但当前生产器仍重复计算六个已承载 section：
`fieldOwnership/layoutContract/nativeActionContract/pageComposition/pageInfo/runtimeContract`。
完整影子仍为 1,230.68～1,805.41 ms、944～1,241 SQL，因此未产生实际收益。

下一步必须追踪各运行时 section 的最小生产依赖，避免调用完整生产器后再丢弃已承载 section，
然后重新测量完整路径。

## 生产者调用追踪

项目经理冷请求的五模块调用追踪识别出 221 个不同函数：

- `_assemble_unified_page_contract_v2` 和 `_assemble_ui_contract` 是横跨全部 section 的单体入口。
- 布局重复候选包括 `_field_widget` ×15、layout bind ×6、layout DSL、descriptor upgrade、
  page composition。
- status、action、data/search 各有独立后续函数，但 `_field_rows` 等输入函数被多 section 共用。
- `_assert_no_frontend_implementation_identity` 在一次请求中递归 4,450 次，最终组合完整性校验
  不能因部分 section 来自载体而跳过。

若在测试中屏蔽布局函数会连带破坏 status/data/search 输入，所以当前接口下不能构造安全的
section-split 影子。下一步进入 C1/R1/R2/R3/V1 分节生产者边界设计，不修改产品源码。

## 分节边界静态审计

对 221 个动态追踪名称中可静态定位的 142 个顶层函数做 AST 审计：

- 3 个直接跨边界写入。
- 15 个有直接写入但调用链未解析。
- 121 个间接调用或只读，边界未解析。
- 3 个没有直接 section 访问。
- 0 个已证明的清晰单边界函数。

三个直接 mixed writer 为 `project_v2_source_policies`、
`_ensure_native_surface_policies`、`_assemble_ui_contract`。审计器正例可识别
layout→status 的单边界函数；两个负例可分别拦截隐藏 helper 调用和 status/action 混合写入。

因此现有生产器不能靠函数名或 monkeypatch 直接拆分，必须先为 3 个 mixed writer 和
15 个 indirect writer 定义显式跨 section 契约，再递归解析其余只读/间接调用。

## 递归调用闭包审计

沿同模块调用递归后：

- 4 个函数证明只写 C1 布局/runtime 载体。
- 1 个函数证明只写 R1 status。
- 6 个函数传递后跨多个边界。
- 13 个函数只写一个已知边界，但外部调用未闭合。
- 107 个函数仍无法证明传递写入集合。
- 11 个函数没有直接 section 访问。

清晰写入候选为 `normalize_component_registry_entries`、
`normalize_layout_hints_entries`、`set_v2_container_tree`、
`_inject_collaboration_runtime_contract`、`set_v2_widget_status`。
两个标准入口、`_assemble_ui_contract`、`_assemble_unified_page_contract_v2`、
`normalize_final_layout_contract`、`project_v2_source_policies` 和
`_ensure_native_surface_policies` 均已证明传递写入跨越多个边界。

合成 `entry -> helper` 负例可拦截隐藏的 status/action 混合写入；未知 external 调用保持
unresolved。

## Imported helper 闭合

剩余 6 个单边界 unresolved 已全部解释：

- 5 个外部调用只读或返回新对象，函数闭合为清晰边界。
- `normalize_post_projected_container_tree` 调用 `declare_container_columns(node)` 写入
  layout node，升级为 layout + status mixed。

当前传递分类：

- 清晰 C1：8。
- 清晰 R1：6。
- 清晰 R2：3。
- 已确认 mixed：7。
- 单边界写入但 unresolved：0。
- 仍待证明的间接/只读：99。

后续先拆分 7 个 mixed collector，再按是否实际接收 Contract/section 对象闭合 99 个只读/
间接函数。

## Alias-aware 写入与 path 边界

补充 `section -> alias -> nested dict/list mutation` 分析后：

- 清晰 C1：10。
- 清晰 R1：6。
- 清晰 R2：2。
- section 级 mixed：20。
- 单边界写入但 unresolved：1。
- Contract-passing 间接入口：2。
- 非 Contract helper：42。
- 本地间接/只读链：40。
- 无 section 访问：18。

20 个 mixed 中多数是合法的 action + `statusContract.buttonStatus` 原子更新。边界需要从
section 级细化到 path 级：R2 同时拥有 actionContract 和 statusContract.buttonStatus。
剩余关键外部依赖为 `_enforce_single_effective_primary_action`、
`_published_version_ref` 和 contract-wide 的 `seal_runtime_contract`。

## Path 级审计结果

- 清晰写入边界：C1 8、R1 3、R2 9、R3 1。
- path mixed：4。
- 单边界写入但 unresolved：0。
- Contract-passing 顶层入口：4。
- V1 待提取：1。

四个 path mixed 为 `normalize_post_projected_container_tree`、
`project_v2_source_policies`、`_ensure_native_surface_policies`、
`hydrate_final_action_modifier_status`。

三个顶层组装入口应归 O1 组合编排器；`_project_native_view_widget_payloads` 需要单独的
extension contract；`seal_runtime_contract` 必须拆为纯 V1 校验封存和运行时动作副作用。

## 分节生产者归属设计 v1

已形成 `07-sectionized-producer-ownership-v1.md`，明确：

- O1 只组合，不写业务 section。
- C1/R1/R2/R3 以 `section.path` 为归属；`statusContract.buttonStatus` 归 R2。
- 四个 path mixed 的拆分 API、顺序和禁止事项。
- widget extension 只返回 occurrence 索引数据，不接收可写 Contract。
- V1 只做最终验证和生命周期 seal，不执行动作、搜索或状态副作用。

七类合成 ownership 测试全部通过：

- O1：只调用分节 producer 通过；直接写 layout 失败。
- C1：只写 carried core 通过；写 widgetStatus 失败。
- R1：写 widget/global status 通过；写 buttonStatus 失败。
- R2：写 action + buttonStatus 通过；写 widgetStatus 失败。
- R3：写 data/search/scene 通过；写 action 失败。
- V1：只读业务 section、写 meta 通过；写 layout 失败。
- EXT：只返回 widgets 数据通过；接收 Contract 并写 layout 失败。

该设计是实施前架构基线，不构成产品修改授权。

## Typed result 与状态机验证

已定义 N0/C1/R1/R2/R3/V1/EXT typed results 和依赖顺序：

```text
N0 -> C1 -> R1_BASE -> R2 -> R3 -> R1_FINAL -> V1
```

合成状态机验证全部通过：

- 正确顺序完成并 sealed。
- R2 缺少 R1_BASE 时拒绝。
- R2 异常时不执行后续阶段，不生成 sealed Contract。
- R1 ownership violation 直接停机。
- V1 提前执行被拒绝。
- extension 合法 occurrence/schema 通过，未知 occurrence 拒绝。

07 文档已将当前清晰 C1/R1/R2/R3 函数、四个 mixed collector、O1 入口、V1 副作用和 widget
extension 映射到具体实现任务边界。

## 分阶段实施任务计划

已形成 S0～S9 候选实施计划：

- S0 ownership guard；
- S1 最小纯 C1/R1 锚点；
- S2 R2 action + buttonStatus；
- S3 四个 mixed collector 拆分；
- S4 R3 data/search/scene；
- S5 V1 从 seal 中提取；
- S6 widget extension contract；
- S7 O1 最终入口；
- S8 删除重复生产并完成完整语义/权限对账；
- S9 性能与持久化收益测量。

每个阶段都绑定目标模块、复用函数、正反归属测试、语义对照和 no-go 条件。S0～S8 不新增
数据库结构或缓存身份；任何重新计算 Odoo 权威、V1 保留业务副作用、需要完整生产器后丢弃结果
的方案都直接停止。

## S0 审查与授权就绪包

审查确认当前 4 个 path mixed / 3 个 O1 是项目样本动态触达结果，不是全 producer 文件基线。
S0 将扫描全部顶层函数、调用闭包和 reachable/not-observed 状态，不把未触达函数推定安全。

S0 最小范围：

- 新增纯 Python `test_contract_section_producer_boundaries.py`。
- 在现有 `verify.node_component_validation.unit` recipe 增加执行行。
- 不新建 Make 平台目标、不改产品源码/缓存/数据库。

必需非零方法覆盖单边界正例、mixed、alias 写入、未知 Contract helper、O1 越界、V1 业务写入、
extension 只读和新增未登记 writer。

回滚仅删除测试文件和 Make recipe 一行。

## S0 实施结果

已按授权完成 S0：

- 新增 `addons/smart_core/tests/test_contract_section_producer_boundaries.py`。
- 接入现有 `verify.node_component_validation.unit` recipe。
- 未修改产品 producer、schema、缓存或数据库。

精准目标结果：

- node component validation：41 tests OK。
- UI Contract V2 boundaries：198 tests OK。
- Contract response cache：54 tests OK。
- ownership guard：8 tests OK。
- 合计 301 tests OK。

全量静态基线：

- 顶层函数 270。
- 运行时样本已触达 142，未观察 128。
- path mixed 8。
- section writer 48。
- Contract-passing unresolved 4。

全量静态扫描额外发现 `_assemble_native_form_projection` 为 path mixed，已登记基线。

`verify.test.coverage.registry` 另行失败，原因是当前分支既有 P0-04 probe tag 未登记及 coverage
snapshot 未刷新；不在 S0 授权文件范围，保留为 PR 前置治理项。

## S1 C1/R1 垂直切片

已提取六个纯 anchor：

- C1：component registry normalize、layout hints normalize、container tree set、
  final layout DSL、page composition。
- R1：widgetStatus set。

新增内部 `SectionProducerResult(owner, paths, patches)`。新 producer 不接触可写 Contract，原函数
继续作为唯一 patch 应用入口，并保留原 section dict 身份。

精准目标 302 tests OK：

- 41 node component validation
- 198 Contract V2 boundaries
- 54 response cache
- 9 ownership guard

静态函数基线从 270 增至 276；writer/mixed 未变化；Contract-passing unresolved 4 → 3，
因为 widget extension 使用脱离 Contract 的只读 request。

`hydrate_final_layout_modifier_status` 暂缓，因为它调用
`_enforce_action_authorization_visibility`，含 R2 action/buttonStatus 副作用；需先拆 R2。

## S1 第二片：布局可见性与动作授权分离

已新增两个不回写调用方 Contract 的 typed producer：

- R2 `_produce_action_authorization_visibility`：只计算 buttonStatus 授权可见性；
- R1 `_produce_final_layout_modifier_status`：只计算 containerStatus/widgetStatus 的原生
  modifier 可见性。

原有 `_enforce_action_authorization_visibility` 和 `hydrate_final_layout_modifier_status`
继续作为唯一应用入口，顺序保持 R1 后 R2，保留原 section dict 身份和最终输出。只复制会被写出
的 status 行；layout 与动态记录值保持只读，避免深拷贝任意运行值。

静态基线更新为：

- 顶层函数 278；
- section writer 49（新增显式 R2 patch 应用入口）；
- path mixed 8，未增加；
- Contract-passing unresolved 3，未增加。

最终精准验证：

```text
make verify.node_component_validation.unit
```

- node component validation：41 tests OK；
- UI Contract V2 boundaries：198 tests OK；
- Contract response cache：54 tests OK；
- ownership guard：9 tests OK；
- 合计 302 tests OK。

受管原始日志：`.runtime/contract-section-producer-s1-c4-layout-action-receipt.log`。

本轮没有切换 O1、修改正式交付路径或给出尚未测量的性能收益。

## S2：Action modifier 状态评估与 R2 应用

已把 `hydrate_final_action_modifier_status` 拆成：

- 纯 R2 evaluator：返回 `actionRuleList` 与 `buttonStatus` typed patch；
- R2 apply：只写 `actionContract/actionRuleList` 与
  `statusContract/buttonStatus`，同步既有列表和行对象，新增行才追加。

同时收窄 `_enforce_action_authorization_visibility` 和 layout modifier 写回，不再通过重写整个
`statusContract` 触及无关 status 区域。移动端回归发现并验证了行对象引用属于公开 wrapper
行为；修复保留引用身份，没有修改测试或最终业务值。

静态基线：

- 顶层函数 281；
- Contract section writer 50；
- path mixed 9；
- Contract-passing unresolved 3。

path mixed 增加 1 的原因是 R2 写回收窄后，静态守卫正确识别
`hydrate_final_layout_modifier_status` 编排 R1 可见性与 R2 授权；这是显式登记的编排边界，
不是新增业务写入。

验证结果：

- `make verify.node_component_validation.unit`：302 tests OK；
- 完整 mobile compact Contract：168 tests OK；
- kanban action registry：28 tests OK。

原始日志：

- 受管 node receipt 日志：`.runtime/contract-section-producer-s2-action-modifier-node-receipt.log`
- `.runtime/contract-section-producer-s2-action-modifier-mobile-r2.log`
- `.runtime/contract-section-producer-s2-action-modifier-kanban-r2.log`

本轮没有切换 O1、修改正式交付路径或建立持久化模型。

## S3.1：投影后容器树 C1/R1 拆分

已把 `normalize_post_projected_container_tree` 拆成：

- C1 `_produce_normalized_projected_container_tree`：只生产规范化容器树；
- R1 `_produce_reconciled_container_status`：只依据 C1 结果对齐 containerStatus。

两个 producer 均先计算、后统一应用；任一计算失败不产生部分写入。应用时保留原容器、嵌套列表
和状态行身份。原公开 wrapper 保留 C1→R1 顺序。

精准与相关回归：

- `make verify.node_component_validation.unit`：302 tests OK；
- 完整 mobile compact Contract：168 tests OK；
- kanban action registry：28 tests OK；
- 非法 columns/span/alias 用例增加异常后输入快照不变断言。

静态基线：

- 顶层函数 284；
- Contract section writer 50；
- path mixed 9；
- Contract-passing unresolved 3。

没有新增 writer、path mixed 或 unresolved，没有切换 O1 或修改正式交付路径。

原始日志：

- 受管 node receipt 日志：`.runtime/contract-section-producer-s3-collector-node-receipt.log`
- `.runtime/contract-section-producer-s3-collector-mobile.log`
- `.runtime/contract-section-producer-s3-collector-kanban.log`

最近一次受管执行：

- 入口：`make verify.changed_tests.orm`。
- attempt：`1798759643004242829`。
- 结果：`1/1 PASS`，非零执行。
- 原始日志：`.runtime/test-baseline/1798759643004242829/odoo.log`。

研究结论：

1. 干净夹具下，正常 `runtime_source` 与同身份 fresh 原生投影等价，之前的四列差异不是产品
   正常计算不稳定。
2. 当前持久化写入边界不会拒绝降级 source；任何一次瞬时原生读取失败都可能被固化成后续请求
   持续命中的错误基线。
3. identity/source token 只能描述输入身份，不能证明输出完整；预编译资产写入前必须另有原生
   读取成功、非降级和所需结构完整门槛。
4. 仅增加 TTL、细化哈希或延长缓存寿命不能阻止降级快照遮蔽后续恢复的健康投影。

详细方法、路径差异和修正后的 G1 下一步见
`docs/research/p0_contract_persisted_compilation_01/05-p0-04-current-main-contract-probe.md`
和 `06-g1-stable-path-classification.md`。

## S3.2 至 S5 连续实施

连续完成四个边界：

1. source policies 拆成 C1 listProfile、R2 action/collection policy、R1 widget status，
   并提取纯 R2 collection import 对齐。
2. native surface policies 拆成 C1 主字段/偏好策略和 R2 collection policies，计算成功后再
   分节应用。
3. `_assemble_ui_contract` 的 dataSource、search 顺序和 sceneEnvelope 提取为 R3 producer
   与应用边界。
4. print 与当前用户 saved-search 从 `seal_runtime_contract` 移到显式 prepass；V1 只保留
   交付校验、seal 与遥测。

当前静态基线：

- 顶层函数 304；
- Contract section writer 58；
- path mixed 10；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 162。

连续整合验证：

- `make verify.node_component_validation.unit`：302 tests OK；
- 完整 mobile compact Contract：168 tests OK；
- kanban action registry：28 tests OK；
- saved-search prepass/seal 顺序：1 test OK；
- `make verify.backend.contract_lifecycle.authority`：全部套件通过，L4/100、8/8 维度。

原始日志：

- `.runtime/contract-section-producer-s3-s4-integrated-node.log`
- `.runtime/contract-section-producer-s3-s5-integrated-mobile.log`
- `.runtime/contract-section-producer-s3-s5-integrated-kanban.log`
- `.runtime/contract-section-producer-s5-runtime-prepass-node-r2.log`
- `.runtime/contract-section-producer-s3-s5-lifecycle.log`

没有切换正式 O1，没有修改数据库结构、缓存身份或创建持久化契约模型。

## S6：只读 widget extension contract

widget payload extension 已拆成纯 evaluator、C1 布局 producer、R1 状态 producer 和两个窄 apply。
hook 只收到深拷贝 occurrence request，不获得 Contract。

新增整体响应验证与失败零写入：

- 拒绝未知与重复 occurrence；
- 拒绝缺 schema、schema 不匹配、payload 非对象；
- 拒绝缺 kind/module 或边界布尔值不合法的 sourceAuthority；
- 合法结果与缺 payload fallback 保持原 Contract 语义。

当前静态基线：

- 顶层函数 309；
- Contract section writer 61；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 167。

相关回归：

- `verify.node_component_validation.unit`：302 tests OK；
- kanban action registry（含新增 provider 拒绝与 request 隔离断言）：28 tests OK。

未切换 O1；S7 作为独立高风险入口重构继续。

## S7.1：C1 field descriptor upgrade

2.6/2.7 field descriptor 升级已提取为纯 C1 producer 与窄 apply；原私有函数保留为兼容返回
wrapper。`_assemble_unified_page_contract_v2` 的版本升级不再调用会修改输入嵌套 layout 的
旧实现。

当前静态基线：

- 顶层函数 311；
- Contract section writer 62；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 169。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK；
- kanban action registry：28 tests OK。

S7 仍未完成，`_assemble_ui_contract` 的跨 C1/R1/R2/R3 基础生产尚未全部拆出；不宣称 O1
或零传递业务写入已经成立。

## S7.2 至 S7.4

已连续提取：

- collaboration runtime：纯 C1 producer 与 runtime/collaboration 窄 apply；
- collection import 对齐：`_assemble_ui_contract` 直接调用纯 R2 producer 与窄 apply；
- form persistence 对齐：actionRuleList、dependencyGraph、buttonStatus 作为同一 R2
  producer 结果，兼容 wrapper 保留。

当前静态基线：

- 顶层函数 316；
- Contract section writer 65；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 174。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK。

S7 仍未完成，剩余动作追加 helper 与 native surface-policy wrapper 继续隔离。

## S7.5：共享 R2 动作追加底座

`_append_actions` 已提取为 detached R2 producer 与窄 apply，保留兼容 wrapper。producer 统一
计算 actionRuleList、dependencyGraph、buttonStatus，不再共享调用方可写 section。

当前静态基线：

- 顶层函数 318；
- Contract section writer 66；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 176。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK；
- kanban action registry：28 tests OK。

具体动作 helper 尚未全部返回 typed R2 结果，S7 继续。

## S7.6：collection-create 与 standard-save

collection-create 与 standard-save 已拆成只读规则 builder、R2 producer 和窄 apply。
`_assemble_ui_contract` 已直接调用 producer；原 helper 保留兼容 wrapper。

collection-create 继续只写 actionRuleList，不额外生成 buttonStatus；standard-save 在同一 R2
结果中包含 actionRuleList、dependencyGraph/page.root 与对应 buttonStatus。

当前静态基线：

- 顶层函数 324；
- Contract section writer 68；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 182。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK；
- kanban action registry：28 tests OK。

S7 继续，剩余 page/header/row 动作与 native surface-policy 编排。

## S7.7：tree-header 与 registered Kanban row

tree header 与 registered Kanban row 已改为只读 rows 构筑并复用共享 R2 append producer；
`_assemble_ui_contract` 已直接调用 producer 与窄 apply，兼容 wrapper 保留。

当前静态基线：

- 顶层函数 326；
- Contract section writer 68；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 184。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- kanban action registry：28 tests OK。

S7 继续，剩余 page/root actions、普通 row actions 与 native surface-policy 编排。

## S7.8：native surface-policy 直接编排

`_assemble_ui_contract` 已直接计算并应用 primary-field、collection-layout 与 collection-action
三个 typed 结果，不再调用可变 wrapper；兼容 wrapper 保留。

静态基线维持：

- 顶层函数 326；
- Contract section writer 68；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 184。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK。

剩余主要 mutable 调用为 page/root actions 与普通 row actions。

## S7.9：page/root 与普通 row actions

page/root 与普通 row action 的规则归一化已提取为 detached producer，统一复用共享
`_produce_appended_actions`；`_assemble_ui_contract` 直接调用 producer 与窄 apply，旧 helper
保留兼容 wrapper。

`_assemble_ui_contract` 不再直接调用任一 legacy action append helper；当前可变 helper 依赖只剩
owner-specific apply。

当前静态基线：

- 顶层函数 328；
- Contract section writer 68；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 186。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK；
- kanban action registry：28 tests OK。

S7 继续，剩余直接本地 section 构造仍需提取。

## S7.10：runtime metadata 与 formStructureContract

runtime interaction、action target、record version、form governance 与 formStructureContract
已提取为 C1 producer 和窄 apply；`_assemble_ui_contract` 中对应直接写入已删除。

当前静态基线：

- 顶层函数 330；
- Contract section writer 69；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 188。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK。

S7 继续，下一片处理 globalStatus / dataMeta 组合。

## S7.11：globalStatus R1 producer

form capabilities、record denied reasons、effective rights、render profile 与 create-denial 已提取
为单一 R1 producer 和窄 apply。O1 在 R1 应用后再执行 R2 collection-import 对齐。

移动端回归发现 partial patch 不能按完整 section 裁剪同步；已修复为按键合并，并同时保留
runtime metadata/governance 未涉及键。

当前静态基线：

- 顶层函数 332；
- Contract section writer 70；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 190。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK。

S7 继续，下一片处理 dataMeta/mainData。

## S7.12：静态 dataMeta source projection

fieldCount、recordIdentity、businessOperationProfile、visibleFields、fieldGroups 已提取为 R3
producer 和按键合并 apply，不再散落于 `_assemble_ui_contract`。

当前静态基线：

- 顶层函数 334；
- Contract section writer 71；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 192。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK。

S7 继续，下一片处理 sourceContext/mainData。

## S7.13：sourceContext、pageAuth 与 mainData

pageAuth 提取为 R1 producer；sourceContext、create defaults、source record 与 relation default
投影提取为 R3 producer。两者独立计算并各有窄 apply，保持原顺序和 fact_env 关系解析。

当前静态基线：

- 顶层函数 337；
- Contract section writer 72；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 195。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK。

S7 继续，下一片处理 hierarchy/activity/calendar/collection layout。

## S7.14：collection visual profiles

Kanban QWeb columns、collection presentation、activityProfile、calendarProfile 已提取为单一 C1
producer，O1 只应用 layout patch。

当前静态基线：

- 顶层函数 339；
- Contract section writer 73；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 197。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK。

S7 继续，下一片处理 pivot/graph 与 hierarchy profile。

## S7.15：Pivot/Graph 与 hierarchy profiles

Pivot/Graph profile、queryRevision、hierarchyProfile 与 hierarchy collection presentation 已提取为
单一 C1 producer 和共享 layout apply。

当前静态基线：

- 顶层函数 340；
- Contract section writer 73；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 198。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK。

S7 继续，下一片处理 carried-core form/table container tree。

## S7.16：native Action 与 intake runtime

nativeActionContract 与 intakeAutosave 已提取为纯 C1 producer；native action 有独立窄 apply，
intake 复用 runtime metadata apply。

当前静态基线：

- 顶层函数 343；
- Contract section writer 74；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 201。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK。

S7 继续，下一片处理 carried-core container tree/status。

## S7.17：carried-core tree 与 status

fields modifier、native/fallback/table tree、formStructure、widget/container status 与语义标题已提取
为纯 evaluator，输出嵌套 C1/R1 typed results，由 O1 分别应用。

移动端回归发现 layout partial patch 被裁剪，已修复为按 layout 键合并。

当前静态基线：

- 顶层函数 345；
- Contract section writer 75；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 203。

验证：

- `verify.node_component_validation.unit`：302 tests OK；
- mobile compact Contract：168 tests OK。

S7 继续，下一片处理 base scaffold、onchange 与按钮标签装饰。

## S7 结构收口

S7 已完成并通过新增 O1 守卫：

- 三个顶层入口直接业务 section 写入为零。
- `_assemble_ui_contract` 至多调用 typed producer/evaluator、read-only 校验和 `_apply_*`。
- `_assemble_unified_page_contract_v2` 只调用源类型 stage builder、typed
  producer/evaluator 和窄 apply。
- 公共入口只调用 `_assemble_unified_page_contract_v2` 写入阶段。

当前静态基线：

- 顶层函数 359；
- Contract section writer 82；
- path mixed 11；
- Contract-passing unresolved 3；
- 运行时项目样本触达 142，未观察 217。

最终整合验证：

- node/component/UI boundaries/cache/ownership guard：41 + 198 + 54 + 10 = 303 tests OK；
- mobile compact Contract：168 tests OK；
- kanban action registry：28 tests OK；
- contract lifecycle authority：L4/100，8/8 维度，0 P0。

S7 只完成结构编排与现有语义回归；S8 的真实页面、角色、公司、记录事实对账仍未执行，不能
据此声称性能或产品交付成立。

## S8 最终受管验证

最终受管 attempt `1798785315381040229`：

- 数据库：`sc_test_0b1290501e7a_1ba75cc228c2`。
- 回执：`.runtime/test-baseline/1798785315381040229/receipt.json`。
- 原始日志：`.runtime/test-baseline/1798785315381040229/odoo.log`。
- 命令：`make verify.changed_tests.orm`。
- 结果：1/1 非零通过，`ORM_RESULT_GUARD=PASS`，模板复用。

报告确认：

- 五个 record-free 页面在冷源、数据库源恢复、热命中和同库第二 Odoo 进程中语义摘要一致。
- 项目台账三角色及 owner 的 A/B 公司保持独立 identity 和语义。
- 付款记录详情不能共享最终契约；热路径仍为 P50 2,070.5 ms / 467 SQL。
- 企业字段策略使 source token 改变并重建，但列表最终语义未变。
- 撤销项目读取能力后，发布路由消失，权限门以 `AccessError` 拒绝。
- Payment Request 全局拒绝 Record Rule 使记录契约立即以 `AccessError` 拒绝。
- 原生 tree View 继承修改使旧 source/assembled 不可命中，新标签进入 Contract；删除后语义恢复。
- 降级 source 写入遮蔽健康投影的现象继续由研究侧录取门槛分开：fallback 拒绝、health source 接受。

最终证据与边界见
`docs/research/p0_contract_persisted_compilation_01/05-p0-04-current-main-contract-probe.md`
第 11 节。

## S9 收益裁决

S7 已完成分节 ownership 和顶层 O1 收口，但 S9 的完整影子仍调用运行时生产器并重复生产全部
6 个 carried section：

- owner：1,488.2 ms / 1,042 SQL；
- 项目经理：2,084.3 ms / 1,285 SQL；
- 项目普通成员：1,273.8 ms / 987 SQL；
- 载体读回仅 0.4～0.9 ms，但语义合并后的完整路径没有实际减少 carried-core 计算。

因此：

- 不批准把当前最终扁平 Contract 整体持久化。
- 不修改 `runtime_source` 缓存身份。
- 不新增最终契约模型、列或表。
- 不调整发布激活指针和正式交付路径。
- 不宣称已达到非运行时 CPU -60%、端到端 P95 -40%、SQL -50% 的目标。

下一项明确任务为测试侧 S9-R1：对项目台账读取六个 carried section，独立执行当前原生身份、
ACL、Record Rule、公司与 R1/R2/R3/V1，与完整生产逐路径对账和配对计时。达到语义零差异与量化
门槛前不进入数据库持久化实现。

## PR #1551 R1 整改

R1-01：

- 探针类显式带 `-standard`，只由
  `p0_04_contract_compilation_probe/smart_construction_acceptance_fixture:TestP004ContractCompilationProbe`
  选择。
- `changed_odoo_tests` 对排除 standard 的显式标签类生成带标签选择器；普通
  `/smart_construction_acceptance_fixture` 与裸模块类选择器不会被 Odoo `TagsSelector` 选中。
- 探针在任何夹具操作和 `publish_scenarios` 前校验实际进程的
  `SC_ENVIRONMENT=test`、`SC_ALLOW_DEMO_DATA=0`、`DB_NAME`、`SC_TEST_DB_NAME`、
  `ODOO_DBFILTER` 和 `sc_test_<worktree>_<attempt>` 库名。缺少或错配时在夹具写入前拒绝。

R1-02：

- 第二进程五页首次请求只接受 `runtime_source_asset_hit`，不再接受普通 `hot_cache_hit`。
- 第二进程内的生产探针和主测试断言均独立执行该判断；同时加入 `hot_cache_hit` 必失败反例。
- 最终 attempt `1798785315381040229` 五页均为首次 `runtime_source_asset_hit`，语义摘要一致。

本轮只完成上述评审整改与同一 PR 的定向回执，不启动 S9-R1、不新增表、不修改最终契约持久化
边界，也不部署。
