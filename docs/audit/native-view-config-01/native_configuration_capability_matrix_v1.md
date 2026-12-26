# 原生配置能力矩阵 v1

基线：`97f673f55221597905c7c6ca781725f5cfec93b0`。本矩阵只根据源码和正式配置资产
判断“声明 → 契约 → 呈现 → 执行/回读 → 证据”是否连通，不替代安装态或浏览器验收。

| 能力原子 | 原生声明 | 契约生产/承载 | 呈现消费 | 执行或回读 | 采用状态 | 边界与证据 |
| --- | --- | --- | --- | --- | --- | --- |
| 菜单进入 Action | `ir.ui.menu.action` | 导航/入口契约 | 路由打开正式入口 | ACL/路由授权 | 可用 | 入口身份来自正式菜单/Action，不由前端按标签推断 |
| 多入口复用模型 | 多个 `ir.actions.act_window.res_model` | 每入口保留 Action 身份 | 各入口独立页面 | 按入口权限与动作执行 | 可用 | 同模型多 Action 不构成结构问题 |
| Action View Set 与默认视图 | `view_mode`、`views`、`view_id` | `native_action_view_set.py:105-152` | renderer registry | 默认视图回读 | 可用 | 以生效 `action.views` 顺序为权威 |
| 指定 Search View | `search_view_id` | Action 解析与 Search Contract | 搜索控件 | 查询范围 | 可用 | 已解析；最终消费按视图核实 |
| 固定业务 Domain | `domain` | 页面域与执行域 | 范围呈现 | ORM 记录规则交集 | 条件可用 | 可切换范围可能整体替换，见工作表范围边界 |
| 新建默认值 | Action Context `default_*` | `create_initialization.py:63-85` | 新建表单初始化 | 原生 `onchange` 与回读 | 可用 | Action 默认值进入模型 Context |
| 入口操作收窄 | `create`、`edit`、`delete`、`duplicate`、`no_*` | `page_assembler.py:120-165` | 工具栏/字段可用性 | ACL/记录规则 | 可用 | 只能收窄，不能突破原生授权 |
| 默认业务筛选 | Context `search_default_<filter>` | 普通集合装配未承载；分析链支持 | 集合筛选 / 分析筛选 | 服务端 Domain | **已证实缺口 `NVC-GAP-01`** | `treasury_ledger_views.xml:120-139` 实际使用，`page_assembler.py:3217-3261` 不处理普通筛选默认值 |
| 多个默认分组 | Context `search_default_*` 数值顺序 | 分析链排序；普通装配只取首个 | 分组导航 | 查询分组 | 条件可用/缺口语义 | 普通列表不按数值顺序组织多个默认分组 |
| 关系字段 Context | View `field[@context]` | `native_relation_context.py:54-68,176-206` | 关系控件初始化 | 权限/范围检查 | 条件可用 | 支持受控表达式，不执行任意前端/Python |
| 关系字段 Domain | View `field[@domain]` | 原生 Domain 解析与候选范围 | 选择候选 | 服务端范围交集 | 条件可用 | 仅保证已实现表达式；草稿依赖和越界参数会拒绝 |
| 关系搜索视图 | 目标 Action `search_view_id` / Search View | `native_relation_search.py:49-160` | 关系候选筛选/分组 | 原生范围方法 | 条件可用 | 未闭合的 facet/依赖模式保留稳定原因码 |
| 表单结构 | `header/sheet/group/notebook/page` | 原生视图投影与 UPC V2 | 通用表单渲染 | 字段与动作执行 | 可用 | 布局来自有效 View；页面特例不优先 |
| 列表列与顺序 | Tree `field` | Tree Contract | 通用集合渲染 | 列表查询 | 可用 | 字段顺序与标签来自 Tree/Search |
| 高级列表表达 | `sum`、`decoration-*`、`column_invisible`、`optional`、`editable` | 解析器字段依能力承载 | 不同 renderer 消费子集 | 按字段执行 | 条件可用 | 逐入口/逐 renderer 证明，不能由解析器存在推定 ready |
| 对象和页面按钮 | Form Header/Rows、Tree Row | 原生动作身份与目标 | 按钮呈现 | 原生方法/动作交回执行 | 条件可用 | 动态可用性、目标和权限按 occurrence 核实 |
| ACL 与 Record Rule | Odoo 原生安全声明 | 契约权限判决 | 可见/只读/可办说明 | ORM 执行 | 可用 | 配置不得扩大授权；每次采用都保留交集 |
| 层级浏览/计划 | `js_class="smart_hierarchy_*"` | `page_assembler.py:1273-1558` | hierarchy renderer | 层级查询/对象命令 | 条件可用 | 需父子关系、字段可读性和范围成立 |
| 工作表导航与详情 | `js_class="smart_hierarchical_worksheet"` | `page_assembler.py:1560-1843` | worksheet renderer | 集合图/详情标签/动作 | 条件可用 | 复用已有配置；不承诺任意行内编辑 |
| 工作表关系分组身份 | Action Context `navigation_groups` | 字段配置与显示值 | `hierarchicalWorksheetDataSource.ts:196-230` | 导航节点 | **已证实缺口 `NVC-GAP-02`** | 当前以显示文本拼路径，不同关系 ID 同名会合并 |
| 工作表范围标签 | Context `sheet_domain_tabs` | `page_assembler.py:1808-1823` | `hierarchicalWorksheetDomainTabs.ts:28-32` | 替换当前 sheet Domain | 条件可用/需审核 | 标签是完整替代范围，不自动叠加原 Action Domain |
| 工作表行内编辑 | BOQ 行补丁配置 | 现行 model-specific 写入 | `HierarchicalWorksheet.vue:420-429` | BOQ patch 回读 | 模型限定 | 仅工程量清单模型，不是通用能力；无业务需求和机制依据前不扩展 |
| Pivot/Graph | Action `view_mode/view_ids`、分析 View | `pivotProfile/graphProfile` 与聚合执行 | registry `core.pivot/core.graph=ready` | `api.data.aggregate` 与下钻 | 条件可用 | 渲染 registry 源码 `actionSurfaceRendererRegistry.ts:40-41` 已 ready；部分入口验收资产仍记 fallback，需对账 |
| Calendar/Activity | Action/View | 原生视图投影 | registry `core.calendar/core.activity=ready` | 原生集合/活动执行 | 条件可用 | 仍按入口字段、日期和动作核实 |
| Gantt/Dashboard | Action/View | 视图投影 | registry 回落 `readable_records` | 可读降级 | 能力闭环 | `RENDERER_GANTT_PLANNED` / `RENDERER_DASHBOARD_PLANNED`，不承诺配置优化 |
| Action `target` / `help` / `limit` | Action 字段 | 部分解析和携带 | 按入口/空态实现 | 弹窗/新页/分页执行 | 未完全证明 | 没有当前优先业务需求前不登记为已证实缺口 |

## 结论

真正已经形成“声明存在、明确页面需要、契约/消费行为不同”的缺口只有：

1. 普通集合没有消费 Action 的默认业务筛选，且多默认分组语义与分析链不同；
2. 工作表关系导航使用显示文本作为分组身份，同名关系记录会合并。

Project Kanban 未进入当前入口矩阵、税务报表 registry 与验收表状态不一致，都属于需要先
对账证据的优先研究项，不能在证据不足时直接登记为产品代码缺陷。
