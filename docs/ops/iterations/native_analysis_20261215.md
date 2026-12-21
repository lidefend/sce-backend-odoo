# Odoo 原生透视表与图表接入专题

专题工作树为 `/home/lidefend/workspace/sce-backend-odoo-native-analysis-20261215`，分支为 `feature/native-analysis-20261215`，基线为主线 `6a09992ea248ca2ce9a69bd3f82028d6dbca878c`。首发使用阻断的修复与验收继续由 `fix/scene-entry-repair-20261213` 跟踪。

## ANALYSIS-01 资产核对和真实统计对照

| 核对范围 | 发现 | 证据 |
| --- | --- | --- |
| 主线原生视图 | 施工行业模块有 29 项透视、10 项图表，覆盖 30 个模型。 | 现有 NATIVE-SCENE 资产生成器按 XMLID 汇总并解析继承。源码输入指纹为 `2a85083ef8f1a8b0987331fca7303532edf69a1b80d3df418e582535e6bbe898`。 |
| 主线 Window Action | 38 个独立 Action 的静态视图集合含分析视图，37 个含透视，17 个含图表。 | 从合并后的 Action 及显式 View 绑定统计。一个 Action 可同时计入两种视图。 |
| 首发隔离安装库 | `615926990` 安装态有 29 个生效且由施工模块持有的透视视图、10 个图表视图。税务报表绑定透视、图表、列表，劳务分包报表另有详情。 | `.runtime/native-analysis-inventory/pilot-installed-observations.json`。安装回读属于首发修复候选，源码统计属于主线。 |
| 正式场景的原生汇总 | 劳务分包场景按生效 Action 域和调用人公司范围调用 Odoo ORM，按月汇总 21 条劳务事实，2026 年 2 月金额为 231。原生分组域回读同一范围得到 21 条。 | `read_group` 使用 `fact_date:month` 和 `labor_amount:sum`，原生月区间为 2026-02-01 至 2026-03-01。首发历史浏览器仅取第一页 20 条，同组显示 220。 |

39 个分析原生架构共有 197 处度量声明，4 处明确使用月粒度。10 个现行图表都声明柱状，其中 7 个显式声明堆叠。成本偏差率、项目毛利率以及资金日报的账户与银行余额已经列入行业口径核对。原始分组见 `.runtime/native-analysis-inventory/analytical-view-facts.json`。这些计数按生效 XMLID 与声明统计，用户实际可达范围继续由发布场景裁决。

原生统计读回证明现有事实可被 Odoo 正确聚合。它不代表自定义前端的统计执行、透视或下钻已达到首发成熟度。综合成本和资金日报等入口的事实来源继续由首发 RELEASE-10 跟踪。

## 通用执行与表达

1. 现有发布场景及 Action View Set 负责入口、顺序和搜索视图。P0 扩充现有 Contract V2 的 `pivotProfile` 和 `graphProfile`，交付行列轴、日期粒度、允许的度量与聚合、度量默认值、格式、图型、堆叠及下钻设置。图表的原生默认活动度量是 XML 最后声明的可见度量，缺省为计数。透视可有多个活动度量。 [Odoo 17 视图](https://www.odoo.com/documentation/17.0/developer/reference/user_interface/view_architectures.html#graph) · [图表原生解析](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/graph/graph_arch_parser.js#L44-L87) · [透视原生解析](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/pivot/pivot_arch_parser.js#L15-L63)。
2. P0 提供一个分析查询入口，现阶段名称用 `api.data.aggregate` 讨论。请求使用场景、发布版本、视图以及在契约中声明的维度、粒度、度量标识。服务端从已发布目标解析 Action 和模型，复用当前筛选、记录作用域、字段权威与权限解析。客户端提供的筛选只能收窄范围。执行以调用人身份和原生记录规则为准。读者不能用客户端传入的模型、Action、任意字段或操作符决定授权。
3. 用原生 `read_group` 执行多维聚合，延用既有 ORM 环境与用户时区。结果交付稳定分组键、显示值、各度量、行列边际及全范围总量、受管下钻身份。分组分页和展开以完整查询统计为基础。平均值、去重计数和比率的边际统计由服务端按正确粒度计算，不能从显示中的子组相加。分析视图直接取分组结果，点开下钻时再调用已发布列表或表单。 [原生 Pivot 的 ORM 调用](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/pivot/pivot_model.js#L971-L982) · [原生 Graph 的 Web ORM 调用](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/graph/graph_model.js#L442-L473)。
4. 透视前端依发布行列轴组织单元格，现有 ScTable 先评估分层表头、固定合计和展开的适用性。图表复用 ChartDatasetPanel 和 ECharts 适配器，先覆盖柱状、折线、饼图及堆叠配置。自定义前端遵循契约度量和图型，不从明细记录推导经营指标。点击单元格或序列后，平台重新按当前作用域验证下钻目标，源报表搜索与筛选上下文保持可回读。
5. P1 通过原生字段、来源投影与度量定义承担统计语义。例如比率按汇总后分子分母、余额按指定时点，跨币种、跨计量单位及非存储字段只能使用已声明的转换或计算口径。平台提供通用执行，不替行业选择聚合口径。

### 首个服务端批次的复用边界

| 现有实现 | 分析执行的接入要求 |
| --- | --- |
| `ui_contract_v2_authority.resolve_scene_native_request`、`scene_native_target_admitted` 和 `resolve_scene_delivery_envelope` | 从发布场景提取 Action 与允许的视图，校验公司交付资格和版本。菜单存在时按发布证据裁决，独立办理仍使用已发布的 Action 身份。分析执行和页面契约复用同一事实。 |
| Contract V2 的原生 Action 和搜索投影 | 取生效的固有域和查询上下文，再合并已声明的用户筛选。域中的字段也要经过验证，避免未授权字段成为统计筛选条件。 |
| `project_context.apply_business_scope_domain` 和调用人 ORM 环境 | 同一公司、项目和记录规则应用到单元格、边际合计、总计及下钻。下钻时从当前发布版本和用户范围重新求交集。 |
| `ApiDataHandler` 的数据校验与原生分组 | 复用字段和数据范围校验。现有 `_op_list` 自带明细分页，分组摘要只覆盖首个分组。透视和图表共享完整分组执行，并用原生分组范围处理日期和空分组。 |

第一批验收对同一发布场景比对原生 ORM、聚合回执和最终渲染金额。双月份用来区分行、列与总计，另一公司和非授权项目用于验证范围，原生权限不足的度量必须在执行前拒绝。不同权限下复验同一场景，并用普通浏览器入口验证换视图和下钻仍使用原筛选。

## 执行批次与验收

| 批次 | 交付 | 关闭条件 |
| --- | --- | --- |
| ANALYSIS-01 | 源码资产、两项安装态试点及原生聚合能力核对 | 当前基线静态盘点与首发隔离库试点证据已记录。剩余行业来源和指标口径按后续批次逐项核对。 |
| ANALYSIS-02 | P0 服务端聚合及查询准入 | 同场景验证超一页、分月份、完整总计、跨公司与跨项目、停用场景与旧版本、未授权字段与度量。 |
| ANALYSIS-03 | 生效的 Pivot、Graph 和搜索契约 | 核对原生默认度量、行列轴、粒度、图型、堆叠、字段元数据、格式和下钻声明。 |
| ANALYSIS-04 | 透视表表达与交互 | 行列交换、多级展开、度量切换、小计总计和下钻通过非加总度量案例。 |
| ANALYSIS-05 | Graph 接入 ECharts | 默认与可选度量、柱状堆叠、折线、饼图、负值和图例与契约一致。 |
| ANALYSIS-06 | 搜索、切换与下钻联动 | 当前公司、项目及筛选随视图切换保留。下钻数据与授权后的分组口径一致。 |
| ANALYSIS-07 | 行业语义回读 | 税务与劳务优先；综合成本和资金日报等来源齐备后再验。核对非加总、多币种、时点与口径。 |
| ANALYSIS-08 | 产品验收与证据 | 精确源码配对安装态事实与自定义前端办理。成熟的入口按现有发布门禁晋升。 |

首个服务端试点使用现有税务和劳务分包 XML 与生效发布场景，从两者各选择一个原生存储度量和已声明月度维度。先输出全范围分组和原生范围可重建的下钻结果，再完成前端分析交互。汇总契约尚未实现的报表保持待验状态。

### ANALYSIS-02 首个执行协议

P0 `smart_core` 的 `api.data.aggregate` 负责通用执行。P1 报表只提供既有原生视图、字段、动作和统计事实。变更范围是显式调用分析查询的已发布 Pivot 或 Graph，既有明细查询、图表驾驶仓和报表原生声明沿用原路径。安装态唯一门槛的对账断言使用税务和劳务两个试点。远端 PR 和主线定时 CI 分别承担集成与发布核验。

请求使用 `scene_key`、`view_type`、原生分析声明的 `query_revision`、`dimensions` 与 `measures`。可用 `filters` 依据已声明维度收窄查询范围，`project_id` 收窄已接管项目范围的报表，`offset` 和 `limit` 控制分组翻页。全范围总计独立执行，分组页大小不影响总计。下钻使用同一筛选和分组页提交 `drilldown` 分组标识，由服务端重新取得原生分组域，再读取一页记录 ID 和范围计数。

试点阶段继续跟踪完整搜索视图筛选、行列小计、动态维度粒度、下钻页面和报表特有指标。多币种现阶段会明确阻断无法证明统一币种的度量，行业换算及期末余额等口径在 ANALYSIS-07 对账。

`2b91346c3` 安装态唯一门槛通过。劳务报表在透视和图表都取得 23 条授权事实，合计 271。二月组下钻为 21 条，分组翻页仍保留全量总计。税务两个视图都取得本公司一条，合计 52。项目筛选、外公司排除、过期契约及未声明字段均已对账；安装态回执见 `.runtime/test-baseline/1797311695433580701/receipt.json`。

### ANALYSIS-03 原生默认布局与计数

39 个分析视图的原生默认语义对账发现，10 个图表里有 9 个的默认度量与当前取首项的前端实现不同。图表以最后声明的可见度量作为初始度量，缺省为计数。未显式指定堆叠时沿用原生的启用状态。税务图表的原生默认度量是销项税额，劳务分包图表默认是分包结算金额。[Odoo 图表解析](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/graph/graph_arch_parser.js#L44-L87) · [Odoo 图表默认值](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/graph/graph_view.js#L29-L44)

透视明确按 `type=row` 和 `type=col` 提取初始轴。工程量清单的六项无轴声明维度保留可选资格，初始显示度量总计。关系建议透视没有显式度量，原生默认使用记录计数。契约增加有效默认值、下钻开关及堆叠配置，查询复用原生记录数执行计数，并按视图禁用下钻。浏览器实际渲染、切换和完整搜索联动仍在后续批次。 [Odoo 透视解析](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/pivot/pivot_arch_parser.js#L14-L63) · [Odoo 透视默认度量](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/pivot/pivot_view.js#L28-L45)

`20d1cf29c` 的安装态唯一门槛通过。四种试点视图的月粒度、默认轴与度量、计数、堆叠及查询范围均纳入同一安装态对账。契约 Schema、页面组装和生命周期摘要已校验，Web 解码探针验证了汇总无维度以及关闭堆叠两种声明。回执见 `.runtime/test-baseline/1797312383651971619/receipt.json`。

下一批从现有 ActionView 预检完成后接入统计查询。分析模式直接消费聚合回执，视图切换、筛选和下钻继续使用当前授权范围。图表复用现有 ECharts 组件并接入契约的堆叠设置，透视的行列交叉、小计和总计分别取服务端结果。两条试点需用真实菜单和浏览器确认分析模式没有分页明细汇总。

### Web 分析首版接线

ActionView 在完成页面预检后按分析视图进入场景聚合查询。查询版本绑定生效分析声明、原生视图与 Action 固有范围。浏览器携带的页面上下文继续按各自权威处理。分析页面使用完整范围总计及当前分组页，按发布行列轴编排透视单元格，图表复用 ECharts 并消费默认度量和堆叠。浏览器只拼装分组的标签和布局。下钻沿用同一查询及分组标识，并按场景声明显示可用的详情入口。

原生筛选和收藏由服务端通过当前 Search Contract 查找，可以和项目范围、已声明字段的自定义条件合并。涉及额外原生筛选上下文、任意路径域、比较期或动态分组的情况仍需对应契约能力，页面会说明当前范围无法统计。小计、日期粒度调整及跨页交叉布局仍在后续批次。

`0a3c9f54d` 已完成同源码安装态与 Chromium 配对验证。劳务分包通过真实菜单打开透视，21 条合计 231，筛选和度量切换保持相同业务范围，下钻回读 21 条并从发布场景打开详情。分析期间没有发出该报表的分页明细请求，切回表格后恢复明细取数。税务透视和图表均核对到本公司金额 52，外公司样本被排除。 图表单元定位与下钻也已在真实浏览器通过。 回执见 `.runtime/test-baseline/1797313727576347197/receipt.json` 和 `.runtime/native-analysis-inventory/web-browser/browser-receipt.json`。

### 透视轴合计、转置和层级

`0016737d9` 已通过配对验收。透视请求的行列轴必须来自生效场景声明。统计以整条查询的公司、项目、记录权限和用户筛选为准。Odoo 分别计算可见行、可见列和全范围总计，前端使用分组身份对齐单元格。轴上一侧为空或等于完整分组时，直接复用已有汇总结果。翻页只影响显示的分组。日期桶比较使用原生起止边界。 [Odoo ORM 日期区间](https://github.com/odoo/odoo/blob/17.0/odoo/models.py#L2263-L2334)

安装态用劳务报表对账 23 条事实合计 271。只返回第一组时，项目行合计为 262，月份列合计为 231。平均值按完整范围分别计算为 262 ÷ 22 和 271 ÷ 23。两条实际菜单都确认行列合计。劳务浏览器复验转置、整轴层级展开和折叠、视图切换保留筛选以及下钻。两条报表分析期间对应分页明细请求均为 0。回执见 `.runtime/test-baseline/1797314331216342310/receipt.json` 和 `.runtime/native-analysis-inventory/pivot-browser/browser-receipt.json`。

### 日期粒度

`c46ffec37` 已通过配对验收。分析回执从已授权日期维度给出年、季度、月、周、日的可选值。前端提交所选粒度，执行入口使用 Odoo 的相应分桶。未选择的字段、非日期字段和无效粒度由服务端拒绝。改变粒度后，翻页回到首组，下钻继续使用同一查询粒度及范围。

安装态的劳务与税务透视、图表均核对年份分组、全范围合计及下钻。Chromium 中劳务透视按日显示 21 组，按月显示 1 组，授权金额始终为 231，图表可切换成年。税务透视切换成年后，本公司金额仍为 52，外公司金额继续排除。回执见 `.runtime/test-baseline/1797314704728200130/receipt.json` 和 `.runtime/native-analysis-inventory/grain-browser/browser-receipt.json`。

### 尚未通过的发布条件

- 透视逐分支展开、自选维度和度量以及完整轴分页待验收。当前整轴升降可在原生声明的层级之间切换。
- 分析执行暂未接管含 `search_default_*` 或原生 `group_by` 上下文的完整搜索语义。资金日报 Action 使用 `search_default_group_business_entity`，会命中分析默认筛选未接入的明确阻断。下一阶段要从发布的搜索契约解析原生分组意图，按原生视图语义应用到 Pivot 行轴或 Graph 分组。 [Odoo Pivot 搜索分组](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/pivot/pivot_model.js#L680-L698) · [Odoo Graph 搜索分组](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/graph/graph_model.js#L159-L181)
- 资金日报与综合成本的 SQL 模型调用空投影构造方法，待 RELEASE-10 补齐行业事实来源。资金日报余额指标还需明确按账户时点取数，跨日相加会改变业务含义。
- 项目成本偏差率和项目毛利率当前是普通 `Float` 字段，并被原生透视指定为度量。原生缺省求和会累加记录层百分比。成本预算投影还按项目、科目、WBS 和币种连接月度实际，同一份总预算会匹配多个实际月份。P1 需要先确定预算和实际的统一统计粒度，再由服务端按汇总后的分子分母计算比率。 [Odoo Float 聚合缺省值](https://github.com/odoo/odoo/blob/17.0/odoo/fields.py#L1377-L1379)

### 发布搜索默认值与分析分组

`7d0a3d4a2` 已完成同源码安装态和浏览器验证。生效 Search Contract 将普通筛选和分组分别放在 `filters` 和 `group_by`，均以各自的 `key` 为身份。分析入口在场景、公司和权限裁决后解析这些声明。命名默认筛选及普通字段默认值参与服务端域裁决，分组选择作为 Pivot 行轴或 Graph 分组。前端读取回执中的实际分组、行列轴和已应用默认筛选。 [Odoo Pivot 搜索分组](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/pivot/pivot_model.js#L680-L698) · [Odoo Graph 搜索分组](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/graph/graph_model.js#L159-L181)

安装库使用两项目、两个月份及外公司对照，劳务仍为 23 条、271，税务为本公司 52。额外断言验证声明的项目默认值只保留对应的 22 条事实，按项目分组保留同一总计，下钻绑定调用人、公司、原生分组、筛选与分组页，无法把旧分组身份用于新分组。未发布的分组键会拒绝执行。

浏览器在隔离库给实际劳务 Action 配置默认用工筛选和默认按业务层级分组，走真实菜单验证默认生效、下钻 21 条、恢复视图默认轴，以及选择按项目分组后切换图表仍保持 231。税务对照 52，两条报表分析模式均无分页明细请求。首轮回读发现分析执行误读了分组身份，随后 Chromium 复验定位了视图重建时的分组状态丢失。执行端改用发布的分组键，显式分组选择随场景导航传递。回执见 `.runtime/test-baseline/1797315795845949466/receipt.json` 和 `.runtime/native-analysis-inventory/search-browser/browser-receipt.json`。

当时待补的多个命名默认筛选 OR 分组边界，已在后续「原生多筛选组合」验收关闭。该项复用关系搜索在原生视图中识别组合分组的机制，使分析执行直接消费已发布的分组边界。搜索面板、比较期和动态收藏表达式也仍待接管。资金日报的默认分组机制已有试点证据，资金日报来源事实与余额时点仍需单独验收。

逐分支 Pivot 展开按父组及所在轴维护状态。下一步先由服务端在现有授权域内回读可见父组，再计算该父组的下一层和当前对侧轴的交叉组。总计和其他分支保留原始统计范围。 [Odoo Pivot 的分支展开与折叠](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/pivot/pivot_model.js#L413-L527)

### 透视分支和独立轴分页

`7a6a6eb2c` 完成行、列分支的验证。Web 在分支区使用同一个透视表渲染器，主表和其他展开分支保留各自结果。服务端按当前场景、公司、查询范围、轴身份和分组页回读可见父组，复用 Odoo 分组域查下一层。每页最多返回 25 个子组。下钻重新解析同一分支，父组、筛选或分组页变化时会拒绝旧身份。

安装库的两项目、两月份用例确认项目分支为 22 条、262。在主表仅显示二月时，可见交叉项为 231，父组小计仍纳入三月。列分支跨月回执为 231 和 31。另用 26 个日组验证子组分为 25 和 1，两页均保持原小计。真实菜单验证两层行展开、列展开与子组下钻 21 条，主表金额维持 231。配对回执见 `.runtime/test-baseline/1797316555348530327/receipt.json` 和 `.runtime/native-analysis-inventory/branch-browser/browser-receipt.json`。

`a96e8a3b7` 将行轴和列轴改为独立分页。数据库先取得当页行组、列组和各自完整统计范围的边际值，再聚合两轴窗口内的交叉项。每轴最多 24 组，空白交叉窗口仍显示行列标签和全范围合计。改变一轴的页码会保留另一轴的页码，并更新分支与下钻身份。

安装库核对列轴从 24 组翻到余下 2 组，行轴身份和全范围总计一致。Chromium 使用 26 个项目、26 个月份的稀疏对角样本。只翻行轴时显示剩余 2 行、首屏 24 列及 0 个交叉组，再翻列轴时显示 2 个交叉组，三个窗口的合计均为 52。劳务与税务真实菜单同时复验原生搜索、分支、隔离和下钻。配对回执见 `.runtime/test-baseline/1797316870098039701/receipt.json` 和 `.runtime/native-analysis-inventory/axis-browser/browser-receipt.json`。

### 透视布局自选

`a3bd5dda7` 已通过配对验收。维度和度量的可选项来自已发布的 Pivot 声明，由服务端按调用人的字段权限和可执行聚合规则投影。可在两个轴上添加、移除及调整维度顺序，至少保留一个度量。当前搜索分组拥有轴布局时，仍可切换度量。布局自选属于当前分析页面，恢复视图设置后重新采用原生默认轴和度量。 [Odoo 字段权限](https://github.com/odoo/odoo/blob/17.0/odoo/models.py#L3173-L3201)

安装态用两项目、两月份和公司对照验证自选维度、计数、分支、下钻和越界拒绝。浏览器用 26 个项目、26 个月份的同一稀疏样本，在第二个轴窗口修改为项目和劳务/分包单位，选中劳务金额与原生计数。行列回到首个窗口，总金额 52、26 条。项目分支小计为 2、1 条，下钻同样为 1 条，恢复设置后保留同一统计范围。回执见 `.runtime/test-baseline/1797317432184084341/receipt.json` 和 `.runtime/native-analysis-inventory/config-browser/browser-receipt.json`。

### 当前透视窗口 XLSX

`30545bf55` 已通过配对验收。导出在当前场景、公司、筛选、分组和轴分页条件下重新执行同一分析查询。工作簿包含当前窗口的单元格以及服务端计算的全范围合计。分支导出使用当前分支、所在轴和分支页的条件，工作簿总计采用完整父组口径。 [Odoo 原生透视导出语义](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/views/pivot/pivot_renderer.js#L145-L163)

安装态检查 XLSX 内容、当前轴窗口总计、分支小计和不可导出的请求。浏览器实际下载并核对了主窗口总金额 52 与项目分支 2，两条报表继续只读取分析聚合数据。回执见 `.runtime/test-baseline/1797317844131924798/receipt.json` 和 `.runtime/native-analysis-inventory/export-browser/browser-receipt.json`。

### 原生多筛选组合

`5d9d79133` 复用原生 Search View 遍历投影筛选组边界。普通相邻筛选同组，原生分隔符、字段、分组节点和搜索分组标签确定边界。关系候选查询与页面搜索共用原生遍历。发布时保留筛选身份和组合组，运行时只接受当前场景已发布的筛选键。组内取并集，组间取交集，再与 Action 固有域、公司、项目和 ORM 权限取交集。默认命名筛选和显式组合遵守同一规则。 [Odoo Search View 的分组解析](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/search/search_arch_parser.js#L87-L101) · [Odoo Search Model 的域组合](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/search/search_model.js#L1555-L1591)

安装态在真实劳务 Search View 的继承配置中加入跨组日期条件。选择劳务和分包两个同组筛选时，保留 23 条、271。叠加跨组筛选后得到 2 条、40，下钻和 XLSX 对账一致。另核对按 Action 默认筛选组合执行、清除后的范围、未知及重复筛选键、旧下钻身份拒绝。浏览器从真实菜单验证同组 231，叠加日期后为 7 条、77，切换图表保留组合，下钻 7 条，工作簿合计 77。两条试点仍保持公司隔离，分析期间未发出分页明细请求。

普通筛选组合已关闭，多个选择随同一场景的透视和图表导航保留。原生日期筛选已经有日期字段与原生属性投影，关系候选查询也已有时区边界和周期计算。接下来复用这段执行语义，并按已发布 Search View 接入搜索面板与比较期。安装态回执见 `.runtime/test-baseline/1797318434635332452/receipt.json`，浏览器回执见 `.runtime/native-analysis-inventory/multi-browser/browser-receipt.json`。

### 原生日期周期

`b9bef1357` 直接消费发布 Search View 的日期字段与 `default_period`。分析页展示服务端返回的周期选项与当前选择，只传筛选键和周期键。日期边界由服务端计算，透视、图表、下钻和 XLSX 共用生效域。关系候选与分析共用周期校验和日期计算，跨时区按当地月初转 UTC，采用包含起点的半开区间。 [Odoo 17 日期范围实现](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/search/utils/dates.js#L130-L215)

安装态用劳务 Search View 的日期筛选对账。参考日期 2026 年 3 月 20 日，原生默认上月为 21 条、231，切换本月为 2 条、40。旧下钻身份以及未知、重复、空和跨筛选的周期键被拒绝。浏览器沿真实菜单验证上月 6、两月 21、本月 15，本月下钻 1 条、XLSX 合计 15，切换图表保留周期，清除后恢复 3 条。日期与日期时间对照包含跨夏令时边界。普通筛选组合和两条报表的公司范围回归通过。首轮浏览器复验发现聚合查询后日期选项自动收起，后续改为由页面保留展开状态，并回读连续选择、反选和清除后的展开状态。

安装态回执 `.runtime/test-baseline/1797319743417971218/receipt.json`。浏览器回执 `.runtime/native-analysis-inventory/date-browser/browser-receipt.json`。本批关闭 Pivot 和 Graph 的原生日期周期。搜索面板的原生字段已进入 Search View 投影，分析端仍缺候选取值、计数和当前选择执行。关系候选查询现有范围方法可复用，面板类别与多选筛选之间的域需要分别裁决。比较期及行业指标口径仍继续跟踪。

### 原生搜索面板的平面筛选

`dd3981f90` 读取发布 Search View 的面板位置、视图范围及单选和多选声明。服务端以场景、公司、项目和原生权限为候选边界，通过原生范围方法分别执行类别和多选取值与计数。每项计数排除该项自身选择并保留其他条件。选择在统计前落入同一授权域，聚合、下钻和 XLSX 复用结果范围。前端传面板身份和候选键。 [Odoo Search Panel 的类别与筛选执行](https://github.com/odoo/odoo/blob/17.0/addons/web/static/src/search/search_model.js#L1385-L1447)

安装态在劳务报表继承视图验证两个授权项目计数为 22 和 1，外公司项目和未发布面板键被拒绝。选中第二个项目后得到 1 条、合计 9，下钻和 XLSX 与此一致。覆盖显式清除 Action 默认值、旧的下钻身份拒绝、跨面板计数及两个项目多选。浏览器由真实菜单读取 26 个候选项目，各项目计数为 1。选中两个项目及用工类别后合计 4、下钻 2 条、XLSX 合计 4，切换图表保留选择，清除项目后恢复 26 条。之前的普通筛选、日期筛选和公司范围回归继续通过。

首轮安装态回读定位到模型级搜索视图与 Action 生效搜索投影之间的结构丢失，现已在 Action 投影源补齐，并阻止备用投影覆盖其面板。

本批关闭平面单选和多选。同一视图内筛选声明的结构修订已在后续「分析查询版本绑定」验收关闭。层级类别、分组多选、依赖域、扩展候选和无上限面板仍明确标为未支持，比较期与行业统计口径继续跟踪。安装态回执 `.runtime/test-baseline/1797320398628239936/receipt.json`，浏览器回执 `.runtime/native-analysis-inventory/panel-browser/browser-receipt.json`。

### 分析查询版本绑定

`8053def3f` 将最终 Search View 投影中的筛选、分组、搜索字段和面板结构纳入分析查询版本。版本与页面交付复用同一搜索投影，保留 Action 与视图身份的既有绑定。用户收藏仍由运行时读取，统计域变化仍会改变下钻身份。首轮安装回读发现，同一事务内更新继承 Search View 时，原缓存以最新记录写入时间为准，继续返回旧投影。缓存源令牌现绑定所属模型的 Search View 定义，并跟随跨模型继承链。

安装库保持 Action、Search View、筛选键和维度身份不变，只将劳务日期条件从 2 月 15 日改到 2 月 1 日。透视和图表的旧统计、旧下钻与旧 XLSX 请求在执行前返回版本冲突。获取新版本后得到 23 条、合计 271，旧范围为 2 条、合计 40。将旧下钻身份与新版本混用仍被拒绝。真实菜单浏览器保留同一场景和筛选选择，缓存热态从 77 更新到 231，旧统计、旧下钻和旧导出均被拒绝。安装态回执 `.runtime/test-baseline/1797321325650472934/receipt.json`，浏览器回执 `.runtime/native-analysis-inventory/search-revision-browser/browser-receipt.json`。

层级面板后续使用原生范围方法取得父节点和汇总计数。关联字段的 `child_of` 展开走原生高权限路径，执行端还需裁决关联记录的读取范围，再与报表场景范围求交集。Odoo 的关系型 `any` 在普通多对一字段调用关联模型的原生查询规则，`auto_join` 走不同的分支，接入时要逐项验证。同一针对此层级的测试需要覆盖已授权父节点、不可读后代、分支计数和导出。 [原生面板层级与计数](https://github.com/odoo/odoo/blob/17.0/addons/web/models/models.py#L454-L522) · [Odoo 关系树域实现](https://github.com/odoo/odoo/blob/17.0/odoo/osv/expression.py#L819-L846)

### 层级搜索面板

层级面板直接消费发布 Search View 的多对一层级声明，复用 Odoo 的父节点、候选和汇总计数。范围计算先加关联记录读取规则，再由原生范围去掉断开的父链。用户选中父节点后，聚合、下钻与 XLSX 都使用同一批可读后代身份，并与公司、项目和报表记录权限取交集。浏览器按服务端父节点关系排列选项和计数。 [Odoo 原生层级范围](https://github.com/odoo/odoo/blob/17.0/addons/web/models/models.py#L618-L681)

安装态同一报表包含可读叶子、不可读直接后代、藏在不可读父节点下的可读叶子，以及跨项目和跨公司对照。选择父节点得到 2 条、合计 30，选择末端后得到 1 条、合计 11。伪造不可见节点和沿用旧下钻身份均被拒绝。真实菜单验证父节点与中间节点计数为 2、末端为 1；父节点下钻 2 条、工作簿合计 30，切换图表保持选择，清除后恢复报表授权的 5 条。

浏览器验收提交 `69ec0c5fb`，安装态提交 `da11e4d30`。两者的服务端源码及 ORM 验证输入一致，差异限于前端设计系统适配、交付门禁登记与文档。安装态回执 `.runtime/test-baseline/1797322199601716433/receipt.json`，浏览器回执 `.runtime/native-analysis-inventory/hierarchy-browser/browser-receipt.json`。集成预检同步补齐聚合 Intent 的发布目录与权威登记，分析控件和透视表迁入设计系统组合。依赖域、分组多选、扩展候选和比较期已登记为后续范围。

### PR #1271 R1 整改

已同步 #1270 合并提交 `ce5b04d0f`。下钻明细用独立分页参数与前后页回执，服务端每页重新复核已发布场景、公司、项目、筛选及分组身份，按 Odoo 记录 ID 稳定排序。前端每页读取 25 条，打开已授权的表单并携带分析返回路径。税务报表的场景增加同口径原生明细表单，字段范围沿用报表，劳务分包继续复用原有报表明细。

分析契约生产与消费要求名称、标题、字段类型，以及 Selection 字段的唯一枚举映射。页面与 XLSX 拒绝缺失的枚举标签和关系显示名称。无维度声明支持全授权范围总计，未声明显式度量时使用原生记录计数。安装态增加跨明细页、跨范围拒绝、统计组合和真实 XLSX 枚举标签断言。

Release L3 的诊断读取了实际 Odoo 日志 `.runtime/test-baseline/1797329035841764643/odoo.log`。原选择器运行 4 个方法，其中 `test_payment_reject_consumes_the_declared_reason_before_and_at_execution` 与 `test_payment_request_control_uses_the_same_contract_and_execution_boundary` 均在付款提交前置逻辑读取 `payment.request.amount` 时被字段 ACL 拒绝。合成提交者只有财务经办能力，生产财务经办角色同时具备项目资金金额读取能力。本轮仅对齐该测试身份，保留原验证方法与生产权限策略。

首轮 R1 浏览器从真实菜单复验。劳务分包同一分组的 26 条记录拆为 25 和 1，回翻保留原分组，第二页记录能进入原生详情并通过表单返回透视图。税务报表也完成详情往返，统计只包含当前公司事实。运行回执见 `.runtime/native-analysis-inventory/r1-browser/browser-receipt.json`。完整安装选择器的分析断言先通过，后续锁定菜单校验发现税务明细的原生 View Set 未同步到生成投影。已用 `contract.product_menu.generate` 重建两个发布版的锁定投影与校验和，并修正前端 lint 报出的搜索面板变量。

`abf36468c` 的分析安装态和浏览器采用同一提交及源码指纹验收，配对回执见 `.runtime/native-analysis-inventory/r1-exact-paired.json`。完整安装选择器通过，浏览器复验三项动作，包括下一页、在第二页打开详情以及从表单返回透视图。

Release L3 复跑进入了此前未到达的审批人工作项及表单投影。审批人的合成身份也缺少项目资金金额读取能力，分别在读取金额和生成审批按钮语义时暴露。实际日志见 `.runtime/test-baseline/1797330628176777620/odoo.log`。对齐经办和主管两个合成身份后，原有四个 ORM 用例均执行通过，断言、业务规则及生产授权保持原样。诊断回执见 `.runtime/test-baseline/1797330695872757356/receipt.json`。

### PR #1271 R2 布尔显示

独立复审关闭 S1-01、S1-02、S2-01 和 Release L3。R1 精确候选 `a683ba6aa` 的安装态与 Chromium 配对见 `.runtime/native-analysis-inventory/r1-delivery-paired.json`。GitHub Release L3 四个原有选择器通过，已回读候选提交、树和日志校验和。

S2-02 复用标准字段的 `boolean_true`、`boolean_false` 标签，页面与 XLSX 按生效搜索契约解析覆盖值。布尔维度、透视单元格、行列小计和总计分辨是、否及空。XLSX 的布尔度量保留 Excel 布尔类型。Graph 明确限制为数值结果，布尔字段的记录计数仍可绘制。零记录的布尔聚合在回执中呈现为空值。

安装态验证使用同一选择器直接验证 Odoo `bool_and`、`bool_or` 和真实 XLSX 单元格类型。Odoo 17 会把存储层 SQL NULL 的原生布尔分组归一为 False。本轮保留 Odoo 的原生分组定义，显示层按回执中实际存在的 JSON null、false 与 true 区分。

R1 的远端专业门禁还发现严格 Schema 解码器中的诊断字符串被字段键白名单提取。R2 将该处换为具体字段说明，保留解码拒绝、分析渲染器的错误码和既有守卫。

发布性能阻断独立登记。远端同环境控制版 `ce5b04d0f` 的付款申请新建表单中位数为 3692 ms，R1 `a683ba6aa` 为 4146 ms，均超出门禁的 1600 ms 中位数预算。R1 的 `ui.contract.v2` 条件读取中位数为 1218 ms，`api.onchange` 为 1999 ms。当前确认瓶颈在新建表单串行请求，现有证据尚不足以把差值归因于具体改动。R2 保留现行预算、复测规则和付款办理链，证据见 [同环境前端发布性能回执](https://github.com/lidefend/sce-backend-odoo/actions/runs/49520062409)。

候选 `e0a3529d6` 的布尔安装态与浏览器同源码配对，见 `.runtime/native-analysis-inventory/r2-final-paired.json`。远端原有 Release L3 四用例回执与精确提交、源码树和日志校验和匹配。

该候选的完整专业门禁还运行了原生视图解析器离线用例，发现 Search 的测试 XML 节点与真实 lxml 的哈希语义不一致，以及 Graph 会静默丢弃缺字段元数据的维度。补齐测试替身的节点身份哈希后，普通筛选与重复分组保留独立身份。Graph 仍滤掉已知的不支持分组类型，缺元数据的声明保留给 Contract V2 严格校验。真实 lxml 路径和不加载第三方包的替身路径均通过原有 61 个用例。

同次远端前端性能门禁采用现行同环境判定通过。付款新建中位数为 2962 ms，主线控制为 2997 ms，均高于 1600 ms 的绝对目标。随后的发布审计在结算合规字段与付款读取资格一致性守卫出现 8 个分组失败。用原样主线 `ce5b04d0f` 的文件独立重放了同一断言，复现相同的 8 个分组。该项单独登记，涉及结算字段可见性与付款读取授权。证据见 [远端前端发布门禁](https://github.com/lidefend/sce-backend-odoo/actions/runs/49523935607) 和 `.runtime/native-analysis-inventory/r2-main-settlement-guard.log`。

### PR #1271 R3 图标与日期分组

透视行列的排序按钮复用设计系统的 TDesign SVG。上移和下移保留带维度名称的无障碍标签及首尾禁用状态。Pivot 和 Graph 通过同一契约解析器读取已声明维度与原生日期粒度。严格解码拒绝未声明字段、非法粒度、非日期字段附加粒度，以及同一维度重复分组。空维度总计保持可用。请求携带字段身份，日期默认值继续由服务端原生视图和搜索声明裁决。

人民币断言移交第二条线。原样 Base `ce5b04d0f` 与 R2 候选 `be47d05de` 在 Node 22.17.0、ICU 77.1、CLDR 47.0、`LANG=LC_ALL=C.UTF-8` 下执行相同的 `collection_view_semantics_test.ts`，均在金额断言返回 `CN¥1,234.50`，断言期望 `¥1,234.50`。两版金额测试与一对多金额消费源码相同。实际默认语言解析为 `en-US`，同一 ICU 显式使用 `zh-CN` 返回期望值。第二条线需统一测试指定的语言与用户会话的格式化语义。回执见 `.runtime/native-analysis-inventory/r3-money.TmkMSV/`。 [原始前端门禁](https://github.com/lidefend/sce-backend-odoo/actions/runs/49527172049)

### 同步采购经理角色后的主线

同步主线 `2828c2409`。保留新增采购经理角色的入口投影，并保留税务报表分析下钻需要的表单视图。两个正式菜单策略文件逐字节一致，校验和根据组合后的内容重新生成，工程报告同步从源码刷新。

## 2026-12-21 主线同步与复评准备

- 保留全部 48 个已发布专题提交，将 `main@f5f091ecb2502765243681cd7bfafd5e255a24bd`
  合入为双父提交 `2b3ce275e2819cef77e942529ce4c573a6755ff0`，没有重写专题历史。
- 解决 21 个合并冲突，继续保留服务端原生聚合、查询版本、搜索面板、下钻和导出实现；
  主线新增的可打开记录资格等独立修复继续保留。分析空值统一复用
  `FIELD_VALUE_EMPTY_TEXT`，不再保留分析页私有文案。
- 重新绑定契约生命周期 Schema 哈希 `2073b100796a…`；R4 整改后组装缓存提升到
  `ui-contract-v2-demand-driven-snapshot-v303`，并按真实输入重新绑定摘要
  `2b3ddf68793f…`。
- 重算正式菜单策略校验和、重建四份统一页面契约样例与原生场景库存，并刷新工程生成报告。
- `verify.unified_page_contract.v2.schema`、`verify.backend.contract_lifecycle.authority`、
  `verify.unified_page_contract.v2.assembler`、`verify.native_scene.inventory.unit` 与
  `verify.frontend.action_surface_renderer_registry.unit` 通过。
- 唯一产品事实 ORM 为 `1/1 VERIFIED`，安装模板为 `smart_construction_scene`，回执为
  `.runtime/test-baseline/1797843987946847350/receipt.json`。
- #1313 的 goal/run 完成记录与 active-runs 解绑已并入本 PR，不单开收口 PR。
- 本候选保持等待独立复评，不执行合并或部署。

### R4 终审整改

- 列表、透视和图表共用单一筛选选择：单条件写入 `preset_filter`，组合条件写入
  `analysis_filters`；列表无法表达多条件时保留透视并显示明确阻断提示。
- 原生 Action 的 `context_today()` 改为 `fields.Date.context_today(env.user)`，与日期
  周期解析共用 Odoo 用户时区；覆盖跨月、跨年边界。
- 显式选择或清除筛选时不再应用 `search_default_*`，公司、项目、记录规则和场景范围
  继续作为强制执行范围。
- 分析机制路径发生变化时，配置事实范围显式携带 `native_analysis_required`，唯一 ORM
  在同一方法内实际执行并输出 `NATIVE_ANALYSIS_SCOPE`。
- 同一候选的隔离浏览器链路验证列表、透视、图表、记录数、金额、下钻、XLSX 导出与
  多条件切列表阻断，回执为
  `.runtime/native-analysis-inventory/r4-browser/browser-receipt.json`。

### R5 终审整改

- 分析日期粒度保存与请求读取复用同一搜索身份函数，单筛选统一规范为数组；Pivot 和
  Graph 在默认、单筛选、显式清空、组合筛选四种状态下都保留用户刚选择的日期粒度。
- 分析搜索面板与日期周期的路由解析收口到路由运行层。透视和图表之间继续保留这些
  条件；切回列表前检查普通筛选、面板和日期周期，无法表达时明确阻断，不再静默扩大
  查询范围。
- 路由查询、分析契约、Action View 路由 smoke、严格类型检查、lint 和前端契约基础守卫
  均通过。本地静态构建因工作树没有 `.env.dev` 未执行，已登记为环境缺口，由精确
  HEAD 的远端前端发布门禁覆盖。本轮只改前端消费与路由机制，产品事实与唯一 ORM
  输入未变化。

## Completion

- Batch: passed.
- Mainline: PR #1271 merged exact candidate
  `c82a60fe69f0ecc5e864d64f7af6854ef976fee4` against base
  `f5f091ecb2502765243681cd7bfafd5e255a24bd` as
  `5559323f7399406ab5e02e3185e5ba2df30f7a9b` at
  `2026-12-21T13:32:21Z`.
- Required checks on the accepted candidate: `public_guard`,
  `frontend_release_gate`, `professional_quality_gate` and
  `merge_policy_gate` all passed.
- Tree equality: the accepted candidate tree and merge-commit tree are both
  `43171d538d90a3f794d113cb170c9f76f93e273c`. The merge commit is an ancestor
  of `main` at `4a8f26162f6bc6f112ab3c493942685d339b7220`.
- Deployment: not run.
- User acceptance: not run; deployment and real-user acceptance require
  separate authorization.
