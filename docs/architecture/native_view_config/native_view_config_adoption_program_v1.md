# 原生配置采用与长线优化专题 v1

[English](native_view_config_adoption_program_v1.en.md)

> 审查基线：`2b8a3381fb90ff935ef8de6cb4d8c032147d4b0b`
> 计划状态：长期计划已建立；本计划的首个批次 `NVC-00` 只冻结事实判断、能力边界和后续路线。

## 1. 目标

本专题追求的结果不是继续增加页面机制，而是让正式业务入口优先获得最专业、最易办理的
Odoo 原生配置形态。对每个业务入口，先回答：

1. 当前生效的 Odoo Action、View、Domain、Context 和 Search 已经表达了什么；
2. 现有契约生产链和通用前端是否已经把这项事实完整交付；
3. 只修改归属正确的事实层配置，能否改善页面；
4. 若不能，缺口属于配置、P0 投影与消费，还是确实缺少 P1 业务事实或执行能力。

本专题与已有的
[原生视图契约能力闭环专题](../native_view_contract/native_view_capability_closure_program_v1.md)
互补，不重复建设机制：

| 专题 | 解决的问题 | 归属 |
| --- | --- | --- |
| `NATIVE-VIEW-CONTRACT-CAPABILITY-CLOSURE` | Odoo 已有能力能否不丢失地进入契约、渲染和执行 | P0 供给闭环，P4 证据 |
| `NATIVE-VIEW-CONFIG-01` | 正式业务入口怎样优先使用已经承载的配置改善页面 | P1 页面事实配置与产品采用 |
| 两者交接 | 配置需要但 P0 尚未承载时登记稳定缺口并交给能力闭环 | 不建立平行机制 |

一个候选页面只有在其所需能力已被真实消费时，才能标记为“配置即可”。不得以解析器
存在、字段出现在契约中或页面能打开代替该判断。

## 2. 范围与边界

- Formal Product Layer：跨 P0、P1 与前端事实的只读研究与产品采用计划；本 PR 只修改
  P4 专题治理和文档。
- Layer Target：现有 Odoo 配置事实、`smart_core` 既有投影与消费、现行 P1 页面配置及
  通用前端已登记的呈现能力。
- Standard vs User-Specific：只研究可复用的平台与施工产品标准能力，不沉淀客户专属偏好。
- Why Here：页面体验的上限同时受原生事实、契约投影和通用消费能力约束，需要在同一
  入口上判断，再回到各层落位。
- Why Not Elsewhere：本专题不能把行业页面语义写进 P0，也不能用前端特判掩盖配置或
  契约缺口。
- Blast Radius：本规划 PR 只新增文档和 `.agent` 专题记录，运行时影响为零。

本专题不新增契约键、组件、模型、Action、handler、route、渲染器、数据库配置或平台
补丁。后续若证明现有能力不足，缺口以证据登记并交回有所有权的既有专题；不得在
“配置优化”名义下顺手增加第二套呈现机制。

## 3. 两类配置必须按来源分类

以下分类只用于审计和证明，不新增运行时分类协议。

| 分类 | 定义 | 代表配置 | 必须核实的消费者 |
| --- | --- | --- | --- |
| `native` | Odoo 原生定义并由 Odoo 原生语义解释 | `ir.ui.menu`、`ir.actions.act_window`、`domain`、`context` 中的 `default_*` / `search_default_*` / `group_by`、Search View、Tree/Form 原生节点与属性 | Odoo 原生解析结果、P0 投影及自定义前端对应消费链 |
| `platform_interpreted` | 存于 Odoo 原生载体，由 SCE 现有机制解释 | `hierarchy_levels`、`hierarchy_scope`、`hierarchy_commands`、`hierarchical_worksheet`、`navigation_groups`、`sheet_domain_tabs`、`column_widths`、`column_precisions` | 对应 P0 装配器、契约字段和通用前端组件 |

所有配置都可以用于产品开发，但两类配置的证明责任不同。`native` 只证明 Odoo 有该语义，
不自动证明本项目已完整消费；`platform_interpreted` 必须绑定现有实现和稳定失败行为。

## 4. 基线事实判断

本节结论均绑定 `2b8a3381f` 的源码或受管基线文件。它们是源码级事实，不替代后续受影响
页面的安装态或浏览器证据。

### 4.1 Action、View Set 与 Context 已形成可用入口链

- `ir.actions.act_window` 可定义模型、视图顺序、默认视图、搜索视图、固定 Domain、Context
  和入口元数据。Action View Set 以 Odoo 生效的 `action.views` 为顺序权威，并保留重复的
  同类型候选；见 `addons/smart_core/core/native_action_view_set.py:105-152`。
- 同一模型通过多个 Action 形成不同办理入口没有结构障碍。入口身份仍应来自 Action 和
  View 事实，不能由前端按模型名、菜单名或标签推断。
- `default_*` 已进入新建初始化：发布 Action 的原生默认值会进入模型 Context，再执行原生
  `onchange` 并返回权威值；见
  `addons/smart_core/handlers/create_initialization.py:63-85`。
- `create`、`edit`、`delete`、`duplicate` 与 `no_*` 等入口能力按 Action 与请求两端求窄。任一端禁止后，
  最终结果保持禁止；见
  `addons/smart_core/app_config_engine/services/assemblers/page_assembler.py:120-165`。
  这些限制不能放宽 Odoo ACL 或 Record Rule。
- Context 只能改变已有消费者的运行条件。没有现有方法、字段或机制解释的键，即使被传递，
  也不会生成审批、计算、状态迁移或跨模型写入。
- Action 的 `target` 已被解析和携带，但其弹窗、新页、路由等最终体验仍需按实际入口验证。
  Action `help` 在某些 Action 投影中存在，Action `limit` 也有不同来源，二者均不能仅凭
  解析字段存在就宣称已向所有页面完整交付。

### 4.2 默认检索和分组存在真实消费差异

相同的 `search_default_*` 在不同视图中不能按同一能力承诺：

| 消费路径 | 基线行为 | 证据 |
| --- | --- | --- |
| 普通集合装配 | 只取第一个匹配的默认分组并写回 `default`；不处理多项数字顺序，也不处理默认筛选或普通字段默认值 | `addons/smart_core/app_config_engine/services/assemblers/page_assembler.py:3217-3261` |
| 分析查询 | 按数值顺序组织多个默认分组；支持 Search Contract 中的筛选和普通字段默认值；不存在的默认项明确拒绝 | `addons/smart_core/handlers/api_data_aggregate.py:177-218` |
| 页面显式筛选、收藏和动态表达式 | 普通页面与分析的消费链并不相同，仍需逐入口核实 | 分别沿对应页面和执行入口验证 |

因此，依赖多默认分组、默认业务筛选或非分组字段默认值的普通列表，不能在 `NVC-01`
完成前直接标记为“纯配置可用”。

### 4.3 关系字段 Domain/Context 已有专用受控解释

- 关系字段 Context 和 Domain 由后端编译、求值并执行权限与范围检查，不把任意 Python
  表达式交给前端。支持的是现有编译器和核验路径接受的有限语法；未知依赖、越界的范围
  参数或不合法选择会被拒绝。
- 已保存父记录、新建草稿、关系搜索视图、筛选、分组和 Search Panel 都有独立消费链；
  见 `addons/smart_core/core/native_relation_context.py:54-68,176-206` 和
  `addons/smart_core/core/native_relation_search.py:49-160`。
- 普通字段 Domain 的语法支持不代表任意动态业务逻辑都可配置。候选数据范围、父子依赖、
  默认值和打开动作仍需形成完整事实链。

### 4.4 层级浏览、层级计划和工作表已经可以复用

- 原生 Tree 的 `js_class="smart_hierarchy_planner"` 或
  `js_class="smart_hierarchical_worksheet"` 会进入既有装配入口。现有装配器从 Action
  Context 读取层级与工作表配置；配置无效或有缺口时返回稳定 `reason_code`，而不是由
  前端猜默认值。见
  `addons/smart_core/app_config_engine/services/assemblers/page_assembler.py:1273-1843`。
- 现有能力包括层级字段绑定、编码与名称、展开深度、批次、对象命令、创建入口提示、
  页面列、详情标签、列宽、精度、排序、导航分组和数据范围。
- 工程量清单的现有 Action 已使用 `sheet_domain_tabs`、列精度、导航分组和详情标签，
  见 `addons/smart_construction_core/views/core/boq_views.xml:352-421`。这是一项现行
  产品配置样本，不是新增机制建议。
- 日常合同 Tree 已有工作表切换所需的大部分字段，但它是否存在关系记录同名冲突、数据
  规模、范围切换和办理动作仍须由 `NVC-01`、`NVC-02` 核实。

### 4.5 已知能力边界必须进入准入条件

| 边界 | 已核实的源码事实 | 对产品使用的约束 |
| --- | --- | --- |
| 同名分组合并 | `hierarchicalWorksheetDataSource.ts:196-230` 使用显示文本拼接分组路径，不纳入关系记录 ID | 关系字段存在同名记录时，同名节点可能被合并。通用推广前必须解决稳定身份问题；不得将展示合并误判为授权越界或已证明越权 |
| 数据范围整体替换 | `sheet_domain_tabs` 的标签 Domain 是完整替代范围，当前选择后会替换工作表默认 Domain；见 `page_assembler.py:1808-1823` 与 `hierarchicalWorksheetDomainTabs.ts:28-32`。层级范围内的 `hierarchy_scope` 也按字段值形成替代集合 | 每个可切换范围必须自洽并显式包含必要的固定业务条件，不能假定原 Action Domain 会自动叠加 |
| 行内编辑限定模型 | `HierarchicalWorksheet.vue:420-429` 只有工程量清单模型允许行内补丁编辑 | 工作表可普遍复用于导航、列表和详情，但“任意字段可直接行内编辑”不是现成通用能力 |
| 多项默认分组/筛选差异 | 普通列表与分析查询消费规则不同 | 入口若依赖这些能力，先选对视图并完成对应消费验证 |
| 视图属性不等于端到端可用 | Tree Form 等解析器能够识别多项属性，但不同呈现器可能只消费子集 | 列汇总、装饰、条件列隐藏、行内编辑、批量编辑、Widget 和复杂视图必须按能力原子登记状态 |
| Context 不创造业务逻辑 | 没有消费者解释的键不会产生持久化或服务端执行语义 | 不能把审批、自动生成、状态流转或计算规则写成 Context 愿望 |

### 4.6 正式入口数量已经闭合，策略与验收表仍需逐字段对账

`make verify.frontend.business_entry.matrix.universe` 在基线上直接给出：

| 入口类型 | 数量 | 来源 |
| --- | ---: | --- |
| Action 承载入口 | 143 | `docs/product/frontend_business_entry_acceptance_v1.csv` |
| 独立场景入口“角色首页” | 1 | `config/frontend/role_surface_exposure_declarations_v1.json` |
| 正式入口合计 | **144** | 与 `formal_business_product_menu_policy_v1.json` 一致 |
| 缺失、重复、额外入口 | 0 | `verify.frontend.business_entry.matrix.universe` |

因此，之前关于“策略有 144 个、验收表只有 143 行，缺少第 144 行”的判断是错误的，
现予撤回。验收 CSV 只承载 143 个 Action 入口；角色首页由独立 Scene 入口承载，并且已经
纳入同一 144 单元宇宙。无须补造第 144 条 Action 行。

但数量闭合不能证明入口事实一致。以正式菜单策略的受管 `menu_groups` 与验收 CSV
逐项比较，仍有下列差异：

| 策略与验收表差异 | 数量 | 当前对象 |
| --- | ---: | --- |
| Action 身份不同 | 1 | `menu_sc_product_scenario_business_config`：策略声明 `action_sc_product_scenario_business_scope`，验收表记录 `action_sc_product_scenario` |
| 菜单名称不同 | 3 | 项目驾驶仓/项目看板、系统用户/人员档案、企业设置/企业初始化 |
| 所属中心不同 | 5 | 供应商档案、客商黑名单、材料入库、材料出库、材料退货：策略归供应链与资源中心，验收表归项目中心 |
| 模型不同 | 0 | 无 |

这些差异必须分别回到正式菜单策略、验收表和实际生效事实确认，不能因为入口数都是 144
而认定页面代理、办理动作、权限范围或显示名称一致。

## 5. 配置优先的采用规则

每个页面优化需求按以下顺序裁决：

1. 先用正式有效的 Odoo View 解决结构、字段、按钮和状态表达；
2. 再调整 Action、固定 Domain 和原生 Context 解决入口、默认范围和默认值；
3. 再调整 Search View 和检索 Context 解决检索、筛选、分组和排序；
4. 再复用已经承载的层级浏览、层级计划、工作表、Pivot 和 Graph 配置；
5. 只有上述路径存在可复现缺口时，才登记所属层的精准补齐；
6. 最终才考虑通用前端新能力；
7. 只有确实缺少业务事实、计算、校验或状态迁移时，才进入模型与执行能力建设。

前四级是本专题的日常产品页面优化主路径。任何候选至少记录：

- 正式入口身份、模型、Action、有效 View Set 和 Search View；
- 配置属于 `native` 还是 `platform_interpreted`；
- 当前固定 Domain、入口 Context、可切换范围和最终组合语义；
- 业务状态、办理动作、创建/编辑/删除范围和权限边界；
- 目标视图类型的已有消费状态、数据规模与分组稳定性；
- 采用后预期的页面行为、不会改变的业务结果和验证入口。

配置只能收窄用户可见能力并复用已有授权，不能扩大 ACL、记录规则、字段权限或业务资格。
同名、同标签、同字段文案均不能代替稳定业务身份。

页面优化还必须有明确的用户办理收益，例如减少入口选择、减少重复筛选、突出当前工作范围
或缩短常用办理路径。若现有原生配置已经正确、改变视图反而增加理解或操作成本，或者收益
无法被用户任务证明，**保留现状是合法的评审结论**。配置机会不能按“能否换一种视图”计数。

## 6. 长线批次路线

| 批次 | 单一目标 | 退出条件 |
| --- | --- | --- |
| `NVC-00` | 冻结整体方向、能力边界和入口事实 | 修正数量判断，登记 144 入口内的字段差异，并保留后续只读审计边界；不修改运行时 |
| `NVC-01` | 建立原生配置能力矩阵 | 每项能力都追踪声明、契约、呈现、执行和证据；登记首次丢失位置、前置条件与终态，不在本专题建立平行机制 |
| `NVC-02` | 建立 144 个正式入口的配置机会清单 | 每个入口明确用户办理收益、优化价值、候选配置路径、依赖、风险和保留现状条件；不能只登记“可以换视图” |
| `NVC-03` | 建立已证实的能力缺口台账 | 只登记已有原生事实、明确业务需求和可复现消费差异；写明首次丢失位置、责任层、既有原生配置尝试和复验条件 |
| `NVC-04` | 完成三到五个代表性配置试点 | 证明用户办理体验得到改善，同时业务结果、写入回读和权限范围不变；保留现状也必须成为可接受的评审结论 |
| `NVC-05` | 按页面类型逐批复制 | 按已验证页面类型分批复用通用配置，只精准验证候选差异；未达标或收益不足的类型不强制推广 |

`NVC-01` 至 `NVC-03` 是下一项只读审计任务的三个必需交付；`NVC-04` 必须在前三项给出
可执行结论后再开始。现阶段不承诺任何业务入口已经完成安装态和浏览器验证。

`NATIVE-VIEW-CONFIG-01A` 的三项只读结果见
[审计目录](../../audit/native-view-config-01/README.md)、
[原生配置能力矩阵](../../audit/native-view-config-01/native_configuration_capability_matrix_v1.md)、
[144 个正式入口配置机会清单](../../audit/native-view-config-01/formal_entry_configuration_opportunities_144_v1.csv)
和
[已证实契约与消费缺口台账](../../audit/native-view-config-01/proven_contract_consumption_gap_ledger_v1.md)。

### 6.1 业务信息展示与正式单据输出扩展

在 `NVC-00` 至 `NVC-05` 的配置采用路线之外，本专题增加业务查阅和正式单据输出两条
同源表达链路，不建设另一套只读表单或 PDF 排版机制：

| 批次 | 单一目标 | 退出条件 |
| --- | --- | --- |
| `NVC-FORM-01` | 审计只读详情的原生能力闭环 | 逐项追踪入口呈现意图、原生 View 声明、Contract V2、通用前端和可执行动作；登记首次丢失位置，并区分呈现模式与权限只读 |
| `NVC-FORM-02` | 完成项目立项、合同管理和付款申请展示试点 | 优先使用原生 Form View 与现有契约消费能力；缺少通用能力时回到所有层补齐，不建立业务专用详情页 |
| `NVC-PRINT-01` | 审计原生 QWeb Report 完整链路 | 盘点安装库中的 `ir.actions.report`，核实视图绑定、动作语义、Contract V2、受控执行、文件交付、纸张与 PDF 运行环境及授权边界 |
| `NVC-PRINT-02` | 完成付款申请正式打印闭环试点 | 原生 QWeb 模板和报表动作经场景与 Contract V2 交付到前端，完成预览、下载、打印、多页中文、一致性及权限反例验收 |

“打印当前表单”通过浏览器打印当前可见的原生表单，未保存时标明草稿，无需 QWeb 报表。正式单据由已授权的原生打印绑定和有效 QWeb 模板提供。Contract V2 承载动作身份，服务端在渲染前重新校验所选记录。

这四项是现有 NVC 路线的扩展，不替代 `NVC-00` 至 `NVC-05`。它们继续遵守同一条证据链：
原生声明 → 场景与授权 → Contract V2 → 通用前端 → 实际执行与回读。当前源码审计见
[原生业务展示与正式单据输出：NVC-FORM/NVC-PRINT 源码审计](../../ops/iterations/native_business_output_01_source_audit_20261228.md)。

## 7. 优先评估方向

首批研究按下列顺序开展；下表是后续证据排序，不是本 PR 的实施承诺：

| 方向 | 可优先研究的现有路径 | 必须先回答的问题 |
| --- | --- | --- |
| 日常合同 | 原生 Search、默认项目分组、Tree/Form 与工作表 | Action 已在 `general_contract_views.xml:223` 声明 `search_default_group_project`；先证明该默认分组是否进入生效契约并被当前集合实际消费，再决定是否需要工作表 |
| 收入、支出合同 | 现有层级工作表 | 复用边界在哪里；关系分组同名、完整范围标签、数据规模、详情标签和办理动作是否成立 |
| 项目台账 | Tree、Kanban、Search 组合与默认入口 | 默认入口、卡片主字段、分组搜索、空状态和办理动作是否都来自生效 View |
| 税务报表 | Pivot、Graph、筛选和下钻 | 原生默认维度/度量、筛选、切换视图、下钻范围和金额口径是否由现行分析链交付 |
| 成本科目 | 层级浏览或层级计划 | PR #1369 合并后再评估既有层级配置作为复用样本，先核实父子关系、编码、权限和新增编辑动作 |

## 8. 后续验证口径

配置优先不等于降低验证责任。每个实际采用的页面至少回答四段事实：

1. Odoo 生效的 Action、View、Search、Domain、Context 和权限事实是什么；
2. 现有契约生产链是否完整携带这些事实；
3. 通用前端是否按契约实际呈现和执行，失败时是否显式停机；
4. 用户可读、可办的数据范围是否保持不变，写入和回读是否仍符合原业务规则。

页面验收按受影响入口和代表场景进行，不需要把本专题变成全量浏览器巡检。新增能力组合、
机制变化或无法证明依赖时只扩大无法证明的范围。文件存在、选择器出现、解析器能识别
或构建通过都不能单独证明页面采用成立。

## 9. 完成与回退

本长线专题完整完成时，应得到：

- 144 个正式入口均有基于同一权威来源的配置采用结论；
- 143 个 Action 入口与 1 个独立 Scene 入口始终作为同一 144 单元宇宙对账，字段差异有明确处置；
- 每项启用的原生配置或既有扩展配置均能追到真实消费者与受影响页面证据；
- 已用配置可以解决的问题不再建立专用页面、同义配置或前端特判；
- 不能由配置解决的真实缺口均进入有所有权的既有专题，不静默降级；
- 配置优化证明用户办理收益，没有改变原业务结果、授权范围或回读事实；无收益时允许保留现状。

本规划 PR 只包含文档和 `.agent` 计划记录。回退时删除该 goal、run、active-run 绑定和
双语计划文档即可；没有数据库、运行时配置或产品行为需要恢复。
