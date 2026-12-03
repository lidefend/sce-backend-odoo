# Contract verification convergence — separate follow-up

Original stacked base: restored PR #1118 at 5c94245ea0a62abef48f5b086e39843c5768b24d. Source candidate: 29e5efb88ca81707eb1fc0d05c1cf8a19992e2cb. Existing evidence below is inherited by unchanged relevant inputs, not by SHA alone. This draft does not change PR1118 scope.

### 嵌套视图发生位置与上下文修复

配置定义视图集合，P0 不得另设类型白名单。嵌套字段按当前用户、真实子模型及发生位置投影，空 fieldInfo、父子同名字段隔离已修复；每列独立保留 readonly/options/domain/context，最终装配编译列 domain，查询使用对应描述与上下文。原生 occurrence domain 优先于模型默认 domain，独立复核发现的覆盖错误已修正并加反例。

20 项 smart_core ORM 通过，回执 `.runtime/test-baseline/1796300687917025180/receipt.json`；集合语义、实际查询参数、装配守卫与严格类型检查通过。其后 context/domain 传递改动仍需当前验证。动态 parent/row context 尚无完整运行时承接，明确报 NATIVE_SUBVIEW_CONTEXT_GAP，不伪装配置错误或完整能力覆盖。当前未推送、未触发远端 CI、未合并。


### 精准验证与独立审计边界收敛

最新全集诊断回执 `1796300820102227917`：142 声明入口，两组对账共 8 项失败（上次34），集中在原生动态上下文和已发布的 partner 隐藏字段配置。补齐单层 parent/row 的有序上下文步骤、not 数据表达式、查询上下文和依赖失效；实际配置隐藏 user_id 应被尊重，oracle 读取同 actor/action context 下的 native get_view 与有效发布配置，搜索表面亦不再用 sudo 原始 arch。多层动态 frame 和动态 context 链未实现部分明确报 P0 NativeCapabilityGap，不能宣称完整支持。

21项嵌套ORM（`1796301726910373340`）、五个原失败入口回归一方法（`1796301735818619599`）、184项handler边界、查询正反例和严格类型检查通过。改动后的全集仍待当前审计回执。

全集对账拆为独立审计类，日常保留实际失败入口回归。backend计划显式登记 included/excluded 与原因；分片和非分片都遵从，同一策略进入回执身份。显式完整套件及审计实现变动执行全集；普通配置迭代不默认运行全集。旧回执缺少或不匹配审计范围不能授权复用。没有修改通过状态冒充完整机制基线。


### 当前声明全集对账通过

回执 `.runtime/test-baseline/1796302814516068352/receipt.json`：2 个完整审计方法成功，两个矩阵均为 142 个声明入口、0 项问题。原始日志为 `.runtime/p4-shard-recovery/final-declared-matrix.log`，结构化结果为 `.runtime/p4-shard-recovery/final-declared-matrix-summary.json`。范围是 configured administrator 的原生配置/契约投影，不代替所有角色、状态和业务写入回读，也不宣称任意未来模块能力均已支持。

冻结计划现在校验独立审计政策、focused范围和每个实际selector；历史估时只接受有限非负数，不改变类/方法数量/selector覆盖身份。161项计划器与回执测试通过。旧P1 finalize的权威闭环引用已迁移为P1 typed content provider与P0 validate/compile链路。当前需完成增量门禁、clean精确HEAD独立复核和新HEAD远端CI；尚未推送、未合并。


### 本地验证耗时整改（未宣称整体门禁通过）

本地执行器原为串行目标调度，远端四分片未用于本地。注册表修复后组合门禁通过34个目标，停于前端新增测试两处any；已修复并通过lint与集合语义。保留原回执，不重写为成功。便宜lint/typecheck前置，职责文档及三个守卫有独立入口，回执披露triggerPaths且明确仅目标级映射。尝试的manifest跨内容复用因依赖闭包未证明已撤回，严格复用规则保持。

剩余9个ORM入口去重为4次不同选择：两项page-finalize方法已在73项回执1796304312495856519实际执行；native_action.family覆盖view_set和contract；p0c与action_id入口的MODULE/TEST_TAGS完全相同。保留剩余检查责任，不再从头重复77目标。尚未实现本地分片，不能宣称整个效率目标已完成。


### 有界验证收尾

保留34项已通过目标及失败原回执，未重新执行整轮。剩余ORM按实际标签去重并合并：native family 27项通过（1796305514245176013），行业反馈/P0C/工作流50项通过（1796305527659128942）。前端生命周期夹具补嵌套描述；付款状态测试与语义声明测试改为调用实际P1声明/P0编译，分别203项和16项通过。最后未执行目标日志为`.runtime/p4-shard-recovery/final-unexecuted-targets.log`；源码lint和严格类型检查通过。组合门禁的失败历史保持，不伪造整体PASS。

当前本地定向证据已完成，待精确HEAD独立复核和远端集成。未实现本地并行、任意配置影响闭包或跨内容通用复用；这些限制不能冒充效率问题全部解决。


### 本地重复验证自动消除

P4计划器通过Make实际展开定义核对纯local.test配方、模块及正向selector包含关系，自动合并五个重复入口：native family覆盖view_set/contract，内容扩展类覆盖两项finalize方法，P0C覆盖同选择器action_id入口。未知配方、额外叶子先决条件、目标专属变量、排除selector均不去重；覆盖责任写入coveredOrmTargets，父目标必须真实执行通过。

当前变更计划79→74个本地目标，18→13个ORM入口，减少约28%独立ORM启动。339项测试11.259秒通过，其中真实Make载体只执行一次并保留组合selector；独立复核无剩余阻断。证据见`.runtime/p4-shard-recovery/orm-dedup-effective-make-tests.log`及`orm-dedup-comparison.json`。本次仅工具变化，不重跑既有业务ORM；未引入跨内容证据复用或并行调度。


### 新 main 集成边界

PR #1118 已受保护合并为 `1830ebb6bbf3729ca43ac79fb32b02229b76fcae`。本分支通过
`make workspace.branch.merge-main` 的 published-history start/finish 两阶段保留
原发布提交，并把该 exact main 合入为本地同步 HEAD
`176d46d28801f6f5ef7574ab91bc396cbba4cf50`。

冲突处理没有把旧 #1118 历史重新计入本 PR：

- P4 goal/run/iteration 记录采用新 main 的已完成版本；
- backend planner、receipt 和 exact selector 校验保留本分支的验证收敛改动，并继承
  main 的 `(module, execution)` merge preflight 修复；
- main 的 `PIT-082` 保留，本分支全声明审计条目顺延为 `PIT-083`；
- 生成报告在合并源码上重新生成。

该同步后的 staged diff 相对新 main 保持为 #1119 原定的 79 个 P0/P1/验证文件。
同步 HEAD 的 74 个 affected local targets 已非零通过。另补齐缺失的受管
`make pr.retarget` 入口：它只允许已发布 stacked PR 在依赖 PR 合并后从指定旧 base
迁移到 `main`，并要求 local/remote/PR exact HEAD、旧 base、实时 main、OPEN 状态和
操作后 base/state readback 全部匹配。该入口不允许修改代码、标签、草稿或合并状态。

这些改动仍待最终精确 HEAD 远端集成和独立复审。


### Full lane artifact 根权限修复（PIT-084）

候选 `8d352faf13591f17d6af27e346d9bd1b57d0e89d` 的 full frontend lane 在
performance environment 之后执行 performance gate 时，于 `make/runtime_ops.mk:1478`
的 `mkdir` 报 `Permission denied`。release 因此未执行，audit 和 evidence upload
因缺少 performance/report 文件联动失败；这是 CI 环境准备缺陷，不是性能回归。

复现顺序显示容器准备在 host-owned artifact 根建立之前发生。修复在任何容器构建或
运行之前由 host 建立 `artifacts/frontend-delivery-hardening` 和
`artifacts/frontend-release-audit`，并用现有 `ci_artifact_host_write_guard.py`
验证原子写；workflow contract 现在锁定该步骤必须早于 performance environment。

定向回归：`test_ci_risk_workflow_contract.py` 37 项通过，
`test_github_actions_security_guard.py` 18 项通过。`PIT-084` 记录该目录权限边界。
替代候选仍需新的 exact-head full frontend lane；原 `8d352faf…` 绿灯不可继承。


### Formal-list 跨表面身份修复（PIT-085）

替代候选 `91496f71f3dd4c121c17158831a2c14729e58c80` 已越过 artifact
权限失败点，但在真实付款申请列表 action `889` / menu `565` 的导航返回 409
`CONTRACT_SOURCE_VIEW_MISMATCH`。同一 action 的 form 合同此前成功，浏览器随后
等待 list surface 超时；性能 gate 的失败是该产品错误的联动结果。

P0 formal-list 编译原先把页面顶层活动 `view_id` 与 tree/list 子表面身份合并，
当顶层仍指向 sibling form 或另一活动表面时，两个合法 view ID 被误判为列表内部
冲突。修复后以正在编译的 tree/list carrier 自身身份为权威；只有没有列表 carrier
时才回退顶层活动 ID。同一 tree surface 内部出现多个身份仍会失败。

定向回归 `test_formal_list_configuration_baseline.py` 14 项通过，包含跨 sibling
顶层 ID 的正例和 tree 内部冲突反例。`verify.unified_page_contract.v2.assembler`
同时通过，assembled cache 已提升到 v180 并重钉输入摘要。
该修复仍需新的 exact-head full frontend lane。


### Clean receipt 去重口径修复（PIT-086）

精确 clean HEAD 已生成通过 receipt，但 `pr.push` 的 clean-HEAD 复用在历史目标
重放后没有调用实际执行阶段的 `coalesce_orm_targets`。原始 83 个目标与 receipt 的
78 个 required targets 不一致，导致 `verified_exact_receipt_missing` 并重复执行。

修复让历史 selector 重放继续使用与实际 executor 相同的 ORM 去重和 remote 分流；
clean 复用同时改用 executor 相同的 verified checkpoint 链与增量路径范围，避免用
run baseline 重算后要求一份不存在的累计 receipt；当 exact cache key 不存在时，
允许选择 exact current head、同 clean identity 且父链闭合的 checkpoint receipt。
RunScopedPlannerTest 22 项通过。`PIT-086` 记录该一致性要求。


### Frontend 真实依赖与失败证据路径收口（PIT-087 / PIT-088）

候选 `cbd676631746231420711bc4fffcba84d85c3f40` 的 full frontend lane 中，
performance probe 与 performance gate 已成功；authoritative release 的首个真实失败是
`relation_column_descriptor_authority_test` 抛出 `nativeFieldSubview is not a function`。
`useRecordRelationshipNavigation` 已改为消费嵌入原生子视图，但该测试仍注入旧的
`loadModelContractV2` 依赖，且本地选测规则没有登记导航源和测试自身，因此
`ci.local.iteration` 没有提前执行受影响目标。

关系列测试现按真实依赖验证：可读关系消费嵌入 `subview.fields`，不可读或不存在的
关系在 native/model contract I/O 前返回，可读但缺少字段权威时抛
`ContractGapError`。`useRecordRelationshipNavigation.ts`、
`useRecordRelationships.ts` 与测试文件单独变化时均选中
`verify.frontend.professional_relation_field.unit`。

同一运行的性能证据已生成，但 upload 拒绝
`attempts/47165521429:1/attempt-1/attempt-execution.json`。门禁现保留逻辑 session
身份，同时把 artifact 路径键规范为仅含字母、数字、点、下划线或连字符的安全形式。
性能 gate 的新回归使用真实 `run:attempt` 形状并断言路径为
`attempts/47165521429_1`。

清理 `contract_source_extensions.py` 的 EOF 空白后，assembled cache 输入发生变化；
按守卫要求将版本提升为 `v181` 并重钉摘要
`a303420cb5b40254a2ea1f1e1e452a2fcb290f4d793db3c2cceaa4566ef2165b`。

当前 dirty 候选的 `ci.local.iteration` 已通过 27 个 affected target、1041 项测试，
回执为
`.runtime/frontend-dev-validation/executions/20261203T180110Z-3315395-4034943/receipt.json`；
其中关系列目标 40 项、performance gate 7 项、incremental selector 345 项。
该回执不绑定 clean replacement HEAD，不能替代后续 `pr.push` 和新 HEAD 四项必需门禁。


### System-init 单一交付导航消费

候选 `9ea8f46dccc0a65b4b6fbe3e7cb6c0bb11282f6d` 的前端 full lane 已证明关系列
和 artifact 路径修复有效，但 performance gate 在两次完整采样后返回
`INCONCLUSIVE`：login 合并中位数 `3010 ms`（预算 `3000`），company switch
合并中位数 `2164 ms`（预算 `2000`）；p95/max 均未超过预算。该结果保持非成功，
没有放宽阈值或把边界样本当作 PASS。

采样中的 `system.init.startup_profile` 显示 `build_nav` 约 `1.0-1.4 s`，是启动和
公司切换的主要耗时段。源码核对同时确认：`EffectiveDeliveryService.resolve()` 已经
生成唯一有效交付导航和 route authority，随后 `system_init` 仍通过
`NavDispatcher.build_nav()` 重建一份原生导航，再用前者覆盖后者。该第二次构建只被
用于兼容元数据，却重复执行菜单投影。

`system_init` 现直接消费 `effective_delivery.payload["nav"]`；默认落地和 feature
flags 继续由同一 effective role surface 和既有 payload builder 生成。缺少有效导航时
显式报 `effective_delivery_navigation_required`，不恢复第二套导航回退。

定向验证：

- `test_system_init_final_route_authority_static.py` 4 项通过；
- `verify.backend.navigation_delivery.unit` 的 11 组纯单元检查通过；
- `verify.system_init.menu_boundary.guard` 通过；
- 真实 `TestIntentSmoke` 10 项 ORM 方法通过，回执
  `.runtime/test-baseline/1796322523148113748/receipt.json`。

该优化仍需新的 clean HEAD full frontend lane 证明实际启动耗时改善；本地 ORM 通过不等于
性能预算通过。


### Startup performance proof 与用户文案守卫（PIT-089）

替代候选 `30c39f754daf51dcb3c753da6d2ab22630d9579e` 的 exact-head AMD runner
performance 已通过全部七个场景：

| 场景 | median | p95 | max |
| --- | ---: | ---: | ---: |
| 登录到界面就绪 | 1888 ms | 1929 ms | 1929 ms |
| 公司切换 | 1257 ms | 1301 ms | 1301 ms |
| 新建表单打开 | 814 ms | 885 ms | 885 ms |

相较前一候选的合并中位数（登录 3010 ms、公司切换 2164 ms），单次导航消费消除了重复
原生菜单投影；`build_nav` 在远端启动 profile 中不再出现第二次重建。本机 clean
performance probe 也一次通过（登录 2165 ms、公司切换 1577 ms）。

同一 full lane 后续停在 `business_config_user_language_guard`：P0
`ui_contract_v2.py` 的 `NativeCapabilityGap` 用户提示包含禁用短语“当前契约”。
release 命令因此短路，后续 navigation、role projection、browser hardening、
accessibility、responsive 和 recovery evidence 均未生成；audit 报告的 missing
evidence 是这条短路的结果，不是六个独立产品失败。

提示已改为“页面暂不支持该原生功能，请联系管理员处理”。本地选测规则现让
`ui_contract_v2.py` 和两份低代码产品文档变化选中
`verify.frontend.product_language.guard`，防止该扫描面只在 full lane 末尾才暴露。
文案守卫通过，选测器 346 项测试通过。`PIT-089` 记录扫描根与选测归属必须同步。


### 验收数据库重复 ensure 幂等修复（PIT-090）

候选 `4e498611f20e18cc51380ea8c2abd2ea90775422` 已通过性能阶段和产品文案守卫，
但 authoritative release 的第二次 `db.frontend.acceptance.ensure` 报
`acceptance product baseline is not initialized`。日志表明 performance 阶段首次
fresh install 已写入 `product_base_keys=construction,platform`；后续 DB 仍存在且
`smart_construction_bundle` 为 installed，只是该 post-install 参数缺失。

Odoo 不会对已安装模块再次执行 `post_init_hook`，而原 ensure 只检查模块状态，把
“已安装”等同于“post-install 声明事实完整”。修复在 bundle 已安装但 construction
基线缺失时调用 bundle 自身导出的幂等 `merge_construction_product_base_keys(env)`，
提交后重新读取参数，再执行原有的模块状态与参数断言。没有硬编码产品键、跳过模块状态
或删除数据库。

`test_frontend_release_local_entry.py` 31 项通过并锁定该修复接线；`bash -n` 通过。
该 DB 顺序修复仍需新的 clean HEAD full lane 证明 performance 与 release 两个步骤连续执行。


### 全复用 clean 回执的检查点闭合（PIT-091）

clean HEAD `2d57a3e6709c3da4a844132c188ef3115e212e7a` 的
`ci.local.iteration` 已成功复用 5 个目标，并生成目标日志、摘要和来源都完整的
`executedTargetCount=0` 回执；但 `--reuse-clean-worktree` 仍报
`verified_exact_receipt_missing`。根因是检查点闭合器硬性要求 `testsRun=true`，把纯复用
成功回执排除在链外。

闭合条件现区分两种合法终态：

- 真实执行：`testsRun=true`，目标结果完整；
- 纯复用：`testsRun=false`、`reused=true`、`executedTargetCount=0`，
  `reusedTargetCount` 覆盖全部 required targets，且每一行都有有效日志摘要、
  `reusedFrom` 和 `reuseReason`。

新增 all-reused checkpoint 回归；`RunScopedPlannerTest` 23 项和完整
`verify.frontend.dev.incremental.unit` 347 项通过。`PIT-091` 记录该边界。


### 嵌入式子视图 temporal 权威恢复（PIT-092）

候选 `620e1b5694dbd768b6155cda64d6724b21c8d4c0` 的后端分片 1 在
`TestDailyContractSettlementNativeLowcode` 报 `date_request` 已声明为日期，但
`temporal` 为空。首个真实根因不是测试残留或分片覆盖，而是新嵌入描述符投影通过
`fields_get` 重建 `subview.fields` 与 `column_occurrences.fieldDescriptor` 时，
未同步既有原生字段投影已经派生的 temporal 语义。

修复让所有重建后的嵌入字段描述统一经过 `project_declared_field_temporal`，同时覆盖
模型字段描述和独立 occurrence。日期仍固定声明 `timezoneAuthority=not_applicable`，
日期时间继续使用既有 `user` 权威；不按视图节点或前端模型名二次推断。

因为修复改变 assembler 输入，assembled cache 按守卫提升为 `v183`，并重钉摘要
`e79e9ba820123f69b1d572081ed313a9dd036359c4270c5163090ada4f31abf4`。

定向证据：

- `test_native_subview_descriptors.py`：8 项通过；
- 原始失败 `TestDailyContractSettlementNativeLowcode`：13 项通过；
- `verify.contract.embedded_projection.orm`：22 项通过；
- `verify.unified_page_contract.v2.assembler`：通过；
- dirty 候选 `ci.local.iteration`：10 个目标实际执行、12 个未变目标复用并通过，最终回执
  `.runtime/frontend-dev-validation/executions/20261203T200936Z-4193706-479643555/receipt.json`。

该结果只关闭本地产品缺陷；clean 替代 HEAD、增量回执复用和四项 exact-HEAD 必需门禁仍待执行。
