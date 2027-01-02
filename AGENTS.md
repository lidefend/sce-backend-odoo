# Agent Instructions

## 开发阶段单向前迭代（2027-01-02，所有者裁定）

- 系统尚未正式投入使用。日常迭代以可复用的稳定合成数据库基线，加上当前候选源码在隔离库
  升级后的原生配置、有效契约和新建业务单据为验收基准。远端 clean/fresh 检查独立承担全新
  安装与正式资格证据；不得要求本地每次迭代重复从零安装。只有正式模式、远端全新安装证据或
  显式全新安装审计要求从零安装。
- 稳定合成数据库基线必须由精确最新主线创建并登记；候选分支的升级产物只作为该候选的
  精确复用缓存，不得成为其他候选的兼容基线。
- 默认直接修正当前权威事实及其消费链。不得为旧数据、旧角色版本、历史草稿或已退役字段新增兼容分支、双写、兜底、迁移或回填逻辑。不得手工回填展示字段来满足验收。
- 计划、实现、验收和评审均不以取得历史样本或历史数据兼容为前置条件或合并门槛。稳定合成
  数据库基线及其隔离升级是当前候选验证环境，不构成历史数据迁移承诺；已知升级风险在正式
  版本资格阶段统一治理，仅在所有者明确指定专项时纳入对应范围。
- 保留当前版本的权限、公司隔离、业务校验和有效回归测试。本约束不授权删除已有数据、重置租户或绕过受管验证。

## 事实层配置优先与单一事实源（2026-12-24，所有者最新裁定，最高优先）

- 开始任何产品行为、页面入口、权限、呈现、配置或机制改动前，必须先判断 Odoo 原生能力、
  正式产品事实和现有配置数据能否表达或解决。事实层配置数据能够解决的，必须在所属事实层
  修正，并由既有投影、生成和消费链完成闭环。
- 事实层能够解决时，严禁新增平行配置键、同义字段、第二份菜单/动作/路由策略、模型、handler、
  intent、协调层或前端常量来承载同一事实。不得把“需要验证”“运行时读回不方便”或
  “补充说明”作为新增第二事实源的理由。
- JSON、校验和、baseline、报告和其他声明策略只能是权威事实经既有生成器产生的派生产物。
  不得手工维护与权威事实并行的值；投影缺失时修复所属生成器或消费链，不复制业务值补齐。
- 只有证明现有原生能力与事实层配置确实无法表达，且新增机制本身获得所有者明确授权时，
  才允许新增权威事实或机制。计划、run 记录和 PR 说明必须写清既有事实所有者、已尝试的配置、
  具体表达缺口及为何不能复用。
- 静态守卫和回归测试应直接读取权威事实及其共享投影函数，检查派生结果是否一致，禁止把
  同一业务值再写成一份可独立漂移的运行时配置。发现同一事实存在两个可独立维护来源时，
  fail-closed 阻断。

## 整改只做收敛与新增逻辑硬拦截（2026-12-25，所有者最新裁定，最高优先）

- `fix/*` 是整改分支。整改只修复既有事实、所有者、生成链和消费链的偏离，不得借机增加
  新机制、同义配置、公共解析入口、适配层、handler、route 或平行协调层。
- 整改候选新增运行时文件、函数、类、方法、公开参数、配置键、Make target、XML 记录或
  其他可执行入口时，`verify.ci.workflow.contract` 与
  `professional_quality_gate` 必须 fail-closed 阻断，其他验证不得绕过。
- 整改过程中的测试、文档和证据更新不视为运行时新增。确需增加运行时逻辑时，必须转入
  `feature/*`/`refactor/*` 等独立开发专题，先完成专题论证，再单独提交和执行。
- 明确授权且只修改治理面的新增治理逻辑，必须以独立 `governance:` 提交交付；一个提交
  同时携带产品代码时不得获得豁免。
- 整改速度应随稳定基线增加而提高。只选择真实受影响入口；因无关公共文件变更扩大选测
  面属于执行错误，不得用全量验证掩盖。

## Odoo 原生能力优先

- 新增或扩大业务能力前，依次裁决能否直接复用 Odoo 原生能力、通过原生配置实现、
  通过原生继承做最小扩展、或确需自定义业务能力。采用最先满足需求的方式，
  在此裁决后确定 P0～P4 归属。
- Odoo 负责原生业务能力、数据和权限执行。P0 负责契约生产、交付及通用执行。
  P1 负责施工行业独有的业务事实和规则。前端负责契约解释、展示及交互。
  权威字段、身份、状态、授权来源和生命周期由既有事实所有者负责。
- 修改既有模型的生命周期，或新增同义字段、跨模型写入及提权时，在既有任务记录
  `run.json` 的 `native_reuse` 中提交 `candidate_digest`、`decision`、`upstream`、
  `gap`、`extension`、`verification`。说明原生行为和可用配置、实际缺口、
  最小扩展、事实所有者、影响范围以及验证入口。候选摘要从精确分支差异的
  `ci_risk_classifier.py` 报告读取，按候选说明理由，允许有同一理由的候选合并说明。
- 现有质量门禁仅对变更检测到的候选校验证据完整性和摘要。必要性及业务归属
  由独立评审裁决，并在现有 PR 评审中留下结论。沿用现有验证车道与产品事实入口。

## 产品迭代验证唯一门槛（2026-12-10，所有者最新裁定，最高优先）

- 每一次会改动施工产品、产品事实、Scene 准入、合同生成或契约投影的迭代，只允许
  用以下两个结论判定产品收口：
  1. 维护中的 XML 产品事实能否完成安装/升级；
  2. 安装后数据库生效事实能否与最终生成契约逐项一致。
- 唯一必需入口是 `make verify.product.fact_closure.orm`。该入口必须选择且只选择
  `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`。
  证据必须同时声明 `database_installation` 与
  `installed_facts_to_generated_contract`，缺一不得记通过。
- 日常迭代启用在稳定合成数据库基线上的隔离模块升级，不重复远端 clean/fresh 检查已经承担
  的全新安装职责；正式模式或显式全新安装审计才关闭模板升级。无论采用稳定基线升级还是
  全新安装，唯一 ORM selector、安装/升级事实和最终契约对账结论均保持不变。
- Odoo 自身机制不是本项目的验证对象。原子能力发现、`res.groups` 继承、`has_group`、
  ACL、Record Rule、原生 Action/Menu 执行、用户组分配/撤销/并发、浏览器权限矩阵、
  原生 ORM 语义及 `TestBusinessRole` 类级回归不得进入产品迭代验证计划。
- 任何计划、Make 入口、CI 选测或冻结计划一旦同时选择上述原生机制验证，或者在选择
  唯一门槛之外扩展 ORM selector，必须直接 fail-closed 阻断，不得提示后继续。
- 平台必需的静态、构建、发布身份和安全门禁可以继续运行，但它们只证明平台交付条件，
  不能替代上述两个产品结论，也不能被解释为产品办理能力成立。
- 该节覆盖历史流程中与本裁定冲突的“全模块原生权限回归”“真实角色 ACL 矩阵”等验证
  要求；历史记录保留，但不得据此重新扩大后续迭代范围。

## 机制基线与配置精准验证（2026-12-03，所有者最新裁定，最高优先）

- P0 独占契约协议结构、schema、节点类型、身份、组合、校验和生成机制；P1/P2/P3
  只能通过 P0 已声明的内容槽及配置能力提供内容。布局顺序、分组、列数可作为合法配置，
  不等于允许行业层直接改写最终契约树、状态结构或解释规则。
- 契约接管原生能力的描述、交付和调用，不得静默裁剪原生已授权能力或额外设置业务限制。
  表达缺口必须显式暴露并回生成/消费机制补齐；结构校验不等于新增能力白名单。
  新模块接入须对账其生效且授权的原生能力与契约表达、消费及执行能力；无法接管时明确
  模块、入口、能力、原生事实和缺口归属。缺口未闭合的范围不得宣称接入完成，不得静默
  丢弃能力或由 P1 改写协议绕过；扩展 P0 契约并补齐消费端后，以受影响能力验证闭环。
- 视图类型、入口视图集合、顺序和默认视图来自 Odoo 生效配置及已安装模块的声明。P0
  不得以硬编码类型集合限制这些事实。解析/渲染能力登记仅描述实现覆盖；未覆盖的已配置
  类型必须保留身份并报告机制缺口，不能过滤、替换或将配置本身判为非法。验证范围从
  原生 action 的有效 views 推导，不能固定抽取 form/tree/kanban 后宣称完整接管。
- 工作流的状态、业务校验和状态转换归业务模型，按钮、显隐与只读归 Odoo 有效视图，
  审批归企业审批规则和实际审批实例。ActionContract、StatusContract 由上述事实和原生
  权限生成。新增原生业务按钮不要求补录 Profile、动作注册表、JSON 或前端业务规则。
  禁止引入手工工作流 Profile 或维护独立的状态动作映射。原生事实或投影有缺口时，
  直接修复所属模型、有效视图或通用提取机制。
- P1 可以实现行业业务判断、计算、状态迁移及业务写入；P0 负责通用调度、原生权限执行、
  协议校验与契约编译。配置变更、P1 业务代码变更、P0 机制变更分别选择对应验证，
  不得把业务执行逻辑迁入平台，也不得把业务代码变更当作纯配置变更。
- 机制基线验证转换规则；日常配置变更只验证受影响配置及其契约投影。
  机制输入、依赖和验证器未变且能力范围已覆盖时复用其有效证据；配置变化不能自动触发
  整套机制回归。新增能力组合、机制输入变化或依赖不完整时补相应机制证明并注明边界。
- 证明过程必须绑定：同身份数据库生效事实 → 明确转换义务 → 真实生成结果逐项对账。
  预期不能由被测契约自己推导；字段/动作/权限的遗漏、重复、错译和额外授权必须可检出。
  条件行为须有正反例；涉及执行机制变化时实际调用并回读。声明集合、覆盖集合和缺口须可追溯。
- 故障归属固定：数据库事实错误修配置；事实正确而契约错误修生成机制；契约正确而呈现错误
  修消费端。测试自身假设错误归验证工具，不得靠削弱真实断言或修改正确产品行为换绿灯。
- 全量审计是独立入口，不是配置迭代默认路径。未知依赖只扩大到无法证明的所属范围并公开
  原因；不得因旧 SHA、缺回执或任意同模块测试改动推定全量必跑或精准覆盖已成立。
- 机制清单见 `config/ci/contract_generation_mechanisms_v1.json`；静态清单不等于运行时闭包或
  机制稳定证明。当前未闭合项必须保留，禁止通过修改状态字段宣称收口。


## 历史踩坑强制读入与自动沉淀（2026-11-30，最高优先）

执行体在修改代码、配置、契约、测试或运行夹具之前，必须先运行：

```bash
make agent.pitfalls.read
```

该命令会完整输出 `.agent/EXECUTION_PITFALLS.md`，并按当前分支、当前 HEAD 和清单
内容哈希写入本地阅读回执。`make agent.run.resume`、`agent.run.begin` 和
`agent.run.record` 都要求当前清单存在有效回执；切换分支、清单更新或回执提交不在
当前历史中时，必须重新读取。

发现新的历史踩坑后，不得只修代码或只写叙述。失败检查记录必须关联已有
`AGENT_PITFALL_ID`，或者提供完整的新踩坑事实，由
`make agent.pitfalls.record` 自动分配 `PIT-NNN`、追加清单并刷新阅读回执。缺少
踩坑事实的 `failed` 记录必须 fail-closed。

清单是历史知识入口，不是产品契约、测试基线或权限授予；其内容仍受本文件及更高层
治理规则约束。

## 数据迁移与一次性测试授权（2026-11-26，所有者最新裁定，最高优先）

已登记的一次性隔离测试可直接执行，无需逐次向所有者确认。执行器应使用现有受管
Make 入口及工作树作用域的测试身份；测试所需的新安装、模块升级、种子/fixture 重建、
迁移 dry-run 和测试模板准备/复用均属于测试执行范围。记录精确源码、目标身份、
实际测试数量、结果及清理/恢复证据，保留既有隔离、锁和非零测试门禁。

本授权仅适用于可丢弃的合成测试数据及专属测试载体，不授权向持久开发库、样本库、
验收库、生产库或真实业务数据写入，也不授权发布快照刷新、部署或跨工作树清理。
目标身份或数据超出一次性测试范围时，停止写入并按下述迁移规则处理。

上述一次性测试范围之外，任何数据库结构、数据、场景身份、发布快照、种子数据或
修复脚本的迁移，都必须先向所有者说明“是否需要迁移、原因、精确版本/模块、目标数据库
角色与身份、预期写入、备份与恢复方式、dry-run 计划及回读断言”，并由所有者明确确认后执行。

- 所有者未确认前，不得对上述非一次性测试目标执行迁移；可以继续源码修复和方案设计。
- 确认需要迁移不等于授权任意执行；执行仍需绑定已确认的精确目标、脚本版本和恢复方案。
- 不得从历史批次、已有 Make 入口或测试失败推断持久数据库迁移授权。
- 真实数据副本不因“一次性”或“dry-run”名称自动获得测试授权。
- 迁移中若目标身份、数据内容或自定义数据超出确认范围，立即停止并重新确认。

## 增量迭代发布规则（2026-11-03，所有者最新裁定）

本节适用于普通 GitHub 与 Gitee PR，覆盖下文相反的“每个候选必须先完成完整本地 Quick”
要求；不改变契约边界、正式版本发布或数据库验收规则。

- 本地负责 `make ci.local.iteration`、按真实变更及依赖选择的非零定向测试、diff/身份检查。
  在当前 run 记录影响集合、实际结果、原始日志和未覆盖项；失败、未知、零收集均不能记通过。
- 普通候选发布与受保护合并不再以完整本地 Quick 回执为必要条件；缺少旧回执、指纹机制
  演进、文档或提交身份变化，不得自动触发全量 Quick、浏览器矩阵、ORM 或重新建设验收环境。
- Quick 保留为显式全量审计/基线重建工具；增量 Quick 无合法复用来源时应说明原因并停止，
  不阻断已满足定向验证要求的普通候选进入远端 PR。不得改写旧回执或伪造新基线通过。
- 证据只按相关输入、断言、依赖及受管环境变化失效。受影响集合由确定性分析得出；未声明
  完整依赖的检查不得推定可复用，按风险执行定向检查并公开覆盖限制。
- 手工调用测试前，必须在当前 run 写清“变更断言 -> 具体测试方法 -> selector”。单点修复
  不得用模块、tag 或整类夹具代替方法级选择；缺少精确 selector 时先补测试入口，不得以
  整个重型测试类或模块包探索结果。粗粒度类/模块执行只允许作为显式全量审计，不能作为
  日常整改证据。
- Codex 的日常验证只允许调用 `make ci.local.iteration` 或已登记的 `verify.*` 精准目标。
  直接调用 `local.test.test` 并自由拼接 `MODULE`/`TEST_TAGS` 视为验证选择错误，必须立即
  停止且不得记作证据；需要新增精准入口时，登记到既有选测/验证入口后再执行。
- clean 精确 SHA、独立复核、公开范围审查、生成证据一致性及远端快进约束保持。
  本地检查不等于远端成功；当前源提交与目标基线的 public_guard、merge_policy_gate、
  professional_quality_gate、frontend_release_gate 全部满足后，才可通过受保护 PR 合并。
- 合并前再次核对源/目标身份及检查状态；禁止直接推 main、管理员绕过、关闭必需 CI、
  跳过已知失败或将旧 SHA 的 CI 成功冒充当前候选。合并后回读；合并不等于部署或产品交付。

## 三层验证职责与 PR 时效（2026-11-23，最高优先）

执行器在第一次修改或启动验证前，必须明确三层责任，未知项不得省略：

| 层 | 唯一职责 | 不能替代 |
| --- | --- | --- |
| 本地精准验证 | 当前 diff 的受影响静态、契约及非零定向测试 | PR 集成、主线发布 |
| 远端 PR CI | 精确 PR HEAD 对当前目标 Base 的集成验证 | 定时主线发布资格 |
| 定时 CI | 当前远端 main 的发布资格 | 某个 PR HEAD 的集成检查 |

必须声明 `local_targeted`、`remote_integration`、`scheduled_release` 的目标入口、
身份和状态。不适用必须写 `excluded + reason`；环境不可用只能写
`not_run + environment_defect`，不得记 PASS。
新建 `run.json` 使用 schema v2；`make agent.run.resume` 在检查开始前 fail-closed
校验三层责任声明，历史 schema v1 只保留读取兼容，不能作为新任务模板。

- 小迭代只跑受影响表面。`smart_construction_core` 全模块套件、完整浏览器矩阵和
  本地 Quick 不是本地内循环默认门禁。计划中的 `*.module_baseline` 必须记录为
  `deferred_remote`，由远端精确 HEAD CI 执行；本地不得重复跑全模块冒充及时性。
- test-only 或局部契约修补优先运行对应非零单元/契约测试、语法/静态检查和 diff 身份检查。
- test-only 模块使用 `verify.changed_tests.orm`，按变更文件选择测试类并复用未变化
  的非零通过回执；同一模块存在生产源码变更时才保留 owning-module 覆盖，且该全模块
  覆盖仍下沉到远端集成。
- local.test 使用 worktree 作用域的 Compose project、volume、锁和模板。默认复用
  已校验的模块模板，并把每次 attempt 克隆到独立的 `sc_test_<worktree>_<attempt>`
  数据库；不得在两个 worktree 之间共用数据库或等待对方的锁。当前工作树锁被占用时，
  记录 `not_run + environment_defect`，完成不依赖数据库的精准检查后立即提交并创建 PR。
- 普通 PR 的最低本地门槛是 clean 精确 HEAD、无越界 diff、相关精准测试非零通过，
  或已如实记录环境不允许执行的 `not_run`。
- 合并只以当前 PR HEAD 的必需远端检查全部成功为准。定时 CI 只决定发布资格，
  不能回写成 PR 集成结果；PR CI 成功也不能宣称主线可发布。


## 契约驱动最高职责界限（2026-10-08，最高优先）

本节是仓库最高职责界限，优先级高于本文件其余任何小节、任何历史流程约定。

- 运行时契约是唯一的产品事实来源：后端配置/契约声明决定这是什么产品——有哪些模型、
  字段与列、动作、可见性、权限与只读、状态语义、呈现参数与默认值；前端只负责契约消费：
  渲染、交互、调用。前端不得自造、推导或用默认值兜底任何契约未声明的产品语义。
- 契约缺失（或声明与消费不一致）时，唯一正确动作是在对应层级的声明载体（P0
  `smart_core`、P1 `smart_construction_core`、P2 `smart_construction_custom`、P3 低代码
  运行时配置）补齐声明；禁止在前端用硬编码常量、模型特判或隐式约定填补。
- 契约缺失即停机：声明缺失或非法时，前端不得用默认值、夹取范围或模型特判兜底，
  必须进入显式停机状态（例如可见的契约缺口错误态）并回到声明层补齐。这是机制，不是约定。
- 前端唯一的例外是**已登记的渲染/传输机制常量**（例如请求分块大小、批次让渡间隔）；
  它们必须登记归属层与理由，且不得承载产品语义、可见集合、权限或状态语义。
- 「前端判断即停机」是机制，不只是约定，由三层 fail-closed 强制：运行时消费缺声明即抛
  `ContractGapError`（`frontend/apps/web/src/app/contract/contractGap.ts`）；静态守卫
  `scripts/verify/frontend_contract_basis_guard.py` 发现未登记的前端判断站点即 FAIL；
  交付车道 `make verify.frontend.contract_basis.enforce` 在存在未闭合契约缺陷时禁止冻结
  （已挂入 `ci.delivery.freeze.prepare`）。台账 `docs/architecture/frontend_contract_basis_ledger.json`。
- 反向约束同样成立：后端不得把产品语义藏在只有前端知道的隐式约定里；声明必须显式、可审计。
- 判定口径（任一命中即为越界，阻断收口）：
  - 同一产品面存在两套口径（前端写死 + 契约声明）且取值不一致；
  - 前端出现没有对应契约声明的产品参数、文案或状态；
  - 契约声明了却无人消费（declared-but-unconsumed）且未登记收口结论。
- 产品面收口的证据必须绑定“声明 → 消费 → 实际行为”三段；选择器字符串、`data-*` 字面、
  `44px`/`60px` 之类的文本出现本身不构成正确性证明。

## 所有者 CI 通过即合并规则（2026-09-23，本节优先）

适用范围：本仓库普通 Gitee PR。所有者已授权必需 CI 通过后直接通过受保护 PR 流程合并，
不再逐 PR 请求人工审查、人工测试确认或重复合并授权；平台审查/测试最低人数设为 0，
新建 PR 不自动附加人工审批门槛。此规则覆盖下文相反的人工批准要求，GitHub 原流程不变。
保留 main 保护及 public_guard、merge_policy_gate、professional_quality_gate、
frontend_release_gate 四项必需检查。成功必须属于当前 PR 的最新源提交及当前目标基线；
失败、缺失、运行中、旧提交或基线漂移均不得合并。按可信风险分类产生的显式 skip 可以接受。
保留既有独立代码复核、公开范围检查；不将其变成所有者点击审批步骤。
合并前重新核验源/目标身份及检查结果，使用平台受保护 PR 合并；不得直接推送 main、
强推、关闭必需 CI 或伪造人工审核。平台若不能绑定合并对象，应明确报告实现限制，
不得宣称已具备无人值守原子自动合并。合并后回读 PR 状态、合并提交及 main；合并不触发产品部署。
平台审批配置的实际降低仍须满足工具要求的操作时确认；本段记录所有者目标，不代表平台已更新。

## 所有者最新执行分工（2026-09-23，本节优先）

本地是代码迭代环境，普通 Gitee PR 候选发布不再要求本地完整 `ci.local.quick` 或完整生成证据门禁。
本地只做 `ci.local.iteration`、按变更影响选择的非零定向测试及 diff/身份检查；普通
`pr.push.gitee` 和 `gitee.ci.pr.create` 不得再因缺少本地 Quick receipt 拒绝候选。
完整公共扫描、生成报告检查、风险选择的前后端集成检查交由远端 PR 执行；远端检查完成前不得
宣称主线集成或合并资格。clean 精确 SHA、独立审查、公开范围审查、远端身份/快进约束与
main 的必需检查保持；人工审核按上方最新合并规则执行。新候选不得继承旧 SHA 的远端成功。
此项覆盖本文旧的“先完整本地 Quick 再普通 Gitee 候选推送”顺序；历史 ci-only bootstrap、
正式版本发布/数据库验收及 GitHub 原入口暂不改变。本地 Quick 可显式诊断，不是普通推送前置。

## Codex Execution Policy
- Canonical allowed write branches: `feature/*`, `fix/*`, `refactor/*`, `audit/*`, `release/*`, `codex/*`.
- `CANONICAL_ALLOWED_WRITE_BRANCH_REGEX=^(feature|fix|refactor|audit|release|codex)/.+`
- Always follow `docs/ops/codex_execution_allowlist.md` for all execution and validation steps.
- If a requested action falls outside the allowlist, stop and ask for confirmation before proceeding.
- Always follow `docs/ops/codex_workspace_execution_rules.md` before any write action.
- Mandatory preflight before edits: `pwd` + `git rev-parse --show-toplevel` + `git branch --show-current` + `git status --short`.

## Stable Baseline Incremental Collaboration (2026-10-26, Hard Lock)

- The established test-baseline anchor is PR735, main `5b58d6a1b2ac759c2f1c1cac26e820236fd74f9f`; its proof is limited to the declared manifest and ORM scope, not all repository tests or product acceptance.
- Before planning subsequent iterations, read and apply `docs/ops/codex_delivery_collaboration_protocol_v1.md`: it governs code evolution, risk-selected tests, evidence invalidation/collection, protected integration, rollback and handoff on this baseline.
- Use the current run as the single result index. The protocol replaces its historical separate context-switch-log workflow; do not resume completed baseline work or build parallel evidence ledgers.
- Preserve baseline assertions and ownership boundaries. New behavior needs affected tests and actual collection; changing the baseline requires an explicit scope delta, reviewed evidence and protected integration. Never remove failures, weaken gates or infer ORM reuse to keep a green baseline.
- Platform-specific GitHub/Gitee gate requirements above remain intact. This protocol adds no deployment authorization and does not claim all collaboration judgments are machine-enforced.

### Stable Baseline Iteration Invariants (2026-11-18, Hard Lock)

- Before the first implementation edit, read
  `docs/architecture/stable_baseline_iteration_invariants_v1.md` and produce its
  required/excluded/not_run gate responsibility table for the changed surface.
- A P0/P1 Odoo model, service, handler, permission, security, workflow or state
  change requires owning-module baseline coverage for every affected existing test
  family. Focused tags supplement that coverage; they never replace it.
- Baseline coverage is reusable. A valid module receipt may satisfy unchanged
  inputs; changed behavior invalidates only tests declaring a dependency on the
  changed model, symbol or behavior. If that affected set cannot be proven, run the
  full owning module ORM baseline.
- A validation plan that omits a required module baseline or existing test family is
  invalid. Unknown impact is required, not excluded.
- The active run must identify the reusable module baseline receipt or register the
  module baseline target and complete input surface. The local planner must select
  all affected existing families, and fall back to the full module baseline with
  fail-closed registration when dependency derivation is incomplete.

## Baseline Iteration Phase (Hard Lock)
`BASELINE_ITERATION_EXECUTION_POLICY=v1`
- This repository is in baseline-backed iteration. Before any mutation, inventory and reuse the registered worktree, Make targets, runtime profile, database, ports, volumes, fixtures, and evidence tools described in `docs/ops/codex_workspace_execution_rules.md`.
- Reuse the current batch inventory and result index across commands and resumed turns. Recheck only identities or dependencies affected by an observed change; this requirement does not authorize repeating a full repository, menu or environment inventory before every edit.
- Business topics must consume existing governed infrastructure. They must not derive or create a Compose project, database, port, volume, credential file, fixture system, or runtime profile. Within an already authorized acceptance scope, minimal P4 extensions to existing test tools and local.dev wrappers are authorized when they reuse the registered environment, credentials and data authority, preserve gates, bind the exact target scope, and provide restoration checks for test configuration writes. Record the owning layer and run focused tests; do not request redundant approval. New environment or credential authority still requires separately authorized P4 work.
- Required order for ordinary protected-PR integration: governed worktree and exact baseline -> layer/scope declaration with HEAD and explicit dirty state -> lightweight static guards -> risk-selected non-zero targeted tests -> affected governed runtime checks when required -> generated-evidence preparation -> clean exact HEAD -> `make pr.push` -> exact-head remote PR CI -> protected merge. Local Quick is not a PR-integration prerequisite. The remote required checks remain the integration gate.
- Required order for formal delivery or release qualification: the same local and runtime checks -> delivery documentation and generated-evidence preparation -> freeze clean HEAD with complete tracked+untracked fingerprint -> one exact-head Quick -> independent review and external archive -> protected publication and exact-head release gates. Module upgrade, fixture reset and release snapshot apply only when required by the selected release lane.
- A validation command that reports zero tests is a failure. A command executed with an unregistered project/database/profile or manually assembled credentials is diagnostic only and cannot satisfy a gate.
- Synthetic test data may be exempted from personal-data scanning only through the governed false-positive registry, bound to the exact rule, repository path, full immutable Git blob SHA, classification, and a synthetic-fixture reason. Never exempt a directory, wildcard, mutable branch, or all test data.
- One candidate worktree has one writer. Final independent reviews and delivery runtime reports must bind the same frozen full fingerprint; daily observations and batch product review use the stage identity defined below. Shared acceptance database mutations are serialized.
- Worktrees are organized by one independently acceptable product result (PFL), not by P0/P1 responsibility labels. P0/P1 determine code ownership, commit boundaries, review and rollback order; they do not automatically require separate worktrees, branches, PRs or runtime environments.
- Split a worktree only when the proposed topic can deliver independent value, can be accepted without another topic, does not modify the same files, does not contend for the same runtime, and can be rolled back independently. All five conditions are mandatory.
- At most two active worktrees are allowed: one product-delivery worktree and one genuinely independent platform/environment worktree. Before creating a third, finish, freeze or governably clean up an existing worktree.
- Do not rerun full browser acceptance while an earlier static, backend, identity, or normalized-contract gate is known to fail. Fix only the owning layer, refreeze, then resume from the earliest invalidated gate.

### Completion Status Boundaries (Hard Lock)
- Report batch status, mainline status, deployment status and user acceptance status separately.
- Use 批次验收完成 only after scoped changes, targeted tests and batch product review pass; 主线集成完成 only after reviewed/CI-passed changes merge; 版本发布完成 only after a selected version is deployed with required upgrades, smoke checks and rollback readiness; 产品交付完成 only after agreed target-environment usability, accounts, permissions, data, key workflows and support are accepted.
- Multiple batches may share a PR; a product version may include multiple PRs. Daily work uses lightweight checks, PRs use integration gates, and cross-batch product acceptance is organized only for a selected delivery version. Reuse valid evidence and focus version acceptance on integration effects and real business loops.
- The first product-delivery scope is the formal 89 entries, validated by entry responsibility including queries, handling, key writes and permission boundaries. Menu existence, page reachability and zero compatibility consumers are not proof of product delivery.
- Below, final delivery/frozen delivery HEAD for a PR means integration finalization only; it does not imply deployment or product delivery and does not require a new full product-acceptance package for each PR. Existing mandatory gates remain enforced.

### Stage-Scoped Evidence (Hard Lock)
- Daily development uses HEAD plus explicit dirty state; no full fingerprint, screenshot hash inventory, Quick, or delivery package is required. Keep the purpose, affected paths, targeted results and necessary page observations in one living batch record. Dirty work must never be described as frozen.
- Batch product review uses an explicit candidate (HEAD and any uncommitted scope), representative pages, behavior results and uncovered cases. Run one consolidated product review per batch; after fixes, recheck only affected cases. Reuse unchanged evidence into finalization instead of rerunning the matrix per commit.
- Final delivery requires a clean frozen identity, complete tracked+untracked fingerprint, independent review, successful Quick receipt, required remote gates and externally archived key evidence with readable-file/hash verification. Generate the complete identity and archive hashes once here, reusing unchanged original evidence. A new affected candidate follows the existing justified revalidation rules.
- High-risk writes require exact governed object/environment identity, write outcome, authoritative readback and recovery or cleanup provisions before/after the write as applicable. A tool's mandatory input/receipt checks remain enforced even during development; never silently bypass them. This does not impose a full delivery package on ordinary styling changes.
- Evidence invalidation follows changed inputs and dependencies, not every commit. Documentation changes do not invalidate page evidence; test-tool changes invalidate only results whose execution/assertions depend on the change, not automatically the whole business journey. Keep the impact rationale in the same batch record.
- Wall-clock age is not a validity key for code-bound acceptance evidence. Reuse is decided by declared suite inputs, evidence-byte integrity, and the governed environment identity; elapsed calendar time alone must not force a long-running branch to rerun unchanged evidence. Any genuine environment-freshness requirement must be declared as deployment evidence with its own authoritative readback.
- Mainline integration, deployed version and overall user delivery are separate statuses. One batch record and one final evidence set; do not create a delivery package for each fix. These stage rules refine the identity requirements below, not the actual test or write gates.

### Layered Validation Efficiency (Hard Lock)
- Before running validation, declare the changed paths, affected product layers, risk class, the earliest required validation layer, and explicit reasons for every skipped layer. Validation layers are fixed: L0 identity/fingerprint; L1 syntax, static, architecture, schema, and focused pure tests; L2 non-zero targeted module/contract/frontend tests; L3 governed module upgrade and runtime smoke; L4 frozen-candidate fixture, snapshot, build, and affected browser journeys; L5 independent review, generated reports, full delivery/release gates, and exact-head publication.
- A required earlier layer in `failed`, `not_run`, stale, or identity-mismatched state blocks every later layer. Never run a broad gate to discover a defect that a cheaper owning-layer check can determine.
- A passing result may be reused while its relevant inputs are unchanged (full fingerprint equality is sufficient at final delivery). After a mutation, an unchanged upstream result may be carried forward only through recorded deterministic impact analysis proving that its command inputs, governed environment identity, and relevant file set are unchanged; bind source/current HEAD and dirty scope during iteration; bind source/current full fingerprints only for frozen delivery evidence. Do not rerun unchanged passing layers for reassurance.
- A mutation invalidates the results whose inputs or dependencies changed, including affected downstream results, but not independent unchanged results. Update the stage identity and resume from the earliest invalidated layer; refreeze the full fingerprint only at final delivery.
- Do not retry an unchanged failure. Retry only after the owning product/tool input changed or the exact environment prerequisite was proven recovered; record the failure classification and changed recovery fact first.
- A runtime lane (`kind=runtime`) may reuse its receipt only through a declared authoritative environment readback: the check names a `readback` artifact under the ignored runtime-evidence area (`.runtime/` or `artifacts/`), and the ledger hashes that artifact into the check's dependency state, so a regenerated readback for a changed environment invalidates the receipt exactly like any other changed input. A runtime check with no declared readback is never reusable and a `runtime` run environment stays non-reusable; a missing or over-broad readback path fails closed at run resolution.
- Browser matrices, fixture resets, release snapshots, and full release gates are frozen-candidate activities, not inner-loop debugging tools. During iteration and consolidated product review, browser checks cover declared affected surfaces. If the selected release lane requires a separate full matrix, the full required matrix runs once at the frozen delivery head; unchanged representative product-review evidence is reused, not rerun solely to change identity.
- The default inner-loop static entry is `make ci.local.iteration`, which resolves the registered run, plans the affected exact L2 set, executes every required mapped target, and records per-target status, exit code and original log. A plan, a zero-target run or an unexecuted target never counts as a validation PASS. Focused `local.dev.*` runtime checks follow only when needed. Test count follows the declared risk and is never mechanically fixed to one. This entry is not delivery evidence. Run `make ci.delivery.freeze.prepare` before the final commit so generated evidence is reviewed before the clean HEAD is frozen. `make ci.local.quick` is reserved for a clean frozen delivery HEAD and must not be used after every edit or local commit; for this flow it runs once after the final commit.
- Every validation result records layer, exact command/entrypoint, stage identity (HEAD/dirty scope during iteration, full fingerprint at final delivery), any carried-forward source identity, status (`passed`/`failed`/`not_run`), non-zero test count when applicable, failure owner, and next earliest valid step. Exit code zero alone is not proof of a passed gate.

### Incremental Evidence Set (Hard Lock, 2026-10-07)
- Closing a declared gap defaults to the **affected exact set**, never to rerunning the whole
  batch, matrix or viewport set. Before any rerun, produce a reviewable deterministic impact
  analysis: list the changed inputs (probe, fixture, contract, declaration CSV, identity), then
  derive the affected key set offline from declaration data x runtime identity. Record the
  derivation method and the resulting key list in the same batch record.
- Run only that set. A whole-matrix, whole-batch or whole-viewport rerun must state its trigger
  in the batch record: the frozen delivery HEAD lane, an explicit owner request, or a proof that
  the affected set equals the whole. "Belt and braces", "to be safe" and "identity changed" are
  not triggers.
- Newly added entries are handled incrementally too: rerun only the new keys plus the keys whose
  inputs actually changed; keep reusing passed keys whose inputs are unchanged.
- Read-only lightweight diagnostics used to compute the set (for example a script that only logs
  in and reads a principal's capability closure or released navigation-target count) are expected
  and cheap. They are not delivery evidence and never replace the owning layer's assertion.
- A set is closed when `uncovered == 0` and every key has a discriminating candidate observed with
  a real outcome - not when a full rerun happened to pass.
- The reuse decision is owned by one systemic, check-agnostic engine, not by ad-hoc per-check
  caches: `scripts/ops/evidence_scope.py` holds the only reusable/affected/blocked authority and is
  covered by `scripts/ops/test_evidence_scope.py` (run through
  `make verify.frontend.business_entry.evidence_scope.unit`). A governed check declares its surface
  as units with per-unit input fingerprints and records only what it actually executed.
- The declaration-driven business-entry matrix entry is reuse-first by default:
  `make verify.frontend.business_entry.matrix.incremental` plans against the ledger, executes only
  the affected key set, and records the outcome. Re-executing an already-covered key needs an
  explicit `SC_ENTRY_SCOPE_REVERIFY_REASON`; re-walking the whole matrix needs
  `SC_ENTRY_SCOPE_FULL=1` together with `SC_ENTRY_SCOPE_FULL_REASON`. The raw
  `verify.frontend.business_entry.matrix.browser` remains the executor the entry drives.
- A served-bundle revision is provenance, not a validity key: a deploy alone never invalidates the
  set. What invalidates a unit is a change to its declared inputs (row, overlay behaviour, derived
  denial), to the model/probe assertions, or to the governed runtime identity (base url, database,
  acting login, candidate order). Carrying evidence across a deploy requires a recorded impact
  analysis, exactly as any other reuse does.

### Diagnosis Before Delivery (Hard Lock)
- Close known delivery blockers before finalization. A clean commit or a documentation update is not proof of delivery readiness. Reuse the current result index to record required earlier-layer results and any explicit independent-review exclusion; unresolved delivery blockers keep freeze preparation, final Quick and candidate dispatch pending.
- Collect independent same-layer failures before refreezing. After a fail-fast gate, inspect existing results and run only remaining independent, affected, registered cheap checks whose prerequisites pass. Do not discover each sibling failure through another Quick/publication cycle or rescan the whole repository.
- Diagnostic-only changes must not trigger a delivery cycle. Logging, screenshots, report formatting and evidence collection are iteration work until the underlying blocker is resolved. Use an existing bounded diagnostic entry; missing capability requires a scoped P4 change, never a full release run as a substitute.
- Maintain one result index and reference original evidence. Record command, candidate/environment identity, outcome, duration and log path as work runs. Update only changed results; do not repeatedly copy logs or maintain parallel narrative reports. Prepare tracked delivery documents and generated evidence together after convergence; post-freeze receipts and CI results stay in existing untracked evidence storage or PR text.
- Reuse a successful Quick for an unchanged candidate. A failed candidate may be revalidated after a justified fix and affected targeted checks; record the changed recovery fact before a new final cycle. Cancelled runs are not passes and issue no receipt. No automatic approval request is needed for an already-authorized justified rerun.
- Final Quick and required remote checks remain mandatory for delivery. These rules govern execution order and evidence reuse; policy-text guards do not prove that runtime blockers are closed.

### Local development lifecycle (Hard Lock)
- Local feature iteration uses only `make local.dev.*`: project `sc-local-dev`, database `sc_dev_demo`, and fixed `sc_local_dev_*` volumes. It is the persistent demo-backed feature database.
- Daily-data compatibility uses only `make local.sample.*`: project `sc-local-sample`, database `sc_dev_sample`, and fixed `sc_local_sample_*` volumes. It is technical sample data and is not feature/demo authority.
- Clean installation uses only `make local.clean.*`: project `sc-local-clean`, database `sc_clean`, and fixed `sc_local_clean_*` volumes. It is disposable and contains no demo/fixture authority.
- Never assemble local Compose, database, dbfilter, port, volume, or credential commands by hand. Never use one profile's env file or volumes with another profile. Preserve/refresh/discard/rebuild only through their exact governed Make targets and confirmations.

## Database Architecture Governance
- `docs/governance/database_architecture_policy.md` is the single authoritative database architecture policy.
- Before any task involving database creation, copy, upgrade, migration, destruction, module lifecycle, tenant provisioning, users or multi-company design, fixture or acceptance environments, filestore/session/backup/restore, or cross-tenant interfaces and analytics, read and apply that policy.
- Every database-writing task must resolve the target database role, tenant, environment, exact database filter, and filestore identity before any write. An unresolved role or a policy violation is a fail-closed stop.
- UM-P1 and all later user-module productization tasks inherit this policy. UM-P2 installation rehearsal must use a newly created isolated customer-tenant rehearsal database.

## Architecture Guard
- Always follow `ARCHITECTURE_GUARD.md` and `docs/architecture/ai_development_guard.md` before making code changes.
- For frontend page work, always follow `docs/architecture/native_view_reuse_frontend_spec_v1.md`.
- For product/module boundary decisions, always follow `docs/product/formal_product_boundary_v1.md` and then map the decision to `docs/architecture/backend_contract_boundaries.md`.
- For every implementation task, explicitly identify `Formal Product Layer`, `Layer Target`, `Module`, and `Reason` before coding.
- Boundary decision is mandatory before every iterative change that touches contracts, forms, menus, frontend rendering, runtime configuration, data repair, or business semantics. Before editing, answer:
  - `Formal Product Layer`: P0 platform kernel product, P1 construction industry standard product, P2 specific user product, P3 low-code configuration product, or P4 ops delivery tool.
  - `Layer Target`: concrete module/mechanism target, such as `smart_core`, `smart_construction_core`, `smart_construction_custom`, low-code runtime configuration, ops repair/replay, or frontend renderer.
  - `Standard vs User-Specific`: whether the rule belongs to the platform mechanism, construction product standard, confirmed customer baseline, administrator runtime configuration, or one-off ops repair.
  - `Why Here`: why the chosen layer owns the rule.
  - `Why Not Elsewhere`: why the rule must not be placed in another P0-P4 product layer, frontend, runtime config, or module as applicable.
  - `Blast Radius`: expected affected menus/models/contracts and what validation will prove containment.
- Platform core must not receive industry or customer-specific business semantics. Put construction-industry defaults in `smart_construction_core`; put stable customer-specific differences in `smart_construction_custom` or a dedicated customer module; keep temporary administrator changes in low-code runtime configuration; use migration scripts only for repair/replay/verification. Keep frontend changes limited to generic contract rendering behavior.
- Ownership rules for configuration and orchestration:
  - `smart_core` owns platform mechanisms only: contract models, versioning, publishing, rollback, low-code handlers, orchestration merge behavior, and generic frontend contract consumption. It must not encode construction-industry semantics or customer preferences.
  - `smart_construction_core` owns construction-industry standard defaults: models, menus, actions, native XML baselines, standard business fields, standard search/list/form behavior, and semantics that every standard construction deployment should inherit.
  - `smart_construction_custom` owns stable customer/user preferences and delivery configuration: customer-specific form layouts, field order, labels, visibility, role/company defaults, confirmed low-code results, and confirmed user data baselines that must survive rebuilds and upgrades.
  - User product changes must separate function/preference from data baseline. Stable customer preferences and stable customer data can both belong to P2, but they need separate carriers, replay paths, and validation evidence. One-off data repair remains P4 until it is customer-confirmed as a long-term data baseline.
  - Low-code configuration is an editing surface and runtime carrier, not the final architectural owner. If a low-code change becomes a confirmed standard, move it to the industry module; if it becomes a confirmed customer preference, move it to the custom module; if it is experimental, it may remain runtime data.
  - Ops scripts are for migration, repair, replay, and verification. They must not be the long-term source of truth for platform behavior, industry defaults, or customer preferences.

## AI Engineering Context

This repository maintains AI engineering context under `.agent/`.

Before making changes:

1. Read `.agent/context.yaml`
2. Identify related goals under `.agent/goals/`
3. Check related decisions under `.agent/decisions/`

When executing work:

- Follow existing contracts.
- Preserve recorded architecture decisions.
- Prefer small incremental changes.
- Generate verification evidence for completed work.

The `.agent/` directory records engineering context and decisions. It does not replace existing source code, contracts, tests, or CI rules.


## Unified Executor Resume Entry (2026-09-30)

This applies to every executor (interactive, controller, CLI, or handoff), not only Codex.
Before the first mutation, resolve the current branch through `.agent/active-runs.json`
and run `make agent.run.resume`. A new task must register one goal and
`.agent/runs/<goal-id>/run.json` after identity/layer preflight; this bounded metadata
bootstrap is permitted before the resume entry can pass. No active run may silently
inherit another branch's task or select a completed historical workflow.

On continuation: reuse the current run and its original evidence index. Perform the
mandatory lightweight identity preflight, read the run, and reconcile only changed
inputs, dependencies, authority or environment. Do not repeat full worktree, menu,
repository or environment inventory without an observed relevant change. If the run
is absent, invalid or out of scope, repair that specific context before product writes.
Record `next_exact_step`, blockers, stage identity and truthful check results at handoff.

`make ci.local.iteration` requires this same run resolution. Local dependency receipts
are advisory development observations, never substitutes for required tests, exact-head
Quick, remote checks or runtime readback. Failed/unknown/zero-test results are not passes.
Input lists must include test tools and build/config dependencies; an omitted dependency
must be corrected before reuse. Runtime writes require existing authority and readback;
a saved next action never authorizes write replay. Rules for final delivery remain intact.

The run is the single current result index; long-form batch records and original logs
are referenced, not copied into parallel coverage tables. One independently acceptable
product result may have multiple layer-owned commits; layer labels alone do not require
new batches, worktrees or repeated acceptance. Source of truth and enforcement limits
are documented in `.agent/README.md`.
