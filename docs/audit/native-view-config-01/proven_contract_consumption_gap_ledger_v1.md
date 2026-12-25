# 已证实契约与消费缺口台账 v1

基线：`97f673f55221597905c7c6ca781725f5cfec93b0`。
准入规则：必须同时具备生效原生声明、明确页面需要、可复现的消费差异和可追溯首次丢失位置；
仅有解析器不完整、抽象能力边界或“将来可能需要”的项目不进入本台账。

## 已准入缺口

### NVC-GAP-01 — 普通集合没有消费 Action 默认业务筛选，多分组顺序语义也不一致

| 字段 | 结论 |
| --- | --- |
| 原生事实 | 资金台账原生 Search View 定义了 `direction_in`/`direction_out` 筛选和 `group_project` 分组，见 `addons/smart_construction_core/views/projection/treasury_ledger_views.xml:19-28` |
| 正式业务需要 | 收款统计表和付款统计表分别在 Action Context 中声明默认方向筛选与默认项目分组，见同文件 `:120-139` |
| 契约/消费差异 | 普通集合装配 `page_assembler.py:3217-3261` 只寻找匹配的 `group_by` 行并写 `default`，不消费默认筛选，也不按数值组织多个默认分组；分析查询 `api_data_aggregate.py:177-218` 已消费筛选、字段默认值和数值顺序 |
| 首次丢失位置 | P0 `smart_core` 普通集合默认检索装配：将 Action Context 转成最终搜索契约时只保留一个默认分组 |
| 责任层 | P0 平台内核产品 |
| 当前证据级别 | 源码和正式声明已证实；本批未运行 ORM 或浏览器 |
| 复验条件 | 用同一正式 Action 同时验证默认筛选和默认项目分组进入最终契约、实际查询范围正确、用户显式清除默认条件后仍能扩大范围；多个默认分组按 Odoo 数值顺序出现 |
| 建议归属 | 现有原生配置承接/契约消费缺口，由 P0 处理；不得用 P1 页面特判或重复搜索配置弥补 |

### NVC-GAP-02 — 工作表关系导航使用显示名称，可能合并不同关系 ID

| 字段 | 结论 |
| --- | --- |
| 原生事实 | 收入合同和支出合同工作表在 Action Context 中对 `project_id`、`partner_id` 等关系字段声明多层导航，见 `addons/smart_construction_core/data/contract_execution_component_profile_data.xml:9-55,58-102` |
| 正式业务需要 | 合同履约页面需要按项目、往来单位和执行状态组织合同；不同项目或往来单位可能共享名称 |
| 契约/消费差异 | `hierarchicalWorksheetDataSource.ts:196-230` 通过 `displayGroupValue` 取显示文本并拼入 path，关系记录 ID 未进入分组身份；不同 ID、相同显示名称会命中同一导航节点 |
| 首次丢失位置 | P0 通用前端工作表数据源的关系分组身份：稳定记录 ID 在分组路径构建时被丢弃 |
| 责任层 | P0 通用前端呈现机制 |
| 当前证据级别 | 源码已证实；没有证据证明发生越权读取，只证明显示分组可能混淆 |
| 复验条件 | 两个不同项目 ID 使用同名显示值时必须保持两个导航节点；同一 ID 改显示名称后仍保持稳定身份；组内记录清单、选中详情和范围不变 |
| 建议归属 | 现有 native-view contract capability closure 或对应 P0 通用呈现机制；不得在收入/支出合同页面按模型写前端特判 |

## 不准入为“已证实缺口”的项目

| 项目 | 当前事实 | 未准入原因 | 下一步 |
| --- | --- | --- | --- |
| 工作表范围标签替换原 Domain | `page_assembler.py:1808-1823` 和 `hierarchicalWorksheetDomainTabs.ts:28-32` 明确按完整替代范围设计 | 这是已声明语义，不是契约丢失；只有定义不完整或越界数据范围出现时才构成缺陷 | 配置时逐标签证明完整范围，不假定自动叠加 |
| 工作表行内编辑仅 BOQ | `HierarchicalWorksheet.vue:420-429` 明确模型限定 | 尚未有收入/支出合同或其他页面要求通用行内编辑的已证实业务需求 | 后续需求出现时先证明原生写入、权限和用户收益，再进入平台论证 |
| 项目台账 Kanban 未见于入口矩阵 | Action 源文件声明了 Kanban view，见 `project_native_action_overrides.xml:8-29`；验收矩阵当前只记录 Tree/Form | 尚未证明最终 Action View Set/契约丢失 Kanban，也可能只是矩阵尚未刷新 | 首批研究先读取生效 View Set 与最终契约；缺哪一段再定位责任层 |
| 税务报表 matrix 标 `readable_fallback` | Action 声明 Pivot/Graph/Tree/Form；registry 已把 `core.pivot/core.graph` 登记为 `ready`，见 `actionSurfaceRendererRegistry.ts:40-41` | 渲染器实现和入口验收资产状态不一致，尚不能证明最终入口执行缺失 | 首批研究对账 Action、生成契约、renderer 和入口证据，不在本批改代码 |
| 日常合同默认项目分组 | Search View 定义 `group_project`，Action Context 声明 `search_default_group_project`，见 `general_contract_views.xml:4-35,217-228` | 单分组在普通装配器存在对应匹配路径，目前没有证据证明消费失败 | 首批研究证明它是否进入最终契约并被普通集合实际采用 |
| 日历/Gantt/Dashboard | registry 中 Calendar/Activity ready，Gantt/Dashboard 是可读回落并带稳定原因码 | 当前优先页面没有提出 Gantt/Dashboard 明确需求 | 需求出现后进入既有 renderer 能力闭环 |

## 后续纪律

1. 本批只记录缺口，不修改 P0/P1/前端产品代码。
2. 首批四类页面先完成自己的配置路径验证；不能让一个通用缺口的教训直接推出“所有页面都该改成长工作表”。
3. 每个缺口修复都必须在原所属专题建立独立短分支，并以首次丢失位置为回归边界。
4. 无用户办理收益、无明确业务需求或现行原生配置已经满足任务时，保留现状是合法结论。
