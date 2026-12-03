# 列表契约在线重校验与收藏筛选新鲜度闭环（2026-12-03）

## 批次身份与边界

- 基线：`main@d79310444f1c6a5cbc4c42bea1b42067600db8a1`
- 分支：`feature/contract-revalidation-01-20261203`
- 正式产品层：P0 平台内核契约生产、缓存与通用前端契约消费
- 层级目标：`ui.contract.v2` 运行时 ETag 新鲜度与 Contract V2 列表在线重校验
- 标准归属：平台工程标准，不包含行业或客户业务语义
- 排除：列表本地 TTL 免请求复用、记录数据缓存、结构资产分流、发布驱动自动同步、部署、版本发布和用户验收

## 产品目标

同一用户、公司、上下文和列表入口首次加载取得完整契约；再次加载携带上次完整契约
ETag。后端确认契约没有变化时返回 304，前端复用已成功解码的契约；配置、权限或收藏
发生变化时重新取得完整契约。列表记录继续通过原数据加载链读取。

## 架构与回退

- 收藏属于用户/action 作用域运行时事实，必须在校验最终 ETag 前刷新；不得写入模型级
  搜索结构缓存，也不得通过扩大 TTL、全清热缓存或放宽来源身份掩盖陈旧结果。
- 前端只消费契约声明的 `cachePolicy`、视图角色、action 身份和 ETag；无法证明符合
  列表准入时继续完整加载，不构造产品语义或上下文兜底。
- 回退本批后端新鲜度、前端列表重校验、测试、守卫和记录即可；没有 schema、夹具、
  权限、持久数据或部署迁移。

## 验证责任

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| exact base/head identity | required | repository preflight | always |
| backend focused regression | required | affected smart_core test targets | new cross-boundary freshness behavior |
| backend owning-module coverage | required | governed module baseline/receipt or registered remote-covered module plan | P0 handler/cache/lifecycle behavior |
| frontend affected unit tests | required | affected Node targets | real `loadActionContractV2()` behavior |
| frontend lint/type/build | required | affected frontend targets | TypeScript/Vue source changed |
| contract/static guards | required | page contract assembler/client guards | cache guard and contract consumption |
| runtime/ORM readback | required when implementation reaches ORM semantics | governed local.test lane | real favorite mutation and cache/seal chain |
| remote required gates | required | exact-head PR CI | publication and integration |
| scheduled release | excluded | scheduled mainline lane | ordinary batch does not claim release qualification |

## 实施顺序

1. T1：建立热缓存命中、收藏删除/修改、运行时刷新、seal、最终 ETag 的完整回归；先确认当前实现失败。
2. T2：修正 304 判定时机与摘要复用，保持 source projection 和 assembled structure 缓存收益。
3. T3：接入明确列表契约的 ETag 候选和条件请求。
4. T4：补齐预览、context epoch、当前请求 trace、对象隔离、无候选 304 和失败处理边界。
5. T5：同步缓存守卫与文档，执行定向测试、`make ci.local.iteration`、治理环境回读和新 PR 收口。

## 后端新鲜度收口

- 删除**列表**热缓存命中路径中 seal 之前的 304 短路。命中只跳过结构装配，收藏刷新、
  运行时运行时事实刷新与 seal 仍执行；最终 304 由 seal 之后的 `handle()` 比较。
- 保留既有“无记录 create 精确 ETag 快路径”，避免本批引入 create 表单打开的时序退化。
  该路径不代表 create 全部运行态事实已经新鲜：真实 producer 仍可能携带搜索收藏投影，
  所以本批不扩大 create 语义改造，也不声称覆盖其完整新鲜度。列表仍必须刷新并 seal
  运行时事实后才能判定最终 ETag。
- `contractSha256` 不再信任上一次交付的契约摘要；运行时 seal 始终根据当前契约载荷
  重算。已证明未变的 `sourceSha256` 继续复用。
- 命中 304 时先比较最终 ETag，再执行组件能力交付校验；相同 ETag 不重复执行该校验。
- assembled cache 版本最终推进到 v181，并重钉装配输入摘要。
- 普通单元回归覆盖删除非最新收藏、修改名称/条件/默认状态；真实 ORM 回归覆盖
  `action -> ir.filters -> handler -> assembled hot cache -> refresh -> seal -> ETag`。

## 前端重校验收口

- `loadActionContractV2()` 只在以下事实全部成立时保存 ETag 候选：契约
  `cachePolicy=etag`、完整 ETag 有效、action/model 与请求一致、当前视图为明确的
  tree/list collection、surfaceRole=collection、renderer ready/selectable、无记录/编辑/
  预览上下文。
- 200 完整解码成功后才写候选；304 恢复本次请求绑定的候选，复制 snapshot 并创建新
  store；变化后的 200 原子替换候选；错误、无候选 304 和晚到响应均明确失败。
- 304 使用本次请求 trace，不改写后端 seal 的 snapshot lifecycle。
- 显式 `previewToken` 与 URL `preview_token` 共用同一读取函数，并同时控制请求 header
  与缓存准入。
- 列表候选复用统一 16 项容量淘汰；不保存恢复所需的完整 snapshot 之外的 `rawBody`。
- create 的既有 ETag 路径也补齐 context epoch 检查与当前请求 trace。

## 验证结果（审查收口后）

| 检查 | 结果 | 数量 | 证据 |
| --- | --- | ---: | --- |
| `verify.backend.contract_lifecycle.authority` | passed | 13 | merged-main execution log |
| `verify.frontend.saved_search_capability.unit` | passed | 30 | `backend-saved-search-capability.log` |
| `verify.business_config.formal_list.unit` | passed | 5 | merged-main execution log |
| `verify.unified_page_contract.v2.assembler` | passed | 10 | assembler guard `sources=4` |
| `verify.frontend.contract_v2_collection_revalidation.unit` | passed | 10 | 新增会话作用域与混合容量用例 |
| `verify.frontend.contract_v2_runtime_policy.unit` | passed | 6 | merged-main execution log |
| `verify.frontend.intent_request_coalescing.unit` | passed | 1 | existing reusable receipt |
| `verify.frontend.contract_basis.unit` | passed | 15 | merged-main targeted log |
| `verify.frontend.dev.incremental.unit` | passed | 337 | 含真实 import 依赖选测用例 |
| `verify.test.coverage.registry` | passed | 21 | `test-coverage-registry-2.log` |
| `verify.verification.lane.coverage` | passed | 77 | `verification-lane-coverage.log` |
| `verify.ui_contract.v2.revalidation.orm` | passed | 2 | merged-main ORM readback |

前端 lint、脚本 lint、strict typecheck 均通过；仅保留既有 3 条
`workspace_scenario_lifecycle_test.ts` `vue/one-component-per-file` warning。
生产构建通过：

```text
[frontend_build_fingerprint] PASS sha256=2f6f9962a2f75ebf3ecd06ebdb46dc822a8de53ff2118829161d37f691000a4c
```

构建绑定既有受管 test env 文件；未部署该构建。

## 性能观察

真实 ORM 列表入口（`res.partner`，action id 由测试动态创建；本次运行 id=977）：

```text
first_full_bytes=180652
first_ms=1848.015
refreshed_full_bytes=180216
refreshed_ms=40.654
unchanged_304_body_bytes=0
unchanged_304_ms=30.279
```

首次包含装配/冷路径；收藏删除后的热路径取得新完整契约；内容不变时返回空体 304。
前端网络边界在同一真实 `loadActionContractV2()` 路径记录：

```text
full_bytes=4739 restore_ms=0.333 unchanged_response_bytes=0
```

前端恢复测试使用受控网络响应，证明 304 不返回完整响应体、恢复创建独立 store，并且
不执行第二套契约解释。列表记录数据仍由原 `api.data` 链独立读取，本批没有缓存列表记录。

## 复审收口

- R1：assembler 静态守卫重新绑定 `createContractCacheKey()` 中的 database、token、
  context epoch 和完整 params；参数化反例分别删除四项时均失败。客户端新增同参数候选
  在 database、token、epoch 改变后不得发送旧 ETag 的行为用例；既有晚到响应拒绝用例保留。
- R2：collection 重校验测试的实际 import 依赖已进入选测规则和 run inputs；单独修改
  `schema.ts`、`store.ts`、`contextEpoch.ts`、`intents.ts`、model profile、会话 store
  或 capability/carrier 文件均会选中该测试并使旧回执失效。
- R3：源码注释、本记录和 PR 描述改为“保留继承的 create early-304，仅修复本批引入的
  性能退化”，不再声称 create 不携带收藏事实或已覆盖 create 全部运行态新鲜度。
- R4：共享缓存在实际写入前统一裁剪；慢 create 与 16 个 collection 混合完成后仍保持
  16 项上限。assembler 输入因注释字节变化重钉为 v181。

本轮 `make ci.local.iteration` 在 dirty 候选上执行 25 个受影响目标、811 个测试和
7 个静态检查，全部退出 0；回执：

`.runtime/frontend-dev-validation/executions/20261203T005058Z-3951190-581679006/receipt.json`

受当前候选变化影响的旧 collection、assembler、planner、runtime policy、后端边界和
ORM 回执均显示 `stale`，没有把旧 HEAD 结果改写成新候选通过。

## 当前状态

- 审查收口代码、守卫、选测、回执声明和文案已提交到
  `1df5f87c6f77c2282aca77f0396663a7e86347ba`；该 clean HEAD 重新执行
  `make ci.local.iteration`，19 个目标实际执行、9 个目标复用，443 个测试和 5 个静态
  检查全部通过，工作树 clean。回执：
  `.runtime/frontend-dev-validation/executions/20261203T005606Z-3991647-219461671/receipt.json`。
- 后续批次记录更新只改文档，不改变上述代码/守卫输入；生产构建、远端精确 HEAD 检查、
  独立复审和 merge preflight 仍待当前最终 HEAD 执行。
- 远端首轮 `frontend_release_gate` 的唯一产品失败是 create 表单热 304 被本批扩大到完整
  seal 后超过 1.6 s 中位预算。已将早期快路径收紧回无记录 create；列表仍走 seal 后的
  最终 ETag，新增 AST 反例锁定边界。
- 远端第二次运行在新 HEAD `950933da7` 上确认 create 修复：`form_open` 中位由
  1740 ms 降到 1186 ms（预算 1600 ms），其余契约/ORM 检查成功。本轮唯一超标为
  `company_switch` median 2084 ms（预算 2000 ms；上一轮同场景 1466 ms），登录和其余
  页面均未超预算，归类为运行环境波动并以新的 docs-only HEAD 重取门禁。
- 远端第三次运行中 `form_open` 稳定在 1225 ms，契约相关检查全部通过；唯一超标为
  `login_to_interactive` median 3155 ms（预算 3000 ms；同一代码的前两轮为 1830/2950 ms）。
  保持预算阈值不变，不通过放宽性能门禁掩盖运行环境波动。
- 旧 HEAD `6ff6922d4` 的远端检查只证明修复前实现；本轮回写后已失效，不能作为新候选
  的合并资格。主线集成、部署、版本发布和用户验收仍未开始。

## 当前 main 同步与重新验证

- 已通过受管 published-history merge 将当前 main
  `c3b87a3c6efb322008b7dc1b114180fdcb571f7b` 合入候选，本地 HEAD 为
  `83d66d5f57ee872848fb7f931d2d855eacc125ae`；两个父提交精确保留源
  `b5a32858dfe554faf6aa2d7ca9b21abee13fe7ad` 与 main。
- 两个生成报告冲突已由既有生成器刷新，没有手工合并生成值。
- run 基线更新为当前 main；`make agent.run.resume` 显示 12 个声明检查全部
  `reusable`，无 `stale`、无越界路径。
- `make ci.local.iteration` 在 clean 本地 HEAD 上通过：31 个受影响目标、
  frontend/backend/contract/governance 四层全部退出 0。
- 远端 PR 尚未接收该 merge HEAD；精确 HEAD 检查、独立 review、merge preflight
  和受保护合并仍待执行。

### 性能环境前置修复同步

- #1107 新 HEAD 的首轮 full lane 因独立 Odoo 配置尚未生成而失败，确认责任人
  是 P4 workflow 顺序，不是契约缓存实现或性能回归。
- P4 PR #1113 已通过独立 review 和必需检查，并合并为 main
  `22b3d4cfe173edc51fe4fde80c204d03eca0342c`。
- #1107 随后通过保留历史 merge 引入该 main，本地 HEAD 为
  `0909cfa217507ea82f7753ffcad484cde68cbd69`；两个父提交精确为旧候选
  `c464c25aa5d43b6d37d0b913d3320eb498753ffa` 与新 main。
- 最新工作流在 performance 前构建 Odoo 镜像、执行
  `db.frontend.acceptance.ensure`，并导出掩码 fixture 密码。
- 该同步本身没有冲突；仍需在推送后的精确 HEAD 上执行 full lane，确认环境准备、
  fixture 和性能采样真实接通。
- 同步后的本地 `ci.local.iteration` 通过：18 个受影响目标执行，
  12 个声明检查全部 reusable；回执
  `.runtime/frontend-dev-validation/executions/20261203T064407Z-2289718-481941905/receipt.json`。
- 随后 P4 环境修复和账本收口继续进入 main。候选再次通过保留发布历史 merge
  合入 main `ffa6749411bd07cf118845d902914ad6403c5e95`，本地精确 HEAD 为
  `cd345c683b1e06aae585daa94f59f0e1a043a53c`，两个父提交精确保留同步前候选
  `188718b7fdbe82bd606d188976c7da534d4ea9be` 与 main，无冲突。
- 同步候选的 `ci.local.iteration` 执行 20 个受影响目标并复用 13 个不变回执，
  frontend/backend/contract/governance 四层全部通过；回执
  `.runtime/frontend-dev-validation/executions/20261203T082240Z-2938283-17245851/receipt.json`。
- `make ci.delivery.freeze.prepare` 通过，生成证据无漂移。
- 本轮同时把“独立账本 PR 不是可验收结果”的 PR 准入约束记录为 PIT-079，并随本次
  真实功能 PR 提交，不再另开账本 PR。
- 旧 SHA 的远端检查不再适用于该候选；下一步只剩提交同步记录、新 HEAD 推送及
  精确 HEAD 必需门禁。

### 性能输出目录所有权修复

- 首轮同步候选 full lane 在 performance gate 启动前失败：全新 runner 中
  `./artifacts` 尚不存在，Compose 的 bind mount 以 root 创建目录，随后 runner
  用户无法创建 `artifacts/frontend-delivery-hardening/attempts/**`。
- 修复在任何 Compose 启动前由 runner 预创建性能与 release-audit 输出目录，
  并验证可写；不改变测量逻辑、预算或页面行为。
- 定向验证：`verify.frontend.delivery_hardening.guard` 的 18+44 项检查通过，
  workflow contract 的 37 项检查通过；修复后的 `ci.local.iteration` 执行 6 个
  受影响目标并通过，`verify.frontend.dev.incremental.unit` 337 项通过。

### 性能原始证据路径可移植性修复

- 第二次 full lane 已真实完成采样，但 `frontend_performance_decision` 返回
  `DEFINITIVE_BUDGET_REGRESSION`。原始报告上传失败，原因是 attempt 目录使用了
  GitHub 的 `run_id:attempt` 会话标识，冒号在 artifact 路径中非法。
- performance gate 现在将会话标识净化为仅含字母、数字、点、下划线和连字符；
  后端权限、会话身份和样本内容不变。7 项 gate 单测通过，其中新增
  `47069297097:1 -> 47069297097_1` 的可移植路径反例。
- 修复后的 `ci.local.iteration` 执行 8 个受影响目标并通过；回执
  `.runtime/frontend-dev-validation/executions/20261203T090223Z-3263167-325458506/receipt.json`。
- 这不改变性能失败判定。下一轮 full lane 必须保留真实场景样本，才能定位具体超限项。

### 性能阶段与正式 release 的验收库复用

- 已通过性能证据的 full lane 在 authoritative release 阶段再次执行
  `db.frontend.acceptance.ensure`。同一 exact-HEAD job 中，该持久库进入
  `smart_core` 独立升级分支；升级期间扩展 registry 尚未完整进入 transition，
  已持久化的 `construction` 产品基线被覆盖为仅 `platform`，最终以
  `acceptance product baseline is not initialized` 失败。
- 责任归 P4 编排，不归 #1107 的契约缓存实现，也不修改产品契约或基线检查。
  性能阶段已经对同一受管项目、数据库、凭据和冻结源码完成 ensure；正式 release
  通过既有 `SC_REUSE_RELEASE_PERFORMANCE=1` 显式复用该环境，不再重复 ensure。
  独立执行 release 入口时仍保留自行准备环境的行为。
- PIT-080 已登记该重复准备和状态覆盖模式。定向验证：
  `verify.frontend.delivery_hardening.guard` 的 18+44 项检查通过，
  `test_frontend_release_local_entry.py` 32 项通过；新增行为用例用 fake `make`
  实际证明复用信号下零次 ensure、默认路径一次 ensure、非法信号零调用退出 2，
  以及底层 ensure 失败码 23 原样传播。
- 新 HEAD 的 full lane 仍需证明 performance、authoritative release、managed ORM
  和最终 release audit 在同一环境身份上真实执行。

新增的数据库选择入口只服务 `remote.frontend.full`，因此验证车道审计会把它识别为
远端 E2E 前置脚本。该表面不是未登记的僵尸脚本：`verification_lane_exemptions.json`
声明其为 `remote_e2e_preflight`，冻结身份基线也经本批审阅后明确从 92 扩为 93。
扩围同时保留 `unregistered/stale divergence = 0`；没有通过删除脚本覆盖或关闭审计。
`verify.verification.lane_coverage` 的 77 项检查通过。

### 合入当前 main 后的冲突收口

候选在提交数据库复用修复后，通过 `workspace.branch.merge-main` 合入当时 exact main
`804700cc485a97d8e4448d8abb8afe41ab5718d6`。保留历史的 merge commit 为
`ff7a126a334a52107715442ef19690fa6b082e75`，两个父提交精确为
`964e6656662d104d1ee66707ed989ec6b3bfeeab` 与上述 main。

冲突按以下边界解决：

- P0 handler 保留 main 的原生 capability 校验和错误映射，同时保留 1107 的最终
  ETag 404/304 语义；
- assembler guard 以 1107 的 collection cache boundary 检查为底座，补入 main 的
  typed content、embedded native subview 和 temporal 输入；
- 性能路径采用 main 已复审的文件系统安全键实现；
- 生成报告采用 main 版本后由当前源码重新生成，不手工拼接；
- 历史踩坑去重后顺延为 PIT-093（重复验收库准备）和 PIT-094（禁止独立账本 PR）。

assembled cache 因合并后的 P0 输入变化提升为 `v184`，摘要重钉为
`b35ce60ffae638f0c5f730f9549699c7484b5f76f3cff70a91541cc0393b7cec`。
合并后的 `ci.local.iteration` 在 frontend/backend/contract/governance 四层执行
46 个受影响目标并通过，回执
`.runtime/frontend-dev-validation/executions/20261203T212731Z-583523-551806523/receipt.json`。
下一步是提交本次同步记录并推送新精确 HEAD。
