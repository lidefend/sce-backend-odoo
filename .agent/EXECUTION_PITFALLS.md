# Execution Pitfalls / 历史踩坑强制清单

- Schema: `sce.agent.execution_pitfalls.v1`
- Authority: repository-local execution guard; `AGENTS.md` and higher-priority policies still prevail.
- Reading entry: `make agent.pitfalls.read`
- Guard entry: `make agent.pitfalls.guard`
- Receipt: `.runtime/agent-pitfalls/<branch-key>.json`

执行体在修改代码前必须运行 `make agent.pitfalls.read`，完整读取本文件。
`make agent.run.resume`、`agent.run.begin` 和 `agent.run.record` 会校验当前分支
是否存在相同清单哈希的回执。清单更新、切换分支或回执提交不在当前历史中时，
必须重新阅读。

本清单只记录已经实际发生、已经定位根因、并需要防止重复发生的踩坑。新增条目必须
写明现象、根因、必须执行的规则、验证方式和来源证据，禁止只写笼统口号。

## 初始语料边界

本次初始基线审阅了仓库现有 488 个 run 记录和 690 份迭代/运维记录（约 11 MB）。
清单按“重复出现的共同根因”归并，而不是把每次单点故障复制成一条。初始状态收录
60 条高影响或已多次复发的模式；未被收录的一次性事件仍保留在原始 run 和迭代记录中，
后续再次出现时必须通过失败记录入口自动追加。

### PIT-001 — 契约事实不得在前端重新发明

- 现象：后端已经声明页面、字段、动作或权限后，前端仍按模型名、菜单名、角色或默认值二次推导，最终出现双重口径。
- 根因：把产品事实放进了前端实现，而不是回到 P0/P1/P2/P3 的声明载体。
- 必须：后端契约是唯一产品事实来源；前端只解释并消费契约。契约缺失或非法必须显式停机。
- 验证：删除或篡改契约关键语义时，前端必须报 `ContractGapError` 或进入明确缺口状态。
- 来源：`AGENTS.md`、`docs/architecture/native_view_reuse_frontend_spec_v1.md`

### PIT-002 — 平台控制库与租户库职责必须分开

- 现象：平台控制库安装行业模块，或租户库缺少行业模块；业务配置管理员登录后无法开始工作。
- 根因：把“平台内核环境”和“客户租户产品环境”当成同一个数据库职责。
- 必须：平台控制库只安装平台内核；新建租户库安装部署声明的完整产品/行业模块集，并分配业务配置管理员角色。
- 验证：租户库模块状态全部为 `installed`，管理员具备目标分组，数据库所有者是租户专属角色。
- 来源：`.agent/runs/LOCAL-PLATFORM-ONE-SHOT-VALIDATION-20261130/run.json`

### PIT-003 — 前端不得使用 Odoo `/web` 绕过契约

- 现象：自定义前端缺少能力时直接打开 Odoo Web Client，形成第二套交互和权限展示。
- 根因：把原生 Web UI 当成快捷入口，而不是把原生模型/视图/动作语义解析成 Contract V2。
- 必须：平台和产品页面统一走自定义前端与 `/api/v1/intent`；原生能力通过契约投影后消费。
- 验证：用户旅程的网络请求和路由中不得出现 `/web` 管理页依赖。
- 来源：`docs/architecture/ai_development_guard.md`

### PIT-004 — Odoo Selection 必须能被元数据反射

- 现象：Python 字段有选择值，但 `ir.model.fields.selection` 为空，契约随后报 `FIELD_DESCRIPTOR_CONDITIONAL_REQUIRED`。
- 根因：Odoo 17 静态 `fields.Selection` 使用 tuple，运行时可用但元数据反射不完整。
- 必须：静态 Selection 声明使用 list 或 `list(CONSTANT)`；动态 callable/string 选择除外。
- 验证：`ir.model.fields.selection` 行数正确，`fields_get()` 返回本地化选择项。
- 来源：`docs/architecture/backend_model_field_declaration_standard_v1.md`

### PIT-005 — 权限闭环必须覆盖菜单、动作、按钮和关系访问

- 现象：角色能看到菜单，却无法打开动作；能看到表单，却按钮不可执行；能读取主记录，却无法访问必要关系。
- 根因：只验证菜单可见性，没有验证角色声明能力到真实执行的闭环。
- 必须：每个产品默认角色按菜单、动作、ACL、记录规则、字段、按钮、关系和写入能力逐项闭环。
- 验证：用真实角色执行查询、打开、创建、修改、关系选择和代表性业务动作，并验证拒绝路径。
- 来源：`docs/product/formal_product_boundary_v1.md`

### PIT-006 — 场景层与配置事实层不得反向引用

- 现象：配置层事实引用了场景化动作，导致场景启用、按钮和事实配置互相分叉。
- 根因：没有区分“场景化交付层”和“配置事实层”的引用方向。
- 必须：场景引用事实；事实层只引用模型、视图、动作、权限等原生事实，不得引用场景动作。
- 验证：配置事实写入被场景动作引用时必须硬拦截；场景目标可反向约束事实配置内容。
- 来源：`.agent/decisions/contract-driven-runtime-authority.yaml`

### PIT-007 — 关系显示名必须由事实所有者提供

- 现象：动作上下文提供裸 ID，前端临时查询名称或直接显示数据库 ID。
- 根因：契约没有携带关系值所需的稳定身份和权威显示名。
- 必须：后端投影 `[id, displayName]` 或等价关系描述；前端不得按 ID 猜名称。
- 验证：合同、项目、默认值及下拉关系均返回权威显示名，跨公司越权名称被拒绝。
- 来源：`docs/architecture/backend_contract_boundaries.md`

### PIT-008 — 原生视图/动作/菜单身份使用 XMLID，禁止写死数据库 ID

- 现象：测试或适配代码写死 `view_id`、`action_id`、`menu_id`，模块重装后指向其他模型或不存在。
- 根因：数据库自增 ID 不是稳定的产品身份。
- 必须：产品事实使用 XMLID；运行态 ID 只从当前数据库解析，并由后端契约投影。
- 验证：全新数据库安装、模块升级和测试数据库重建后仍指向同一模型和语义。
- 来源：`addons/smart_construction_core/tests/test_native_view_permission_projection.py`

### PIT-009 — 契约装配输入变化必须失效缓存

- 现象：修改 assembler 后仍服务旧 assembled contract。
- 根因：缓存版本和输入哈希没有随产品源变化提升。
- 必须：assembler、handler 或其他输入变化时同步重钉 `ASSEMBLED_CACHE_INPUTS_SHA256` 并提升缓存版本。
- 验证：`verify.unified_page_contract.v2.assembler` 通过，守卫报告的新哈希与代码一致。
- 来源：`scripts/verify/unified_page_contract_v2_assembler_guard.py`

### PIT-010 — 修改源字节后必须同步内容绑定基线

- 现象：产品契约文件已修复，但来源哈希、生成清单或设计基线仍指向旧字节，远端门禁失败。
- 根因：把生成/声明基线当成普通说明文件，没有纳入变更闭环。
- 必须：产品源变化后检查所有内容绑定基线和生成证据，按所属入口重新生成或重钉。
- 验证：对应来源哈希守卫、生成证据 preflight 和精确 HEAD CI 均通过。
- 来源：`docs/architecture/p0_contract_producer_01/remediation_design.json`

### PIT-011 — Compose 变量必须有唯一职责归属

- 现象：共享 compose 新增变量后，无关 duty 因 env 文件缺少键而 fail-closed。
- 根因：变量只加进一个 profile，却没有声明哪个 duty 拥有它，或没有为无关 duty 提供明确空默认。
- 必须：每个 compose 变量要么属于 duty 声明和 env 模板，要么显式使用空默认并说明非该 duty 不消费。
- 验证：`validate_stack_surface`、duty identity 和完整 database-duty 门禁通过。
- 来源：`scripts/ops/daily_runtime_database_duty.py`

### PIT-012 — 新测试必须登记覆盖处置

- 现象：新增 Odoo 测试已执行，但测试覆盖注册表没有对应 group，远端专业质量门禁失败。
- 根因：新增测试只进入代码和运行日志，没有进入 coverage registry。
- 必须：新增测试 group 必须登记为 gated/on-demand/unwired 之一，并说明 gate、owner 和原因。
- 验证：`verify.test.coverage.registry` 通过且非零测试。
- 来源：`scripts/verify/test_coverage_registry.yaml`

### PIT-013 — 模块清单和角色清单属于部署声明

- 现象：前端或行业模块内硬编码租户应安装的模块和初始管理员组。
- 根因：把部署策略混入产品实现，导致不同环境和行业包无法统一配置。
- 必须：模块 profile、初始角色和客户扩展模块由受管部署配置声明，运行时注入租户开通流程。
- 验证：本地平台 env 与租户开通向导显示声明值；实际租户库回读一致。
- 来源：`config/tenant/module_sets.v1.json`、`config/ops/local_platform_control.v1.json`

### PIT-014 — 租户数据库不得长期归平台控制角色

- 现象：租户库创建后仍由平台控制 PostgreSQL 角色持有，生命周期和权限边界混在一起。
- 根因：复用平台控制连接角色完成初始化，却没有把最终所有权转移给租户角色。
- 必须：每个租户使用独立数据库角色，初始化完成后转移数据库所有权；租户角色默认 NOLOGIN、NOSUPERUSER。
- 验证：`pg_database.datdba` 和 `pg_roles` 回读符合租户命名及属性约束。
- 来源：`docs/governance/database_architecture_policy.md`

### PIT-015 — 原生模块源码只读

- 现象：为适配业务直接修改 Odoo `base`、`web` 或其他原生模块源码。
- 根因：把外部依赖当成本仓库可维护代码，导致升级和溯源失稳。
- 必须：原生模块只通过继承、声明数据、ACL、视图扩展、服务适配或本仓库契约层接入。
- 验证：差异中不存在原生 Odoo 安装目录或原生模块源码修改。
- 来源：`ARCHITECTURE_GUARD.md`

### PIT-016 — 数据准备与产品缺陷必须分类

- 现象：走查失败后直接把错误归咎产品，或直接用脚本补数据掩盖产品默认配置不自洽。
- 根因：没有区分 P0-P3 产品代码、产品默认数据、一次性夹具、测试工具和环境状态。
- 必须：先定位责任层；影响用户真实办理的默认配置自洽性属于产品面，一次性数据只能作为验收载具。
- 验证：失败证据包含首个有效根因、责任层、修复位置和回归目标。
- 来源：`docs/product/formal_product_boundary_v1.md`

### PIT-017 — 验收工具硬编码和工具过期不能冒充产品回归

- 现象：产品已迭代，验收脚本仍使用旧数量、旧路径、旧契约、旧数据库 ID 或旧角色数据。
- 根因：验收工具没有随声明和运行身份升级。
- 必须：先核对工具输入与当前契约/运行身份；工具问题在 P4 修复，不反向篡改产品语义。
- 验证：同一根因修正后，受影响断言在真实当前候选上通过。
- 来源：`docs/ops/codex_workspace_execution_rules.md`

### PIT-018 — 同因失败禁止盲目重跑

- 现象：输入未变化却反复重跑长门禁，结果相同且浪费时间。
- 根因：没有读取首个失败根因、没有记录失败分类和恢复事实。
- 必须：只有产品输入、工具输入或已证明恢复的环境前提发生变化后才重试。
- 验证：每次重试前存在明确根因、修复提交或环境恢复回读。
- 来源：`.agent/README.md`

### PIT-019 — 精确 HEAD 与运行态必须分别绑定

- 现象：本地通过就宣称远端通过，或部署版本/截图身份与候选 SHA 不一致。
- 根因：把源码候选、PR 集成、部署和用户验收四个状态混成一个“完成”。
- 必须：PR 检查绑定精确 HEAD；部署绑定实际服务版本；用户验收绑定实际环境、账号、数据和操作结果。
- 验证：每层分别报告 `candidate/head`、远端检查、部署 SHA 和用户走查证据。
- 来源：`AGENTS.md`

### PIT-020 — 不重复职责、不保留平行事实

- 现象：菜单、场景、发布、配置和前端各维护一套入口/权限/布局规则。
- 根因：职责边界不清或历史冗余没有根治，只做表面去重。
- 必须：一个事实只有一个权威；组合层只引用事实。重复职责必须从根本上剔除，不能长期保留兼容分叉。
- 验证：字段/动作/菜单来源可追溯到唯一事实，冲突时守卫失败关闭。
- 来源：`docs/architecture/backend_contract_boundaries.md`

### PIT-021 — 原生 QWeb 必须递归解析成语义契约

- 现象：遇到 QWeb 或嵌入式组件时，前端重新解析 XML、组件被标记为不可执行，或能力直接丢失。
- 根因：把 QWeb 当成前端模板，而不是后端解析、投影和契约化的原生事实来源。
- 必须：后端沿原生解析路径递归解析嵌入式组件，并投影为现有 Contract V2 可承载的语义结果。
- 验证：原生 QWeb 页面中的嵌入能力进入契约，前端无需 XML 解析即可完整办理。
- 来源：`docs/ops/iterations/native_qweb_semantic_unification_01_20261130.md`

### PIT-022 — 嵌入式组件不能形成不可执行占位

- 现象：组件出现在页面上但无法办理，或被降级成“展示占位”。
- 根因：解析器识别了组件名称，却没有把动作、字段、权限和交互语义完整投影。
- 必须：遇到嵌入式组件继续解析其视图、字段、动作和权限；不能表达时才显式登记能力缺口。
- 验证：嵌入式组件的原生办理行为可由契约消费并通过浏览器实际执行。
- 来源：`docs/ops/iterations/native_qweb_contract_01_20261130.md`

### PIT-023 — 场景与发布只能单向引用事实

- 现象：场景发布引用另一套场景动作，或发布层反过来修改事实语义。
- 根因：没有把场景目标、事实配置和发布记录拆成单向引用关系。
- 必须：场景目标引用事实；发布记录组合场景；事实层不得引用场景或反向消费发布动作。
- 验证：事实配置中不存在场景动作引用；发布变化不改变底层事实身份。
- 来源：`docs/ops/iterations/scene_product_02_enterprise_config_journey_20261120.md`

### PIT-024 — 工作台集合不能替代事实层

- 现象：普通业务对象为了做工作台而另建集合/场景事实，形成两套数据。
- 根因：没有先判断对象是否已有原生模型事实层。
- 必须：有事实层的集合只做场景组合和呈现；只有没有事实层的聚合工作台才允许场景级集合。
- 验证：工作台条目的数据仍来自既有业务模型、动作和权限。
- 来源：`docs/ops/iterations/scene_product_01_enterprise_base_config_20261120.md`

### PIT-025 — 动作 purpose 必须绑定具体 occurrence

- 现象：同一动作在多个位置使用时只声明一个业务目的，前端或后端猜不到当前按钮的语义。
- 根因：动作身份和页面出现节点没有绑定。
- 必须：动作语义绑定到具体 occurrence、容器和来源通道，不能靠动作 XMLID 或标签推断。
- 验证：同动作在多处出现时各自目的、可见性和主次关系独立且可回读。
- 来源：`docs/ops/iterations/frontend_shared_foundation_gap_audit_20260909.md`

### PIT-026 — 动作可用性只能有一个执行权威

- 现象：页面展示 allowed，后端执行又有另一套 guard，二者判断不一致。
- 根因：可用性投影与实际执行分别实现了相似规则。
- 必须：同一业务 guard 同时驱动契约可用性和真实执行；前端不得重新计算。
- 验证：允许与拒绝用例中，契约结果和真实执行结果一致。
- 来源：`docs/architecture/backend_contract_boundaries.md`

### PIT-027 — 路由授权只能有一个消费者

- 现象：菜单、场景、能力目录或前端各自生成可访问路由，导致重复入口或越权分叉。
- 根因：多个消费者共同解释路由权威。
- 必须：后端最终路由权威唯一生成，其他层只引用；未声明路由必须拒绝。
- 验证：新增或撤销入口只改变权威声明，前端和菜单不另算可达性。
- 来源：`.agent/runs/FE-CONTRACT-RUNTIME-02/run.json`

### PIT-028 — Action Contract 必须验证真实执行器能力

- 现象：动作描述很完整，但执行器只支持 Odoo 原生按钮，新增动作无法执行。
- 根因：只验证声明 schema，没有验证动作目标、参数、确认和回读由真实执行器承载。
- 必须：动作声明与执行器能力一起验收；不支持的 action target 必须显式失败。
- 验证：至少通过一个真实非原生动作完成 dispatch、权限二次校验和结果回读。
- 来源：`docs/ops/iterations/page-convergence-01/p4-collaboration-implementation.md`

### PIT-029 — 原生按钮和状态相位必须全覆盖

- 现象：视图里有按钮，契约中没有对应动作；或声明了不可达状态相位。
- 根因：只扫描了部分注册表或只做字符串匹配，没有按原生视图 occurrence 和状态集双向校验。
- 必须：所有原生按钮和状态转换都必须登记或显式退役；不可达相位和死条目必须被拦。
- 验证：覆盖守卫同时有正向清单和真实负例。
- 来源：`docs/ops/iterations/frontend_shared_foundation_gap_audit_20260909.md`

### PIT-030 — 页面只读不是独立产品配置

- 现象：契约或前端额外维护页面级只读，导致有权限的用户仍无法直接办理。
- 根因：把字段/动作/记录权限之外的页面状态误当成产品事实。
- 必须：业务只读来自 ACL、record rule、字段权限和动作资格；不得另建页面级只读事实。
- 验证：有权限用户进入表单即可直接编辑；无权限项由后端逐项裁剪。
- 来源：`.agent/runs/P0-NATIVE-ACTION-PERMISSION-CONTRACT-20261128/run.json`

### PIT-031 — 进入表单后不应再要求点击“编辑”

- 现象：用户已进入可编辑表单，仍要先点页面级编辑按钮。
- 根因：前端把页面模式、后端写权限和动作资格混成一个状态。
- 必须：前端根据契约允许状态直接开放输入；保存提交由动作契约和后端权限决定。
- 验证：有权限角色进入表单可直接填写、级联选择和保存；无权限角色显式只读。
- 来源：`docs/ops/iterations/fe_relation_interaction_01_20261117.md`

### PIT-032 — 关系字段可维护性来自权限与原生关系语义

- 现象：某个关系字段在页面可看不可选，或新建能力由前端硬编码。
- 根因：没有把 `no_create`、写权限、关系域和 active actions 统一投影。
- 必须：关系字段是否可维护由后端权限、原生字段语义和动作契约共同决定。
- 验证：可维护、只可选、不可新建、不可编辑和拒绝路径均有真实用例。
- 来源：`docs/ops/iterations/p0_relation_field_native_semantics_20261128.md`

### PIT-033 — 关系域和上下文必须由后端求值

- 现象：前端自行构造 domain，或关系弹窗忽略父记录上下文。
- 根因：原生关系表达式没有被解析和投影。
- 必须：关系 domain/context 由原生命令和后端估值输出，前端只传递用户选择和当前表单身份。
- 验证：父子联动、当前记录字段引用、复杂域和拒绝域均按服务端结果工作。
- 来源：`docs/ops/iterations/project_task_relation_domain_01_20261130.md`

### PIT-034 — 级联选择必须按值域和依赖刷新

- 现象：上级选择变化后，下级选项仍是旧值，或前后端枚举不一致。
- 根因：选择值域、依赖关系和刷新时机没有来自契约，而是前端局部缓存。
- 必须：选择元数据、依赖字段和刷新动作由后端契约声明；值失效时清空或提示必须显式。
- 验证：级联选择、默认值、空值和跨公司字典均有完整交互用例。
- 来源：`docs/ops/iterations/relation_select_official_driver_convergence_20260924.md`

### PIT-035 — 数据权限不能只靠菜单和界面隐藏

- 现象：财务等角色看不到项目，或能看菜单但关联项目数据缺失。
- 根因：把数据访问权限与菜单可见性混为一谈。
- 必须：角色数据权限由 model ACL、record rules、项目/公司范围和关系字段共同闭环。
- 验证：目标角色既能进入业务页，也能读取必需关系数据，越权记录仍被拒绝。
- 来源：`docs/ops/iterations/finance_role_data_read_default_20261128.md`

### PIT-036 — 平台管理员可视控制不得直接暴露底层菜单

- 现象：平台管理员或业务配置管理员看到大量底层模型和技术菜单。
- 根因：只按 ACL 投影菜单，没有经过场景发布和用户产品面的控制。
- 必须：底层能力先进入场景化发布，再按产品面和授权向用户暴露；平台管理员也不自动继承业务数据面。
- 验证：不同管理员看到的菜单数量、入口来源和业务数据范围均有权威解释。
- 来源：`.agent/runs/P0-PLATFORM-USER-NAVIGATION-PREVIEW-20261129/run.json`

### PIT-037 — 产品默认配置必须自洽

- 现象：默认角色能看菜单但操作失败，或初始化能完成但业务场景无法启用。
- 根因：产品代码、默认数据、角色能力和场景状态分别维护，从未做端到端自洽校验。
- 必须：产品交付前按每个默认角色全量校验菜单、动作、按钮、关系、数据权限和场景状态。
- 验证：全新安装后无需实施人员临时补数据即可完成代表性业务闭环。
- 来源：`docs/ops/iterations/daily_dev_mainline_product_acceptance_closeout_20261009.md`

### PIT-038 — 初始化状态与业务场景启用状态口径必须统一

- 现象：企业初始化页面已经可用，业务场景页面却显示“未启用”。
- 根因：初始化完成、场景定义、场景发布、租户启用和用户可见被混成同一个状态。
- 必须：分别声明初始化状态、场景定义、发布状态、租户启用状态和运行可见状态，并定义转换关系。
- 验证：完成初始化后场景状态、菜单、动作和页面可用性一致。
- 来源：`docs/ops/iterations/p1_enterprise_initialization_lifecycle_20261129.md`

### PIT-039 — 企业初始化是配置入口，不是另一套产品页面

- 现象：为初始化单独手写页面和动作，未复用原生模型、视图、向导和权限。
- 根因：把初始化误当成前端专题，而不是事实层配置流程。
- 必须：初始化使用原生模型、视图、动作、向导和权限；前端只消费契约。
- 验证：初始化所有步骤可在自定义前端完成，且底层事实与原生视图一致。
- 来源：`docs/ops/iterations/enterprise_initialization_route_authority_20261128.md`

### PIT-040 — 审批链必须作为用户可维护的配置数据

- 现象：验收只准备单一审批链，无法证明用户能定义审批节点、岗位、条件和顺序。
- 根因：把审批链当成代码或夹具，而不是低代码配置事实。
- 必须：审批步骤、节点、岗位、条件和金额范围由用户通过配置工作台维护并在运行时生效。
- 验证：用户自定义审批链后，业务提交、审批通过和拒绝路径按新链执行。
- 来源：`docs/ops/iterations/system_permission_roles_20261019.md`

### PIT-041 — 草稿所有权和批次身份必须唯一

- 现象：设计器或表单读取了不是本入口打开的草稿，或同一草稿被多个页面复用。
- 根因：草稿身份只按模型/用户，不绑定入口、动作、视图、配置版本和批次。
- 必须：草稿键必须包含入口和表单身份；恢复、丢弃、提交都校验当前批次所有权。
- 验证：跨入口隔离、重复打开、过期草稿和用户切换均有拒绝或恢复用例。
- 来源：`docs/ops/iterations/close_03_project_intake_draft_restore_20261119.md`

### PIT-042 — 草稿规范化不等于业务提交

- 现象：保存草稿后显示“提交成功”，或草稿值没有经过原生规范化。
- 根因：混用了草稿保存、记录持久化、业务提交和审批提交四种语义。
- 必须：分别声明草稿保存、记录保存、提交和审批动作；草稿保存不得伪造业务状态变化。
- 验证：草稿可恢复，正式提交仍执行业务 guard 和审批链。
- 来源：`docs/ops/iterations/fe_convergence_fe03_draft_submit_20261113.md`

### PIT-043 — onchange 字段规格必须来自原生视图

- 现象：同名字段在不同视图类型或动态节点中类型不同，前端统一按一个模型字段处理。
- 根因：忽略了原生视图字段规格和 onchange 的 occurrence 身份。
- 必须：onchange 规格绑定到实际视图、字段类型、容器和 occurrence，不能只按字段名缓存。
- 验证：同字段在多视图、多子表和不同 widget 下各自返回正确结果。
- 来源：`docs/ops/iterations/product_user_gap_closeout_20261026.md`

### PIT-044 — 子表求值必须继承父表单上下文

- 现象：子表 onchange 无法读取父记录或同级字段，或读取了过期父值。
- 根因：只传递子行值，没有把当前父表、根记录和集合快照纳入求值身份。
- 必须：子表求值携带父记录、根表单和当前明细集合；变更后重新服务端求值。
- 验证：父字段影响子表、子表影响汇总、父子连续编辑和新增行均有用例。
- 来源：`docs/ops/iterations/product_user_gap_closeout_20261026.md`

### PIT-045 — 未保存明细必须使用稳定虚拟身份

- 现象：新增明细没有 ID，联动或定位把行当成已保存记录，导致丢行或错行。
- 根因：端侧位置、虚拟行身份和服务端记录 ID 没有分开。
- 必须：未保存明细使用稳定 occurrence/虚拟 ID；保存后再绑定真实记录 ID，不混用。
- 验证：连续新增、删除、排序、onchange 和保存过程中行身份保持一致。
- 来源：`docs/ops/iterations/product_user_gap_closeout_20261026.md`

### PIT-046 — 隐藏只读子列仍需消费 force_save

- 现象：子表隐藏或只读字段在保存时丢失，计算公式随后错误。
- 根因：前端把“不可见”等同于“不提交”。
- 必须：`force_save`、只读、不可见和提交语义分别由原生字段规格决定。
- 验证：隐藏只读、可见只读、可编辑和 force_save 组合均通过保存回读。
- 来源：`docs/ops/iterations/product_user_gap_closeout_20261026.md`

### PIT-047 — 已保存记录与草稿值不是同一事实

- 现象：详情页把草稿值当成已保存值展示，或保存后仍显示旧快照。
- 根因：没有区分持久化记录、规范化草稿和未提交用户输入。
- 必须：读取和保存分别声明来源；保存成功后重新回读权威记录，草稿状态单独管理。
- 验证：草稿恢复、保存成功、保存失败和冲突时各状态可区分。
- 来源：`docs/ops/iterations/onchange_draft_identity_roundtrip_20260924.md`

### PIT-048 — 查询、筛选、排序和分页必须在服务端完成

- 现象：前端只对当前页排序或筛选，却展示成全量业务结果。
- 根因：把客户端展示状态当成查询权威。
- 必须：筛选表达式、排序字段、分组、分页和总数由后端契约与查询服务返回。
- 验证：跨页、总数、分组、空结果和后端拒绝排序字段均正确。
- 来源：`docs/architecture/backend_contract_boundaries.md`

### PIT-049 — 列表展示配置不能改变授权与行身份

- 现象：管理员改列名、顺序、宽度或隐藏列后，行动作、权限和记录身份发生变化。
- 根因：展示配置被错误并入业务契约身份。
- 必须：列呈现与业务身份、权限、动作分开；配置发布只能改变已允许的呈现属性。
- 验证：改列后仍能打开同一记录、执行相同授权动作并保持冲突检测。
- 来源：`docs/product/formal_product_boundary_v1.md`

### PIT-050 — 默认值只能来自后端业务事实

- 现象：新建页面取数组第一项、当前用户或前端常量作为默认项目、类型、税率或币种。
- 根因：契约缺默认值后前端自行补值。
- 必须：默认值来自模型 `default_get`、动作 context 或明确业务声明；缺失就停机或留空。
- 验证：默认值、用户可修改空值、无默认值和非法默认都有用例。
- 来源：`docs/architecture/native_view_reuse_frontend_spec_v1.md`

### PIT-051 — 附件上传必须执行后端策略

- 现象：前端限制文件类型和大小，但 API 直传可绕过；或附件未绑定消息来源。
- 根因：只做端侧校验，没有消费服务端上传策略和附件关系。
- 必须：allowlist、大小、MIME、业务记录归属和 message_attachment_rel 均由后端执行。
- 验证：合法上传、超限、非法类型、越权下载、删除和消息关联均可回读。
- 来源：`docs/ops/iterations/business_collaboration_foundation_r1r2_20261129.md`

### PIT-052 — 消息、备注、关注者和通知必须分开

- 现象：评论型消息只保存正文就宣称已通知，内部备注出现外部接收人，关注者与单条通知混用。
- 根因：把 `mail.message` 持久化等同于完整协作和通知生命周期。
- 必须：消息、内部备注、关注者、单次接收对象和通知结果分别表达并执行。
- 验证：评论、备注、关注、提醒、失败通知和访问权限均有真实用例。
- 来源：`docs/ops/iterations/business_collaboration_foundation_r1r2_20261129.md`

### PIT-053 — include_audit 不是权限开关

- 现象：普通项目读取用户通过 `include_audit=true` 获得审计数据。
- 根因：把查询范围参数误当成授权判断。
- 必须：审计可见性由后端独立治理权限决定；客户端参数只能缩小查询，不能扩大授权。
- 验证：普通用户直调 API 仍被拒绝，授权角色正常读取。
- 来源：`docs/ops/iterations/collaboration_audit_authorization_20261129.md`

### PIT-054 — Bus 事件不是持久化事实

- 现象：前端把 Bus 推送内容直接追加到时间线，断开或重复事件后数据不一致。
- 根因：把实时传输层当成业务记录来源。
- 必须：Bus 只触发失效和刷新；消息、通知、附件和待办始终回读权威业务记录。
- 验证：掉线、重连、重复事件、跨用户事件和未授权频道均不产生伪记录。
- 来源：`docs/ops/iterations/collaboration_realtime_bus_poll_01_20261130.md`

### PIT-055 — 验证车道必须声明工具链能力

- 现象：需要 pnpm、Node modules、`tsc` 或 `origin/main` 的检查被接入不具备这些前置的 backend/governance 车道。
- 根因：只按文件名选择检查，没有声明目标真实依赖和车道能力。
- 必须：每个验证目标声明工具链、工作目录和环境前置；错误车道 fail-closed 或被重新路由。
- 验证：正确车道通过，错误车道在启动前拒绝而不是运行到中途失败。
- 来源：`docs/ops/iterations/daily_dev_mainline_product_acceptance_closeout_20261009.md`

### PIT-056 — 测试身份必须精确且不可手工拼装

- 现象：测试误用 demo/dev/acceptance 数据库、卷、端口或凭据，导致假通过或污染。
- 根因：手工组装环境身份或依赖调用者环境变量。
- 必须：每次测试使用登记的独立 project、database、volume、role 和 credential authority。
- 验证：运行日志和回执绑定精确数据库、dbfilter、模块、候选和清理结果。
- 来源：`docs/ops/codex_workspace_execution_rules.md`

### PIT-057 — 生成证据必须绑定内容和身份

- 现象：截图、报告或清单路径存在，但内容来自旧候选、旧环境或旧契约。
- 根因：只校验文件存在，不校验完整指纹、环境身份和生成输入。
- 必须：证据绑定候选 SHA/树、契约输入、运行环境和原始日志哈希；变化只失效下游证据。
- 验证：生成前 preflight、证据引用和精确候选检查一致。
- 来源：`AGENTS.md`

### PIT-058 — 并发和锁顺序必须有真实用例

- 现象：并发提交、审批或关系写入出现死锁、重复活动执行或丢更新。
- 根因：只验证串行 happy path，没有定义锁顺序、冲突返回和幂等身份。
- 必须：并发动作声明唯一锁顺序、幂等键和冲突结果，数据库约束与服务逻辑一致。
- 验证：双标签页、并发审批、并发创建关系和重放请求均有真实事务测试。
- 来源：`docs/ops/iterations/daily_dev_mainline_product_acceptance_closeout_20261009.md`

### PIT-059 — 关系创建能力必须与只读能力分开

- 现象：关系字段能选择已有记录，但不能新建关联；或只读用户仍能创建。
- 根因：把 many2one/many2many 的可读、可选、可创建和可编辑合并成一个布尔值。
- 必须：关系身份、选择范围、创建权限、写权限和 active actions 分开声明。
- 验证：读、选、建、写、删和递归子视图均有允许与拒绝用例。
- 来源：`docs/ops/iterations/relation_create_capability_boundary_20260924.md`

### PIT-060 — 页面验收必须覆盖完整用户业务闭环

- 现象：页面能打开、字段能显示，但用户无法完成新增、下拉、级联、维护、审批和后续查询。
- 根因：用“页面可达”替代“业务可办理”。
- 必须：以用户身份覆盖初始化、新建、选择、级联、保存、提交、审批、回看和拒绝路径。
- 验证：代表性场景从准备数据到业务结果回读完整成立，且不依赖人工改库。
- 来源：`docs/product/formal_product_boundary_v1.md`

### PIT-061 — 原生动作参数声明在规范契约投影中丢失

- 现象：真实 execute_button 拒绝业务动作的 query 和 patch 参数，报 MISSING_PARAMS
- 根因：runtime business action 声明 required_params，但规范 actionRuleList 组装未复制输入声明，旧专用意图绕过此缺口
- 必须：退役专用意图必须用真实规范契约驱动统一执行器；所有原生动作参数声明必须贯穿规范投影，禁止放宽未声明参数校验
- 验证：verify.unified_page_contract.v2.runtime; verify.native_business.execution.orm; 伪造身份和未声明参数保持拒绝
- 来源：.runtime/test-baseline/1796064104058194662/receipt.json

### PIT-062 — 审计输出在 Odoo 前置检查前被截断

- 现象：local.dev Odoo 未运行时执行 verify.workflow_contract.backend，audit.workflow_state.inventory 先把已跟踪的 sc_demo inventory 文档截断为空，随后才因 service not running 失败。
- 根因：Make recipe 直接在命令启动前用 shell 重定向写入最终文件，环境或执行失败不会恢复原文件。
- 必须：生成型跟踪文件必须先写同目录临时文件，命令成功后再原子替换；失败时保留原文件并输出明确的环境前置错误。
- 验证：失败命令后目标文件保持原 blob；成功命令后临时文件被替换且无残留；受管 git diff 不出现无关空文件。
- 来源：.runtime/test-baseline/1796087222173595678 and make/ci.mk audit.workflow_state.inventory

### PIT-063 — 关系字段验证不得按字段名合并 occurrence

- 现象：project_type_id 同时存在只读与可编辑原生 occurrence，测试用第一个只读 occurrence 覆盖同名可编辑 occurrence，误报 relation can_create 越权。
- 根因：验证代码和页面装配辅助逻辑把字段名当作全局身份，丢失了 model、subview scope 与 native occurrence 三层边界。
- 必须：关系权限必须按 owner model 和 occurrence 验证；字段级 relationEntry 仅在当前节点内收紧，不得由同名子视图或另一 occurrence 反向污染。子视图创建权限须同时消费 policies/capabilities 的 create 事实，edit=false 不得推断 create=false。
- 验证：make local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:TestProductCapabilityContractMatrix.test_all_product_action_controls_align_with_native_contract_facts
- 来源：.runtime/test-baseline/1796120279024817601/receipt.json; .runtime/test-baseline/1796120431239816944/receipt.json

### PIT-064 — 契约行为验收必须双向且区分只读与可编辑契约

- 现象：产品矩阵全部使用 readonly 契约，导致平台保存草稿动作从未进入测试；改看 editable 契约后又发现 contract-derived open_form 被错误标成 native row action，且业务/UI动作缺少统一声明边界。
- 根因：只验证原生到契约的单向覆盖，没有验证契约私有动作的来源、身份和语义；同时把只读投影误当成完整交付面。
- 必须：契约行为必须双向验证：每个原生 occurrence 必须在契约中可追踪，每个非原生动作必须有稳定身份、source channel、source trace；业务执行必须使用统一 actionSemantics 词汇。保存/提交等持久化行为必须在 create/edit 契约验证，contract 生成的导航不得冒充 native authority。
- 验证：make local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:TestProductCapabilityContractMatrix.test_all_product_action_controls_align_with_native_contract_facts; python3 addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py
- 来源：.runtime/test-baseline/1796121076751220256/receipt.json; .runtime/test-baseline/1796121246042416720/receipt.json

### PIT-065 — 页面级状态必须是多事实交集而不能只读单一静态声明

- 现象：原生表单已声明 edit=false，但只读能力只在列表类视图收紧，表单仍可能以 write=true 进入前端；页面级只读没有被完整表达。
- 根因：把模型权限、View capability、动作 context 与 render profile 分开判断，没有在 Contract V2 中形成唯一 effective verdict。
- 必须：页面有效能力必须至少按 模型ACL ∩ 记录规则 ∩ 原生View能力 ∩ 动作context 收紧；编辑请求在 write=false 时必须发布 effectiveRenderProfile=readonly。不得新增可独立维护的 pageReadonly 第二事实；安全执行边界仍由ACL、记录规则、字段权限和执行器承担。
- 验证：python3 addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py; make verify.product_capability_contract.orm
- 来源：.runtime/test-baseline/1796122097559219337/receipt.json; .runtime/test-baseline/1796122097559219337/odoo.log#native_form_denials_by_entry

### PIT-066 — 平台持久化动作必须由契约进入前端行为与文案

- 现象：form.save 规则使用 submit 触发器，被前端只接受 click 的过滤逻辑丢弃；页面随后用 rights 推导保存资格并硬编码保存草稿文案，契约语义没有真正到达用户操作。
- 根因：前端把动作构建限制为 click，并在归一化 actionSemantics 时漏传 intent/target；兼容页头保留了第二套保存状态与文案来源。
- 必须：form.save 不得因 triggerType=submit 被过滤；其 label、enabled、purpose、executor、target 必须从 Contract V2 原样消费。缺失或非法语义必须 ContractGapError 停机，不得由 rights、字段状态或硬编码文案补造保存入口。
- 验证：make verify.frontend.contract_header_action.unit; make verify.frontend.contract_basis.unit; make verify.frontend.product_page_header.unit; make verify.frontend.create_record_user_journey.unit
- 来源：frontend/apps/web/src/pages/contractForm/contractActionPresentation.ts; frontend/apps/web/scripts/contract_header_action_presentation_test.ts; frontend/apps/web/src/pages/ContractFormPage.vue

### PIT-067 — 原生字段节点的 temporal 不能只存在于 fieldInfo

- 现象：exact-main browser 的独立 payment.request 表单中 date_request 已是 type=field 节点，fieldInfo.temporal 存在，但节点自身没有 temporal，前端仍以 field.date_request.temporal 停机。
- 根因：native V2 field-node 规范化只保留了 fieldInfo，没有把 canonical temporal 投影到节点字段；此前的 relation carrier 测试只验证了 list/tree 节点。
- 必须：所有 date/datetime 原生字段节点必须同时从字段类型投影 temporal 到 fieldInfo 和 canonical field node；契约测试必须覆盖 type=field 根节点，不能只扫 tree column 或 fieldInfo。
- 验证：python3 addons/smart_core/tests/test_unified_page_contract_v2_kanban_action_registry.py; make local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:TestDailyContractSettlementNativeLowcode; exact-head and exact-main frontend_release_gate browser.
- 来源：exact-main run 46805527025 failure-contract.json: payment.request containerTree type=field date_request fieldInfo.temporal present, node temporal absent

### PIT-068 — 契约生产或消费改动不能用 focused diagnostic 代替 PR release browser

- 现象：PR #1102 的 frontend_release_gate 为绿，但 authoritative frontend release command 被 skipped；只有 focused payment-request diagnostic 运行。合并后的 exact-main 全量浏览器立即复现 ContractGapError。
- 根因：risk classifier 已把 contract schema、assembler、decoder 和通用 relation consumer 标成 contract diagnostic，但 PR effective lane 把 full 降为 standard，并让 focused diagnostic 成为替代，而不是要求 authoritative release browser；初版修复还漏掉了 page assembler、view parser 和 contract lifecycle 生产者。
- 必须：任何 Contract V2 producer/projection service/decoder、schema、form/relation composition consumer 路径在 PR 中都必须输出 frontend_contract_release_required=true 并运行权威 frontend release command；focused diagnostic 只能在 full 之外补充，不能替代。范围覆盖 `app_config_engine/**`、契约生命周期、Contract V2 core/handler/utils/model 族及前端 canonical consumer。
- 验证：python3 -m unittest scripts.ci.test_ci_risk_classifier scripts.ci.test_ci_risk_workflow_contract; exact-head PR frontend_release_gate step Run the single authoritative frontend release command 必须 success 而非 skipped.
- 来源：PR #1102 run 46811605829 frontend_release_gate: authoritative release step skipped; exact-main run 46812740568 failed the same browser path.

### PIT-069 — 关系子表列必须在异步 descriptor 到达前消费 occurrence temporal

- 现象：exact-main payment.request 契约中每个 date_request occurrence 都已有 temporal，前端仍在首帧抛 field.date_request.temporal；relation field descriptor 异步加载完成后才恢复正常。
- 根因：one2manyColumnsFromSubview 只从 async descriptor 读取 temporal，忽略当前 subview row/column occurrence 已声明的 temporal，导致 column 的声明字段在首帧暂态丢失。
- 必须：关系子表 column 构建必须优先消费当前 row/business column 的已声明 temporal，再回退 descriptor temporal；不得依据字段类型在前端重新推导。测试必须覆盖 descriptor 尚未到达的 occurrence。
- 验证：make verify.frontend.collection_view_semantics.unit; exact-head frontend_release_gate authoritative browser; exact-main full audit.
- 来源：exact-main run 46812740568 failure-contract: all date_request carriers include temporal, while frontend relation column loses it before async descriptors; final merged main 0c90222.

### PIT-070 — 交付硬化聚焦入口必须先启动依赖服务并对命令失败保留原错误

- 现象：delivery_hardening browser/performance 目标在本地工作树未启动 acceptance 后端时静默 Error 2；单独执行 operation entry 才显示 acceptance.module.upgrade DENY module upgrade requires a clean checkout。
- 根因：Make recipe 先执行 release_snapshot/runtime_ids，后启动 backend.acceptance.up；同时 snapshot 在 set -e 的命令替换中执行，失败时子命令诊断还未打印 shell 就退出。dirty checkout 又被模块升级入口正确拒绝。
- 必须：聚焦交付硬化入口必须按 fixture -> 建立 cleanup -> backend.acceptance.up -> snapshot/runtime IDs -> frontend/browser 排序；任何 prerequisite 变化先 commit 到 clean exact HEAD 再运行需要模块升级或运行态证据的入口；命令替换不得吞掉首个错误。
- 验证：python3 scripts/verify/test_frontend_release_local_entry.py; clean HEAD make verify.frontend.delivery_hardening.release.performance_probe SC_ACCEPTANCE_RUNTIME_PROFILE=local
- 来源：PR #1103 run 46819853248 failure-contract; local sc-fe-r2-p1-01 sc_frontend_acceptance focused recovery 2026-12-02

### PIT-071 — 公司切换的启动契约必须绑定同一授权公司作用域

- 现象：切换B公司后system.init返回200但record_context公司为B而导航principal_scope仍为A，前端拒绝初始化。
- 根因：认证环境的allowed_company_ids仍以令牌默认公司A开头；record_context消费请求company_id，导航生产却消费env.company，形成两种公司身份。
- 必须：system.init必须在交付资格和导航装配前，将已授权且属于凭据范围的选中公司排到allowed_company_ids首位；不得扩大公司集合或放宽前端身份校验。
- 验证：真实ORM验证A/B/A导航和记录作用域一致、凭据范围拒绝；一次性浏览器公司切换；精确HEAD集成与main全量发布资格。
- 来源：e5dd8aac679dafbf367aa6f65d45e4107ca87e1e disposable failure.zip system.init principal_scope company 2 versus requested/record company 3; PR 1103 original run 46819853248

### PIT-072 — 关联明细渲染反复投影全量字段契约导致性能超限

- 现象：公司切换修复后结算详情中位耗时2780ms，关联读取仅约90ms。
- 根因：单元格读取通过普通函数反复生成全量字段描述映射，CPU采样约1.7秒耗于同一投影。
- 必须：先用真实CPU采样定位热点；用响应式缓存复用契约投影并验证契约替换及嵌套变更失效；禁止放宽性能阈值。
- 验证：make verify.frontend.professional_relation_lifecycle.unit; make ci.local.iteration; 正常冻结候选disposable browser。
- 来源：MAIN-SCHEDULED-CI-LONG-CHAIN-06-20261202 settlement-cpu-8c6a3a500

### PIT-073 — V2表单身份消费仍依赖旧views.form.profile

- 现象：详情数据已有name但标题退化为付款申请详情，J10记录身份断言超时。
- 根因：后端V2未投影原生记录身份，页面适配器仅读取旧契约profile。
- 必须：由后端显式声明已授权快照中的原生_rec_name，V2 schema与decoder验证并由页面消费；禁止前端猜测字段。
- 验证：真实fixture用户UI handler测试、V2组装/schema/decoder、page_identity、冻结browser。
- 来源：MAIN-SCHEDULED-CI-LONG-CHAIN-06-20261202 identity-failure-30e68cbbc

### PIT-074 — 配置命令迁移必须验证真实安装和重复升级

- 现象：旧 pack 升级将 datetime 对象直接写入 Json 字段，安装成功后再次升级抛出序列化错误。
- 根因：原 HTTP 实现只有入口与 dry-run 检查，未覆盖实际升级历史持久化。
- 必须：迁移配置执行链必须验证正式登记测试身份下的实际写入和重复执行；Json 历史时间显式序列化，不能靠 sudo 或仅静态通过掩盖缺陷。
- 验证：verify.configuration_pack.orm：实际安装、升级历史字符串、安装记录复用及无登记拒绝。
- 来源：.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/configuration-transport-orm-v3.log

### PIT-075 — 去重后每个测试目标必须具有自身的非零终态

- 现象：P0A 前端断言通过但仅打印自定义 PASS，前置 Python 测试去重后增量门禁正确拒绝零执行证据。
- 根因：原聚合把前置测试的数量当成目标自身证据，目标没有标准运行器终态。
- 必须：测试目标独立输出真实非零运行器终态；去重必须保持原断言，不能补造计数或放宽零测试拒绝。
- 验证：Node TAP 单独片段由 test_execution_metrics 识别 tests=1、status=ok；原始描述符和页面数据全部断言保留。
- 来源：.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/final-candidate-publish-v8.log; .runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/p0a-own-test-summary-v2.log

### PIT-076 — 本地检查点必须与执行器共用责任划分和权威输入

- 现象：本地104目标2405测试通过后仍退回整批304文件选测，重复执行无关ORM
- 根因：检查点保留退役设计文档哈希且要求远端模块目标出现在本地通过集合；ORM子选择器仍从原run基线重新扩大范围
- 必须：回放已提交的本地选测和远端划分；生成消费共用权威文件清单；下游测试类选择沿用已验证迭代范围。远端责任不得省略或冒充本地通过
- 验证：335项选测测试通过，覆盖远端责任遗漏和伪造、局部车道、失败拒绝；实际旧回执闭合；ORM选择非零单测确认不回扩原批次
- 来源：scripts/verify/frontend_dev_incremental.py; scripts/dev/run_changed_odoo_tests.py; checkpoint-responsibility-unit-v2.log

### PIT-077 — 远端计划待定不能判为缺失覆盖并重复调度

- 现象：新SHA的PR运行尚不可见时闭环收集器额外启动demo套件
- 根因：automatic_closure用False同时表示计划未知和成功运行确认未覆盖，调用方因此触发补跑
- 必须：PR运行不可见、计划未完成或失败必须阻断补发；只有成功完成的精确PR证据才能确定覆盖缺口
- 验证：backend_iteration_lanes单测覆盖不可见、排队、运行中、失败、取消及真实全部计划；待定和失败路径断言dispatch未调用
- 来源：scripts/ci/backend_iteration_lanes.py; backend-closure-pending-unit.log; run 46932481172

### PIT-078 — 远端提交索引漏报不能否定精确运行事实

- 现象：按head_sha查询为空，但同工作流列表及精确运行ID明确绑定当前提交，合并闭环收集被阻塞
- 根因：将服务端提交搜索索引当成唯一运行发现来源
- 必须：空筛选可回退同工作流有界列表并核对完整SHA；保留事件和最新运行选择、状态及artifact计划身份验证；API错误不回退为成功或调度
- 验证：18项单测覆盖外来SHA、不同事件、最新失败、空结果和API错误；真实只读查询发现46939148449；独立复核无新增S0-S2
- 来源：scripts/ci/backend_iteration_lanes.py; ci-head-discovery-unit.log

### PIT-079 — 重模块只做模块级加权仍形成不可拆分关键路径

- 现象：四个后端 shard 实测 20m34s / 7m52s / 6m31s / 3m09s；虽然已按历史模块耗时做 LPT，最慢 shard 仍由单个 smart_construction_core 决定。
- 根因：调度粒度仍是整个模块；当单模块测试耗时超过四分之一总预算时，任何模块级装箱都无法降低关键路径，旧的平均约十分钟结论也不再成立。
- 必须：持续监控 shard 墙钟和块级耗时；当单模块成为不可拆分关键路径时，必须按精确活动测试类拆分该模块，并保持每段 selector 互斥、测试全集不变、独立数据库日志 receipt、最终聚合校验全部任务。
- 验证：backend_suite_plan 74 tests; test_backend_test_receipt 82 tests; dispatch workflow 34 tests; main_full_release evidence 6 tests; real plan class coverage against run 47074576214 and exact-head full lane.
- 来源：PR #1118 run 47074576214 backend shard jobs 144143020638,144143020622,144143020599,144143020693; docs/ops/iterations/p4_execution_efficiency_01_20261203.md

### PIT-080 — 分片执行身份必须贯通准备守卫和覆盖夹具

- 现象：PR1118 分片在测试前报 invalid isolated target database，coverage registry 两个用例因 shell 未定义变量退出。
- 根因：规划器增加模块分片身份和 task_test_tags，但依赖准备仍只接受模块数据库名，截取真实 shell 的覆盖夹具未初始化新增输入。
- 必须：改变执行粒度时核对准备、执行、重试和证据全链消费者；真实工作流产生的身份必须通过准备守卫，夹具必须明确设置当前选择模式和输入。
- 验证：运行依赖准备合法分片和非法身份拒绝测试、真实工作流分片循环接准备校验、coverage registry 和精确 HEAD 远端 CI。
- 来源：https://github.com/lidefend/sce-backend-odoo/actions/runs/47086872609 ; c91c7e44e98736080652d1c05b788b237e2537a5

### PIT-081 — 分片测试必须自行建立业务夹具

- 现象：分片独立新库中 TestHomeObjectsContract 返回空行，原整模块执行未暴露此依赖。
- 根因：测试只断言数据库已有项目合同付款记录，没有创建自有业务夹具，隐式依赖演示数据或其他测试残留。
- 必须：可分片的 TransactionCase 自行建立并回滚所需记录，断言自有记录身份；不能靠共享数据库、开启 demo 或跳过断言修复。
- 验证：独立非 demo 库定向执行 TestHomeObjectsContract，再核验完整分片非零测试及覆盖回执。
- 来源：https://github.com/lidefend/sce-backend-odoo/actions/runs/47089641430/job/144195641174 ; f2d595a52c83423055f99d872a3da03876e33b96

### PIT-082 — 精确任务计划必须贯通合并前远端 artifact 校验

- 现象：分片执行、覆盖和回执均已按唯一 execution 通过，但 merge preflight 仍按每模块只能出现一次校验远端 plan artifact，报 frozen plan identity/scope mismatch。
- 根因：执行计划已从模块粒度扩展到 (module, execution) 任务粒度，merge 前 reader 仍用 shard 模块列表判断完整性与唯一性，形成消费者遗漏。
- 必须：任何执行粒度身份变化都必须检查计划生成、工作流消费、覆盖聚合、回执验证和 merge preflight 的全部消费者；分片计划必须按唯一 (module, execution) 校验，同时保留整模块计划兼容。
- 验证：python3 -m unittest test_backend_iteration_lanes test_backend_suite_plan test_backend_test_suite_dispatch_contract：129 tests passed；make pr.merge.preflight 对精确 HEAD 通过。
- 来源：PR #1118 HEAD 5c94245ea0a62abef48f5b086e39843c5768b24d; make pr.merge.preflight frozen plan identity/scope mismatch

### PIT-083 — 全声明契约检查不能继承抽样测试的隐含假设

- 现象：从8入口扩为142入口的动作矩阵报告51项问题，含创建NewId、子视图与默认表单错配、列表能力语义混淆
- 根因：抽样范围未声明且测试预期未绑定精确原生表面；全量通过与机制稳定的证明边界不清
- 必须：先核对原生事实身份和协议语义，分别归类配置、机制及验证工具问题；不能把扩大样本或放宽断言当作完整证明
- 验证：.runtime/test-baseline/1796297055559546607/receipt.json；.runtime/p4-shard-recovery/contract-matrix-observation.json
- 来源：P4-EXECUTION-EFFICIENCY-01-20261203

### PIT-084 — 前端全量性能阶段必须在容器准备前预建 host-owned artifact 根

- 现象：frontend_release_gate full lane 在 performance gate 的 mkdir 处报 Permission denied，release 未执行，audit 与 upload 因缺少 performance/report 文件联动失败。
- 根因：isolated performance environment 先构建/运行容器，artifacts 根在 host 尚未预建和校验前已由容器创建为当前 runner 不可写；performance 前没有与 professional full lane 等价的 host-owned artifact root 准备步骤。
- 必须：任何会在容器后写 host artifact 的 full lane，必须在第一个容器构建/运行之前创建目标根并由 ci_artifact_host_write_guard 验证 host 原子写；该步骤必须排在 performance environment 和 performance gate 之前。
- 验证：python3 scripts/ci/test_ci_risk_workflow_contract.py：37 tests passed；PYTHONPATH=scripts/verify python3 scripts/verify/test_github_actions_security_guard.py：18 tests passed。
- 来源：PR #1119 run 47146576976 job 144396126198: make/runtime_ops.mk:1478 mkdir Permission denied; frontend_release_gate.yml full lane

### PIT-085 — formal list 编译必须按列表表面身份校验

- 现象：付款申请列表 action 889/menu 565 在 full frontend lane 返回 409 CONTRACT_SOURCE_VIEW_MISMATCH；同一 action 的 form 契约已成功，随后列表导航超时。
- 根因：P0 formal-list 编译把页面顶层活动 view_id 与 tree/list 子表面身份合并为一个集合；当顶层仍指向 sibling form 或另一活动表面时出现两个合法 view ID，被误判为列表视图不一致。
- 必须：formal-list 结构校验必须以正在编译的 tree/list surface carrier 自身身份为权威；只有列表表面没有身份时才回退页面顶层活动 ID，同一列表表面内部出现多个身份仍须失败。
- 验证：PYTHONPATH=addons/smart_core:scripts/verify python3 scripts/verify/test_formal_list_configuration_baseline.py：14 tests passed，包含跨 sibling form 顶层 ID 的正例和 tree 内部冲突负例。
- 来源：PR #1119 run 47155711141 job 144429024204: action_id=889 menu_id=565 list navigation 409 CONTRACT_SOURCE_VIEW_MISMATCH

### PIT-086 — clean-HEAD receipt 重放必须复用同一 ORM 去重口径

- 现象：clean HEAD 已通过 ci.local.iteration 并生成完整 receipt，但 pr.push 的 --reuse-clean-worktree 仍报 verified_exact_receipt_missing，随后重复执行数十个目标。
- 根因：历史 selector 重放直接使用原始 select_iteration_targets 结果，没有套用执行阶段已有的 coalesce_orm_targets；78 个实际 requiredTargets 与 83 个原始重放目标不一致，closed receipt 被判无效。
- 必须：任何 clean receipt 复用验证都必须用与实际执行阶段同一目标选择、ORM 去重和 remote 分流函数；历史重放只负责恢复变更路径和选择器版本，不能在聚合前改变执行口径。
- 验证：PYTHONPATH=scripts/verify:scripts/ops python3 -m unittest scripts.verify.test_frontend_dev_incremental.RunScopedPlannerTest：22 tests passed，含历史重放调用 coalesce_orm_targets 的回归。
- 来源：PR #1119 candidate 244f60935f28b64cd7385ac8fff6297ebae4ca5a: pr.push CLEAN_REUSE not_run reason=verified_exact_receipt_missing

### PIT-087 — 性能 attempt 目录键必须文件系统安全

- 现象：frontend performance 已产出通过报告，但最终 artifact 上传因 attempts/47165521429:1/attempt-1/attempt-execution.json 含冒号而失败，失败证据无法上传。
- 根因：门禁把 GitHub run id 与 attempt 用冒号组合后直接作为 artifact 路径段，逻辑 session 身份与可上传文件名没有分离。
- 必须：逻辑 measurement session 可以保留冒号，但任何 artifact 路径段必须先转换为仅含字母、数字、点、下划线或连字符的安全键；测试必须使用真实 run:attempt 形状并断言路径无非法字符。
- 验证：make verify.frontend.performance.gate.unit：7 tests passed；新增 47165521429:1 路径回归断言生成 attempts/47165521429_1。
- 来源：PR 1119 run 47165521429 job 144464420226 upload step: Colon is not allowed; scripts/verify/frontend_performance_gate.sh

### PIT-088 — 测试依赖变更必须同步选测归属

- 现象：full frontend release 在 relation_column_descriptor_authority_test 报 nativeFieldSubview is not a function；本地 ci.local.iteration 未选择 professional_relation_field 目标，因此未提前发现。
- 根因：useRecordRelationshipNavigation 已从 loadModelContractV2/relationFieldDescriptors 依赖切换为 nativeFieldSubview/selectOne2manySubview，但本目标的路径选测规则和对应反例仍只登记旧渲染器与旧测试输入；测试夹具也继续注入旧依赖。
- 必须：生产依赖契约或对应测试夹具变化时，必须同时更新选测规则的直接源、消费接线和测试路径，并用真实新依赖运行测试；不能只验证目标内部断言或旧路径。
- 验证：useRecordRelationshipNavigation.ts、useRecordRelationships.ts、relation_column_descriptor_authority_test.ts 单独路径均选中 verify.frontend.professional_relation_field.unit；该目标 25+40 tests 和前端断言 PASS；verify.frontend.dev.incremental.unit 345 tests passed。
- 来源：PR 1119 exact HEAD cbd676631746231420711bc4fffcba84d85c3f40 run 47165521429: nativeFieldSubview is not a function; scripts/verify/frontend_dev_incremental.py mapping omission

### PIT-089 — 用户文案扫描必须绑定扫描根选测

- 现象：frontend full lane 在 business_config_user_language_guard 拒绝 ui_contract_v2.py 的“当前契约”用户提示；本地 ci.local.iteration 未选择该文案守卫，导致长时间 full lane 才失败并联动跳过浏览器证据。
- 根因：文案守卫扫描 smart_core handlers，但对应的 handler 路径选测只登记 intent/runtime 检查，没有把允许用户文案的生成源映射到文案守卫。
- 必须：用户文案守卫声明扫描的源根中，实际会生成用户可见文案的入口必须登记到该守卫；新增或修改错误提示时同时运行守卫，不能依赖 full release 最后兜底。
- 验证：make verify.frontend.product_language.guard PASS；ui_contract_v2.py 与对应 low-code 文档路径均选中该目标；make verify.frontend.dev.incremental.unit 346 tests passed。
- 来源：PR 1119 run 47176648833 job 144504229941: addons/smart_core/handlers/ui_contract_v2.py banned phrase 当前契约

### PIT-090 — 幂等验收环境必须重放已安装模块的声明基线

- 现象：performance 阶段 fresh install 已写入 product_base_keys，后续 authoritative release 再次执行 db.frontend.acceptance.ensure 时 bundle 仍为 installed 但 product_base_keys 缺失，环境准备直接失败并跳过全部浏览器证据。
- 根因：重复 mod.install 不会对已安装模块再次执行 post_init_hook；ensure 只检查 installed 状态，没有在声明基线事实缺失时重放 bundle 自身幂等 hook。
- 必须：幂等验收数据库准备必须校验产品基线参数等 post-install 事实；模块已安装但声明事实缺失时，只能调用该模块提供的幂等声明 hook 修复并提交回读，不能伪造产品键或跳过状态检查。
- 验证：python3 -m unittest scripts.verify.test_frontend_release_local_entry：31 tests passed；frontend_acceptance_db_ensure.sh 通过 bash -n；修复后仍需同一性能/发布顺序的 exact-head full lane。
- 来源：PR 1119 run 47182052048: acceptance product baseline is not initialized after performance fresh install; scripts/test/frontend_acceptance_db_ensure.sh

### PIT-091 — 全复用 clean receipt 也必须闭合检查点

- 现象：clean HEAD 的 ci.local.iteration 成功且五个目标全部从已验证回执复用，但 --reuse-clean-worktree 仍报 verified_exact_receipt_missing，pr.push 又退回重复执行。
- 根因：检查点闭合证明硬性要求 testsRun=true，把 executed=0 的 all-reused 成功回执排除在链外，尽管其 requiredTargets、targetResults、日志摘要和来源复用记录完整。
- 必须：闭合检查点只要证明所有 required targets 都有可验证 passed 结果即可接受纯复用回执；仅当 testsRun=false 时必须同时要求 reused=true、executed=0、reused count 完整，且每个结果带 reusedFrom 和 reuseReason。
- 验证：RunScopedPlannerTest 23 tests passed，新增 all-reused checkpoint 回归；verify.frontend.dev.incremental.unit 347 tests passed。
- 来源：PR 1119 candidate 2d57a3e6709c3da4a844132c188ef3115e212e7a: clean iteration executed=0 reused=5 but CLEAN_REUSE not_run verified_exact_receipt_missing

### PIT-092 — 子视图重建后必须保留声明字段语义

- 现象：#1119 分片 1 在 TestDailyContractSettlementNativeLowcode 发现 date_request 节点为 date 但 temporal 为 None；关系子视图 fields 重建后真实前端会以字段声明缺口停机。
- 根因：native_subview_descriptors 新增以 fields_get 重建 subview.fields 和 occurrence fieldDescriptor 的路径，但只复制原生元数据，没有像既有 native field descriptor 投影一样按字段类型重新投影 temporal。
- 必须：任何从 fields_get 重建的字段描述都必须保留现有 P0 派生语义，至少同步 project_declared_field_temporal；subview.fields 与 column_occurrences.fieldDescriptor 必须同时覆盖，并提升 assembled cache 版本后按守卫重新钉输入摘要。
- 验证：python3 -m unittest scripts.verify.test_native_subview_descriptors（8 tests）；make local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:TestDailyContractSettlementNativeLowcode（13 tests）；make verify.contract.embedded_projection.orm（22 tests）；make verify.unified_page_contract.v2.assembler（PASS）。
- 来源：https://github.com/lidefend/sce-backend-odoo/actions/runs/47187479359/job/144544329779 TestDailyContractSettlementNativeLowcode.test_relation_subview_date_columns_keep_temporal_authority; candidate 620e1b5694dbd768b6155cda64d6724b21c8d4c0

### PIT-093 — 前置阶段与正式阶段重复准备同一验收库

- 现象：full lane 的性能阶段已通过，随后 authoritative release 再次执行 db.frontend.acceptance.ensure；persistent 分支升级 smart_core 时将 product_base_keys 覆盖为 platform，最终以 acceptance product baseline is not initialized 失败。
- 根因：性能阶段前移后只补了它所需的环境前置，却保留正式 release 内再次 ensure 的旧调用，形成同一 exact-HEAD job 的重复数据库准备和状态覆盖。
- 必须：同一 job 中若前置阶段已经完成并验证同一受管验收环境，正式阶段必须通过显式复用信号跳过硬件的重复 ensure；复用必须绑定同一 exact HEAD，独立入口仍保留自行准备环境的能力。
- 验证：verify.frontend.delivery_hardening.guard；verify.frontend.release.local_entry；精确 HEAD full lane 必须证明 performance 与 authoritative release 使用同一 environment identity。
- 来源：PR #1107 run 47073218643 frontend job 144137678434; docs/ops/iterations/contract_revalidation_01_20261203.md

### PIT-094 — 独立账本 PR 不是可验收功能结果

- 现象：P4 工具与测试载体 PR 合并后，为关闭 run/goal 状态继续创建独立账本 PR，形成没有产品结果的连续 PR。
- 根因：把合并后的账本收口误当成独立交付批次，没有在原始 PR 冻结前确定自退役策略，也没有限制后续 PR 必须承载独立可验收结果。
- 必须：每个 PR 必须对应一个独立可验收的功能或环境结果，并在开 PR 前写明目标、非目标、验收、边界、依赖和回滚；账本、run/goal 状态与分支绑定应随同一功能 PR 或下一真实功能 PR 提交。
- 验证：make verify.agent.pitfalls.unit；make verify.agent.ledger.unit；PR 开立前检查独立结果、明确验收和非目标，缺少任一项即停止。
- 来源：docs/ops/iterations/p4_ci_tooling_lane_01_20261203.md; docs/ops/iterations/p4_merged_run_ledger_01_20261203.md

### PIT-095 — Focused mixed Python files must bind to their planned execution identity

- 现象：PR 1120 backend_suite shard 0 executed 536 passing ORM tests and three passing mixed Python files, then failed with ValueError scope plan identity or target mismatch during receipt recording.
- 根因：backend_test_receipt.scope_reference only counted shard task execution or module membership; focused_python_files entries in a focused plan were visible to the workflow but excluded from the execution membership identity.
- 必须：For a non-empty mixed-python execution, receipt membership must match the exact basename in focused_python_files for the same module. Unmatched executions fail closed and must not fall back to module-only membership.
- 验证：PYTHONPATH=scripts/ci python3 -m unittest scripts.ci.test_backend_test_receipt: 83 tests passed; make verify.ci.workflow.contract: PASS, including backend suite plan, dispatch and receipt contracts.
- 来源：https://github.com/lidefend/sce-backend-odoo/actions/runs/47229560715/job/144693408888; scripts/ci/backend_test_receipt.py; scripts/ci/test_backend_test_receipt.py; candidate bdca81e0f8319328296bb0c71b99bc8d82d89078

### PIT-096 — 常驻说明不能冒充动态业务反馈

- 现象：PR1120 全入口契约对账在业务能力目录失败：legacy native alert has no declared visibility condition。
- 根因：新增常驻 alert 被投影为 advisory；缺少 invisible 会被拒绝，常量 False 也不满足动态反馈的事实依赖要求。
- 必须：常驻说明使用原生静态文本载体并验证真实契约保留全文；动态 advisory 必须声明真实条件，不得伪造条件或弱化守卫。
- 验证：业务目录离线9项通过；TestContractHandlingPagePolicy真实ORM8项通过，包含静态说明契约与权限正反例；企业启停真实ORM1项通过。
- 来源：PR1120 HEAD57e2974e648e6efb8f77d6359547e77fa9e6c7d5 run47231659780 job144701000225

### PIT-097 — 产品定义写权限必须在原生ACL闭合

- 现象：PR1120独立审查发现企业配置管理员仍可经api.data原生表单及batch/unlink修改场景定义。
- 根因：仅封锁api.data.create/write单一路由，遗漏实际表单和批量入口共同依赖的原生CRUD权限。
- 必须：在所属P1模块原生ACL收回租户定义写权限，保留独立产品维护身份；真实验证读取、拒绝CRUD、产品维护CRUD及企业启停。
- 验证：TestContractHandlingPagePolicy八项ORM及EnterpriseInitializationJourney企业启停一项ORM通过；独立增量审查无剩余S0-S2。
- 来源：PR1120 independent review; receipts 1796343809135574333 and 1796343866819934128

### PIT-098 — 增量规划器重复选测形成 O(N²) 卡顿

- 现象：make ci.local.iteration 在选测阶段长时间无子进程、无结果，几千个 target 与 path 组合反复扫描。
- 根因：execute_targets 和 print_plan 在逐 target 生成 triggerPaths 时，对每个 target、每个 path 重复调用 select_iteration_targets，形成 O(targets×paths²) 的纯规划开销。
- 必须：路径选测必须先按 path 预计算一次 target 集合并复用；changed paths、unmapped 判定和 triggerPaths 都读取同一份冻结选择事实。
- 验证：make verify.frontend.dev.incremental.unit 349 tests PASS；scripts/verify/frontend_dev_incremental.py 的 path_targets 预计算路径。
- 来源：.runtime/frontend-dev-validation/executions/20261204T060649Z-439052-32141481/receipt.json; scripts/verify/frontend_dev_incremental.py

### PIT-099 — Generated runtime route artifacts must drive every release consumer

- 现象：A release generated a namespace-derived runtime entry but refreshed the static entry and selected only demo/platform_control.
- 根因：The producer was added without updating the release plan digest, duty selection, refresh, upgrade and entry-verification consumers.
- 必须：When a generated route or projection becomes authoritative, every plan, digest, refresh, verification and selected-duty consumer must bind that same exact artifact.
- 验证：verify.daily.runtime.deployment_identity.unit: 58 tests covering generated entry selection and tenant duty propagation.
- 来源：PR #1123 review at 4e9e8923f445af054d8b769c36df9cb775f17bb1

### PIT-100 — Layered namespace nginx must rewrite cookies only at the outer face

- 现象：A tenant prefix crossing public and private Nginx could be added to Set-Cookie Path twice and break browser sessions.
- 根因：Both layers used the request URI to apply the same namespace cookie-path rewrite.
- 必须：Only the serving entry may add the public namespace cookie prefix; private platform and tenant faces must preserve Path=/ for the outer rewrite.
- 验证：verify.daily.runtime.database.duty: 175 tests including serving/private SC_ENTRY_COOKIE_SCOPE assertions and the shipped Nginx map.
- 来源：PR #1123 review at 4e9e8923f445af054d8b769c36df9cb775f17bb1

### PIT-101 — Directly executed repository scripts must add the repository root to sys.path

- 现象：make daily.runtime.main.release failed at the real namespace route entry with ModuleNotFoundError: scripts, although unittest imports passed.
- 根因：Python set sys.path[0] to scripts/ops for direct execution, while tests imported the file through the repository package path.
- 必须：A Make-invoked repository script must establish the repository root before importing scripts.* modules, and at least one regression must execute the real file rather than import it as a module.
- 验证：verify.daily.runtime.namespace.route_entry.unit: 8 tests, including direct python3 scripts/ops/daily_runtime_namespace_route_entry.py --help without PYTHONPATH.
- 来源：daily.runtime.main.release plan on main ae1fbc42497cfc2e467c550c4f47566ec19d3eaa

### PIT-102 — Duty cluster container is not the Odoo container

- 现象：The namespace projection probe tried to run odoo shell in sc-platform-control-dev-db-1 and failed with executable not found.
- 根因：The ops entry reused cluster.container, which identifies PostgreSQL, instead of deriving the application container from cluster.compose_project.
- 必须：When an ops entry targets Odoo rather than the cluster, derive the application container from the declared compose project and add a regression proving the database container is not used.
- 验证：verify.daily.runtime.namespace.route_entry.unit: 9 tests, including exact platform Odoo container command construction.
- 来源：daily.runtime.main.release plan on main 0df11babbd9cd4206d507bc9efb859d98537f41d

### PIT-103 — Odoo computed password fields cannot prove stored login credentials

- 现象：Signed practice bootstrap failed with TCB_ADMIN_PASSWORD_READBACK_FAILED after writing the admin password; the transaction rolled back, and readback then failed earlier at TCB_REGISTRATION_NOT_PROVISIONED.
- 根因：Odoo 17 res.users.password is a non-stored compute field whose getter returns an empty string. Verifying the password against admin.password therefore compares against a computed empty value rather than the stored res_users.password hash.
- 必须：Credential readback must use the target user environment native _check_credentials path or read the stored hash explicitly from res_users; never validate login with res.users.password field access.
- 验证：Extend verify.daily.runtime.tenant.customer_bootstrap.unit to require target-user _check_credentials in the embedded apply program and reject direct verification against admin.password; then rerun the signed practice apply, readback and ordinary password login.
- 来源：PR #1138 merge 84cf67df67b03ab29a7e286169d22942a336b494; signed practice apply TCB_ADMIN_PASSWORD_READBACK_FAILED

### PIT-104 — Signed import recordsets must be rebound before post-provisioning readback

- 现象：Signed practice bootstrap passed capability and native password checks, then failed with AccessError when reading sc.tenant.company.registration after the temporary importer group was removed; the transaction rolled back and readback reported TCB_REGISTRATION_NOT_PROVISIONED.
- 根因：The registration was created through a temporary imported_env whose user held the importer group for signed create only. That same recordset retained the restricted environment after its groups were replaced, so later readback correctly failed the registration model ACL.
- 必须：After a scoped signed-import create, rebind the created record through the privileged transport readback environment before removing the temporary importer membership; never use the temporary import recordset for post-provisioning assertions.
- 验证：Require the generated apply program to rebind the created registration through Registration.browse(registration.id), then rerun the signed practice apply and full readback.
- 来源：PR #1139 merge 9d7ae51823ef13e30d8a82319d75c78b7303021e; signed practice apply AccessError on Tenant Company Registration after importer removal

### PIT-105 — Odoo shell commits must signal cross-process cache invalidation

- 现象：The signed practice apply and readback passed, ordinary password login returned 200, but the first system.init returned 403 Access to unauthorized or invalid companies until the duty Odoo worker was manually restarted.
- 根因：The embedded Odoo shell committed the user, company and group write directly but did not call registry.signal_changes. Odoo request-service code normally performs that signaling; the standalone shell therefore left long-running workers holding stale identity cache.
- 必须：After an Odoo shell operation mutates ORM/cache state and commits, explicitly call env.registry.signal_changes before reporting success, and cover the commit-to-signal sequence in the tool regression.
- 验证：Require env.cr.commit() followed by env.registry.signal_changes() in the generated apply program; then rerun the focused bootstrap tests and runtime readback/login acceptance.
- 来源：PR #1140 merge c8dc020bfe85d95eccb67903da417f2bf1fb2355; practice system.init 403 until governed duty restart; Odoo service/model.py signal_changes boundary

### PIT-106 — Generic create scope must not materialize readonly related company fields

- 现象：The Practice enterprise role-assignment form returned 403 无创建权限 even though the configuration administrator could create the same draft assignment through native ORM and the selected role belonged to company 10.
- 根因：api.data.create filtered readonly company_id out of create defaults, then unconditionally injected the request company into safe_vals. sc.user.role.assignment derives company_id from role_id and rejects explicit company writes, so the generic scope injection changed a valid model-owned relation into a forbidden client write.
- 必须：Create-scope enforcement may inject company_id only when the target field is writable; related/computed/readonly company fields remain model-owned. Explicit client values may still be validated, but omitted readonly fields must not be materialized.
- 验证：test_api_data_sudo_scope_order_boundaries covers the readonly guard, and smart_construction_core TestBusinessRole.test_api_role_assignment_does_not_write_related_company_scope creates a real draft assignment through api.data with company scope present.
- 来源：Practice role-assignment UI 403 at main 01350451; api.data safe_vals contained role_id,user_id,company_id while UserRoleAssignment.create allows only role/version/user/note

### PIT-107 — Customer tenant bootstrap must materialize product-default enterprise roles

- 现象：Practice had the customer company, registration and business configuration administrator, but sc.business.role contained only the 12 product-default roles for technical company 1 and zero roles for customer company 10; the enterprise role-assignment UI could not provide a usable project-manager role.
- 根因：The signed first-admin bootstrap created the tenant company and registration but did not invoke the existing tenant-owned role materialization service import_product_default_roles for that company.
- 必须：After the customer company exists and before declaring the first administrator ready, the tenant bootstrap must materialize every product-default role as a company-owned copy with its published current version; readback must compare the tenant role code set with the product catalog.
- 验证：verify.daily.runtime.tenant.customer_bootstrap.unit requires import_product_default_roles and catalog equality; the practice apply receipt reports 12 created roles and 12 published versions for company 10.
- 来源：Practice company 10 after PR #1140; 0 sc.business.role rows before bootstrap role materialization; product-default roles existed only for company 1

### PIT-108 — Product role authority roots must return native group IDs

- 现象：Activating a Practice role assignment first failed with GROUP_AUTHORITY_INVALID_GROUP_ID even though the product-default role version had valid root groups.
- 根因：BusinessRoleVersion._grant_roots returned a res.groups recordset, while the downstream group-authority path requires a list/set of integer res.groups IDs.
- 必须：Product-default role authority resolution must return native group IDs (groups.ids), not ORM recordsets, and the focused role test must assert the exact ID set.
- 验证：make verify.business_role.orm plus real Practice role-assignment activation through execute_button.
- 来源：Practice role assignment ID 4 on main 1439f8df: GroupAuthorityGap GROUP_AUTHORITY_INVALID_GROUP_ID before role roots hotfix.

### PIT-109 — Product role preview must tolerate optional capability facts

- 现象：After fixing role roots, the same Practice role activation failed with KeyError: capability_facts during business-role assignment preview.
- 根因：Product-default roles materialize a native group graph and intentionally have no capability_facts or keys, while BusinessRoleChange preview indexed both optional fields as mandatory snapshot keys.
- 必须：Authority snapshots may omit optional capability_facts/keys; preview must read them with empty defaults, while new product-default snapshots should declare capability_facts as an empty mapping.
- 验证：make verify.business_role.orm covering product-default roots, empty capability facts and role-change preview; real Practice role-assignment activation through the frontend intent API.
- 来源：Practice role assignment ID 4 on main 1439f8df after roots hotfix: KeyError capability_facts in business_role_change._plan.

### PIT-110 — Resolved scene actions must replace stale TARGET_MISSING routes

- 现象：The project manager could see 新项目立项 but /s/project.initiation rendered 操作未完成 because the full scene contract retained /workbench?scene=projects.intake&reason=TARGET_MISSING.
- 根因：The scene normalizer preserved a stale TARGET_MISSING route after resolving action 796/menu 379, even though it then retained the valid native action identity.
- 必须：When XMLID resolution obtains a native action or model for a scene whose route is a TARGET_MISSING fallback, replace that route with the canonical /s/<scene_key> route before publishing the target. Do not remove the enterprise-start carrier as a workaround.
- 验证：test_scene_normalizer_entry_target (6 tests), test_action_only_scene_semantic_supply (66 tests), and the Practice PM page opens the new-project form from the corrected scene target.
- 来源：Practice main 1439f8df: the project-initiation page showed 操作未完成 while the full scene target had resolved action 796/menu 379 but retained reason=TARGET_MISSING.

### PIT-111 — Browser acceptance must execute declared Contract V2 action facts

- 现象：The Practice submit button was clicked by label while the script assumed an immediate execute_button request; the contract actually declared requires_confirm and the frontend correctly waited in IntentConfirmationDialog.
- 根因：The acceptance harness guessed intent and lifecycle copy instead of consuming the page actionRef, action_safety, executor, backend identity and runtime status labels published by Contract V2.
- 必须：Frontend journeys must bind to declared data-action-ref/backend identity/action safety and execute the same confirmation path as the UI; status assertions must use the current contract label and ORM value, never guessed synonyms.
- 验证：Contract V2 action rule action.action_sc_submit declares object/contract.action/requires_confirm; the browser journey confirms 提交立项, receives execute_button 200, executes 启动项目 200, and verifies UI 在建 plus ORM in_progress.
- 来源：Practice first-project journey on main 1439f8df: submit appeared to hang because the required IntentConfirmationDialog was not confirmed; UI status label is 在建, lifecycle value is in_progress.

### PIT-112 — Candidate-wide rerun caused by whole-tree invalidation

- 现象：A correction to one target in the same dirty worktree caused ci.local.iteration to execute all 38 affected targets because the aggregate execution receipt was invalidated by runtimeTreeSha256/subsequent runner changes.
- 根因：Receipt reuse compared whole-candidate identity before per-target invalidation, and target rows did not persist the changed-path content manifest or mapped-input digest needed to distinguish unaffected targets.
- 必须：Local candidate reuse must bind a changed-path content manifest and per-target input digest; only targets selected by paths whose content changed since the receipt may be invalidated. Whole-tree identity remains an execution-integrity guard and final publication identity, not a same-candidate whole-batch invalidation key.
- 验证：verify.frontend.dev.incremental.unit: 362 tests passed, including frontend/backend/governance layer-specific invalidation, unchanged path reuse, target input digest, environment change, SIGINT resume and unrelated-path reuse. Unchanged ci.local.iteration receipt: executedTargetCount=0, reusedTargetCount=38.
- 来源：20261205 contract native entry closure candidate; receipts 20261205T040140Z-1884994-43240397 and 20261205T040500Z-1913249-476229455

### PIT-113 — Local selectors passed while remote backend planner lacked runtime mapping

- 现象：PR 1143 local ci.local.iteration passed, but backend_impact_suite / plan failed with precise_validation_mapping_required for configuration facts, extension wiring and seventeen backend runtime inputs.
- 根因：The local path selector and remote backend_suite_plan consume different declared inputs: the new runtime files were mapped locally, but backend independent audit runtime_inputs, deleted-path coverage and the product menu configuration artifact policy were not updated together.
- 必须：When product runtime or configuration paths change, update both the local target selector and the remote focused backend planner declarations, including independent audit runtime_inputs and deleted paths, then replay the real backend_suite_plan before push.
- 验证：verify.ci.precise_selection.unit: 216 tests passed; backend_suite_plan focused replay must produce an audited focused plan with no unmapped runtime inputs; ci.local.iteration must pass on the same candidate.
- 来源：PR #1143 job 145540761135; candidate 62f3513f4a9861387a0fc6b0890ab3d40db32340

### PIT-114 — Nested Make fixture inherited outer plan output overrides

- 现象：verification.validation.plan failed its dry-run contract unit when VALIDATION_SOURCE_OUTPUT was supplied by the outer Make invocation.
- 根因：GNU Make exported command-line variables through both MAKEFLAGS and environment; the nested fixture inherited an unrelated source-output path.
- 必须：Isolated Make contract fixtures must clear MAKEFLAGS MFLAGS MAKEOVERRIDES and their tested variable namespace before applying fixture arguments. Do not weaken real entry assertions.
- 验证：Run verify.validation.plan.unit under explicit VALIDATION_SOURCE_OUTPUT and the real verification.validation.plan entry with paired output paths.
- 来源：PR 1147 candidate 20f5c33a784f82b5a51e4d19019f7036eb0e76f7 local-checks/plan.log

### PIT-115 — Business capability must close through native Action and ACL

- 现象：A selected quality, safety, or settlement capability produced a group but the formal Action or model ACL still required project/finance groups, so authorization looked successful while the page or operation remained unavailable.
- 根因：The user-facing capability catalog mapped capability groups without a cross-check against the native Action groups and model ACL rows that actually execute the business page and operation.
- 必须：Every user-facing business capability must map to a domain capability group used by the corresponding formal Action and model ACL. Verify positive entry/read/write and negative create/write boundaries rather than only checking that a res.groups relation exists.
- 验证：TestNativeMenuSceneAuthority quality/safety/settlement closure tests and the focused ORM run on the disposable database; all 11 selected tests passed.
- 来源：PR #1154 second review; commit ebea7b45a and current capability closure changes

### PIT-116 — Installed Scene extension must register its runtime hook

- 现象：smart_construction_scene could be installed without smart_construction_bundle, but scene delivery hooks were absent and every Scene-contract request failed with SCENE_ADMISSION_REQUIRED or missing menu identity.
- 根因：The Scene module neither appended itself to sc.core.extension_modules nor exported its manifest post_init_hook; bundle-only registration masked the failure in full deployments.
- 必须：A module that owns an extension hook must register itself on install and upgrade, preserve other configured modules, export every manifest hook, and be tested in a scene-only install without relying on the bundle.
- 验证：Fresh disposable clone installed only smart_construction_scene; extension modules became smart_construction_core,smart_construction_scene and the material inbound preview/publish/rollback test passed.
- 来源：PR #1154 second review; Scene 17.0.0.4 post_init and migration

### PIT-117 — Independent audit execution kind must follow the test file

- 现象：A changed pure-Python Scene audit was added to focused_orm_files, producing an Odoo ORM task with zero tests even though the 65 Python tests passed separately.
- 根因：backend_suite_plan added every included independent audit path to the ORM lane without classifying the test file through the existing execution inventory kind.
- 必须：Route each included audit to focused_orm_files or focused_python_files using its declared or inventoried kind; never infer the lane from audit inclusion alone.
- 验证：make verify.ci.workflow.contract (93 tests) and focused planner replay showed smart_construction_scene only in focused_python_files, with --orm-files returning no entries.
- 来源：PR #1154 backend_suite(2) at e0abcd8b2; planner fix in ebea7b45a

### PIT-118 — Historical entry-group cleanup must use concrete action models

- 现象：Exact-main daily deployment upgraded platform control but demo and practice failed while loading menu_action_group_parity.xml.
- 根因：cleanup_entry_visibility_groups searched groups_id on abstract ir.actions.actions, which does not declare that field.
- 必须：Historical action permission cleanup must enumerate concrete action models and query groups_id only when the model declares it; preserve the fail-closed unlink path.
- 验证：TestNativeMenuSceneAuthority.test_cleanup_retired_entry_groups_uses_concrete_action_models plus the full menu-scene authority ORM class, then exact-head deployment upgrade.
- 来源：Daily main release 187a2340bd7356697664134aa27a17a995f0250a failed at menu_action_group_parity.xml cleanup_entry_visibility_groups with ValueError Invalid field ir.actions.actions.groups_id.

### PIT-119 — New-record field context must resolve declared empty model fields

- 现象：Adding a construction contract line failed closed because line_ids context remained the raw Python string after contract_id was absent from a new-record snapshot.
- 根因：Contract V2 field-context hydration only evaluated names already present in mainData; a known model field omitted from an unsaved record was treated like an unknown symbol.
- 必须：For new records, seed context scope with False only for symbols that exist in the target model field metadata; keep unknown symbols unresolved and fail closed.
- 验证：test_ui_contract_v2_boundaries covers known-empty contract_id resolution and unknown missing_project_id fail-closed behavior; Practice contract line creation must be rerun after deployment.
- 来源：Practice contract line add at main c62c263ed: 明细默认值上下文尚未解析

### PIT-120 — Enabling payment approval must materialize an executable step chain

- 现象：Publishing approval_mode=single created an active payment.request policy with zero steps, and submitting a payment request failed with no matching approval rule.
- 根因：The governed system-parameter publisher changed only policy mode fields and did not create the default finance approval step or synchronize tier definitions.
- 必须：Enabling payment approval must create a finance_manager step for single mode and the declared multi-step chain for linear mode; repair enabled zero-step policies on the next managed publish.
- 验证：test_product_system_parameter_change covers single-step creation, multi-step creation and zero-step repair through the governed publish entry; Practice payment submission must enter review after deployment.
- 来源：Practice system parameter publish at main c62c263ed: payment submit BUSINESS_RULE_FAILED with zero-step policy

### PIT-121 — Monetary x2many child onchange must admit its currency wire field

- 现象：Practice adding a contract line sent currency_id with a monetary child initialization, but the handler returned ONCHANGE_SPEC_INVALID because currency_id was absent from the authorized native child spec.
- 根因：build_native_onchange_spec collected only fields rendered in the x2many XML tree, while the frontend Contract V2 monetary wire format also sends the declared read-authorized currency field.
- 必须：For native x2many onchange specs, every monetary field must admit its declared readable currency field even when that currency field is intentionally absent from the rendered tree; keep unknown fields and denied reads fail-closed.
- 验证：Run verify.onchange.feedback_evaluation.unit with a child initialization containing a monetary field and its currency wire field, then rerun the Practice contract-line journey after exact-branch deployment.
- 来源：Practice 9e398a2b contract-line add api.onchange 422 ONCHANGE_SPEC_INVALID; request child fields included currency_id but view_id 1581 spec omitted it

### PIT-122 — Related one2many child onchange must resolve delegated inverse

- 现象：Practice contract-line initialization still returned ONCHANGE_SPEC_INVALID after admitting currency_id because construction.contract.expense.line_ids has inverse_name=None; the real link is construction.contract.line.contract_id on the delegated parent model.
- 根因：The native child evaluator read only the related one2many field inverse_name and required the inverse comodel to equal the leaf model name, which excludes the inherited parent model declared in _inherits.
- 必须：Resolve a native child inverse from the declared relation metadata or a unique child many2one whose comodel is the leaf parent or one of its _inherits bases; reject ambiguous or unrelated inverses.
- 验证：Run verify.onchange.feedback_evaluation.unit with a delegated parent model whose one2many inverse points to the inherited base, then rerun the Practice contract-line journey after exact-SHA deployment.
- 来源：Practice 456f954ab new contract line api.onchange 422; construction.contract.expense._fields.line_ids inverse_name=None, related=contract_id.line_ids; construction.contract.line.contract_id targets construction.contract

### PIT-123 — Related one2many inverse writes the child owner field

- 现象：A controlled write to draft_capability_line_ids reached business.role.capability.write with an unchanged version_id and was rejected as a forbidden relation transfer.
- 根因：Odoo related-one2many inverse propagation writes the same owning many2one back to existing child rows; the child write guard allowed only business fields and treated every version_id write as a transfer.
- 必须：Writable related child guards must accept a same-owner many2one write while the target draft remains editable, and must continue rejecting cross-version or cross-company transfers.
- 验证：make verify.business_role.orm with the role parent related-write test passing through the real related inverse.
- 来源：PR #1164 main 7bfa94e60; Practice role save returned 403 and ORM test_role_parent_write_routes_only_controlled_draft_fields failed at business.role.capability.write version_id guard.

### PIT-124 — Release gate references require an available fact fallback

- 现象：In user mode, nav_meta could omit platform_release_gate while edition_runtime.diagnostics still held the real gate; final projection then emitted a compact reference with zero snapshot_id and empty product/version.
- 根因：The final response projection derived the summary only from nav_meta but unconditionally rewrote the diagnostic carrier, without selecting the available diagnostic gate fact or refusing an empty reference.
- 必须：Resolve the release-gate summary from nav_meta first, then edition_runtime.diagnostics; write the same summary to nav_meta and the compact diagnostic reference only when a non-empty fact exists; never fabricate an empty reference.
- 验证：test_release_gate_falls_back_to_diagnostics_for_platform_minimum, test_release_gate_reference_is_not_fabricated_without_a_fact, navigation delivery and release preview unit/ORM checks, plus local.clean runtime preview versus direct system.init navigation.
- 来源：PR #1173 review at 9551cb203d2600bb7ac409aa8537140003d413fa; addons/smart_core/core/system_init_payload_builder.py and addons/smart_core/handlers/system_init.py conditional publication path.

### PIT-125 — No-record form profile must reconcile native view and context create denials

- 现象：Enterprise initialization published effectiveRenderProfile=create while its native form declared create=0/edit=0 and the action context declared create=false, so the page failed with a missing form.save action.
- 根因：The shared render-profile resolver selected create from model ACL before intersecting the native view and action-context capability verdicts; the assembler and handler also continued from the stale profile.
- 必须：For a no-record form, create is valid only when model ACL, native view and action context all permit it. Explicit native-view or action-context denial publishes readonly; ACL-only denial keeps create identity for a fail-closed page denial. Never synthesize form.save when creation is not effective.
- 验证：make verify.unified_page_contract.v2.runtime (165 tests), make verify.unified_page_contract.v2.assembler (57 tests), make verify.p0_contract_producer.p0a.descriptor_conformance (5 real ORM tests), and python3 scripts/verify/contract_governance_form_render_split_guard.py passed.
- 来源：.runtime/enterprise-form-persistence-contract/enterprise-initialization-contract-capture.json; addons/smart_core/utils/contract_governance_form_render.py; addons/smart_core/core/unified_page_contract_v2_assembler.py

### PIT-126 — New company-scoped relation models must register their existing company rule

- 现象：The data-scope guard rejected sc.business.role.capability.group on current main because it declares company_id but had no enforced, deferred, exempt or source_bounded declaration.
- 根因：The model and its native global rule rule_sc_business_role_capability_group_company were added, but the authoritative data-scope declaration and generated scoped-model carrier were not updated with the new model.
- 必须：Every product model that declares company_id must have exactly one data-scope decision. When its global company rule already exists, register that rule as source_bounded and synchronize the generated scoped-model carrier; never weaken the guard or add a second rule.
- 验证：A clean HEAD archive reproduced the failure; after registering the existing rule, make verify.sc_data_scope.rule_coverage passed 38 tests and make verify.sc_data_scope.ceiling.check passed 15 tests.
- 来源：addons/smart_construction_core/models/support/business_role.py:BusinessRoleCapabilityGroup; addons/smart_construction_core/security/business_role_security.xml; scripts/verify/data_scope_declarations.json

### PIT-127 — ActionView must not reauthorize capabilities after Contract V2 is issued

- 现象：The deployed enterprise initialization entry returned a successful ui.contract.v2 with pageVisible=true and all five native buttons, but ActionView redirected the user to /workbench?reason=CAPABILITY_MISSING because a second frontend capability check rejected stale action-meta required capabilities.
- 根因：Menu and scene authorization had been converged in the backend contract, but ActionView load preflight still called evaluateCapabilityPolicy against nextMeta.required_capabilities, creating a second frontend authorization authority after the contract had already authorized the page.
- 必须：After Contract V2 is issued, ActionView consumes the contract status, access policy and executable actions; it must not re-evaluate menu/action capability grants. Contract denial remains fail closed through the contract access guard. Entry visibility and native authorization stay owned by the backend navigation/contract chain.
- 验证：make verify.frontend.typecheck.strict, make verify.frontend.contract_basis.unit (16 tests), and the real daily enterprise-initialization company save/readback journey on the exact deployed SHA.
- 来源：frontend/apps/web/src/app/action_runtime/useActionViewLoadPreflightRuntime.ts; frontend/apps/web/src/views/ActionView.vue; deployed contract pageVisible=true but browser redirected to CAPABILITY_MISSING action_id=966

### PIT-128 — pageAuth must derive from reconciled render profile

- 现象：Enterprise initialization published effectiveRenderProfile=readonly and pageVisible=true, but sourceContext pageAuth was none because pageAuth was still derived from the original create profile.
- 根因：The assembler reconciled render_profile to readonly but sourceContext authorization recomputed from the pre-reconciliation create profile, so ACL create denial overrode the page readability verdict.
- 必须：After render-profile reconciliation, every pageAuth projection must consume effective_render_profile. Keep fail-closed page denial only when the effective profile remains create and creation is denied.
- 验证：make verify.unified_page_contract.v2.runtime passed 166 tests; verify.unified_page_contract.v2.assembler passed 44 tests; verify.p0_contract_producer.p0a.descriptor_conformance passed 5 real ORM tests; ci.local.iteration passed 29 affected targets.
- 来源：addons/smart_core/core/unified_page_contract_v2_assembler.py; addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py; addons/smart_construction_core/tests/test_p0_contract_producer_p0a.py; .runtime/enterprise-form-persistence-contract/page-auth-effective-profile/ci-local-iteration-r2.log

### PIT-129 — Release probes must consume the current Contract V2 scene route

- 现象：The complete frontend release gate opened /r/payment.request/39 and /s Scene paths, but the product router only registered /p/:sceneKey, so a valid record rendered as not-found before any Contract V2 request.
- 根因：The release-hardening browser retained legacy route constructors and legacy action_open response matching after the product route authority had converged to Scene page routes.
- 必须：Release and acceptance probes must build record and collection routes from the target scene_key using /p/:sceneKey, pass record_id as a query fact, and match source_type=scene_contract by exact scene and record identity. Guards must reject legacy /r and /s probe routes.
- 验证：verify.frontend.delivery_hardening.guard passed 63 tests, verify.frontend.contract_route.guard passed, and ci.local.iteration passed all 23 affected targets; the exact-head full frontend release lane and exact-main complete release gate remain the runtime integration proof.
- 来源：scripts/verify/frontend_delivery_hardening_browser.mjs; scripts/verify/frontend_delivery_hardening_guard.py; scripts/verify/test_frontend_delivery_hardening_guard.py; .runtime/enterprise-form-persistence-contract/page-auth-effective-profile/frontend-release-evidence/frontend-release-audit/gate-result.json

### PIT-130 — Same-job performance control needs an explicit source identity mode

- 现象：The exact-main frontend release run switched to the Base commit and immediately failed in acceptance.frontend.fixture with DENY: isolated frontend release checkout identity mismatch.
- 根因：The frozen release identity correctly bound Candidate CHECKOUT_SHA and SC_SOURCE_REVISION, but had no declared role for a Base working tree used only as a same-environment performance control, so the validator rejected the legitimate control checkout.
- 必须：Add an explicit SC_FRONTEND_RELEASE_CONTROL_SHA mode that permits only the declared distinct control SHA as the working-tree HEAD while requiring CHECKOUT_SHA and SC_SOURCE_REVISION to remain the Candidate, the control SHA to be an ancestor of the Candidate, and the frozen environment/database/volume identity to remain unchanged; never bypass the identity guard or relabel the Candidate.
- 验证：Run scripts/verify/test_frontend_release_ci_identity.py with positive control, missing/malformed control, same-SHA, and non-ancestor negative cases; run verify.frontend.delivery_hardening.guard and verify.ci.scheduled_gates, then repeat the exact-main full release.
- 来源：GitHub run 48234464680 Measure same-environment performance control; logs show HEAD switched to 6d5911211 then DENY: isolated frontend release checkout identity mismatch.

### PIT-131 — Base performance control must run the candidate measurement harness

- 现象：The exact-main run switched to the Base commit and still failed DENY: isolated frontend release checkout identity mismatch after candidate control support had merged, because the Base commit executed its older identity harness.
- 根因：Switching the worktree to Base replaced both product source and the measurement harness. A newly introduced control capability cannot exist in an arbitrary pre-change Base, so the control run must use the Candidate harness while retaining Base product source and immutable Candidate environment identity.
- 必须：Before measuring the Base control, overlay the declared candidate-owned identity harness from CHECKOUT_SHA onto the Base checkout, verify the overlay bytes/identity, and restore the exact Candidate checkout after measurement. Never require the Base commit to pre-contain new harness code, never relabel Candidate SC_SOURCE_REVISION, and never disable the control identity guard.
- 验证：Static delivery guards must require the candidate harness overlay and restore path; run verify.frontend.delivery_hardening.guard and verify.ci.scheduled_gates, then repeat the exact-main full release and confirm the control step completes before candidate measurement.
- 来源：GitHub run 48240086294 Measure same-environment performance control; HEAD switched to 2fcb8767f (main before the control-identity merge) and its old identity script rejected the declared control working tree.

### PIT-132 — Performance control checkout helper must live outside the switched worktree

- 现象：The Base performance measurement completed and then failed to restore Candidate because scripts/ci/frontend_performance_control_checkout.sh was absent from the older Base checkout.
- 根因：The workflow executed prepare and restore through a candidate-only helper stored inside the Git worktree. Switching to Base removed that helper before restore, so the trap itself became unavailable.
- 必须：Copy the candidate-owned control checkout helper to an immutable runner-temp path before switching source, and use that same external helper for both prepare and restore. Never execute checkout lifecycle recovery through a script that can disappear with the checkout.
- 验证：Static delivery guards must require the runner-temp helper copy before prepare and both prepare/restore calls through the copied path; run the checkout state-machine unit and delivery hardening guard, then repeat exact-main full release.
- 来源：GitHub run 48244724168 Measure same-environment performance control; Base probe completed, then restore reported bash: scripts/ci/frontend_performance_control_checkout.sh: No such file or directory.

### PIT-133 — Retired product routes must be retired from every architecture verifier

- 现象：The exact-main operator release failed in professional_quality_checks because web_contract_v2_frontend_architecture_guard still required /a/:actionId, /f/:model/:id, /r/:model/:id and ContractFormRoute router ingress after the product had converged to /p/:sceneKey.
- 根因：The frontend product route was migrated to the single ContractPageRoute scene ingress, but an independent P4 architecture guard and its route matrix retained the pre-migration route tokens.
- 必须：When a product route converges, update every independent architecture verifier in the same owning change and add positive and negative tests against the current unique ingress. Do not restore retired routes to satisfy a stale guard.
- 验证：verify.unified_page_contract.v2.web_architecture must run non-zero cases proving /p/:sceneKey plus both ContractPageRoute render kinds pass and legacy route/ContractFormRoute ingress fails; verify.frontend.contract_route.guard, guard inventory and path ownership must pass; rerun the locally executable release long chain and exact-main release after merge.
- 来源：GitHub run 48312884629 professional_quality_checks job 148334668919; scripts/verify/web_contract_v2_frontend_architecture_guard.py; frontend/apps/web/src/router/index.ts

### PIT-134 — Product iteration must not verify Odoo native authorization mechanisms

- 现象：Exact PR #1194 backend_suite(0) expanded TestBusinessRole into native group inheritance, has_group, ACL, revocation and scheduling cases; the broad rerun had to be cancelled.
- 根因：A changed product test/audit was allowed to emit class-level ORM selectors after the product fact closure proof was already available, so unrelated Odoo native behavior entered the remote iteration.
- 必须：For construction product iterations, select only TestScenarioDirectInitialization.test_installed_database_facts_match_contract; any additional ORM selector or class-level Odoo native authorization regression must fail closed before execution.
- 验证：PYTHONPATH=scripts/ci python3 -m unittest scripts.ci.test_contract_mechanism_impact scripts.ci.test_backend_suite_plan (118 tests), exact backend plan inspection, and make verify.product.fact_closure.orm.
- 来源：GitHub Actions run 48460668369 backend_suite(0) at 0fe803bde; current product fact closure gate in AGENTS.md and config/ci/contract_mechanism_impact_v1.json

### PIT-135 — Native Action Scene targets must resolve without menu authority

- 现象：A parent Contract V2 issued a valid nested native Action Scene target, but opening that Scene returned SCENE_NATIVE_TARGET_INVALID because the target Action had no primary-menu identity.
- 根因：The native-delegate resolver searched only published route-authority navigation and did not reverse the exact stable Scene identity to the installed Action XMLID or runtime Action identity.
- 必须：A Scene identity produced by P0 must be resolvable by the P0 target runtime from its own exact native reference. Resolve the stable key to one installed Action, recompute the forward key and require equality, then continue through normal Contract V2 permission checks. Never require a menu, accept client Action IDs, guess by model, or add a duplicate mapping.
- 验证：Run verify.scene.shell_compiler.unit, verify.ui_contract.v2.revalidation.orm, and verify.product.fact_closure.orm; the latter must materialize every enterprise-initialization target Contract V2 from installed facts before deployment.
- 来源：runtime/enterprise-initialization-main-9c0b5d4d-20261210/report.json; ui.contract.v2 SCENE_NATIVE_TARGET_INVALID for entry.smart_construction_core.action_sc_enterprise_company on main 9c0b5d4deeccdbd58c8cd42c28dc45cf50a756d6

### PIT-136 — Button journey verifier must follow canonical route and declared view modes

- 现象：The enterprise initialization verifier passed the first button but used the /s compatibility path and a single browser-back step; later it forced a form detail for a tree-only action and timed out.
- 根因：The verifier stored the system.init compatibility route instead of the actual /p page route, assumed history depth from DOM clicks, and treated every row primary control as proof that the contract declared a form view.
- 必须：Acceptance tools must record the actual canonical page URL after navigation, use bounded history attempts with a canonical-route fallback, and enter record detail only when the source contract action declares view_modes containing form. Preserve list-only actions as successful target openings with detail not_available.
- 验证：Run verify.local.dev.enterprise_configuration.consumer.unit and the read-only deployed enterprise initialization journey; all advertised buttons must pass and tree-only actions must not wait for a form.
- 来源：runtime/user-operation-validation/enterprise-initialization-main-35be867a-depthfix3-20261210/report.json and successful depthfix4 report on rc.98

### PIT-137 — Presentation tier is not a singular primary action

- 现象：Collection action runtime called presentation.tier=primary actions primary actions, while the contract only declares a presentation tier and reserves primaryResolution for form/record-state resolution. The contract-basis ledger also cited the form-only enforcer as the collection declaration source, and budget errors referenced a non-existent top-level surface_policies path.
- 根因：Presentation grouping was conflated with business primary-action authority, and declaration provenance was inferred from a similarly named helper instead of the actual schema and producer facts.
- 必须：Collection pages consume actionRuleList[].presentation.tier and presentationPriority only as presentation grouping and report exact actionContract.surfacePolicies paths. They must not infer a singular primary business action or consume actionContract.primaryResolution, which remains form/record-state authority. Contract-basis bindings must cite the actual schema or producer.
- 验证：Run make verify.frontend.contract_shape_projection.unit (110 cases), make verify.frontend.action_view_page_actions.unit (19 checks), make verify.frontend.contract_basis.unit (25 tests), make verify.frontend.typecheck.strict, make verify.frontend.lint.src, make verify.frontend.build, and make ci.local.iteration.
- 来源：PR #1205 frontend contract-consumption closeout; owner review that the contract has no standalone primary-action semantic; branch refactor/frontend-contract-consumption-closeout-20261210 before new local HEAD.

### PIT-138 — Keep occurrence options through relation adapters

- 现象：Web 多对多标签按钮携带字段位置，但页面适配层丢弃位置，正式快建拒绝请求
- 根因：组件和表单运行时已接入位置级授权，页面适配器仍声明旧的字符串参数，静态守卫也沿用了旧创建调用
- 必须：关系搜索、快建和回填必须完整传递字段位置。修改表单适配时同时运行关系守卫的反例和实际组件测试
- 验证：make verify.frontend.professional_relation_field.unit verify.frontend.contract_field_occurrence_identity.unit
- 来源：FRONTEND-PAGE-IDENTITY-CLOSEOUT-01-20261211 relation occurrence recheck

### PIT-139 — Classify synthetic browser checks as local targeted verification

- 现象：ci.local.iteration stopped before tests when a native import change selected its synthetic browser target
- 根因：The target name contains browser, while the local selection policy defaults every browser target to candidate-only
- 必须：Declare loopback synthetic-browser targets explicitly as local checks and keep candidate environments in the candidate lane
- 验证：test_native_import_synthetic_browser_is_available_in_development
- 来源：FRONTEND-PAGE-IDENTITY-CLOSEOUT-01-20261211 incremental iteration log

### PIT-140 — 立项 Scene 产品事实夹具必须隔离发布状态

- 现象：核心模块独立安装的产品事实用例读取立项 Scene 得到 409；共享发布夹具后，供应商应付科目校验误见已发布的关联创建入口。
- 根因：立项断言依赖已发布快照，核心模块独立安装没有发布器；为立项补出的快照如果跨断言存活，会改变后续应针对原安装状态核验的事实。
- 必须：在可回滚的保存点内通过正式组合器准备立项声明，再回到原安装状态继续其他事实对账。涉及同一工作树的 ORM 门禁按顺序运行。
- 验证：make verify.product.fact_closure.orm，应覆盖立项及供应商会计科目两种发布状态，不扩展 ORM selector。
- 来源：addons/smart_construction_core/tests/test_scenario_direct_entry_initialization.py

### PIT-141 — Scene 创建条件读取必须先校验运行态契约

- 现象：Web 启用 Scene 创建表单的条件读取后，命中旧的创建 ETag 快捷分支会提前返回 304。
- 根因：原生委派进入普通契约处理器时，旧 ETag 读取发生在最终节点、组件能力和当前运行态封装之前。
- 必须：Scene 重新读取沿已准入的原生委派完成当次运行态校验和封装，再比较 ETag。将直接创建入口的既有快捷分支限制在其原调用范围。
- 验证：运行契约 V2 节点与边界单测，覆盖 Scene 创建、直接创建、记录绑定及联动授权的快捷分支选择。
- 来源：addons/smart_core/handlers/ui_contract_v2.py

### PIT-142 — Payment term fixture assertion ignores HTML normalization

- 现象：The payment-term note assertion compared a Markup field carrying a <p> wrapper with a plain-text literal and failed after successful module installation.
- 根因：account.payment.term.note is an HTML field normalized by the ORM, so the test literal was not equivalent to the installed database value.
- 必须：For human-readable HTML product facts, normalize the installed value with html2plaintext before exact text comparison while retaining exact checks for name and calculation fields.
- 验证：Re-run verify.product.fact_closure.orm with a normalized note assertion and require the sole selected test to pass with database_installation and installed_facts_to_generated_contract evidence.
- 来源：.runtime/test-baseline/1797145099961693778/odoo.log: payment_term.note Markup mismatch at test_scenario_direct_entry_initialization.py line 145

### PIT-143 — CSV template assertion compares complete row items

- 现象：A material template test expected a five-field mapping to be contained as a complete dict_items view in a CSV row that also carries optional auxiliary unit and remark columns.
- 根因：dict_items containment requires all key-value pairs to match, so it is unsuitable for asserting a required subset of a CSV row.
- 必须：Assert each required CSV field individually or compare a projected subset; reserve complete-row equality for schemas with an exact declared column set.
- 验证：Re-run verify.product.fact_closure.orm after changing the template assertion to compare required fields one by one.
- 来源：.runtime/test-baseline/1797152196671185680/odoo.log: template row dict_items mismatch at test_scenario_direct_entry_initialization.py line 310

### PIT-144 — Repository history verification needs published refs

- 现象：PR #1275 professional quality reported RH021 for three registered audit blobs still present on GitHub.
- 根因：The exact-candidate professional runner fetched only the base, head and origin/main. The audit blob paths were reachable from a separate public remediation branch.
- 必须：Provide authoritative public branches and tags when the professional runner invokes the repository-wide history guard. Recheck exact checkout identity after fetching refs.
- 验证：Use the workflow contract to verify fetch scope and ordering. Require the exact PR quality gate to pass with the existing exception registry.
- 来源：GitHub Actions run 49632104135, job 152856017014

### PIT-145 — Git object enumeration drops reused blob paths

- 现象：A live oversized evidence exception was rejected with RH021 when the same blob also existed at an earlier path.
- 根因：git rev-list --objects provides a single path hint per blob. Exact exception liveness requires every committed path occurrence.
- 必须：Use the same committed path occurrence metadata as the full history guard when checking a candidate exception against public refs. Keep exception matches bound to the exact path, object and size.
- 验证：Run the history guard regression with one oversized blob at two retained paths and require the candidate guard to find the registered second path.
- 来源：Independent review of GitHub PR #1275 at 62efe5eda and test_candidate_accepts_exception_live_in_another_public_ref

### PIT-146 — 隔离浏览器写入探针需要独立工具身份

- 现象：付款新建诊断在构建和登录通过后，被 delivery-hardening 的 isolated-write 策略拒绝
- 根因：通用交付诊断工具的操作目录只授权只读与模拟写入，新增真实保存探针沿用了该身份
- 必须：真实保存使用独立的测试 profile 工具身份与专属写入租约，保留原通用工具的操作边界
- 验证：验证旧工具继续拒绝实际写入，专用工具仅接受 test profile 隔离写入，并绑定候选重跑
- 来源：GitHub run 49976459559 exact e0446bf9f

### PIT-147 — 原生明细回放需要包含契约声明的金额辅助字段

- 现象：真实付款初始化请求返回 HTTP 200 后，Vue 在 one2many_initial_snapshot 停机
- 根因：明细命令回放只按列名校验，金额列的 currencyField 已声明为数据依赖但不是独立显示列
- 必须：回放使用现有明细数据字段集，保留已声明技术字段参与后续计算并拒绝未声明字段，写入继续遵循原有字段权限
- 验证：原生收据确认货币字段，回归覆盖 CREATE 和 LINK 技术字段、后续联动载体及未声明字段拒绝，待隔离浏览器重跑
- 来源：run 49977790361 和付款原生明细收据

### PIT-148 — 原生联动差分需要保留新建草稿的只读计算基线

- 现象：新建付款删除最后一条明细后仍显示上次合计及只读金额，无法回到直接填写
- 根因：自有准入过滤掉原生联动用于比较的只读非存储计算值，原生在空明细时把默认 false 和 0 视为无变化
- 必须：已准入关系变化可携带其原生声明的只读计算基线，保留现有写入准入与审批状态保护
- 验证：真实 ORM 对账保留和省略显示基线，修复后清空明细返回 false 和 0；现有审批状态与字段边界测试继续通过
- 来源：GitHub run 49979110671 及本地安装态 run 1797483781044845297

### PIT-149 — 浏览器真实回读先解析 Intent 响应包

- 现象：付款直接填写后的创建返回新记录身份，回读却报告字段不匹配
- 根因：浏览器已认证请求辅助函数返回 status 和 body 的响应包，断言误从外层读取 records
- 必须：用既有 successfulIntentData 校验并解析响应包后对账，保存回读必须保留原字段断言
- 验证：按当前浏览器验收入口重跑创建及记录回读，并保留脱敏字段差异
- 来源：GitHub run 49980896785

### PIT-150 — 动态恢复可编辑后保存使用当前正式控件状态

- 现象：正式付款表单删除明细后恢复输入 31，创建与回读仍得到 0
- 根因：正式表单无旧布局节点；补收脏字段时，初始只读描述符否决了当前可编辑的契约控件
- 必须：正式表单的编辑与拾取已修改字段应以当前同一控件权威为准；无正式裁决时使用既有描述符，并保留后端权限
- 验证：前端测试覆盖未授权、只读转编辑可保存 31、再次只读阻断；真实 ORM 接收 31 明细为空后保存并回读 31；浏览器增加提交金额断言
- 来源：GitHub run 49982419669 和 ORM 1797485208845594623

### PIT-151 — SQL 报表模型在来源表之后注册

- 现象：标准经营总览视图在空库安装时报 UndefinedTable，缺少 sc_treasury_ledger。
- 根因：核心模型间接导入 support，提前注册了经营总览视图；安装逐模型执行 init，资金台账实体尚未建表。
- 必须：在模块依赖表注册完成的位置导入依赖实体的 SQL 报表模型；不得捕获缺表后静默建空视图。
- 验证：受管空库安装并通过唯一产品事实对账，同时保留 SQL 报表真实数据源回归。
- 来源：PR #1305 71a708ea1 安装日志 .runtime/test-baseline/1797752429005560380/prepare.log

### PIT-152 — Demo 通用驾驶舱覆盖场景风险投影

- 现象：隔离 Demo 校验在 S73 失败，风险治理项目返回 warn。
- 根因：场景已写入成本和进度风险输入，通用驾驶舱种子又两次显式写入存储计算字段 health_state。
- 必须：由专属场景持有的计算投影必须保留业务事实来源，种子重放从指标重新计算而非写死风险结果。
- 验证：保持 demo.verify 的 S73 风险投影断言，完整隔离装载和重放均应从实际业务指标读到 risk。
- 来源：demo_addons/smart_construction_demo/models/project_demo_cockpit_seed.py; scripts/demo/verify.sh; GitHub demo.ci 50603410419

### PIT-153 — Demo 重放结算采购依据沿用经办身份

- 现象：从完整场景装载进入同库发布样本重放，校验已审批结算的采购关联时触发字段 AccessError。
- 根因：草稿写入使用既有结算经办岗，已审批校验却回到原提交人读取受采购读取能力保护的字段。
- 必须：种子重放按同一字段的既有授权席位回读不可变关联，继续核对采购状态、行额和产品。
- 验证：通过现有 Demo 生命周期验证及 demo.ci 的同库 load_release，保持产品 ACL 和验收断言。
- 来源：demo_addons/smart_construction_demo/seed/steps/step_40_contracts_demo.py; GitHub demo.ci 50605132820

### PIT-154 — Demo 发布回读必须匹配真实业务单据身份

- 现象：完整场景及同库发布种子装载通过，发布验收仍按已停用的 DEMO_COCKPIT_R2 前缀查到零条。
- 根因：种子改由原生模型和状态机生成真实合同、成本及收付款，验证继续依赖历史标记名称。
- 必须：发布回读核对同项目成组的真实合同方向与状态、成本明细和收付款阶段，保留样本完整性断言。
- 验证：用现有 demo.ci 验证同库重放、发布样例与正式产品覆盖。
- 来源：scripts/verify/demo_release_seed.sh; demo_addons/smart_construction_demo/models/project_demo_cockpit_seed.py; GitHub demo.ci 50606356841

### PIT-155 — Demo 正式产品覆盖报告由宿主回收

- 现象：全量场景、同库重放及发布样例均通过，覆盖状态生成后因 Odoo 容器无法写宿主目录而丢失。
- 根因：执行入口在宿主创建 artifacts/demo，但 Odoo 运行身份无权写该挂载路径。
- 必须：覆盖报告先写入容器临时目录，受管入口沿用 compose cp 取回，报告和失败断言不依赖宿主目录开放写权限。
- 验证：使用既有 demo.ci 完成覆盖检查并验证回收报告。
- 来源：make/dev_test.mk; scripts/verify/demo_formal_product_coverage_runtime.py; GitHub demo.ci 50607704499

### PIT-156 — Demo 正式入口覆盖使用实际用户和正式场景身份

- 现象：正式入口审计识别了 144 个菜单，但角色首页没有解析，四项配置样例为空。
- 根因：通用审计将纯 Scene 的运行菜单身份等同于 Odoo 原生菜单，同时发布样例缺少企业授权操作轨迹和可编辑的菜单配置。
- 必须：以 Demo 实际用户解析正式发布场景，通过既有作用域匹配场景身份，用合法配置动作生成业务样本并保持产品默认权限。
- 验证：同一隔离环境运行现有场景重建、同库非重置重放、正式入口和样例覆盖检查。
- 来源：scripts/verify/demo_formal_product_coverage_runtime.py; demo_addons/smart_construction_demo/seed/steps/step_formal_product_surfaces.py; GitHub demo.ci 50608772811

### PIT-157 — 分析搜索面板必须来自 Action 生效搜索视图

- 现象：通用 Search View 解析器已包含面板字段，安装态发布契约却缺少 search_panel，分析页无法取候选及计数。
- 根因：Action 使用 app.search.config 单独解析，原路径跳过面板字段，模型默认 Search View 编排也可能覆盖 Action 自有面板。
- 必须：在已解析的 Action Search View 生成面板身份及设置，备用视图编排禁止覆盖面板。候选范围验证必须回读最终发布契约。
- 验证：唯一 ORM 门禁以已安装劳务报表继承视图核对面板、计数、范围、下钻和工作簿，并用同源码浏览器路径对账。
- 来源：NATIVE-ANALYSIS-20261215 20a7fdfe6 .runtime/test-baseline/1797320259970949435/receipt.json

### PIT-158 — 搜索视图定义的原地修改必须使契约缓存失效

- 现象：Action 和 Search View ID 保持不变时，继承视图改了筛选域，热缓存仍交付旧筛选和旧分析查询版本。
- 根因：缓存源令牌只绑定最新视图记录写入时间，同一事务内变更无差异，非最新的继承视图也可能未反映在令牌。
- 必须：缓存源令牌绑定原生 Search View 结构和继承事实，分析查询版本绑定交付的搜索声明。
- 验证：在安装态与真实浏览器热缓存中原地改域，核对新聚合金额，旧统计、下钻与工作簿请求拒绝。
- 来源：NATIVE-ANALYSIS-20261215 2451cac6c .runtime/test-baseline/1797321166544105875/receipt.json

### PIT-159 — 前端调用新 Intent 时必须发布其契约目录

- 现象：实际分析请求可执行，但集成预检没有办法从前端清单确认分析 Intent 已发布。
- 根因：回读覆盖了运行态处理器，生成目录与前端权威登记未同步。
- 必须：新增 Intent 同时生成发布目录并登记前端消费出处，保持静态守卫与运行态契约证明。
- 验证：verify.contract.catalog 与 verify.frontend.decision_authority.unit 均通过。
- 来源：NATIVE-ANALYSIS-20261215 .runtime/native-analysis-inventory/hierarchy-generated-preflight-r2.log

### PIT-160 — 分析页原生控件的职责应由设计系统接管

- 现象：透视和层级筛选通过运行回读，但发布预检识别出分析页、配置面板与矩阵的原生行为绕过。
- 根因：分析页面直接管理控件 DOM 和按钮外观，未复用设计系统控制入口。
- 必须：使用共享折叠、单复选和按钮，原生选择器与矩阵的 HTML 语义落在设计系统适配器。
- 验证：ci.generated_evidence.preflight 与 verify.frontend.primitive_adapter.unit 均通过，并按实际交互标签回读浏览器。
- 来源：NATIVE-ANALYSIS-20261215 .runtime/native-analysis-inventory/hierarchy-generated-preflight-r3.log

### PIT-161 — 普通产品迭代不得触发 ci:candidate 完整候选链

- 现象：普通 feature PR 调用 candidate.required_checks.dispatch 后被加上 ci:candidate，普通四项检查被取消，并额外运行 Release L3 原生机制验证和完整前端候选矩阵。
- 根因：Make 入口只校验 PR head 身份，没有按正式 release 节点约束候选发布用途；工作流把标签视为完整候选请求，普通产品迭代可被误升级为整版候选。
- 必须：显式候选发布只允许 release/* 正式候选节点。Make dispatch 必须在任何标签写入前调用统一边界守卫，四类 PR 工作流必须消费同一分类结果并 fail-closed；普通产品迭代不得请求该路径，也不得通过删除现有标签规避失败。
- 验证：verify.ci.workflow.contract 与风险分类负例覆盖 feature/fix 拒绝、release 允许以及标签写入前阻断；受影响本地计划只含唯一产品事实 ORM。
- 来源：PR #1327 job 157361185209; make candidate.required_checks.dispatch; scripts/ci/candidate_publication_boundary.py

### PIT-162 — 选测依赖测试必须验证覆盖而非冻结完整目标集

- 现象：为行政中心守卫补齐真实输入依赖后，原有精确相等断言把新增的 menu、action guard、ORM 或角色能力目标判为失败，尽管必需的行政中心守卫已经被选中。
- 根因：路径规划器会同时路由同一源文件对多个所有者检查的影响，测试却把当前实现的历史目标快照误写成唯一合法集合，导致新增正确依赖无法通过。
- 必须：验证输入到目标的覆盖义务时，必须断言所有必需目标都被选中，并只针对明确的禁止目标做负例；不得把完整目标数组冻结为唯一合法结果，也不得因此删除规划器依赖。
- 验证：运行 PYTHONPATH=. python3 scripts/verify/test_frontend_dev_incremental.py，要求 385 项测试全部通过，并确认安全、记录规则、ACL、manifest、视图及其守卫路径均包含 verify.product.administration_center.wave1.guard。
- 来源：PR #1327 R1 整改：scripts/verify/test_frontend_dev_incremental.py 选测测试失败详情与修复后 385 tests OK

### PIT-163 — 角色目录增长必须驱动优先级守卫和普通选测失效

- 现象：正式角色目录与 ROLE_PRECEDENCE 已增加到 24 个角色，但策略映射守卫仍用旧 22 角色硬编码名单，并且普通增量选测没有在角色目录或策略映射变化时选择该守卫，导致普通 PR 全绿而完整专业质量检查失败。
- 根因：期望角色顺序被复制成独立手写常量；exact override 只保留原目标列表而遗漏策略守卫，生成来源也没有完整映射到该守卫。
- 必须：角色优先级守卫必须从正式角色目录的 precedence 排序投影期望顺序，并排除 catalog 声明的 capability roles；策略映射、正式目录及其 XML/JSON 生成链变化必须选择该守卫。测试必须保留角色缺失、顺序错误和目录驱动反例，选测断言应验证必需目标包含关系并保留已有目标。
- 验证：运行 make verify.construction.policy_maps.unit，要求目录驱动正例及缺失、乱序负例全部通过；运行 scripts/verify/test_frontend_dev_incremental.py，要求六类角色目录输入均选中 verify.construction.policy_maps.unit 且 386 项测试通过。
- 来源：PR #1327 cc26ab378 独立终审；旧 job 157361185233 失败 test_mainline_role_precedence_is_locked；R2 复现与修复

### PIT-164 — GitHub 跨任务输出会丢弃配置事实范围

- 现象：PR #1329 专业质量门禁在 Materialize owned-logic plan identities 失败，配置事实范围在执行任务中缺失
- 根因：GitHub Actions 对包含视图 XML 的大块配置范围应用敏感输出过滤，跨任务输出被省略
- 必须：跨任务仅传计划摘要和是否需要闭环的布尔量。执行任务用同一 base/head 重建并核对计划摘要，从校验后的计划提取范围供唯一 ORM 入口使用
- 验证：运行 make verify.ci.precise_selection.unit，并用含敏感字段名的配置计划验证本地执行输入和证据一致
- 来源：PR #1329, Actions run 51037256640, jobs 157576126486 and 157576332356

### PIT-165 — 原生字段选测须核对审计字段的不可复制属性

- 现象：PR #1329 R1 在精确产品事实闭环中报告 native field scope is not executable
- 根因：选测器无法识别 Odoo 字段中的显式 copy 声明，整份原生字段范围被阻断
- 必须：显式 copy 值进入安装态字段对账，删除显式声明时仍须解析字段类型决定的默认值
- 验证：运行 verify.ci.precise_selection.unit 和唯一 verify.product.fact_closure.orm，用安装后的字段回读 copy=False
- 来源：PR #1329 R1 local ORM attempt 1797939229572918506

### PIT-166 — 受管用户导入须在原生字段映射入口拒绝非标准授权字段

- 现象：系统用户导入的角色编码受限，原生映射仍可声明角色选择或权限组字段
- 根因：表单只读和角色编码解析无法约束原生导入字段映射
- 必须：受管导入先核对归一化字段路径，只允许标准企业角色编码作为角色输入，正常表单仍走原授权办理入口
- 验证：通过正式导入 Handler 验证预检、新建和更新均拒绝非标准映射，且账号、权限、审批、邮件没有变化
- 来源：PR #1329 R1 independent review, R2-01

### PIT-167 — 独立表单 SSR 夹具须提供页面标题上下文

- 现象：表单组件测试的旧声明拒绝用例出现额外 Vue 注入告警，导致增量校验失败。
- 根因：独立挂载 NativeFormTreeRenderer 的 SSR 夹具省略了 ContractFormPage 提供的标题上下文。
- 必须：SSR 夹具应提供实际页面提供的注入依赖，保留对非预期告警和非法契约的断言。
- 验证：make verify.form_container_presentation.guard 通过，其中 SSR 覆盖 73 个用例。
- 来源：frontend/apps/web/scripts/node_component_consumption_component_test.mjs

### PIT-168 — 焦点浏览器测试应使用公开弹层定位

- 现象：页面标题验证中的浏览器耦合守卫拒绝新增焦点测试的七处组件库内部选择器。
- 根因：焦点测试按组件库内部 DOM 类名查询弹层。
- 必须：用公开弹层配置提供测试标识，或按可见业务内容定位。保留弹层打开和关闭断言。
- 验证：焦点浏览器测试通过 24 个控件和 7 个弹层，页面标题入口中的耦合守卫通过。
- 来源：frontend/apps/web/scripts/input_focus_ownership_browser_test.mjs

### PIT-169 — 共享渲染清单随页面职责变化同步验证

- 现象：系统用户批次的完整增量验证报出 8 项渲染清单和状态守卫失败，干净基线复现同样的 8 项。
- 根因：共享渲染清单保留了旧的页面状态绑定，且新拆出的企业侧栏目录和分析透视控件缺少明确的归属。
- 必须：变更页面状态载体或拆分组件时，同时验证实际渲染、归属声明及反例。复现的基线失败继续阻断完整增量门禁。
- 验证：候选与 HEAD 90c6a48d8 使用同一锁定依赖，渲染验证失败用例集合逐项相同，候选焦点专用守卫通过。
- 来源：.runtime/system-users-continuation-rendering-baseline-bound.log

### PIT-170 — Chromium 回归与本地容器重启分时执行

- 现象：表单契约浏览器验证在隔离验收环境重启期间出现 ERR_NETWORK_CHANGED，并在零请求时超时。
- 根因：本地 clean 环境重建容器与 Chromium 导航重叠，网络变化中断了测试页面加载。
- 必须：等待受管容器健康后再执行依赖浏览器的回归。按环境变化重试受影响的检查，复用独立通过结果。
- 验证：同一源码在隔离环境稳定后通过系统用户桌面端与移动端导入、读回和角色页签复验。
- 来源：.runtime/system-users-current-main-iteration.log 与 .runtime/system-users-current-main-clean-upgrade.log

### PIT-171 — 平台 ORM 测试复用克隆模板的控制职责

- 现象：独立安装态的测试初始化触发 sc_platform_namespace_bound_duty_uniq，未执行开通回执的业务断言。
- 根因：受管测试模板预置 platform_control namespace，克隆后的库名不同，夹具按当前库名查询遗漏该记录。
- 必须：在同一隔离事务内将预置控制 namespace 绑定当前测试库，再由测试夹具配置入口。
- 验证：在重新构建的 smart_core 测试模板上执行回执门禁与建库任务恢复两个方法，通过 2/2。
- 来源：FIRST-AUTH-04A

### PIT-172 — 隔离候选构建不得继承本地 env-file 选择器

- 现象：release.candidate 在 tracked-only 隔离源码中启动 Makefile 时因 .env.dev 不存在而失败
- 根因：顶层 Makefile 导出本地 env-file 赋值，ENV_FILE 被候选编排器原样传入不含忽略文件的隔离构建
- 必须：候选编排器进入隔离源码前必须移除 ENV_FILE 选择器，隔离构建只消费 tracked source 与显式构建输入
- 验证：运行 make verify.production.release_contract，确认 build 子进程保留 ENV 但不再继承 ENV_FILE
- 来源：2.0.1 candidate attempt 20261231T114103Z-3c7767271dc7435b8e23df744a0fa163; scripts/release/test_release_candidate.py::test_isolated_build_does_not_inherit_local_env_file_selector

### PIT-173 — 移除被后置完整声明覆盖的重复菜单声明仍被误判为生命周期变化

- 现象：修复分支只删除同一菜单 XMLID 的前置重复 menuitem 和 groups 覆盖记录后，产品事实选测器报 record lifecycle requires explicit presence/absence mapping，安装态测试在配置对账前即被阻断。
- 根因：native_configuration_scope 只比较单个变更文件删除前后的记录，没有证明该身份在基线和候选的后续 manifest 数据文件中仍由同一模型的完整声明覆盖；menuitem groups 与 record groups_id 的同义事实也未归一。
- 必须：移除重复原生声明前必须按 manifest 加载顺序证明后置路径在基线和新候选均完整承接同一身份与模型；仅后置 groups 覆盖不能视为完整承接。menuitem.groups 与 ir.ui.menu.groups_id 作为同一权限字段组归一，但其他字段缺失仍 fail closed。
- 验证：make verify.ci.precise_selection.unit：266 tests PASS；正例覆盖后置完整 menuitem 承接，负例覆盖后置仅 groups_id 覆盖仍被拒绝；随后 make ci.local.iteration 与唯一产品事实 ORM 1/1 PASS。
- 来源：PC-CONFIG-CLOSEOUT-03-20261231: .runtime/test-baseline/1798710135707613571/receipt.json 与 .runtime/test-baseline/1798711167820350187/receipt.json；修复后回执 .runtime/test-baseline/1798711476574069486/receipt.json

### PIT-174 — 升级回放夹具必须提交跨阶段事实并归一化序列化类型

- 现象：PC-05 升级回放曾把 Odoo 正常刷新的 write_date 当作业务漂移、把 datetime 与 ISO 字符串跨类型比较判失败，并在第一次升级后未提交新建的跨公司字典，导致第二次升级看不到该记录。
- 根因：回放比较未限定受保护业务字段，JSON 状态加载后的值未先序列化归一，且 Odoo shell 的写入只在同一事务中可见而没有跨进程提交。
- 必须：升级回放必须用同一序列化函数比较持久事实，区分产品字段迁移允许刷新的审计时间与用户维护值的精确保留，并在下一次真实升级前显式提交阶段写入。
- 验证：make verify.business_foundation_ownership.orm 通过 16 个 ORM 测试及 prepare、after_upgrade_1、after_upgrade_2 三阶段证据，收据 .runtime/test-baseline/1798759222164222513/receipt.json。
- 来源：scripts/test/business_foundation_ownership_upgrade_rehearsal.py

### PIT-175 — 日期敏感 ORM 测试模板不得跨 UTC 日直接复用

- 现象：产品事实闭包在 UTC 跨日后复用前一日创建的 smart_construction_scene 模板，付款资金基线数据日期与测试当日不一致，导致 payment.request 提交被 P0_PAYMENT_FUNDING_BASELINE_INVALID 拒绝。
- 根因：一次性 ORM 模板保存了依赖当日日期的合成资金基线，模板复用只按源码模板身份判断，没有包含 UTC 日期这一时间输入。
- 必须：日期敏感安装态测试跨 UTC 日复用时，先通过受管目标并设置 LOCAL_TEST_REUSE_DATABASE=0 重建 worktree 隔离模板；按 environment_defect 分类，不改付款业务规则、不弱化日期校验。
- 验证：LOCAL_TEST_REUSE_DATABASE=0 make verify.product.fact_closure.orm 通过 1/1，收据 .runtime/test-baseline/1798762258489578927/receipt.json。
- 来源：scripts/dev/local_test_runner.py

### PIT-176 — 产品事实闭包付款夹具的 2026 硬编码控制期跨年后永久失效

- 现象：在 2027-01-01 新建并发布当日隔离模板后，verify.product.fact_closure.orm 的付款金额权限回归仍以 P0_PAYMENT_FUNDING_BASELINE_INVALID 拒绝提交，原因均为申请日期不在资金基线控制期内。
- 根因：测试夹具把 project.funding.baseline 的 period_start/period_end 硬编码为 2026-01-01 至 2026-12-31，而 payment.request 新建时采用当前日期 2027-01-01；失败与模板创建日或 PC-05 配置无关。
- 必须：此类跨年失效必须分类为 baseline_evidence_defect。测试应围绕被测付款日期构造相对控制期，或显式固定业务日期；不得重建模板冒充修复，也不得在无关配置批次修改付款守卫或弱化日期断言。
- 验证：2027-01-01 当日重建模板 key 213a65b3201e0684470fa8e6e9163ea3d5140cd682ee146a12c332fe0c4173bd 后仍失败，收据 .runtime/test-baseline/1798764621662269000/receipt.json；PIT-175 的模板跨日假设由此被否定。
- 来源：addons/smart_construction_core/tests/test_scenario_direct_entry_initialization.py

### PIT-177 — linked 工作树创建后的准备阶段使用本地 .env.dev

- 现象：从 linked 工作树执行 workspace.worktree.create 后，新目录已经创建，但 fe.install.cached 被跳过，frontend/apps/web/node_modules 缺失，ci.local.iteration 以 required frontend toolchain dependencies are missing 中止。
- 根因：WORKTREE_PREPARE_ENV_FILE 默认绑定当前 ROOT_DIR/.env.dev；.env.dev 只存在主工作树，git worktree add 已先生效，随后 ENV_FILE 存在性检查失败，留下半准备目录。
- 必须：工作树创建准备必须通过 git common dir 解析主工作树 .env.dev；回归测试必须覆盖从 linked 工作树求值，不能只检查 make 文本。
- 验证：make verify.workspace.worktree.guard：154 tests OK，包含 linked worktree 主仓 ENV_FILE 解析与创建后准备参数强绑定。
- 来源：make/codex.mk WORKTREE_PREPARE_ENV_FILE；scripts/ops/test_safe_worktree_create.py；.runtime/frontend-dev-validation/executions/20270102T040556Z-2247625-698734009/receipt.json

### PIT-178 — 未映射配置范围被推迟到模板和数据库运行态

- 现象：视图删除字段声明后，静态分类已产出 unresolved_fact_scope，但本地 runner 仍启动模板与 ORM，数分钟后才在配置对账失败。
- 根因：check_static_fact_errors 只对语法解析错误 fail-closed，对 removed field declaration、未知生命周期等配置映射缺口继续放行到运行态。
- 必须：任何非空 unresolved_fact_scope 都必须在 managed runtime、模板准备和数据库启动前阻断，并明确要求补齐静态映射。
- 验证：verify.changed.odoo.tests.unit 覆盖 ParseError 与 removed field declaration 均在 managed_runtime 前失败。
- 来源：scripts/dev/local_test_runner.py check_static_fact_errors；scripts/verify/test_local_test_runner.py

### PIT-179 — 整文件选测把无关产品方法变化扩成付款审批检查

- 现象：只修改 project_core 的项目执行计划方法，ci.local.iteration 仍选择 verify.payment.approval_state_machine.unit；只改 finalize 测试中的执行计划断言，仍选择页面 finalize 与契约装配器。
- 根因：路径规则按整个文件绑定目标，没有在已绑定主线基线时用实际变化方法判断目标是否可达。
- 必须：已知整文件规则必须结合 iteration_base 与实际 changed methods 收敛；无法解析、无方法变化或无基线时继续保守选测。
- 验证：verify.frontend.dev.incremental.unit 409 项通过；实际 #1556 变更集只读重放不再选择付款审批和契约装配器，相关方法变化仍保留对应目标。
- 来源：scripts/verify/frontend_dev_incremental.py METHOD_SCOPED_FILE_TARGETS；scripts/verify/test_frontend_dev_incremental.py

### PIT-180 — 把消费者存在证明误当成配置对账目标并触发全页展开

- 现象：按钮已经引入项目执行计划，工具仍要求独立菜单验收入口；一个目标未映射时还会把全部149个页面送入契约对账。
- 根因：P4把“找消费者”这一选面辅助误当成独立通过目标，只信任验收菜单表并硬编码少数按钮，未让修改事实直接进入契约对齐；未映射分支又用全页展开兜底。
- 必须：配置对账目标只能是修改事实、安装态数据库与生成契约逐项一致；修改的动作或受影响视图直接生成契约，菜单/按钮引用只用于同时核对引用关系，原生模块菜单和场景组织不是第二事实源。机制已由完整发版证明并锁定时，配置迭代只对账事实源与数据库并继承最终契约结果，不重复回放机制；禁止用同模型、补菜单或全页展开代替精准对账。
- 验证：make verify.ci.precise_selection.unit 275项通过；真实配置范围安装态 verify.product.fact_closure.orm 通过，锁定机制下 configuration/widget 契约生成为0。
- 来源：.runtime/test-baseline/1798875250416319849/receipt.json; docs/ops/iterations/p4_button_action_consumption_20270102.md

### PIT-181 — 定向 Odoo 测试不得从被测模块推导独立模板

- 现象：verify.changed_tests.orm 选中 smart_construction_core 后创建并重建 sc_test_template__smart_construction_core，尽管完整的 smart_construction_scene 模板已经包含该模块，重复耗时数分钟。
- 根因：run_changed_odoo_tests.py 把被测 MODULE 直接写入 LOCAL_TEST_TEMPLATE_MODULE，并把回执运行时模板身份也固定为被测模块，导致模板身份绕开完整主线模板策略。
- 必须：被测模块只决定执行哪些测试；模板模块必须来自声明的完整产品模板策略。完整模板已包含被测模块时只能复用该模板并升级受影响模块，不得另建单模块模板。
- 验证：make verify.changed.odoo.tests.unit 112 项通过（1 项既有跳过），并确认 environment_plan 为 reuse: template_database=sc_test_template__smart_construction_scene，未新建模板。
- 来源：scripts/dev/run_changed_odoo_tests.py; scripts/verify/test_run_changed_odoo_tests.py; make verify.changed_tests.orm

### PIT-182 — 锁定机制必须消费统一影响分类且禁止混合变更掩盖机制变化

- 现象：配置迭代范围原先只携带事实映射，没有完整传递机制变化、契约生成变化和运行时派发变化；混合提交即使包含机制源码，也可能误走锁定继承。
- 根因：产品事实范围在生成后没有把统一机制分类结果写入 configuration_fact_scope，锁定判断也缺少运行时派发与证据状态字段的强校验。
- 必须：统一分类器必须把机制源码、协议结构、扩展接线、共享/运行时依赖和非法未知路径判为需重验证；产品动作、视图、数据、ACL、业务代码、测试、文档和P4评估工具不改变生产契约生成机制。锁定继承只允许 mechanism_changed=false、contract_generation_changed=false、runtime_dispatch_changed=false、evidence=reuse_confirmed_mechanism_baseline；任一缺失或为真都fail-closed。
- 验证：make verify.ci.precise_selection.unit 275项通过；纯配置保持inherited_locked_mechanism，夹带native_view_projection或非法路径同批变为revalidation_required；真实候选configuration/widget契约生成均为0。
- 来源：scripts/ci/contract_mechanism_impact.py; scripts/ci/test_contract_mechanism_impact.py; addons/smart_construction_core/tests/configuration_fact_reconciliation.py

### PIT-183 — VM-loaded runtime values require structural comparison

- 现象：The first-window route-sync plan asserted equal values but strict deep equality failed because the runtime object came from another VM realm.
- 根因：node:assert/strict compares VM-realm object prototypes even when the returned data is structurally identical.
- 必须：Project VM-loaded runtime values into the test realm or compare their serialized structure; do not change correct product behavior to satisfy a cross-realm prototype mismatch.
- 验证：Run verify.action_view_runtime_smoke.behavior after replacing the direct strict comparison with the smoke structural comparison.
- 来源：.runtime/agent-runs/FRONTEND-URL-01-P0-20270102/route-runtime-smoke.log
