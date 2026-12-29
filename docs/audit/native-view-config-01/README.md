# NATIVE-VIEW-CONFIG-01A 只读审计

## 基线与边界

- 基线：最新 `main`，合并提交 `97f673f55221597905c7c6ca781725f5cfec93b0`
- 长期目标：`NATIVE-VIEW-CONFIG-01`
- 当前批次：`NATIVE-VIEW-CONFIG-01A`
- 输入权威：正式菜单策略、验收 CSV、场景/非 Action 暴露声明、有效模块 XML 与现行
  P0/前端消费源码
- 验证方式：只读源码和离线守卫；不修改产品代码，不新增机制，不启动 ORM 或浏览器

本批固化三项交付：

1. [原生配置能力矩阵](native_configuration_capability_matrix_v1.md)
2. [144 个正式入口配置机会清单](formal_entry_configuration_opportunities_144_v1.csv)
3. [已证实契约与消费缺口台账](proven_contract_consumption_gap_ledger_v1.md)

## 144 单元身份

`verify.frontend.business_entry.matrix.universe` 的权威计数为：

```text
scenario_pages=144
matrix_action_rows=143
scene_rows=1
missing=0
extra=0
```

144 单元由 143 个 Action 入口和 1 个独立 Scene 入口“角色首页”组成。策略与验收表之间
仍存在 1 个 Action 身份差异、3 个名称差异、5 个中心差异和 0 个模型差异，清单以
`alignment_code` 原样保留，不静默修正。

## 主线复核

归档底表保留审计基线上的 144 项。同步到 `d724c24d5` 后重新读取正式入口宇宙，
当前 145 项，菜单集合零缺失、零多余。全量对账仍报「我的工作」一行的两个身份差异。
发布策略已经将它声明为独立场景，旧验收 CSV 仍记录原生兼容 Action 和模型。该差异由
审批工作台 #1446 的入口证据同步处理。此次同步保留原始只读审计，当前结果不继承旧基线的验收结论。

## 机会清单代码

机会清单中的 `priority=1` 只表示首批研究对象，不表示产品缺陷或已经批准的页面改动。

| `opportunity_code` | 候选路径与价值 |
| --- | --- |
| `P1_DAILY_SEARCH` | 先验证日常合同已有的 `search_default_group_project`；目标是在不改变办理动作的前提下减少重复项目检索 |
| `P1_WORKSHEET_REUSE` | 核实收入/支出合同既有层级工作表的复用边界；保留导航和详情价值，不默认增加行内编辑 |
| `P1_PROJECT_VIEW_COMPOSITION` | 核实项目台账的有效 Tree/Form/Kanban 组合和默认入口；目标是缩短项目定位与状态识别 |
| `P1_TAX_ANALYSIS` | 核实税务报表 Pivot/Graph、筛选和下钻；目标是减少从原始明细反复汇总 |
| `WORKSHEET_CANDIDATE` | 已使用层级工作表的入口，继续核实稳定分组、完整范围、数据量和办理动作 |
| `ANALYSIS_CANDIDATE` | 已声明 Pivot/Graph 的入口，继续核实维度、度量、筛选、下钻和权限范围 |
| `COLLECTION_CANDIDATE` | 已有 Tree/Form/Kanban 组合的入口，核实默认视图、卡片身份和状态识别收益 |
| `TREE_FORM_SEARCH` | 原生集合/表单基础候选；没有用户办理收益证据时允许保留现状 |
| `SCENE_COMPOSE` | 角色首页等 Scene 入口；沿现有场景与路由契约核实，不重做工作台 |
| `INVENTORY_CONFLICT` | 入口矩阵标为 `readable_fallback` 或当前视图状态未闭合；先对账首次丢失和责任层，不直接承诺纯配置优化 |

`priority` 含义：

- `1`：首批只读研究；
- `2`：在首批结论后按原型评估；
- `3`：保留当前状态，除非提出用户任务、数据规模和预期办理收益后重新排序。

## 准入条件代码

| `prerequisite_code` | 必须回答的问题 |
| --- | --- |
| `P_DAILY_DEFAULT` | `search_default_group_project` 是否进入最终契约并被普通集合实际消费；工作表是否有独立收益 |
| `P_WORKSHEET_BOUNDARY` | 同名关系身份、完整范围标签、数据规模、详情标签与办理动作是否成立 |
| `P_PROJECT_VIEW_SET` | Action 声明的 Kanban 等视图是否进入有效视图集合；默认视图和办理动作是否正确 |
| `P_TAX_ANALYSIS_RECONCILE` | 渲染器 registry 的 `ready` 与入口矩阵的 `readable_fallback` 差异来自哪里；最终分析契约是否成立 |
| `P_ANALYSIS_BOUNDARY` | 原生维度、度量、筛选、下钻、口径和权限范围是否完整 |
| `P_COLLECTION_BOUNDARY` | 有效视图集合、卡片/分组主字段、搜索、空态和办理动作是否齐全 |
| `P_BUSINESS_NEED` | 用户任务、数据规模和可观察办理收益是否足以证明需要变更 |
| `P_SCENE_CONTRACT` | Scene 身份、路由、授权和内容契约是否保持一致 |
| `P_FIRST_LOSS` | 当前 fallback 是契约投影、呈现器还是登记证据的首次丢失；先确认责任层 |

## 对齐代码

| `alignment_code` | 含义 |
| --- | --- |
| `aligned` | 策略与验收表当前可比字段一致 |
| `action_diff` | Action 身份不一致 |
| `label_diff` | 菜单名称不一致 |
| `center_diff` | 所属中心不一致 |
| `scene_only_144th` | 角色首页由独立 Scene 入口承载，不在 143 行 Action CSV 中 |

清单中的 `current_views` 采用 `view:状态` 形式。`ready`、`structural` 和
`readable_fallback` 来自现有入口验收资产；`declared` 表示当前只确认声明，不能解释为
已完整消费。

本批不据这些清单直接修改任何入口。后续产品优化必须另开短分支，逐入口证明配置采用、
用户办理收益、业务结果与权限不变。
