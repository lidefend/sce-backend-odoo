# 契约分节生产者归属设计 v1

日期：2027-01-01
基线：`4a0b47accc72197921bb2abb37b7d3cb492c27d9`
状态：架构研究设计，不是产品实施授权。

## 1. 定位

Contract V2 是 Odoo 原生事实及其统一承载格式的交付结构，不是第二套业务处理引擎。
分节生产者只负责读取、整理、校验和组合载体；身份、权限、公司、记录、动作可用性、
企业配置和原生 View modifier 的事实权威仍属于 Odoo 或既有产品事实所有者。

本设计解决的是当前生产器的函数职责问题：

- 当前 `_assemble_ui_contract` 和 `_assemble_unified_page_contract_v2` 是跨 section 单体；
- 多个函数通过局部 alias 同时修改多个 section；
- 顶层入口无法只调用运行时 section，导致载体 section 被重复计算；
- `seal_runtime_contract` 混合验证、封存、动作投影和保存搜索刷新。

## 2. 路径级归属

边界以 `section.path` 为单位，不以函数名或 Top-level section 粗分。

| 边界 | 允许写入 | 读取约束 | 禁止 |
| --- | --- | --- | --- |
| O1 组合编排 | 无 section 写入 | 可读取各分节结果 | 不直接写任何业务 section |
| C1 已承载 core | `pageInfo`、`layoutContract`、`nativeActionContract`、`runtimeContract`、`fieldOwnership`、`pageComposition` | Odoo Action/View、模型元数据、载体身份 | 不写 status/action/data/search/scene |
| R1 运行时状态 | `statusContract.globalStatus/widgetStatus/containerStatus/selectorStatus` | 当前 Odoo ACL、Rule、View modifier、用户组、公司 | 不写 `statusContract.buttonStatus` |
| R2 运行时动作 | `actionContract`、`statusContract.buttonStatus` | 当前用户、公司、记录、原生动作、授权 | 不写其他 status 子路径 |
| R3 运行时数据/搜索/交付上下文 | `dataContract`、`searchContract`、`sceneEnvelope` | 当前模型、Record Rule、公司、用户偏好、路由 | 不写 layout/status/action 的语义字段 |
| V1 最终校验与封存 | 仅生命周期 `meta`、摘要、ETag/seal 元数据 | 只读全部业务 section、源摘要和校验结果 | 不修改任何业务 section |
| EXT widget extension | 无直接 Contract 写入 | 接收只读的原生 widget request | 不接收可写 Contract；只返回按 occurrence 索引的数据 |

`statusContract.buttonStatus` 属于 R2，因为它是动作规则和动作可用性的同一原子关系。
把 action 与 buttonStatus 分给两个 producer 会产生半更新状态。

## 3. O1 组合编排

O1 是唯一完整交付入口，但不承担 section 生产。O1 必须按显式结果组合：

1. 读取并校验 C1 carried core；
2. 调用 R1 生成基础状态；
3. 调用 R2 生成动作及 buttonStatus；
4. 如 R1 需要动作结果，只读取 R2 的 typed result，不能反写 `actionContract`；
5. 调用 R3 生成 data/search/scene；
6. 调用 V1 校验最终组合、计算摘要并封存；
7. 以不可变结果交付。

O1 禁止：

- 直接修改任一业务 section；
- 为绕过调用顺序自行补字段、改状态或重算动作；
- 捕获分节失败后继续组合；
- 把运行时代码或记录值写回 C1 载体。

三个当前顶层入口在实现阶段应按 O1 重构：

- `_assemble_ui_contract`
- `_assemble_unified_page_contract_v2`
- `assemble_unified_page_contract_v2`

## 4. 四个 path mixed 的拆分

### 4.1 `normalize_post_projected_container_tree`

拆为：

- `normalize_projected_layout_tree`（C1）：只规范 container、columns、owner、alias；
- `reconcile_status_with_projected_layout`（R1）：读取 C1 结果，只写非 button status。

顺序固定为 C1 → R1。R1 不修改 layout。

### 4.2 `project_v2_source_policies`

拆为：

- `project_layout_source_policy`（C1）：写 layout/listProfile 及其声明身份；
- `project_action_source_policy`（R2）：写 deletePolicy、surfacePolicies、动作对齐结果；
- `project_status_source_policy`（R1）：只依据投影身份写非 button status。

三段分别返回结果给 O1，不允许后一段修改前一段 section。

### 4.3 `_ensure_native_surface_policies`

拆为：

- `project_collection_layout_policy`（C1）：写 listProfile preference/column 策略；
- `project_collection_action_policy`（R2）：写 surface/batch/selection/import 策略及 buttonStatus。

### 4.4 `hydrate_final_action_modifier_status`

拆为：

- `evaluate_final_action_modifier_state`：纯计算，读取 action、status 和 record 事实，返回动作
  modifier verdict 与 buttonStatus 更新集；
- `apply_runtime_action_state`（R2）：只写 actionContract 和 buttonStatus；
- 如 verdict 影响非 button status，必须返回显式 R1 输入，由 R1 producer 写入。

不能继续通过完整 `status_contract` alias 修改 breadth。

## 5. Widget payload extension contract

`_project_native_view_widget_payloads` 是当前唯一确认的 extension 写入入口。
extension hook 不得接收可写 Contract。

输入：

- model、viewType、recordId；
- 按 occurrenceKey 索引的只读 native widget 声明；
- payloadSchema、options、semanticType、sourceAuthority。

输出：

```text
{
  widgets: {
    <occurrenceKey>: {
      payloadSchema,
      payload,
      sourceAuthority
    }
  }
}
```

应用阶段必须拆分：

1. C1 `apply_widget_payload_to_layout`：只写 `layoutContract/containerTree/widgets` 中已存在的
   occurrence；
2. R1 `apply_widget_payload_availability`：只写相应非 button status。

extension 不能：

- 创建新 occurrence；
- 修改 fieldCode、widgetId、ownerContainerId；
- 修改 action/record/ACL；
- 返回未注册 occurrence 或错误 schema；
- 在 hook 内部写 Contract。

## 6. V1 与 `seal_runtime_contract`

当前 `seal_runtime_contract` 混合：

- 打印动作投影；
- 保存搜索刷新；
- 打印/动作列表更新；
- 交付要求验证；
- 最终 seal、摘要与 ETag。

目标拆分：

- 动作相关运行态先进入 R2；
- saved search 等用户态先进入 R3；
- 任何 status 更新先进入 R1/R2；
- V1 只执行 `validate_contract_v2_delivery_requirements`、摘要一致性检查、seal 元数据写入；
- V1 失败必须停止交付，不返回部分更新。

V1 可以写生命周期 `meta`，但不得写任何业务 section。

## 7. Ownership 正反测试

研究探针已经对七个归属模型运行合成测试，全部正例通过、越界反例失败：

| 边界 | 正例 | 越界反例 |
| --- | --- | --- |
| O1 | 只调用 C1/R1/R2/R3/V1 | 直接写 layout |
| C1 | 只写 layout/nativeAction | 写 widgetStatus |
| R1 | 写 widgetStatus/globalStatus | 写 buttonStatus |
| R2 | 写 action + buttonStatus | 写 widgetStatus |
| R3 | 写 data/search/scene | 写 action |
| V1 | 只读业务 section，可写 meta | 写 layout |
| EXT | 只返回 widgets 数据 | 接收 Contract 并写 layout |

实现阶段必须把合成规则升级为对真实分节函数和调用链的静态/动态检查：

1. 每个 producer 的传递写入集合不得超出归属；
2. O1 不得直接对业务 section 下标赋值或调用可变方法；
3. extension hook 参数、返回值必须通过只读输入和输出 schema 校验；
4. V1 的副作用白名单只包含生命周期 meta/seal；
5. 负例必须真实失败，不允许通过白名单、忽略调用或静态正则漏报绕过。

## 8. 实施前置门槛

本设计不授权修改正式生产者。进入实现前至少满足：

1. 四个 mixed 函数的拆分 API 与 typed result 通过设计评审；
2. O1 顺序和失败停机行为有状态图；
3. widget extension schema 有正例、缺字段、错 schema、未知 occurrence 和越权写入反例；
4. V1 从 seal 中抽离所有动作/搜索/状态副作用；
5. 新分节路径重新生成完整 Contract，与当前完整生产逐路径一致；
6. 当前 Odoo ACL、Record Rule、公司和记录权威在运行路径不变；
7. 仅在以上条件通过后，才申请产品实现和性能测量。

## 9. Typed result 契约

分节 producer 之间不共享可变 Contract，而是返回明确结果：

| 结果 | 所有者 | 内容 | 写入约束 |
| --- | --- | --- | --- |
| `NativeRuntimeFacts` N0 | Odoo 当前环境 | user、company、allowed companies、group signature、原生 authority versions、ACL、Rule domain、record facts | 只读，不属于 Contract section |
| `CarriedCoreResult` C1 | C1 | carried sections、authority identity、完整性门结果 | 只可产 C1 路径 |
| `RuntimeStatusResult` R1 | R1 | `globalStatus/widgetStatus/containerStatus/selectorStatus` patch | 不含 buttonStatus |
| `RuntimeActionResult` R2 | R2 | actionContract 与 buttonStatus 更新集 | 不写其他 status |
| `RuntimeDataSearchResult` R3 | R3 | dataContract、searchContract、sceneEnvelope | 不写 layout/status/action |
| `RuntimeStatusFinalResult` R1 | R1 | 读取 action/data 结果后的非 button reconcile patch | 不得回写 action/data |
| `SealedContractResult` V1 | V1 | 校验结果、摘要、ETag、seal meta | 不改业务 section |
| `WidgetPayloadExtensionResult` EXT | extension | occurrenceKey → schema/payload/sourceAuthority | 不接收可写 Contract |

任一结果必须带：

- 输入 authority version/identity；
- 成功状态与错误；
- 生成的 section/path；
- 对前置 typed result 的引用，而非可变对象引用。

## 10. O1 依赖图和停机模型

设计级顺序：

```text
N0 native runtime facts
  -> C1 carried core
  -> R1_BASE non-button status
  -> R2 action + buttonStatus
  -> R3 data/search/scene
  -> R1_FINAL non-button status reconcile
  -> V1 validate + seal
```

依赖：

| 阶段 | 必要前置 |
| --- | --- |
| N0 | 无 |
| C1 | N0 |
| R1_BASE | C1 |
| R2 | C1、R1_BASE |
| R3 | C1、R2 |
| R1_FINAL | R1_BASE、R2、R3 |
| V1 | C1、R1_FINAL、R2、R3 |

失败规则：

- 前置缺失：停止；
- 阶段异常：停止，后续阶段不得执行；
- 写入越界：停止；
- V1 失败：停止，不返回部分结果；
- extension occurrence/schema 非法：停止 C1/R1 应用；
- 只有全部成功才生成 sealed Contract。

研究探针中的合成状态机已验证：

- 正确顺序完成并 sealed；
- R2 提前执行被 prerequisite 拒绝；
- R2 阶段失败后不执行 R3/R1_FINAL/V1；
- R1_BASE ownership violation 直接停止；
- V1 提前执行被拒绝；
- extension 只接受已声明 occurrence/schema。

## 11. 当前函数依赖映射

已验证的清晰 producer 锚点：

| 边界 | 当前函数 |
| --- | --- |
| C1 | `normalize_component_registry_entries`、`normalize_layout_hints_entries`、`set_v2_container_tree`、`_bind_native_occurrence_identities`、`_complete_native_list_primary_field`、`_finalize_layout_dsl`、`_inject_collaboration_runtime_contract`、`_page_composition_contract` |
| R1 | `apply_form_record_save_authority`、`set_v2_widget_status`、`hydrate_final_layout_modifier_status` |
| R2 | `project_v2_collaboration_policies`、`_append_actions`、`_append_collection_create_entry_action`、`_append_standard_form_save_action`、`_enforce_single_effective_primary_action`、`_merge_action_rules_by_backend_identity`、`align_collection_import_with_effective_create`、`project_print_actions`、`reconcile_form_persistence_action` |
| R3 | `_align_search_contract_order` |

需要拆分的历史 mixed collector：

- `normalize_post_projected_container_tree`
- `project_v2_source_policies`
- `_ensure_native_surface_policies`
- `hydrate_final_action_modifier_status`

需要改为 O1 的入口：

- `_assemble_ui_contract`
- `_assemble_unified_page_contract_v2`
- `assemble_unified_page_contract_v2`

需要从 V1 抽出的副作用：

- 打印动作投影 → R2；
- saved search 刷新 → R3；
- 其他 action/status 更新 → R2/R1；
- 最终要求和摘要校验 → V1。

需要隔离的 extension：

- `_project_native_view_widget_payloads`：hook 只返回 `WidgetPayloadExtensionResult`；
- C1/R1 应用函数按 occurrence 写入各自路径。

该映射是实现任务拆分的输入。任何实现任务都必须从这些已证明的锚点开始，不能重新把 mixed collector
直接接到 O1。

## 12. 分阶段实施任务计划

以下是候选实施计划，不是实施授权。S0～S8 不新增数据库表、不改变缓存身份、不改变正式授权；
只有 S8 通过完整语义和原生权限证明后，才允许切换 O1。

### S0：建立真实函数 ownership guard

目标：

- 将当前研究探针的 AST/path 分析升级为 P0 测试守卫。
- 在重构前记录现有 mixed/clear 基线，后续只能收敛，不能新增越界。

候选目标：

- `addons/smart_core/tests/test_contract_section_producer_boundaries.py`
- `addons/smart_core/tests/test_ui_contract_v2_boundaries.py`

复用：

- 现有 V2 assembler/projection/status 测试夹具和真实当前 Contract 样本。
- 本文第 7 节 ownership 正反矩阵。

非零验收：

- 对真实生产者解析传递写入路径。
- 七类归属正反例全部非零通过。
- 当前 4 个 path mixed 和 3 个 O1 入口被明确登记；新增未登记越界立即失败。
- 不通过硬编码函数名单掩盖新写入；新增函数必须递归解析或 fail-closed。

### S1：提取最小纯 C1/R1 锚点

目标：

- 先提取无业务语义变化的纯规范化函数，形成内部 typed result。
- 原函数保留为包装器，只委托新 producer，不保留两套实现。

候选目标：

- `addons/smart_core/handlers/ui_contract_v2_projection.py`
- `addons/smart_core/core/unified_page_contract_v2_assembler.py`

复用函数：

- C1：`normalize_component_registry_entries`、`normalize_layout_hints_entries`、
  `set_v2_container_tree`、`_finalize_layout_dsl`、`_page_composition_contract`。
- R1：`set_v2_widget_status`、`hydrate_final_layout_modifier_status`。

非零验收：

- 新旧入口对同一输入产生相同 section/path。
- C1 输出不得含 status/action/data/search 写入。
- R1 输出不得含 buttonStatus。
- 写入权限、路径身份和输入 authority version 保留在结果中。

### S2：提取 R2 动作与 buttonStatus

目标：

- 将 action 与 buttonStatus 作为同一 R2 原子结果。

候选目标：

- `addons/smart_core/core/unified_page_contract_v2_assembler.py`
- `addons/smart_core/handlers/ui_contract_v2_projection.py`
- `addons/smart_core/core/unified_page_contract_v2_runtime_actions.py`

复用函数：

- `_append_actions`、各 `_append_*_action`、`_merge_action_rules_by_backend_identity`、
  `_enforce_single_effective_primary_action`、`project_print_actions`、
  `reconcile_form_persistence_action`、`project_runtime_business_actions`。

非零验收：

- R2 只写 actionContract 和 buttonStatus。
- 读取非 button status 不产生反向写入。
- 动作授权、reasonCode、modifier、按钮状态与旧最终契约逐路径一致。
- 原 Action 权限执行保持不变，不能以契约重构绕过执行门禁。

### S3：拆分四个 path mixed collector

目标：

按第 4 节拆出 C1/R1/R2 显式函数和 typed result。

候选目标：

- `addons/smart_core/handlers/ui_contract_v2_projection.py`
- `addons/smart_core/core/unified_page_contract_v2_assembler.py`

非零验收：

- 每个旧 mixed 函数拆后传递写入只落入一个归属。
- C1/R1/R2 组合结果与旧函数逐路径一致。
- 任一段失败停止组合，不能部分更新。
- 四个旧函数不能继续保留为新 O1 的直接调用点。

### S4：提取 R3 data/search/scene

目标：

- 从 `_assemble_ui_contract` 中剥离 dataSource、search order/defaults、sceneEnvelope 的生产。

候选目标：

- `addons/smart_core/core/unified_page_contract_v2_assembler.py`
- `addons/smart_core/handlers/ui_contract_v2_authority.py`

复用：

- `_ui_contract_data_source`、`_record_data_fields`、`_ui_search_contract`、
  `_align_search_contract_order`、现有 scene delivery envelope。

非零验收：

- R3 只写 data/search/scene。
- 当前用户搜索偏好、公司和 Record Rule 仍来自运行时 Odoo/既有权威。
- 记录请求与 record-free 请求分开；record-free 结果不能外推到记录详情。

### S5：从 `seal_runtime_contract` 提取 V1

目标：

- 把运行时动作、打印、saved search 和状态副作用移回 R2/R1/R3。
- V1 只保留交付要求校验、摘要/ETag 和 lifecycle meta。

候选目标：

- `addons/smart_core/handlers/ui_contract_v2_authority.py`
- `addons/smart_core/core/unified_page_contract_v2_assembler.py`

非零验收：

- V1 对业务 section 写入集合为空。
- 校验失败不返回 sealed Contract。
- 摘要覆盖最终组合 contract，但不把用户/record 临时值写入可共享资产。
- 现有 ETag/304、seal integrity 和 provenance 测试保持通过。

### S6：定义并接入 widget extension contract

目标：

- hook 只返回按 occurrence 索引的数据。
- 核心显式应用 C1 layout payload 和 R1 availability。

候选目标：

- `addons/smart_core/core/unified_page_contract_v2_assembler.py`
- 现有 extension hook 消费入口及相关 P0 测试。

非零验收：

- 未知 occurrence、缺 payloadSchema、错误 sourceAuthority、重复 occurrence 均拒绝。
- hook 不接收 Contract 对象，不修改 section。
- 合法结果与旧 payload 投影逐路径一致。
- C1/R1 失败不产生部分 payload/status。

### S7：把最终入口改为 O1

目标：

- `_assemble_ui_contract`、`_assemble_unified_page_contract_v2`、
  `assemble_unified_page_contract_v2` 改为组合编排，不直接写 section。

非零验收：

- O1 调用顺序符合 N0 → C1 → R1_BASE → R2 → R3 → R1_FINAL → V1。
- O1 对业务 section 直接写入为零。
- 阶段失败停止，不返回部分或降级 Contract。
- 当前完整 Contract 与重构前逐路径一致。

### S8：移除重复生产并完成兼容验收

目标：

- 删除旧完整路径对已由 C1 提供的 section 的二次生产。
- 不以 feature flag 长期保留两套 producer。

非零验收：

- 六类页面：项目台账、合同办理、结算办理、付款申请、审批页面和付款记录详情。
- 三角色、A/B 公司、记录/非记录请求语义摘要差异为 0。
- Odoo 原生 View/字段/ACL/Rule 对账保持 0 差异。
- 撤销权限、View 修改、公司切换、记录规则变化立即影响运行时结果。
- 原生安全验证在正确和拒绝路径均实际执行。

### S9：性能与持久化收益测量

目标：

- 在分节 producer 真正独立后，重新比较：
  - 完整重新读取原生事实并组装；
  - 读取预编译载体 + 当前 Odoo 运行时授权/Rule/公司/记录 + 分节运行时生产。

非零验收：

- 所有语义路径和运行时授权对账通过。
- 分别报告原生切片、载体读回、R1/R2/R3、V1 的 CPU/墙钟和 SQL。
- 完整最终 Contract 语义差异为 0。
- 未达到原始性能目标时，不进入持久化实现；目标沿用 04 文档：
  非运行时 CPU 至少下降 60%、端到端 P95 至少下降 40%、SQL 至少下降 50%，热路径 P95
  回退不超过 10%。

## 13. No-go 条件

任一条件成立则停止后续阶段：

- producer 需要重新计算 Odoo 已经给出的 ACL、Rule、View 或模型字段事实；
- mixed collector 无法拆成 path owner；
- hook 要求可写 Contract 才能工作；
- V1 仍承担动作/搜索/状态生产；
- section-split 只能通过调用完整生产器再丢弃部分结果实现；
- 完整语义或原生权限对照出现任何差异；
- 需要通过 TTL、忽略失败、降级快照或跳过安全验证来获得性能收益。

## 14. S0～S9 设计审查修正

审查发现以下问题，必须在实施时遵守：

1. 当前“4 个 path mixed、3 个 O1、1 个 V1”来自项目经理一次动态请求触达的 142 个顶层函数，
   不是所有 tracked producer 文件的全量基线。S0 必须扫描全部顶层函数及同模块调用闭包；未在
   项目样本触达的函数不能被推定安全，必须登记为 reachable 或 not-observed。
2. S1 的旧函数只能作为单行 delegate 包装；不能在新 producer 与旧函数中保留两套逻辑。
3. 四个 mixed collector 拆分后应删除旧 mixed 实现，不能让 O1 继续调用旧函数。
4. S7 不允许长期保留 feature flag 同时运行旧完整路径和新 O1 路径。开发期只保留当前权威路径；
   影子验证放在测试或研究探针中。
5. S4 需要继续区分 record-free 与 record-bound；R3 不得把临时记录值当作可预编译事实。
6. S6 的 extension hook 不能通过返回对象/可变嵌套 dict 间接拿到 Contract；输入 request 必须
   深拷贝或不可变快照。
7. S5 的 V1 只允许生命周期 meta 写入；摘要计算和 seal 不应改变业务 section。

## 15. S0 授权就绪包

S0 是当前最小、可独立提交且不改变产品行为的首任务。

### 15.1 文件边界

只允许：

- 新增纯 Python 测试：
  `addons/smart_core/tests/test_contract_section_producer_boundaries.py`
- 在现有目标 recipe 增加一行执行该测试：
  `make/contract.mk` 的 `verify.node_component_validation.unit`

禁止：

- 修改 Contract producer、status、authority、projection 或 runtime-action 产品源码；
- 修改 Contract schema、缓存身份、数据库模型或正式入口；
- 新建 Make 平台目标、运行环境、表或持久化结构。

该测试为纯 Python AST/source guard，不依赖 Odoo 数据库，不需要新增 Odoo tag 或 coverage registry
组；如果实现阶段改为 Odoo 测试，则必须停止并按 PIT-012 登记现有或新 group，不能沿用本纯 Python
结论绕过。

### 15.2 精确验证入口

- 本地精准：

```text
make verify.node_component_validation.unit
```

该目标已运行：

- `test_node_component_validation.py`
- `test_ui_contract_v2_boundaries.py`
- `test_load_contract_response_cache.py`

新增 guard 测试加入同一 recipe，复用现有受管目标。

- PR 集成：精确 HEAD 的现有 required CI。
- Scheduled release：不适用，研究工具不改变 release 资格。

### 15.3 必须非零通过的测试方法

1. `test_clear_boundaries_pass`
   - 合成 C1/R1/R2/R3 单边界函数通过。

2. `test_mixed_section_writes_fail_closed`
   - C1 + R1、R1 + R2 等跨边界写入被拒绝。

3. `test_contract_alias_and_mutable_method_write_is_detected`
   - `contract.get(section) → nested dict → append/update` 能识别写入。

4. `test_unknown_contract_helper_is_unresolved`
   - Contract/section 传给未知 helper 时不得被判无副作用。

5. `test_o1_direct_section_write_is_rejected`
   - O1 直接写 layout/status/action/data 必须失败。

6. `test_v1_business_section_write_is_rejected`
   - V1 写任意业务 section 失败；只读业务 section 并写生命周期 meta 通过。

7. `test_widget_extension_contract_is_read_only`
   - extension 参数含 Contract 或返回越权 occurrence 失败。

8. `test_unregistered_new_writer_fails_closed`
   - 在 repository 静态范围内发现新增顶层 writer 但未登记 owner 时失败。

S0 首次运行还必须输出全量静态基线，包括：

- tracked producer 文件全部顶层函数数量；
- reachable/not-observed 数；
- clear/mixed/unresolved 数；
- 当前已知 4 个 path mixed 和 3 个 O1 是否在可达集合中；
- 全量扫描新发现的 mixed/unresolved 必须登记为 baseline，不能因不在项目样本中而忽略。

### 15.4 回滚与评审边界

回滚：

- 删除新增测试文件；
- 删除 `make/contract.mk` recipe 中的一行；
- 无数据库、运行时、缓存或产品行为需要恢复。

评审边界：

- P0：只审计 P0 Contract producer 函数归属。
- P4：只增加测试工具和既有 Make recipe 接线。
- 不纳入 P1/P2/P3 业务语义；不得用业务函数名白名单绕过通用 AST 分析。
- 审查必须确认 guard 对真实源码文件和合成反例都运行，不是仅检查硬编码字符串。

S0 只有在产品实现授权明确后开始；本设计不自动授予实施权限。

## 16. S0 实施结果

S0 已按授权实现，变更仅为：

- 新增纯 Python 测试：
  `addons/smart_core/tests/test_contract_section_producer_boundaries.py`
- 在现有 `make/contract.mk :: verify.node_component_validation.unit` recipe 中增加一行执行。

没有修改任何产品 producer、schema、缓存身份、数据库或正式授权路径。

精准目标非零结果：

```text
make verify.node_component_validation.unit
```

- 既有 node component validation：41 tests OK。
- 既有 UI Contract V2 boundaries：198 tests OK。
- 既有 Contract response cache：54 tests OK。
- 新增 ownership guard：8 tests OK。
- 合计 301 tests OK。

全量静态 ownership 基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 270 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 128 |
| path mixed | 8 |
| Contract section writer | 48 |
| Contract-passing unresolved | 4 |

全量静态扫描比单页动态追踪多发现：

```text
unified_page_contract_v2_assembler._assemble_native_form_projection
```

它被登记为 path mixed 基线，没有被遗漏。

当前 8 个 path mixed 基线：

- `normalize_final_layout_contract`
- `project_v2_source_policies`
- `_ensure_native_surface_policies`
- `hydrate_final_action_modifier_status`
- `_assemble_native_form_projection`
- `_assemble_ui_contract`
- `_assemble_unified_page_contract_v2`
- `assemble_unified_page_contract_v2`

新增、删除或修改任一 writer/path-mixed/unresolved 集合都会使 guard 失败，必须显式审查并更新
baseline。40 个既有失败日志中的 native form fallback 属于原有测试输出，最终测试终态均为 OK。

独立运行 `make verify.test.coverage.registry` 发现当前分支既有问题：

- P0-04 research probe 的 Odoo tag `p0_04_contract_compilation_probe` 尚未登记 coverage group；
- tracked coverage registry snapshot 尚未刷新。

该问题不属于 S0 新增纯 Python guard，也不在本次 S0 授权文件范围；保留为后续 PR 前置治理项，
未顺便扩大修改。

## 17. S1 C1 垂直切片结果

在用户授权 S1 后，先提取六个纯 C1/R1 锚点：

- C1：
  - `_produce_normalized_component_registry`
  - `_produce_normalized_layout_hints`
  - `_produce_v2_container_tree`
- R1：
  - `_produce_v2_widget_status`
- C1 大锚点：
  - `_produce_final_layout_dsl`
  - `_produce_page_composition_contract`

为避免 projection 与 assembler 循环导入，将 `SectionProducerResult` 放入仅含 TypedDict 的内部
模块 `core/contract_section_result.py`。字段：

```text
owner
paths
patches
```

规则：

- 新 producer 只返回结果，不接收可写 Contract，不修改 Contract；
- 原公开函数保留为唯一应用入口；
- 应用 patch 时保留原 section dict 身份，避免调用方引用语义变化；
- 没有新增第二套业务逻辑，原判断与字段处理保持原位置。

S1 guard 新增测试检查：

- 四个 producer 的直接 Contract 写入为空；
- 返回值包含正确 owner/path；
- 六个公开 wrapper 仍属于原 C1/R1 writer 基线；
- 顶层函数静态基线从 270 增至 276；
- path mixed 和 writer 集合不变；
- Contract-passing unresolved 从 4 降至 3，因为 widget extension 现在被识别为接收
  脱离 Contract 的只读 request，而不再视为把可写 Contract 传给未知 helper。

精准目标结果：

```text
make verify.node_component_validation.unit
```

- node component validation：41 tests OK。
- UI Contract V2 boundaries：198 tests OK。
- Contract response cache：54 tests OK。
- ownership guard：9 tests OK。
- 合计 302 tests OK。

本轮没有切换到 O1，也没有修改正式入口。

`hydrate_final_layout_modifier_status` 的初始提取前置条件，是把
`_enforce_action_authorization_visibility` 所含的 R2 action/buttonStatus 副作用拆成独立结果。
该前置条件已在下一片完成。

### 17.1 S1 第二片：布局可见性与动作授权分离

已把上述前置条件拆成一个显式 R2 producer 和一个只读 R1 producer：

- `_produce_action_authorization_visibility`：读取 action 规则与 status 快照，在独立的
  buttonStatus 行上计算授权可见性，返回 R2 `statusContract/buttonStatus` patch；
- `_produce_final_layout_modifier_status`：读取 layout、status 与原生 modifier 记录值，
  在独立的 containerStatus/widgetStatus 行上计算可见性，返回 R1 patch。

producer 不写入调用方传入的快照。只复制会被写出的 status 行；layout 和动态记录值保持只读，
不为了“隔离”而深拷贝任意运行值。原有 `_enforce_action_authorization_visibility` 与
`hydrate_final_layout_modifier_status` 仍是唯一应用入口：先应用 R1 patch，再执行 R2 patch，
保持原调用顺序和最终 Contract 输出，并保留原 section dict 身份。

当前全量静态 ownership 基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 278 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 136 |
| path mixed | 8 |
| Contract section writer | 49 |
| Contract-passing unresolved | 3 |

新增的 writer 是显式应用 R2 patch 的 `_enforce_action_authorization_visibility`，已纳入基线；
两个 producer 均没有直接 Contract 写入。path mixed 和 unresolved 未增加。

最终精准目标结果仍为 302 tests OK：

- node component validation：41；
- UI Contract V2 boundaries：198；
- Contract response cache：54；
- ownership guard：9。

本轮只完成 S1 内部边界提取，没有切换 O1、没有修改正式 Contract 交付路径，也没有产生可以
归因于预编译或持久化的性能收益证据。

### 17.2 S2：Action modifier 状态评估与 R2 应用

`hydrate_final_action_modifier_status` 已拆成两个明确边界：

- `_evaluate_final_action_modifier_state` 是纯计算入口，读取 action、status 与记录事实的
  脱离行，只返回 R2 typed result；
- `_apply_final_action_modifier_state` 只应用
  `actionContract/actionRuleList` 与 `statusContract/buttonStatus`，不重写无关 status 事实。

evaluator 返回的最小 patch 是：

```text
owner  = R2
paths  = actionContract/actionRuleList, statusContract/buttonStatus
```

应用时不替换既有列表或行对象：计算行同步进原对象，新增行才追加。这样调用方持有的 action、
buttonStatus 行引用仍指向同一对象。此要求由移动端 Contract 回归直接覆盖，不能把“JSON 最终
相等”当作 wrapper 兼容性充分的证明。

同一片修复了 R2 写回宽度：`_enforce_action_authorization_visibility` 现在只写
`statusContract/buttonStatus`，不再通过重写整个 `statusContract` 间接触及 R1 区域。
`hydrate_final_layout_modifier_status` 也只同步 `containerStatus/widgetStatus`，保留原有行
身份。两个公开 hydrate 入口暂时仍是显式 C1/R1/R2 编排 wrapper，其中缺失 status section 的
创建和 R1→R2 调用顺序会继续被静态守卫暴露，不能伪装成单 owner producer。

当前全量静态 ownership 基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 281 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 139 |
| path mixed | 9 |
| Contract section writer | 50 |
| Contract-passing unresolved | 3 |

path mixed 从 8 变为 9，不是新增业务写入，而是 R2 写回收窄后，静态分析首次正确看见
`hydrate_final_layout_modifier_status` 同时编排 R1 可见性和 R2 授权。该入口已明确登记，
不再是原来的错误单 owner 归类。

精准与完整相关回归：

```text
make verify.node_component_validation.unit
python3 addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py
python3 addons/smart_core/tests/test_unified_page_contract_v2_kanban_action_registry.py
```

- node component validation、UI Contract boundaries、response cache、ownership guard：
  41 + 198 + 54 + 9 = 302 tests OK；
- 完整 mobile compact Contract：168 tests OK；
- kanban action registry：28 tests OK。
## 36. S8/S9：运行时对账与收益裁决

最终受管 attempt `1798783694701521734` 在 S7 完成后的候选上执行 1 个非零 ORM 测试方法，结果
`passed`，没有修改数据库结构或持久化最终契约。

S8 覆盖：

- 项目台账、合同办理、结算办理、付款申请、审批策略配置五个 record-free 页面；
- 付款记录详情作为独立记录绑定路径；
- 项目台账 owner、项目经理、普通成员三角色；
- 同一 owner 的公司 A/B；
- 同库第二个 Odoo 进程恢复；
- 企业字段策略发布；
- 撤销项目读取能力；
- 新增 Payment Request 全局拒绝 Record Rule；
- 原生 tree View 继承修改及恢复。

所有 record-free 样本在冷源、数据库源恢复、热命中和新进程中保持单一规范 Contract 语义摘要。
角色与公司仍必须隔离：项目台账三角色虽然共享大量结构路径，但最终存在 3 个语义组；A/B 公司
identity 不同。撤销能力在发布路由和权限门立即拒绝；拒绝性 Record Rule 在记录契约前立即拒绝；
View 继承使 source token 改变、旧 source/assembled 均不可命中，新标签进入 Contract，删除后摘要
恢复。该结果证明当前没有以缓存换取运行时安全。

S9 同时证明当前分节 ownership 还不是独立的运行时装配实现。完整影子读取载体只耗时
0.7～1.1 ms，但为保证当前语义，它调用的运行时生产器仍重新构建全部 6 个 carried section：

| 角色 | 运行时生产总 / SQL | 载体读回 | 重复 carried section |
| --- | ---: | ---: | ---: |
| owner | 1,553.9 ms / 1,041 | 0.6 ms | 6/6 |
| 项目经理 | 2,290.5 ms / 1,285 | 0.9 ms | 6/6 |
| 项目普通成员 | 1,609.1 ms / 988 | 0.4 ms | 6/6 |

因此本轮准确结论是：

1. S7 的 section ownership 成立，可用于建立真正的独立运行时装配路径。
2. 完整 Contract 影子语义闭合，但性能收益为 0，不能把理论载体读取时间当作端到端收益。
3. G2 资产复用和 G4 量化收益均未通过，不批准 `sc.ui.base.contract.asset` 扩展、最终契约表或
   发布资产激活。
4. 下一步只做测试侧 S9-R1 单页面原型；不调用完整 carried-core 生产，不修改正式入口，不新增
   持久化结构。

## 18. S3.2 至 S5 的连续实施结果

### 18.1 S3.2：source policies

`project_v2_source_policies` 已拆成三个 typed producer：

- C1 `_produce_layout_list_profile_source_policy`：只投影
  `layoutContract/listProfile`；
- R2 `_produce_action_source_policy`：只投影 deletePolicy 与 surfacePolicies；
- R1 `_produce_list_widget_status_from_profile`：只依据列表事实对齐 widgetStatus。

collection import 裁剪也提取成 R2 `_produce_collection_import_alignment`。source policy 的公开
wrapper 先完成 C1/R2/R1 计算，再依次应用各自窄 patch；没有继续以完整 Contract alias 串写。

### 18.2 S3.3：native surface policies

`_ensure_native_surface_policies` 已拆成：

- C1 `_complete_native_list_primary_field` 与 `_produce_collection_layout_policy`：
  只声明 Kanban 主字段和列表偏好策略；
- R2 `_produce_collection_action_policy`：
  只声明 surface policies、collection capabilities、batch/import 协议事实。

两个独立 apply 边界只写对应 section；公开 wrapper 仅在全部计算成功后按 C1 → R2 应用。

### 18.3 S4：R3 data/search/scene

`_assemble_ui_contract` 中的 data/search 生产已拆为 R3：

- `_produce_search_contract` 只产生 searchContract；
- `_align_search_contract_order` 改为返回 R3 patch，不再直接改写输入；
- `_produce_data_search_contract` 组合 dataSource、最终搜索顺序与 searchContract；
- `_apply_data_search_contract` 只应用 `dataContract/dataSource/primary` 与 searchContract。

场景信封由 `_produce_scene_envelope` 产生，`_apply_scene_envelope` 只写 sceneEnvelope。
记录请求、当前用户搜索、公司范围与 Odoo Record Rule 权威来源均未改变。

### 18.4 S5：运行时 prepass 与 V1 分离

`seal_runtime_contract` 不再调用 print 生产或 saved-search 刷新。两个交付入口在 seal 前调用
`project_runtime_contract_state`：

- R2 `project_runtime_print_actions`：在 detached projection 上计算 print，再应用
  actionContract 与 buttonStatus；
- R3 `project_runtime_saved_search`：在 detached search 上执行当前用户权威查询，再应用
  searchContract；
- `project_runtime_contract_state` 只编排这两个显式阶段。

`seal_runtime_contract` 当前只执行交付要求校验、Contract 封存和投递遥测，不再包含业务 section
生产。ETag、seal、生命周期与 saved-search 运行时顺序仍由现有回归覆盖。

### 18.5 连续实施后的全量静态基线

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 304 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 162 |
| path mixed | 10 |
| Contract section writer | 58 |
| Contract-passing unresolved | 3 |

新增 writer 和 path mixed 来自显式 apply/prepass 编排；业务判断仍只存在于对应 C1/R1/R2/R3
producer。Contract-passing unresolved 未增加。`project_runtime_contract_state` 是运行前编排入口，
尚未成为 S7 的正式 O1 交付编排器。

连续整合验证：

```text
make verify.node_component_validation.unit
python3 addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py
python3 addons/smart_core/tests/test_unified_page_contract_v2_kanban_action_registry.py
make verify.backend.contract_lifecycle.authority
```

- node component validation、UI Contract boundaries、response cache、ownership guard：
  41 + 198 + 54 + 9 = 302 tests OK；
- 完整 mobile compact Contract：168 tests OK；
- kanban action registry：28 tests OK；
- saved-search prepass/seal 顺序用例：1 test OK；
- contract lifecycle authority：L4 governed production ready，8/8 维度、0 P0。

本轮仍未切换正式 O1，也没有建立持久化契约模型或给出未测量的性能收益。

## 19. S6：只读 widget extension contract

native view widget extension 已拆为只读评估、C1/R1 producer 和窄 apply：

- `_evaluate_native_view_widget_payloads` 读取 occurrence 与 provider 响应，不修改 Contract；
- `_produce_native_widget_payload_layout` 只产生对应 widget occurrence 的 C1 patch；
- `_produce_native_widget_payload_status` 只产生对应 containerStatus 的 R1 patch；
- 两个 `_apply_native_widget_payload_*` 是唯一写入点。

hook 只收到深拷贝的 occurrence request，字段为 model、recordId、viewType 与 widgets；不接收
Contract。响应在应用前完成整体验证：

- 未知 occurrence、布局内重复 occurrence 拒绝；
- 已返回 occurrence 缺 schema、schema 不匹配、payload 非对象拒绝；
- sourceAuthority 必须有 kind/module 及显式 projection/authority 布尔边界；
- provider 异常仍按原策略降级为 unavailable；空响应保留原 unsupported/disabled 契约。

合法 provider、缺 payload fallback 和所有拒绝路径均验证；拒绝时输入 Contract 与状态保持不变。

当前全量静态 ownership 基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 309 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 167 |
| path mixed | 11 |
| Contract section writer | 61 |
| Contract-passing unresolved | 3 |

S6 不切换 O1。S7 将单独处理三个顶层完整入口，不能把当前仍存在的 legacy producer 写入视为已收口。

## 20. S7.1：C1 field descriptor upgrade

`_upgrade_contract_v2_field_descriptors` 中的 2.6/2.7 升级计算已提取为
`_produce_upgraded_contract_layout`：

- producer 在 detached layout 上计算 field descriptor、selection label 与货币精度；
- `_apply_upgraded_contract_layout` 只应用 `layoutContract`；
- 原 `_upgrade_contract_v2_field_descriptors` 保留为兼容返回 wrapper，返回新 Contract，
  不再由 O1 直接调用；
- `_assemble_unified_page_contract_v2` 只在命中 2.6/2.7 时调用纯 producer 和窄 apply。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 311 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 169 |
| path mixed | 11 |
| Contract section writer | 62 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168、Kanban 28 均通过。S7 尚未完成：`_assemble_ui_contract` 仍保留跨
C1/R1/R2/R3 的基础生产，`_assemble_unified_page_contract_v2` 仍调用这些 legacy producer。
因此本轮只登记 S7.1，不宣称正式 O1 或零传递业务写入已经成立。

## 21. S7.2～S7.4：C1 与 R2 后置阶段

继续从 `_assemble_ui_contract` 拆出三个可变阶段：

- C1 collaboration：`_produce_collaboration_runtime_contract` 只验证和返回
  `runtimeContract/collaboration`，`_apply_collaboration_runtime_contract` 是唯一写入点；
- R2 collection import：`_assemble_ui_contract` 直接调用纯
  `_produce_collection_import_alignment` 和窄 `_apply_collection_import_alignment`，
  原 `align_collection_import_with_effective_create` 保留兼容 wrapper；
- R2 form persistence：`_produce_form_persistence_reconciliation` 产出 actionRuleList、
  dependencyGraph 与 buttonStatus 的同一 R2 原子结果；apply 只写这些路径，原
  `reconcile_form_persistence_action` 保留兼容 wrapper。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 316 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 174 |
| path mixed | 11 |
| Contract section writer | 65 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168 均通过。剩余 mutable 直接调用集中在动作追加 helper 与 native surface
policy 编排，S7 仍未完成。

## 22. S7.5：共享 R2 动作追加底座

`_append_actions` 已拆成：

- `_produce_appended_actions`：在 detached action/status 快照上完成 action ID 去重、
  actionRule、dependencyGraph 与 buttonStatus 计算；
- `_apply_appended_actions`：只同步
  `actionContract/actionRuleList`、`actionContract/dependencyGraph`、
  `statusContract/buttonStatus`；
- 原 `_append_actions` 保留为兼容 wrapper。

该 producer 不调用任何可变 Contract helper。内部 row 仍由现有纯格式化/输入声明 helper 完成，
因此静态扫描确认 producer 无 boundary write。应用时使用结构同步保留已有 action/button 行
身份，新增行在尾部追加。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 318 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 176 |
| path mixed | 11 |
| Contract section writer | 66 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168、Kanban 28 均通过。具体动作 helper 仍暂以兼容 wrapper 调用该底座。
下一片将让 collection-create、save、header、row 等 helper 直接产出 typed R2 结果。

## 23. S7.6：collection-create 与 standard-save

两个专用动作已从直接修改 Contract 拆成规则 builder、R2 producer 与窄 apply：

- collection-create：
  - `_collection_create_entry_action_rule` 只构造 actionRule；
  - `_produce_collection_create_entry_action` 只追加 actionRuleList；
    collection-create 原本不生成 buttonStatus，拆分后仍不生成；
- standard-save：
  - `_standard_form_save_action_rule` 只构造 save action；
  - `_produce_standard_form_save_action` 在同一 R2 结果中追加 actionRuleList、
    dependencyGraph/page.root 与 buttonStatus。

`_assemble_ui_contract` 已直接调用两个 producer 和各自窄 apply；旧 helper 保留兼容 wrapper。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 324 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 182 |
| path mixed | 11 |
| Contract section writer | 68 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168、Kanban 28 均通过。下一片继续 page/header/row 动作与 native surface
policy 编排。

## 24. S7.7：tree-header 与 registered Kanban row

两个动作入口现已只构筑 rows，并返回共享 `_produce_appended_actions` 的 typed R2 结果：

- `_produce_ui_contract_tree_header_actions`：验证 native locator/region/identity，构筑
  tree toolbar rows；
- `_produce_registered_kanban_row_action`：读取 detached action/native-view 上下文，在不存在
  row-open 时完成 default row-open 或按原规则拒绝。

`_assemble_ui_contract` 已直接调用两个 producer 和 `_apply_appended_actions`；旧 helper 保留
兼容 wrapper。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 326 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 184 |
| path mixed | 11 |
| Contract section writer | 68 |
| Contract-passing unresolved | 3 |

节点 302、Kanban 28 均通过。下一片继续 page/root actions、普通 row actions 与 native
surface-policy 编排。

## 25. S7.8：O1 直接编排 native surface policies

`_assemble_ui_contract` 不再调用会自行应用的 `_ensure_native_surface_policies` wrapper，
而是直接：

1. 调用 `_complete_native_list_primary_field`；
2. 用 primary patch 形成只读 layout preview；
3. 调用 `_produce_collection_layout_policy`；
4. 调用 `_produce_collection_action_policy`；
5. 分别通过 C1/R2 窄 apply 应用。

这与原 wrapper 顺序一致，且三个结果均在应用前计算。原 wrapper 保留兼容调用。

当前静态基线维持：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 326 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 184 |
| path mixed | 11 |
| Contract section writer | 68 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168 均通过。剩余主要 mutable 调用为 page/root actions 与普通 row actions。

## 26. S7.9：page/root 与普通 row actions

`_append_ui_contract_actions` 与 `_append_ui_contract_row_actions` 的规则归一化已提取为
只读 producer：

- `_produce_ui_contract_actions` 接收 detached action/status/layout、UI 与 mainData；
- `_produce_ui_contract_row_actions` 接收 detached action/status/pageInfo/nativeAction；
- 两者完成原有权限、绑定、target、button 与展示归一化后，统一返回
  `_produce_appended_actions` 的 R2 结果；
- `_assemble_ui_contract` 直接调用两个 producer 和 `_apply_appended_actions`。

原 helper 仅保留兼容 wrapper。`_assemble_ui_contract` 当前直接调用的 mutable helper 已经只剩
各 owner 的窄 apply，不再调用 legacy action append helper。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 328 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 186 |
| path mixed | 11 |
| Contract section writer | 68 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168、Kanban 28 均通过。S7 尚未完成：`_assemble_ui_contract` 函数体内仍直接
构造 carried-core、runtime 与 status 等本地 section，需继续提取后才满足 O1 零直接业务写入。

## 27. S7.10：runtime metadata 与 formStructureContract

已提取 C1 `_produce_runtime_contract_metadata`：

- 只读取 detached UI/source/form-structure 事实；
- 返回 interactionMode、actionTarget、recordVersionPolicy、
  governance/form_governance 与 formStructureContract patch；
- `_apply_runtime_contract_metadata` 只写 runtimeContract 与 formStructureContract。

`_assemble_ui_contract` 中对应的四处直接构造已删除，改为 producer + 窄 apply。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 330 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 188 |
| path mixed | 11 |
| Contract section writer | 69 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168 均通过。下一片继续 globalStatus / dataMeta 的直接构造。

## 28. S7.11：globalStatus R1 producer

`_produce_global_status_projection` 现在统一计算：

- form model/record/view/entry/effective capabilities；
- record denied reasons；
- 当前有效 rights 与 effective render profile；
- create 不可用时 pageVisible/pageAuth/reasonCode。

`_apply_global_status_projection` 是该 R1 结果的唯一写入点。O1 在 R1 应用后读取 effective rights，
再执行既有 R2 collection import 对齐，保持 R1 → R2 顺序。

实现过程中移动端回归发现 partial patch 不能调用完整 section 的裁剪式同步，否则会删除基础
`pageVisible`。apply 已改为按 patch 键合并；runtime metadata apply 同样修正为保留未涉及的
runtime/governance 键。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 332 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 190 |
| path mixed | 11 |
| Contract section writer | 70 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168 均通过。下一片继续 dataMeta/mainData。

## 29. S7.12：静态 dataMeta source projection

`_produce_data_meta_source_projection` 统一生产：

- fieldCount；
- native recordIdentity；
- businessOperationProfile；
- visibleFields；
- fieldGroups 与各自 sourceAuthority。

`_apply_data_meta_source_projection` 是唯一写入点，并按 patch 键合并 dataMeta，避免覆盖已有的
sourceContext 或运行时 meta。`_assemble_ui_contract` 两处分散的数据元构造已删除。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 334 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 192 |
| path mixed | 11 |
| Contract section writer | 71 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168 均通过。下一片继续 sourceContext/mainData。

## 30. S7.13：sourceContext、pageAuth 与 mainData

两个 owner 已明确拆开：

- R1 `_produce_page_auth_projection`：仅有 sourceContext 时计算当前 pageAuth；
- R3 `_produce_data_runtime_projection`：
  - 写入 dataMeta/sourceContext；
  - 在 create 上下文投影明确 defaults；
  - 应用 source record；
  - 最终统一投影关系显示值到 mainData。

`_apply_data_runtime_projection` 只按子键更新 dataMeta 并应用 mainData；pageAuth 复用
globalStatus 的 R1 apply。记录值、默认值和 fact_env 关系解析顺序保持不变。按钮标签装饰继续在
data apply 之后读取最终 mainData。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 337 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 195 |
| path mixed | 11 |
| Contract section writer | 72 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168 均通过。下一片继续 hierarchy/activity/calendar/collection layout。

## 31. S7.14：collection visual profiles

`_produce_collection_visual_profiles` 已统一生产：

- Kanban QWeb semantic columns；
- UI collection presentation 与 sourceAuthority；
- native activityProfile；
- native calendarProfile。

结果在 detached layout 上按原顺序计算并由
`_apply_collection_visual_profiles` 单次应用。`_assemble_ui_contract` 中对应多段直接 layout
写入已删除。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 339 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 197 |
| path mixed | 11 |
| Contract section writer | 73 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168 均通过。下一片继续 pivot/graph 与 hierarchy profile。

## 32. S7.15：Pivot/Graph 与 hierarchy profiles

`_produce_analysis_hierarchy_profiles` 在 detached layout 上统一计算：

- Pivot/Graph measures、dimensions、defaults、sourceAuthority 与 queryRevision；
- hierarchyProfile；
- hierarchy collection_presentation 与原生 renderer config。

`_assemble_ui_contract` 原先分散的两段 profile 直接写入已删除，统一应用 C1 layout patch；
后续 native surface policy 仍按原顺序更新 listProfile preference 并保留这些 profile。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 340 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 198 |
| path mixed | 11 |
| Contract section writer | 73 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168 均通过。下一片继续 carried-core form/table container tree。

## 33. S7.16：native Action 与 intake runtime

`_assemble_ui_contract` 起始处的两个 C1 事实已拆分：

- `_produce_native_action_contract_core` 只从原生 action/view/source 事实构造
  nativeActionContract；
- `_apply_native_action_contract_core` 是唯一写入点，O1 应用后读取同一结果继续后续生产；
- `_produce_form_intake_runtime` 只验证并产生 runtimeContract/intakeAutosave，复用 runtime
  metadata 的窄 apply。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 343 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 201 |
| path mixed | 11 |
| Contract section writer | 74 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168 均通过。下一片继续 carried-core container tree/status。

## 34. S7.17：carried-core tree 与 status

`_evaluate_ui_carried_core` 在 detached 输入上一次完成：

- field modifier 到 fieldsByName 的合并；
- native form header 补全；
- native/fallback/table container tree；
- formStructure role 应用；
- widgetStatus 与 containerStatus；
- form container semantic title/anchor。

评估结果内嵌两个 typed result：

- C1 layoutContract/containerTree；
- R1 widgetStatus/containerStatus。

O1 分别通过 C1 layout apply 与 `_apply_ui_carried_core_status` 应用。评估过程不访问可写 Contract，
同时把更新后的 fieldsByName、formStructureContract 与 applied 标记交回 O1 继续后续阶段。

移动端回归发现 partial layout patch 被整段替换会丢失 layoutType，现已将 layout apply 修复为按键
合并；完整 profile patch 行为保持。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 345 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 203 |
| path mixed | 11 |
| Contract section writer | 75 |
| Contract-passing unresolved | 3 |

节点 302、移动端 168 均通过。下一片继续 base scaffold、onchange 与按钮标签装饰。

## 35. S7 结构收口：顶层 O1 与阶段守卫

S7 的结构目标已完成：

- `_assemble_ui_contract` 已不再直接写任何业务 section；
- 它只调用 N0 scaffold、typed producer/evaluator、只读校验和 owner-specific narrow apply；
- `_assemble_unified_page_contract_v2` 已直接编排源类型 stage builder、C1/R1/R2/R3
  producer/evaluator 和窄 apply，不再直接调用 legacy occurrence/action/layout binding helper；
- 公共 `assemble_unified_page_contract_v2` 只负责入口校验、调用 O1 和最终证明，不写 section。

原有兼容 helper 仍服务于 detached evaluator 或旧的显式 rebind API，但没有从三个顶层入口直接
调用。`_assemble_ui_contract` 的 carried-core、runtime/data/search、layout profile、动作、
widget、V1 prepass 均已分节。

guard 新增 O1 调用白名单测试：

- 三个入口直接 write_paths 必须为空；
- `_assemble_ui_contract` 的可变调用只能以 `_apply_` 开头；
- `_assemble_unified_page_contract_v2` 只能调用源 stage builder、typed
  producer/evaluator 或窄 apply；
- 公共入口只能调用 `_assemble_unified_page_contract_v2` 这一写入阶段。

当前静态基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 359 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 217 |
| path mixed | 11 |
| Contract section writer | 82 |
| Contract-passing unresolved | 3 |

S7 最终整合验证：

- node/component/UI boundaries/cache/ownership guard：41 + 198 + 54 + 10 = 303 tests OK；
- mobile compact Contract：168 tests OK；
- Kanban action registry：28 tests OK；
- contract lifecycle authority：L4/100、8/8 维度、0 P0。

S7 完成的是结构编排和现有语义回归，不等于 S8 的六页面跨角色/公司/记录语义对账，也不产生
持久化性能收益证据。

S2 没有切换 O1、修改正式入口、改变原生权限判断来源或建立持久化模型。

### 17.3 S3.1：投影后容器树规范化与状态对齐

`normalize_post_projected_container_tree` 已拆成两个 typed producer：

- C1 `_produce_normalized_projected_container_tree`：
  只规范 container identity、native alias、columns/span、widget owner、child carrier 与唯一性；
- R1 `_produce_reconciled_container_status`：
  只依据 C1 结果对齐 `containerStatus`，保留已有状态并以后序补齐缺失容器默认状态。

原公开函数先调用 C1，再把 C1 结果作为只读输入调用 R1；两个结果均成功后才应用。布局或状态
计算抛错时，不更新传入的容器树，也不写入 Contract。该约束已在原有非法 columns/span/alias
用例中补充异常后输入快照不变断言。

应用结果使用结构同步保留既有容器、嵌套列表和状态行对象身份；计算 producer 在 detached copy
上工作。公开 wrapper 仍承担 C1→R1 编排，但不再把两段业务判断混在一个可写函数里。它尚未
成为 O1 的正式组合入口，正式交付路径未切换。

当前全量静态 ownership 基线：

| 指标 | 数量 |
| --- | ---: |
| tracked producer 文件顶层函数 | 284 |
| 运行时项目样本已触达 | 142 |
| 未观察、仍登记但未推定安全 | 142 |
| path mixed | 9 |
| Contract section writer | 50 |
| Contract-passing unresolved | 3 |

本轮只拆分生产边界，没有新增 writer、path mixed 或 unresolved。相关回归：

```text
make verify.node_component_validation.unit
python3 addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py
python3 addons/smart_core/tests/test_unified_page_contract_v2_kanban_action_registry.py
```

- node component validation、UI Contract boundaries、response cache、ownership guard：
  41 + 198 + 54 + 9 = 302 tests OK；
- 完整 mobile compact Contract：168 tests OK；
- kanban action registry：28 tests OK。
