# P0-01：Contract V2 当前生产链路与性能审计

状态：完成；源码审计、真实运行态性能和 S7 ownership 边界已闭合。
最终研究基线：`4a0b47accc72197921bb2abb37b7d3cb492c27d9`。
最初只读快照基线：`f9c975a902e39a948e7d0728b0a9d05975cdf7f2`。

## 1. 结论

当前一次 Contract V2 请求不是单一“取缓存”或“生成页面”，而是两条明显不同的路径：

- record-free 请求可以命中进程内最终契约，跳过大部分结构生产，但仍执行缓存身份计算、
  节点能力验证、运行时事实刷新、最终校验、深拷贝、重复完整性哈希和交付封签。
- 带 `record_id` 的请求可以命中持久源投影，但不能复用最终契约；它仍在每个请求上执行
  记录覆盖、V2 组装、权限与策略、动作、modifier/status、裁剪和封签。

数据库目前保存的是原生源投影，不是 Contract V2。当前实现已经具备“持久复用原生源投影”的
能力，但没有“产品发布预编译最终结构，重启后直接交付”的能力。

## 2. 核心入口与边界

| 边界 | 源码 | 实际职责 |
| --- | --- | --- |
| 请求入口 | `addons/smart_core/handlers/ui_contract_v2.py:893` | 身份、协商、Scene/记录、缓存、组装、后处理、验证、裁剪、封签和返回 |
| 原生页面装配 | `addons/smart_core/app_config_engine/services/assemblers/page_assembler.py:544` | 从模型、Action/View、字段、搜索和配置投影出 `ui_data` |
| V2 组装 | `addons/smart_core/core/unified_page_contract_v2_assembler.py:1828` | 将源投影转成页面、布局、数据、动作、状态等 Contract V2 结构 |
| 进程缓存 | `addons/smart_core/utils/load_contract_response_cache.py:95` | 保存源投影及 record-free `_assembled_v2` |
| 持久仓库 | `addons/smart_core/core/ui_base_contract_asset_repository.py:265` | 读取/写入 `ui_base`、`runtime_source` 资产 |
| 资产模型 | `addons/smart_core/models/ui_base_contract_asset.py:10` | 通用 JSON 资产载体、版本、作用域和状态 |
| 生命周期 | `addons/smart_core/core/contract_lifecycle.py:186` | source/contract 摘要、seal、ETag、快照标识和完整性校验 |

## 3. 实际执行阶段

下表对应用户要求的 11 个阶段。耗时列表示该阶段是否已有结构化观测；不是本次已测数值。

| 阶段 | 实际位置与输入 | 输出 | 重复性、缓存边界与计算属性 | 现有耗时证据 |
| --- | --- | --- | --- | --- |
| 1. 请求身份解析 | `ui_contract_v2.py:900-1164`；请求 params、headers、用户、组、公司、语言、上下文 | client/profile、view type、projection env、cache key、source token | 每请求实时；cache key 含 `uid + groups + company + lang/tz + params` | `authority_and_cache_lookup` |
| 2. 原生 Action/View 读取 | `page_assembler.py:544-833`；Odoo 模型元数据、动作、有效 View 链、搜索 View | `ui_data.views/fields/search/view_ids_by_type` | 源命中时跳过；持久恢复可以跨进程跳过；动作/View 解析可在发布期预编译，但有效事实和依赖必须绑定 | `source_native_dispatch`，仅 miss |
| 3. 页面结构投影 | `page_assembler.py` 主装配；V2 `_assemble_ui_contract` / `_assemble_native_form_projection` | 原生容器、表单结构、列表/表单字段布局 | 对稳定结构与有效 View 可预编译；静态 modifier 可保留为声明，求值结果不能冒充结构 | `v2_source_assembly` |
| 4. 字段与关系处理 | PageAssembler relation 投影；`ui_contract_v2.py:1839` | 字段描述、关系入口、子视图/搜索对话框、发生位置身份 | 模型和 View 的稳定关系声明可预编译；记录可读性、可打开性、目标记录和动态 selection/currency 必须实时 | `source_form_composition`、`relation_*`、`post_relation_action_projection` |
| 5. 企业配置投影 | View orchestration、字段策略、业务契约；handler 多处注入 | 企业布局覆盖、字段策略、业务配置和 Scene 绑定 | 可按发布配置版本预编译；当前配置 token 是逐请求输入，编译结果不能忽略当前配置版本 | 分散于 source/route/post 阶段 |
| 6. 权限与业务策略 | PageAssembler ACL/record rule、action entitlement、字段策略；`ui_contract_v2.py:1693-1810` | 权限声明、可见/只读、拒绝原因、策略约束 | 模型 ACL 和组级结构可按授权版本符号化或分组编译；记录级规则、用户撤权和业务事实必须实时裁决 | `route_action_entitlements`、`post_field_source_policies`、`post_business_config`、`post_modifier_status` |
| 7. 业务动作投影 | V2 action merge/bind；`ui_contract_v2.py:1777-1810` | ActionContract、动作目标、输入、权限子句和当前可用状态 | 动作定义/目标/输入契约可发布时编译；当前授权、空值、记录状态和 guidance 必须实时 | `v2_action_merge`、`v2_action_binding`、`post_runtime_actions` |
| 8. Modifier 和状态处理 | handler 依赖注入、布局/动作 modifier 求值 | 容器可见性、字段 readonly/required、动作可用性 | 表达式可以预编译；对记录、上下文和动态字段的求值必须按请求执行 | `post_modifier_dependencies`、`post_modifier_status` |
| 9. Contract V2 组装 | `unified_page_contract_v2_assembler.py:1828-1938` | `pageInfo/layoutContract/dataContract/actionContract/statusContract/searchContract/runtimeContract` | 稳定结构可预编译；当前合同仍将多种动态结论混入最终结构，直接整体持久化会扩大失效范围 | `v2_source_assembly`、`v2_action_merge`、`v2_action_binding` |
| 10. 完整性计算 | 组装期 seal 与 `seal_runtime_contract`；`contract_lifecycle.py:186-310` | `sourceSha256`、`contractSha256`、ETag、snapshotId | 至少一次运行时封签；交付遥测再次重算校验。组装期对随后会被修改的中间契约所做的完整哈希不能成为最终身份 | `v2_seal`、`post_runtime_seal` |
| 11. 裁剪与交付 | `unified_page_contract_v2_client.py:65-165`；handler `1889-1991` | client/profile 裁剪、交付要求校验、最终 seal、ETag/304 | 裁剪是 client/profile 相关的独立交付变换；记录-free 命中不再重新 trim，但仍复制、封签和验证 | `post_trim`、`post_delivery_validation`、`post_runtime_seal` |

## 4. 两条命中路径

### 4.1 同进程 record-free 最终契约命中

入口依次执行：

1. 当前用户、组、公司、上下文、请求参数重新生成 `cache_key`；
2. 从当前权威表计算 `source_token`；
3. 命中门控要求 cache version、client type、delivery profile、limit 参数和源类型一致；
4. 对缓存中的最终契约进行节点和 component capability 验证；
5. 只复制最终契约图，`ui_data/source_contract` 以只读借用方式使用；
6. 跳过完整组装、策略、动作、modifier 和 trim；
7. 运行时 seal 刷新收藏等 action-scoped 事实，完成交付要求校验；
8. 重新计算最终合同摘要、ETag，并在条件匹配时返回 304；
9. 遥测再次验证摘要。

因此“命中后不生产整份页面结构”成立；“命中后只做身份和最终输出”尚不准确。当前仍存在节点验证、
全图复制和至少两次最终合同图遍历。

### 4.2 记录请求

记录请求即使命中 `runtime_source`，也必须：

1. 复制或独占持久 JSON 解析后的源图；
2. 执行 `apply_runtime_record_overlay`；
3. 重新执行路由注入、关系动作、V2 组装、企业配置、权限、动作和状态；
4. trim、交付校验、seal、ETag。

这是当前边界中最重要的性能事实：数据库只消除了原生 Action/View 投影，没有消除最终页面生产。

## 5. 重复计算与主要成本点

按源码可确认：

1. `assemble_unified_page_contract_v2` 在最终后处理之前先 seal 一次。之后动作、权限和 modifier 继续修改
   契约，最终 runtime seal 必须重新计算 `contractSha256`。
2. `emit_delivery_observation` 为报告真实完整性还会再次执行 `verify_unified_page_contract_integrity`，
   再次遍历最终契约计算摘要。当前 miss 路径对最终形态至少进行两次完整契约哈希；同进程命中路径
   也至少为最终 runtime seal 和遥测验证各遍历一次。
3. 最终契约命中复制整份结果图，因为它会被 seal/交付过程修改。复制成本随最终契约大小增长。
4. trim 对完整契约做隔离复制；record-free 命中虽跳过 trim，仍没有跳过运行时封签前的隔离复制。
5. `searchContract` 的 saved filters 属于用户动态事实，不进入稳定 source token，命中后仍在
   `seal_runtime_contract` 内刷新。
6. `source_token` 本身不是单个数据库版本号，而是多模型查询、部分全集定义摘要和首次进程内容扫描组成的
   实时身份计算；缓存结构越稳定，这部分固定成本占比越值得单独测量。

这些成本意味着数据库持久化不自动等于更快：反序列化、复制和 token 计算可能取代原来的投影计算。

## 6. 当前持久化资产实况

2026-12-31 对 `sc-local-dev/sc_dev_demo` 的只读聚合结果：

| 指标 | 值 |
| --- | ---: |
| `runtime_source` active | 236 |
| `runtime_source` archived | 165 |
| `ui_base` | 0 |
| 全部 `source_type=runtime_intent` | 401 |
| 不同 Scene cache key | 236 active / 162 archived |
| 不同用户作用域 | 4 |
| 平均 payload 字符数 | 633,270.9 |
| 最大 payload 字符数 | 2,589,945 |
| 最近生成时间 | 2026-12-30 06:26:29 |

该结果只描述这个开发库，不证明当前 HEAD 的正确性或性能。它足以证明两点：

- 当前实际使用方式是请求触发的持久源缓存，不是产品发布预编译。
- 每项源投影体量很大，直接整体 JSON 存的序列化、复制和版本膨胀必须纳入后续成本模型。

## 7. 当前架构约束

`docs/architecture/contract_runtime_cache_layers_v1.md` 将 L2 限定为“只存源”，并声明 record-free
最终契约只进入 L1。`scripts/verify/unified_page_contract_v2_assembler_guard.py` 静态禁止持久资产
仓库出现 `_assembled_v2` 或 `contract_v2`。

这不是无意遗漏，而是现行已固化的安全边界。本专题可以重新评估它，但在新方案通过语义、
撤销、并发发布和回滚证据前，不能绕过或静默删除该门禁。

## 8. 首轮性能证据缺口及后续解除

已运行的探针在读取测试用户时因数据库缺少
`res_users.sc_tenant_owner_company_authority` 列而失败，尚未发出任何契约请求。结论登记：

```text
P0-04 首轮: not_run + environment_defect
```

该失败当时不能提供可冒充本 HEAD 的 P50、P95、SQL 数量或阶段占比。后续已在与
`4a0b47accc72197921bb2abb37b7d3cb492c27d9` 绑定的 worktree 专属受管隔离库完成真实采样，
不再使用该历史环境缺陷作为当前结论。

## 9. 当前生产链最终结论

最终 attempt `1798785315381040229` 对五个 record-free 页面和一个付款记录详情页面完成非零
验证。完整契约生产成本图已由六段真实证据闭合：

1. 冷源包含原生 Action/View/字段/ACL/Rule 读取、源投影与 Contract 组装；
2. 清除进程缓存后，数据库只恢复 `runtime_source`，仍重新执行 Contract 组装；
3. 同进程最终契约热命中显著降低耗时和 SQL，但只限精确 identity/source token；
4. 新 Odoo 进程再次验证只恢复源，不恢复最终扁平契约；
5. 企业配置修改、撤权、记录规则和原生 View 修改均需在运行时重新形成身份或直接拒绝；
6. 记录请求即使命中源，仍逐请求叠加记录事实，不能进入 record-free 最终契约持久化。

最终项目台账完整冷源为 2.1 s / 1,598 SQL，热命中为 P50 56.7 ms / P95 61.6 ms / 30 SQL；
付款记录详情热路径仍为 P50 2.07 s / 467 SQL。该结果证明重复计算主要位于最终组装、企业策略、
权限/动作/状态和数据/搜索投影，而不是单次原生 View 读取。

证据和逐阶段裁决见
[05-p0-04-current-main-contract-probe.md](05-p0-04-current-main-contract-probe.md) 第 11 节。
