# P0-04：当前主线 Contract V2 性能、恢复、隔离与语义采样

日期：2027-01-01
源码基线：`4a0b47accc72197921bb2abb37b7d3cb492c27d9`
运行载体：现有 worktree 专属 `local.test`
最终 attempt 数据库：`sc_test_0b1290501e7a_1ba75cc228c2`
执行入口：`make verify.changed_tests.orm`
执行结果：1/1 非零通过
状态：P0-04、S8 语义/失效对账和 S9 收益裁决完成；不批准持久化最终契约实现。

> 阅读口径：第 3～9 节保留首轮采样和诊断过程；第 11 节是当前最终候选、受管隔离库上的
> S8/S9 收口证据。性能与安全裁决以第 11 节为准。

## 1. 结论

本轮覆盖并量化了 P0-04 要求的全部首轮维度：

1. 清空进程/Registry 缓存后的原生源生产。
2. 同一进程清空热缓存后的数据库 `runtime_source` 恢复。
3. 进程内最终契约热命中。
4. 同一 attempt 数据库上的第二个全新 Odoo 进程恢复。
5. 同一页面三角色、同一多公司用户 A/B 公司。
6. 企业字段策略发布后的 source token 失效与重建。
7. 付款记录详情。
8. 专用审批 Scene 的正式 `my.work.summary(product_workspace=approvals)` 入口。

关键结果：

- record-free 最终热命中 P50 为 32.4～48.4 ms，P95 为 38.7～77.5 ms，SQL 30～33 次。
- 第二 Odoo 进程会从数据库恢复 `runtime_source`，但重新生产 Contract V2；恢复请求为
  83.5～490.7 ms、SQL 61～144 次。
- 第二进程总墙钟 8.24 s；每页路由解析为 1.5～1,478.8 ms。启动、路由和 Contract 成本已分开。
- 同一项目页三个授权角色产生 3 个 cache identity、3 个不同语义，当前没有最终契约共享。
- 同一 owner 切换公司后 identity 和语义均不同，公司 B 首次必须重新生产。
- 字段策略发布使 source token 改变，即使列表最终语义没变也触发 819.5 ms / 438 SQL 重建。
- 付款记录详情在源命中下仍为 P50 1,261.0 ms / 300 SQL，不能复用最终扁平契约。
- 一条真实待审批事项的审批工作台 P50 26.8 ms / P95 36.8 ms / 50 SQL。
- 同一 attempt 沿实际缓存路径进入冷源、恢复、热命中和第二进程时，页面语义完全一致。
- 干净夹具下，持久化 source 与同身份 fresh 投影等价：项目经理两侧均为十五列，owner 与普通
  成员也一致。初轮四列差异已定位为验证夹具的 ORM/SQL 缓存污染。
- 受控一次性原生读取失败仍能触发降级 source 落库，并持续遮蔽之后健康的同身份投影；这是
  持久化写入边界缺少完整性/降级拒绝条件所导致的独立机制风险。

## 2. 环境和方法

运行器只有在模板身份与当前源码不一致时才重建模板；本轮复用已按当前源码建立的模板。
构建和安装模板的 Contract 调用不计入页面样本。

测试通过独立普通连接提交合成公司、角色、项目、合同、结算和付款审批记录，再执行：

```text
第一 Odoo 进程
  → 冷源 / 同进程数据库恢复 / 20 次热命中
  → 付款记录详情
  → 三角色与 A/B 公司对照
  → 20 次真实审批工作台
  → commit 样本与持久源

第二 Odoo 进程（同一 attempt 数据库）
  → 无 Contract 进程内热缓存
  → 记录进程启动与每页路由解析
  → 恢复数据库源并重建 Contract V2
  → 与第一进程逐页比较语义

新配置阶段
  → 发布公司/动作作用域的付款字段策略
  → 比较 source token
  → 不依赖 TTL，验证旧缓存不可达并采样重建
```

冷源、恢复、新进程及配置失效都是单次窗口观测。热命中与审批工作台为 20 个样本，
使用 nearest-rank P95 并满足稳定窗口要求。

## 3. Record-free Contract V2 页面

时间单位为 ms。

| 页面 | 角色 | 冷源总 / dispatch / SQL | 数据库恢复总 / dispatch / SQL | 热总 P50 / P95 | 热 dispatch P50 / P95 | 热 SQL |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 项目台账 | `fixture_role_pm` | 1,919.9 / 1,138.0 / 1,560 | 860.3 / 186.6 / 909 | 32.4 / 38.7 | 30.8 / 37.1 | 30 |
| 收入合同 | `fixture_role_contract_operator` | 1,745.2 / 1,225.7 / 1,026 | 599.3 / 114.2 / 673 | 40.6 / 47.2 | 39.0 / 45.4 | 30 |
| 收入结算 | `fixture_role_owner` | 1,305.4 / 864.3 / 1,076 | 543.5 / 125.3 / 733 | 43.7 / 48.6 | 42.1 / 46.2 | 30 |
| 付款申请 | `fixture_role_finance` | 1,615.8 / 1,020.2 / 1,286 | 729.5 / 188.2 / 885 | 48.4 / 77.5 | 46.5 / 75.4 | 33 |
| 审批策略配置 | `fixture_role_config_admin` | 885.3 / 453.8 / 933 | 604.5 / 69.3 / 771 | 32.7 / 41.0 | 31.0 / 38.2 | 30 |

冷源主要耗时在 `source_native_dispatch` 和 `source_projection`。数据库源命中消除了原生源生产，
但仍执行 Contract V2 组装、企业配置、权限/业务策略、动作和状态、trim、交付验证与 seal。

## 4. 第二 Odoo 进程

第二进程为同一 attempt 数据库上的新解释器实例。进程总墙钟为 8,237.6 ms，包含 Odoo/Registry
加载、路由解析、五个页面恢复与结果输出。各段单列如下：

| 页面 | 路由解析 | 恢复总 | dispatch | SQL | cache reason |
| --- | ---: | ---: | ---: | ---: | --- |
| 项目台账 | 1,478.8 ms | 490.7 ms | 488.2 ms | 144 | `runtime_source_asset_hit` |
| 收入合同 | 446.2 ms | 140.1 ms | 138.3 ms | 66 | `runtime_source_asset_hit` |
| 收入结算 | 1,124.1 ms | 136.3 ms | 134.9 ms | 68 | `runtime_source_asset_hit` |
| 付款申请 | 1.5 ms | 221.7 ms | 220.5 ms | 102 | `runtime_source_asset_hit` |
| 审批策略配置 | 445.7 ms | 83.5 ms | 82.2 ms | 61 | `runtime_source_asset_hit` |

五个页面均命中数据库源，没有任何页面误报进程内最终契约命中。第二进程恢复后的 Contract
语义与第一进程逐页完全一致。

## 5. 角色与公司隔离

### 5.1 同一项目页三角色

| 角色 | cache identity | source ref | 冷源总 / SQL | 热总 / SQL | 语义 SHA-256 |
| --- | --- | --- | ---: | ---: | --- |
| 项目普通成员 | `a62e0445a7a6` | `5aed5e8013af` | 1,095.2 ms / 957 | 107.6 ms / 30 | `6ae6f9d9733e7c41…` |
| 项目经理 | `4599c6d0d000` | `a456ec0215c7` | 941.4 ms / 909 | 31.7 ms / 30 | `95e84a1db4285523…` |
| owner | `cd8e12885c4f` | `61d241a8dc0a` | 993.6 ms / 1,010 | 38.7 ms / 30 | `3818d2514021fcec…` |

三个角色产生 3 个 cache identity 和 3 个不同最终语义。当前没有跨角色最终契约共享；最终热命中
虽能降到约 30 SQL，但各用户仍分别持有源与最终结构。

### 5.2 同一 owner 的 A/B 公司

- 公司 A：identity `cd8e12885c4f`，恢复总 887.3 ms / 776 SQL。
- 公司 B：identity `9f201c418c83`，`asset_not_found`，总 1,054.3 ms / 1,013 SQL。

两公司最终语义不同。公司是强制隔离维度，不能因 source ref 相同而共用最终结果。

## 6. 企业配置失效

将目标公司、目标动作下的 `payment.request.note` 发布为隐藏后：

- source token：`4187abe3b95c…` → `59e34e0ad7e0…`；
- 旧最终热条目不可达，重建 cache reason 为 `asset_not_found`；
- 重建耗时 819.5 ms / 438 SQL；
- 列表页最终语义没有变化。

安全失效成立，但当前模型级 token 的实际失效面大于最终语义影响面。持久契约资产若直接沿用
这一粒度，会为无关页面变化支付重建成本。

## 7. 付款记录详情

| 阶段 | 缓存状态 | 总耗时 | dispatch | SQL | 响应字节 |
| --- | --- | ---: | ---: | ---: | ---: |
| 首次记录详情 | `asset_not_found` | 2,158.0 ms | 2,156.6 ms | 746 | 1,146,184 |
| 后续 10 次 P50 | `hot_cache_hit` | 1,261.0 ms | 1,258.6 ms | 300 | 约 1.15 MB |
| 后续 10 次 P95（窗口最大值） | `hot_cache_hit` | 1,312.2 ms | 1,310.4 ms | 300 | 约 1.15 MB |

记录请求即使命中源缓存，仍需逐请求应用记录事实与动态 Contract V2 生产。该结果直接支持
“不得保存或复用记录级最终扁平契约”的安全边界。

## 8. 我的审批工作台

专用审批 Scene 的正式数据入口是 `my.work.summary`，参数
`product_workspace=approvals`。构造一条真实 tier review 待办后执行 20 次：

| 指标 | 结果 |
| --- | ---: |
| 返回待审批数量 | 1 |
| 总耗时 P50 / P95 | 26.8 / 36.8 ms |
| SQL P50 / P95 | 50 / 50 |
| 响应字节 | 3,380 |

该路径不使用 Contract V2 扁平契约，不能混入上表。它是独立审批工作台交付成本。
通过 `ui.contract.v2(scene_contract)` 强制请求 `my_approval.workspace` 会按设计返回
`SCENE_NATIVE_TARGET_INVALID`，因为这个 Scene 没有原生 Action。

## 9. 语义一致性与完整性

所有 Contract 样本同时满足：

1. `verify_unified_page_contract_integrity` 返回成功；
2. 同一页面在第一进程冷源、数据库恢复、热命中间只有一个规范语义 SHA-256；
3. 第二 Odoo 进程恢复结果与第一进程的同一页面语义完全相同；
4. 付款详情首次和后续 10 次只有一个规范语义 SHA-256；
5. 配置变更后，虽然 token 变化，未受影响的列表最终语义保持不变。

本次 attempt 的语义摘要：

| 页面 | 规范 Contract 语义 SHA-256 |
| --- | --- |
| 项目台账 | `95e84a1db4285523…` |
| 收入合同 | `d6a3ac192968a174…` |
| 收入结算 | `8d198a94612e8f37…` |
| 付款申请 | `ad394010a0118e0f…` |
| 审批策略配置 | `07c26505d29686f3…` |
| 付款记录详情 | `747a82aab6d1e700…` |

这些摘要绑定本 attempt 的记录身份和声明日期，不应跨 attempt 直接比较；跨进程一致性只在同一
attempt 内成立。

### 9.1 同身份等价性诊断与夹具缺陷纠正

为检查现有 `runtime_source` 是否忠实代表当前原生权威，探针先把项目台账按三个角色执行正常
交付，再保持路由参数、用户、公司、缓存键和 source token 不变，只在测试请求内禁止读取和写入
持久化 source，并清空进程热缓存。该对照不修改产品函数、身份算法或数据库结构；持久化写入
失败标记来自测试主动禁用写入，不是产品写入故障。

初轮曾出现项目经理 persisted 四列、fresh 十五列，初始日志为
`.runtime/test-baseline/1798758542077280977/odoo.log`。后续把观测点前移到原生视图边界，
在 `.runtime/test-baseline/1798759234893801508/odoo.log` 中得到首个有效根因：

```text
AssertionError: Could not find all values of payment.request(1,) to flush them
```

该异常发生在第一次读取 Action 绑定的 `project.project.tree` view 1518 时。根因是验证夹具在
`payment.request` 上混用裸 SQL、ORM 写入和未完全稳定的环境缓存；第一次 View 读取触发 Odoo
flush 检查并失败。PageAssembler 捕获该异常后生成没有列的最小 tree 契约，业务操作投影再将其
回退为四列并写入 `runtime_source`。失败检查清理了冲突缓存状态，所以紧接着的第二次同身份
读取恢复十五列。因此：

- 触发差异的是 `validation_tool_defect`，不是正常产品请求的随机计算；
- 项目经理四列不是企业配置、角色模板或稳定产品结构；
- 正常 owner、普通成员和项目经理的有效 View 分别应为 15、14、15 列。

已把夹具改为在裸 SQL 前 flush ORM 待写值，并在夹具结束后 flush/invalidate 环境缓存。
修复后原始日志为 `.runtime/test-baseline/1798759488876890635/odoo.log`：

- 项目经理第一次请求和同身份 fresh bypass 均为十五列，语义 SHA-256 同为
  `6aa295be18544601…`；
- owner 与项目普通成员的同身份对照也全部一致；
- 正常、干净的原生投影具有确定性，persisted 与 fresh 没有差异。

### 9.2 瞬时读取失败后的降级 source 持久化

夹具修复消除了误报，但初轮异常也暴露了一个独立的产品机制边界：原生读取失败被降级后，
降级 source 是否仍会落库。探针随后执行受控的一次性故障注入，只让项目经理 tree view 1518
的第一次 `fetch_native_view_data` 调用失败一次，不改变其他投影或授权代码。

原始日志：
`.runtime/test-baseline/1798759643004242829/odoo.log`。完整结果为
`P0_04_CONTRACT_COMPILATION_PROBE_REPORT/native_fallback_persistence`：

| 阶段 | cache 状态 | 结果 | 语义 SHA-256 |
| --- | --- | --- | --- |
| 故障首次请求 | `asset_not_found` | 4 列，写入 active source | `95e84a1db4285523…` |
| 同身份再次请求 | `runtime_source_asset_hit` | 仍为同一 4 列 | `95e84a1db4285523…` |
| 同身份健康 bypass | 测试主动禁止持久化写入 | 15 列 | `6aa295be18544601…` |

三段 identity 均为 `5b2fa1db24ea…`，source token 均为 `039df66d3861…`，故障只注入 1 次。
`fallback_persisted=true` 且 `fallback_masks_healthy_projection=true`。

这证明现有写入边界允许把降级/不完整的 source 作为正常 `runtime_source` 持久化。后续请求
只验证 identity/source token，不验证原生 source 是否完整；瞬时读取恢复后，旧降级 source 仍会
遮蔽健康的 15 列投影。该问题与验证夹具无关，是发布预编译资产必须显式拒绝的安全边界。

探针随后在测试侧实现了不接入正式写入器的影子录取门槛，读取原生 dispatch 返回的：

- `degraded` 和视图降级 warning；
- tree 列集合与 schema；
- 原生列 occurrence 数量。

判定结果：

| source | 判定 | 理由 |
| --- | --- | --- |
| 一次性读取失败 source | 拒绝 | degraded、`view_contract_fallback`、列/schema/occurrence 均缺失 |
| 健康 source | 接受 | 非降级，15 列、15 个 schema、15 个 occurrence 完全一致 |

健康 source 仍带有与关系访问相关的 `access_policy` warning；影子门槛没有把无关 warning
误判成原生 tree 失败。最新原始日志为
`.runtime/test-baseline/1798759923568918969/odoo.log`。该结果只证明最小录取条件能够分开这两类
source，不代表现有写入器已经执行该门槛。

## 10. 结论和下一步

本轮已经证明：

1. 数据库 `runtime_source` 可以在新 Odoo 进程中恢复，但只能代替原生源生产，不能代替
   Contract V2 最终组装。
2. 夹具恢复干净缓存后，正常 persisted 与 fresh 原生投影等价，项目经理两侧均为十五列。
3. 当前持久化写入边界不会拒绝降级 source。受控的一次性原生读取失败已证明，四列 fallback
   会落库、持续命中，并遮蔽同身份健康的十五列投影。
4. 当前源与最终结构按 UID/角色、公司隔离；真实页面中三角色没有共享同一最终契约。
5. 企业配置失效安全，但当前模型级失效范围偏宽。
6. 记录详情是独立高成本路径，不能靠 record-free 预编译解决。
7. 专用审批工作台是另一个轻量交付协议，不应通过 Contract V2 数据强行比较。

P0-04 的首轮量化问题已经具备进入 G1 的证据基础。下一步应沿真实契约路径统计稳定结构、
企业配置、主体权限、记录事实和交付变换的占比，回答哪些路径可以跨用户共享，以及共享后
能够跳过哪些真实计算。任何候选 source 在进入持久化或预编译资产前，都必须显式证明原生读取
成功、结构完整且未处于降级状态；只校验 identity/source token 不足以阻止故障快照固化。
在降级拒绝门槛与稳定结构独立生成完成前，仍不批准最终契约持久化或新增数据库表。

## 11. S8/S9 最终收口：语义、即时失效与收益裁决

最终受管执行绑定：

- 分支：`audit/p0-contract-persisted-compilation-01-p0-04`
- 源码 HEAD：`4a0b47accc72197921bb2abb37b7d3cb492c27d9`
- 脏候选摘要：`735412ffd99f059a67c6e19effe65845539a030ab6ac4524342efc82642d2711`
- attempt：`1798785315381040229`
- 数据库：`sc_test_0b1290501e7a_1ba75cc228c2`
- 运行器回执：`.runtime/test-baseline/1798785315381040229/receipt.json`
- 原始日志：`.runtime/test-baseline/1798785315381040229/odoo.log`
- 结果：`passed`、`process_status=0`、`guard_status=0`、实际执行 1 个非零测试方法

### 11.1 六个代表页面

单位除 SQL 外为 ms；每个热窗口为 20 次，付款记录详情为 10 次。

| 页面 | 冷源总 / dispatch / SQL | 数据库源恢复总 / dispatch / SQL | 热总 P50 / P95 | 热 dispatch P50 / P95 | 热 SQL |
| --- | ---: | ---: | ---: | ---: | ---: |
| 项目台账 | 2,088.0 / 1,331.6 / 1,598 | 1,046.6 / 297.8 / 959 | 56.7 / 61.6 | 54.6 / 59.7 | 30 |
| 合同办理 | 2,067.9 / 1,291.6 / 1,085 | 942.2 / 180.7 / 719 | 56.4 / 62.8 | 54.2 / 59.8 | 30 |
| 结算办理 | 1,861.2 / 1,251.7 / 1,121 | 857.8 / 222.5 / 778 | 65.0 / 77.4 | 62.7 / 75.3 | 30 |
| 付款申请 | 2,301.5 / 1,363.7 / 1,330 | 1,042.1 / 276.1 / 929 | 66.8 / 78.7 | 64.6 / 76.0 | 33 |
| 审批策略配置 | 1,250.9 / 404.2 / 977 | 719.9 / 107.7 / 815 | 49.8 / 61.5 | 47.6 / 58.8 | 30 |
| 付款记录详情 | 3,365.3 / 1,094 SQL | 不缓存最终记录契约 | 2,070.5 / P95 2,308.3 | — | 467 |

五个 record-free 页面在冷源、数据库源恢复、热命中和第二 Odoo 进程中均只有一个规范 Contract
语义摘要。付款记录详情即使命中源缓存也逐请求生产，首次与 10 次后续的语义摘要一致，但不能
作为 record-free 最终契约持久化。

### 11.2 第二 Odoo 进程、角色和公司

同一 attempt 数据库上的第二个新进程总墙钟为 11,017.1 ms。五页首次请求全部只命中
`runtime_source_asset_hit`，恢复总耗时为 124.4～511.9 ms、SQL 为 61～144；恢复后的契约与
第一进程逐页一致。

项目台账三个角色产生 3 个 cache identity、3 个语义摘要。同一身份的 persisted 与 fresh
bypass 仍全部一致。三角色并集 4,191 条路径，其中共同路径 4,044 条、仅部分角色存在 147 条、
共同路径值不同 133 条。完整阴影程序的三角色 roundtrip 相等，但最终结果本身仍不能跨角色直接
共享。

同一 owner 的 A/B 公司 identity 不同；公司 A 命中持久源，公司 B 为 `asset_not_found` 并重建。
公司并集 4,147 条路径，其中共同 4,120 条、部分存在 27 条、值不同仅 5 条。结构接近相同不等于
可共享最终授权结果，公司及 Record Rule 仍是实时权威输入。

### 11.3 三项即时失效反例

最终报告中的 `security_invalidation` 保留热缓存后逐项验证：

| 变化 | 生效证据 | 旧结果是否可用 | 恢复 |
| --- | --- | --- | --- |
| 撤销项目读取能力 | 发布路由立即消失；请求在 1.2 ms / 1 SQL 内以 `AccessError` 拒绝 | 否，未返回 Contract | 测试 finally 恢复能力 |
| 新增全局 Payment Request 拒绝规则 | 记录请求以 Odoo `AccessError` 拒绝 | 否，未返回记录契约 | 删除规则后语义摘要恢复原值 |
| 添加原生 tree View 继承并修改字段标签 | source token 改变；cache reason 为 `asset_not_found`；新标签进入 Contract | 否，未命中旧 source 或 assembled 缓存 | 删除继承后标签消失，语义恢复原值 |

企业字段策略发布也独立验证：source token 改变、旧条目不可达并重建，耗时 1,427.3 ms / 451 SQL；
该策略不改变列表最终语义。失效安全成立，但当前模型级 token 的破坏范围仍大于最终语义影响。

因此，TTL 不是撤权或 View 修改的安全边界；当前验证证明运行时 group signature、当前 Odoo ACL、
Record Rule 与 View source token 能立即阻断旧结果。该结论只覆盖当前实现和本次样本，未来共享
结构资产仍必须重新验证。

### 11.4 S9：结构拆分已完成，端到端收益尚未成立

S7 已把三个顶层入口收口为 N0/C1/R1/R2/R3/V1 边界，当前 owner 守卫覆盖：

- 顶层函数 359；
- Contract section writer 82；
- path mixed 11；
- Contract-passing unresolved 3；
- node/ownership 精准回归 303 tests OK。

但 S9 的受控影子仍调用完整运行时生产器，再与载体合并。三角色的完整契约路径均逐路径一致：

| 角色 | 当前运行时生产总 / SQL | 载体读回 | 载体后仍重复生产的 carried section |
| --- | ---: | ---: | ---: |
| owner | 1,488.2 ms / 1,042 | 0.9 ms | 6/6 |
| 项目经理 | 2,084.3 ms / 1,285 | 0.6 ms | 6/6 |
| 项目普通成员 | 1,273.8 ms / 987 | 0.4 ms | 6/6 |

载体体量为 57,241～59,105 bytes，内存 JSON 读回只需约 0.9 ms；但当前完整运行时路径仍重复生产
`pageInfo/layoutContract/nativeActionContract/runtimeContract/fieldOwnership/pageComposition`
六个 carried section。影子合并后的语义虽完全相等，却没有减少实际计算，不能报告为已实现
端到端收益。

S9 因此给出明确裁决：

1. 不批准把当前三个角色最终扁平 Contract 整体写入数据库。
2. 不批准调整 `runtime_source` 缓存身份或绕过现有“L2 只存源”守卫。
3. 不新增最终契约表；现有 `sc.ui.base.contract.asset` 尚未被证明能够承载独立编译资产。
4. 不宣称达到原始量化目标：非运行时 CPU 下降 60%、端到端 P95 下降 40%、SQL 下降 50% 均未
   被独立运行时装配路径证明。
5. S7 的收益是职责清晰、可验证和可继续做影子原型，不是产品性能收益。

进入下一阶段前，必须先实现一个仅服务单个 record-free 页面的独立影子装配路径：使用载体获得
六个 carried section，仅运行当前 Odoo 身份/ACL/Rule/公司验证以及 R1/R2/R3/V1，随后再与当前
完整生产逐路径对账并配对计时。该原型不能切换正式交付路径；只有语义零差异且达到 04 文档的
量化门槛后，才允许申请持久化实现。
