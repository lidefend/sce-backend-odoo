# Codex Workspace Execution Rules (Hard Guard)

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
- clean 精确 SHA、独立复核、公开范围审查、生成证据一致性及远端快进约束保持。
  本地检查不等于远端成功；当前源提交与目标基线的 public_guard、merge_policy_gate、
  professional_quality_gate、frontend_release_gate 全部满足后，才可通过受保护 PR 合并。
- 合并前再次核对源/目标身份及检查状态；禁止直接推 main、管理员绕过、关闭必需 CI、
  跳过已知失败或将旧 SHA 的 CI 成功冒充当前候选。合并后回读；合并不等于部署或产品交付。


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

`CANONICAL_ALLOWED_WRITE_BRANCH_REGEX=^(feature|fix|refactor|audit|release|codex)/.+`

## 目标
- 防止 Codex 在错误仓库、错误路径、错误分支下执行改动。
- 将“执行前校验”变成强制步骤，而不是可选习惯。

## 适用范围
- 本仓库内所有 Codex 代码改动、文档改动、开发验证执行。
- 不适用于人工监督下的服务器生产部署协助；该场景适用
  `docs/ops/codex_production_assist_policy.md`。
- 生产协助模式下，Codex 不得修改仓库文件、不得执行 Git 写操作，只能执行只读检查和
  `docs/ops/prod_command_policy.md` 允许的 Makefile target。

## 基线迭代执行锁（Hard Lock）

`BASELINE_ITERATION_EXECUTION_POLICY=v1`

### 稳定基线后的协作入口（2026-10-26）

后续迭代先读并遵守 [稳定基线增量迭代协作协议](codex_delivery_collaboration_protocol_v1.md)。
该协议记录 PR735 的有限范围测试基线及后续代码、测试、证据、集成和回退流程；沿用本文件
与 AGENTS.md 的分层和平台车道要求。当前 run 是唯一结果索引，旧切换日志仅为历史记录。
不因已有基线省略新行为验证，不因文档修改无差别重跑产品全矩阵。

### 阶段事实

- 仓库已经具备正式产品基线、隔离工作树入口、分层门禁、模块增量升级、固定 acceptance
  profile、角色 fixture、release snapshot、浏览器审计、证据指纹和 PR 发布入口。
- 默认动作是复用这些能力，不是重新建设环境或重新发明脚本。
- 同批次及续跑复用既有盘点和结果索引；只在身份、相关输入或环境发生变化时核对受影响部分，不将“变更前核对”解释为每次重新扫描仓库、菜单和全部环境。
- “任务需要验证”不构成创建新 Compose project、数据库、端口、卷、凭据或 profile 的授权。
- 已授权验收范围内，补齐既有工具或local.dev包装的最小P4能力可连续实施，不再因缺少一个精确入口重复申请授权。必须复用登记环境与凭据，保留门禁、限定测试对象、对配置写入保留基线并恢复回读；新环境和凭据权威不在此授权内。

### 四层完成状态（Hard Lock）

每次状态报告分别列明：**批次状态｜主线状态｜部署状态｜用户验收状态**。

| 层次 | 完成条件 | 唯一准确称呼 |
| --- | --- | --- |
| 开发批次 | 一组修改完成，定向测试及该批次产品复核通过，未覆盖项明确 | 批次验收完成 |
| PR合并 | 代码审查、CI通过并已进入主线 | 主线集成完成 |
| 版本发布 | 选定主线版本已部署目标环境，必要升级及冒烟检查通过，并有回退方案 | 版本发布完成 |
| 用户交付 | 约定范围在目标环境可用，账号、权限、数据、关键业务流程及使用支持达到验收要求 | 产品交付完成 |

一个产品交付版本通常包含多个PR，多个开发批次也可组成一个PR；不要求一页、一批、一PR对应一份产品交付包。日常开发走轻量验证，PR走集成门禁，只有选定交付版本才组织跨批次的产品交付验收。有效证据复用，版本验收补查集成影响与真实业务闭环，不从头重复所有测试。

本仓库首批用户交付范围为正式89入口：逐入口按职责验证查询、办理、关键写入与权限边界，并满足目标环境及使用支持条件。菜单存在、页面可打开、兼容消费者清零均不能单独证明产品交付完成。UC1与UC2已有合并事实，称主线集成完成；没有部署证据不得推定版本发布。保留已合并事实，不因旧措辞把UC2回退为待合并。

下文历史术语“最终交付”“delivery HEAD”在PR阶段仅指集成候选收口（冻结、审查、Quick、CI及必要证据归档），不自动升级为版本发布或89入口产品交付验收。只有用户验收层满足约定标准才使用“产品交付完成”；任何必需门禁不得借术语调整跳过。

### 按阶段保留证据（Hard Lock）

| 阶段 | 必须保留 | 不默认执行 |
| --- | --- | --- |
| 日常开发 | 一份持续更新的批次记录：目的、变更范围、HEAD及明确dirty标记、定向结果、必要页面观察 | 完整指纹、截图哈希清单、全矩阵、Quick、交付包 |
| 批次产品复核 | 明确候选（HEAD及未提交范围）、代表页面、行为结果、未覆盖项；每批集中一次，修复补验受影响部分 | 每个提交重跑矩阵、重复证明未变化部分 |
| 最终候选收口（按PR集成或版本交付范围） | clean冻结身份、完整tracked+untracked指纹、独立复核、Quick receipt、必需远端门禁；关键证据外部归档并核对可读性/哈希 | 重复总结、为未变输入反复绑定或重拍 |
| 高风险写入 | 受管对象/环境的精确身份、写入结果、权威回读、适用的恢复或清理措施 | 把高风险写入证据套到普通样式调整 |

本节显式限定下文的身份与报告要求：日常用HEAD/dirty范围；完整身份与哈希在最终归档时集中生成。一份批次记录持续更新，原始结果只引用；主线集成、版本部署、整体用户交付分开登记。UC2已集成，沿用既有证据；U-C3起按本节执行。

**受管入口的实际硬门禁保持有效。** 若既有工具执行所需操作必须校验精确SHA、clean状态、数据库角色或receipt，仍须满足；阶段分级不授权跳过或伪造输入。普通开发不为获取交付receipt而调用最终交付工具。确需工具能力调整时按最小P4改动与定向验证处理，不偷偷绕过。

**P4 CI 工具高频车道（Hard Lock）。** 后端 CI 规划、闭环编排及其契约测试是 P4 控制面工具，不应仅因位于 `scripts/ci/` 就触发产品、demo 和 acceptance 三套 Odoo ORM 闭环；这些改动必须运行其登记的 CI 单元、工作流契约和路径归属检查。`make/ci.mk` 只有在精确提交差异被证明仅落在既有 P4 配方范围时，才可免除后端三套闭环；实际后端测试工作流、测试运行器、Compose/测试载体、混合差异和无法证明的差异仍按原高风险路线 fail-closed。该车道减少无关 ORM 执行，不降低四项必需远端检查、精确 HEAD、权限、数据库或交付冻结要求。

**P4 执行证据复用（Hard Lock）。** `pr.push` 可以先核验当前 clean HEAD 是否存在 runtime tree、changed paths、required targets 和全部 target log 都匹配的 `ci.local.iteration` 成功回执；完全匹配时不得重复执行同一次迭代。回执缺失、输入漂移、脏树、失败或日志哈希不一致时必须执行正常增量检查。后端分片使用登记的实际模块时长基线，历史认证时长优先；任何权重只改变分片顺序，不得删除模块、测试或覆盖目标。受管工作树准备必须复用主工作树的绝对 `ENV_FILE`，不得复制或软链接凭据文件。

### 每个专题的唯一执行顺序

1. **盘点已有能力（只读、零副作用）**
   - 确认主线 SHA、候选工作树、分支、dirty 状态及并行写入者。
   - 从仓库 Makefile、runtime profile 和既有证据中解析权威测试、升级、fixture、运行与清理入口。
   - 明确将复用的 project、database/dbfilter、ports、volumes、credential authority、fixture 和 evidence tool。
   - 若入口或身份无法解析，立即停止；禁止凭经验手工补齐环境变量。

2. **声明阶段身份与边界**
   - 声明 `Formal Product Layer / Layer Target / Module / Why Here / Why Not Elsewhere / Blast Radius`。
   - 同一候选工作树只能有一个写入者。
   - 日常声明HEAD与未提交范围，不冒称冻结；批次复核声明所用候选。最终交付才冻结完整候选指纹，
     覆盖 tracked diff、staged diff、untracked 路径和内容；仅 `git diff` 哈希不完整。
   - 范围 manifest 必须同时覆盖 dirty 态和提交后的 `baseline_sha..HEAD`，不得在 clean CI 中退化为空。

3. **按风险逐级验证**
   - 迭代静态：`make ci.local.iteration` 与受影响的已登记语法、纯单元、架构/契约检查；最终 Quick 后置。
   - Targeted：通过已登记入口执行受影响模块、权限、迁移或业务专项测试；测试必须真实收集。
   - 日常开发只能使用 `local.dev.*`、`sc_dev_demo`、18081 和对应 targeted tests；其报告是迭代
     证据，不得标记为 release snapshot、发布候选或最终验收证据，也不得触发 `make pr.push`。
   - Full Release：仅在产品结果已确定且明确进入最终验收后，消费正式隔离 profile 完成增量
     升级、fixture、release snapshot、生产构建、浏览器用户旅程和证据包。本地入口必须使用
     `CONFIRM_FRONTEND_RELEASE_AUDIT=RUN_FROZEN_FRONTEND_RELEASE_AUDIT make verify.frontend.release.local`；
     该确认不得写入日常脚本、别名或默认环境。
   - 日常开发与 Full Release 是互斥证据通道。发布审计一旦开始，候选必须冻结；若发现需要修改
     产品代码，立即终止发布审计并回到 `local.dev.*`，不得在同一轮中边修边生成发布证据。
   - 任何 `0 tests`、未收集测试、错误标签或错误模块都按失败处理，禁止以退出码 0 计通过。
   - 合成测试数据仅允许通过个人数据误报登记表做精确豁免；登记必须绑定规则、路径、完整 Git
     blob SHA、分类与合成夹具原因。禁止目录级、通配符或测试树整体豁免，内容变化自动失效。

   本地内容扫描以有对应有效门禁证据的 `origin/main` 完整 SHA 为可信基线，复用未变内容。
   通过既有 `security.secrets.scan`、`security.personal_data_scan`、`verify.repository.clean_history`
   自动选择范围；源 Quick receipt 的完整树必须匹配主线（含 squash 同树承接），扫描器、
   入口、政策及豁免输入未变才允许增量。历史扫描涵盖所有候选提交/HEAD；密钥与个人数据扫描
   另涵盖工作区变化（含未跟踪文件），不能只看最终 diff。最终 Quick 仍要求 clean HEAD。
   缺证据或输入变化须输出具体原因并回到相应全量扫描，定时审计保持全量。

   #### 高效分层验证红线（Hard Lock）

   验证不是命令清单，而是按影响面逐层放行的状态机。每次执行前必须列出变更路径、受影响产品层、
   风险等级、最早必跑层，并为每个跳过层写明理由；“可能相关”“更保险”不能作为扩大验证范围的依据。

   | 层级 | 目的与准入 | 典型受管验证 | 禁止事项 |
   | --- | --- | --- | --- |
   | L0 身份 | 任何验证前绑定基线、分支、范围和相关环境；日常HEAD/dirty，最终交付完整tracked+untracked指纹 | preflight、范围/身份检查 | 身份未解析时继续运行 |
   | L1 静态/纯函数 | L0 通过后，以最低成本证明语法、架构、schema 和局部逻辑 | syntax、lint/type、架构/契约守卫、focused pure tests | 用运行态或浏览器发现静态错误 |
   | L2 非零定向 | L1 通过后，验证实际受影响的模块、契约、权限或前端行为 | 已登记 targeted tests；必须报告非零收集数 | 用全仓/全页面矩阵替代可定位的定向测试 |
   | L3 受管运行态 | 仅当 import、模块、schema、权限、数据语义或服务装载受影响，且 L2 通过 | `local.dev.*` 增量升级、受影响 runtime smoke | 文档/纯前端改动机械升级模块或写数据库 |
   | L4 冻结产品候选 | 产品代码停止修改且 L0-L3 所有必需项通过 | fixture reset、snapshot、production build、受影响页面/视口旅程 | 边修代码边生成候选证据；每次提交跑历史全矩阵 |
   | L5 交付/发布 | 唯一 delivery HEAD 冻结且 L4 通过 | 独立复核、生成报告、完整必需矩阵、release/CI、exact-head PR | 用日常开发证据冒充交付或发布结论 |

   - **前层失败必须短路。** 任一必需前层为 `failed`、`not_run`、证据过期或身份不一致，后层一律
     `not_run`；不得先跑昂贵门禁再回头定位便宜层缺陷。
   - **受影响精确集合优先（增量证据红线）。** 收口一个已声明缺口默认只跑「受影响精确集合」，不重跑
     整批/整矩阵/整视口。重跑前必须先产出可复核的确定性影响分析：列出变化输入（探针、夹具、契约、
     声明 CSV、身份、构建产物），再用「声明数据 × 运行态身份」离线推导受影响键集合；推导方法与
     结果键列表记入同一批次记录。全量重跑只有在三种情况下允许，且必须写明触发依据：冻结 delivery
     HEAD 的交付车道、所有者显式要求，或已证明受影响集合等于全集。「更保险」「顺手全跑一遍」
     「身份变了」都不是触发依据。新增条目同样按增量处理：只跑新增键 + 输入真正变化的键，输入未变的
     已通过键继续复用。为「算集合」使用只读轻量诊断（例如只登录读能力闭包/发布导航目标数）是允许
     且被鼓励的成本最小手段；它不产生交付证据，也不得替代被检验层自身的断言。集合是否收口以
     `uncovered=0` 且每个键都存在**可判别候选**的真实结果为准，不以「跑过一次全量」为准。
   - **复用裁决单一权威（体系化复用，非点对点缓存）。** 复用/受影响/阻断的裁决只由
     `scripts/ops/evidence_scope.py` 这一与检查无关的引擎持有，单测
     `make verify.frontend.business_entry.evidence_scope.unit` 保证其语义；受管检查把自身表面声明为
     带输入指纹的 units，且只能登记自己真实执行过的单元，不得声明未执行单元为已覆盖。已落地的矩阵入口
     `make verify.frontend.business_entry.matrix.incremental` 默认复用优先：先对账算出受影响集合，只跑该
     集合再回写台账；重跑已覆盖键必须给出 `SC_ENTRY_SCOPE_REVERIFY_REASON`，整矩阵重跑必须
     `SC_ENTRY_SCOPE_FULL=1` 且给出 `SC_ENTRY_SCOPE_FULL_REASON`。构建产物版本是**溯源信息而非有效性
     键**：仅因重新部署不使集合失效；使单元失效的是其声明输入（声明行、overlay 行为、推导出的拒权）、
     模型/探针断言或受管运行态身份（base url、库、登录、候选顺序）发生变化。跨部署沿用证据同样需要
     记录影响分析。
   - **通过证据按输入复用。** 相关命令输入、受管环境和文件未变即可复用；影响判断记入同一批次记录。
     日常引用源HEAD/dirty范围与当前HEAD/dirty范围，最终冻结才绑定完整指纹。文档变化不重拍页面；
     测试工具变化只使依赖其执行/断言的结果失效，不自动重跑业务旅程。满足条件时禁止为了“更放心”机械重跑。
   - **台账类改动并入相邻产品候选（阻断浪费，不放宽交付）。** run 登记/退役、`docs/` 记录等不影响
     产品面的改动不得单独冻结候选，必须随相邻产品候选的提交一并收口：`make ci.local.quick` 是精确候选
     生产者，每个冻结 commit 只签发一份回执，合并门禁按精确 head 复用同一份回执，因此“只改台账再冻结一次”
     不产生任何新增覆盖，只多付一次全量套件耗时。该约束已机械落地在 `make pr.merge` 的前置
     `pr.merge.local_quick_gate`：在精确 head 无回执时，若相对 `origin/main` 的差异全部落在 `.agent/` 与
     `docs/`（`PR_MERGE_BOOKKEEPING_BASE_REF` 可覆盖基线引用），门禁直接显式拒绝（退出码 13）并提示搭车，
     不再启动全量套件；确属目标终端退役时以 `PR_MERGE_BOOKKEEPING_TERMINAL_RETIRE=<reason>` 显式声明后
     按常规“复用或 fail-closed 回退”路径执行。回执已存在时仍先复用，不因记账类属性被拦。
     该门禁只增加检查：不放宽任何断言、ACL、字段权限、负例或四项必需远端检查，基线不可解析时按非记账类收紧。
   - **失效只向下游传播。** 仅输入或依赖变化的结果及其受影响下游失效，独立未变结果继续有效。
     更新阶段身份后，从最早失效门禁恢复；完整指纹仅在最终冻结生成，不得从L0或L5任意重启整条链。
   - **同因失败不得原样重试。** 只有责任层输入已改变，或精确环境前提已被证明恢复，才能重试；
     重试前先记录 `product_defect`、`baseline_evidence_defect`、`environment_defect` 或
     `validation_tool_defect` 归因，以及本次改变的恢复事实。
   - **浏览器和发布验证后置。** 内循环浏览器只覆盖声明的受影响页面、角色、状态和视口；fixture、
     release snapshot、历史全矩阵及完整发布门禁只在冻结 delivery HEAD 上集中执行一次。
   - **本地入口分车道。** 日常改动先运行 `make ci.local.iteration`；该入口解析当前 run，生成完整
     L2 影响集合并逐项执行全部必需目标，记录每个目标的退出码与原始日志。只读预览使用
     `make verify.frontend.dev.incremental.plan`，真实内循环使用
     `make verify.frontend.dev.incremental.execute`。计划成功、零目标或未执行不得记为验证 PASS；
     测试数量不得机械固定为一个。需要服务或页面事实时才补聚焦
     `local.dev.*`。该 L1 入口不执行全历史隐私/仓库扫描、
     前端全量 typecheck/build、浏览器或 acceptance，也不能生成交付收据。`make ci.local.quick` 仅在
     clean 的冻结 delivery HEAD 上运行一次，不得作为每次编辑或本地提交后的默认检查。
     该入口按 `ci.local.quick.run` 声明清单分片执行（`QUICK_SHARDS` 默认 8），中断只留下已通过的分片
     回执，重跑只补未完成或扫描权威已变的分片，最后由同一份声明清单合成唯一一份精确 head 回执；
     分片只改变恢复粒度，不改变覆盖集合，也不改变墙钟地板——地板是该候选的三次受管扫描能否复用
     已验证的祖先回执（见"并行执行与本地资源利用"）；
     工作区不干净时它先失败关闭，不再跑完整套件却静默跳过回执。脏树上的免回执诊断入口是
     `make ci.local.quick.diagnostic`：它只报告结果，不签发回执、不满足任何门禁，只能用于定位。
     回执目录由 `make ci.local.quick.gc` 按 `QUICK_RECEIPT_KEEP`（默认 50）回收，并始终保留当前 head
     与窗口外最近的祖先回执，避免增量扫描因失去可用 base 而退化为全量。
   - **验证工具按执行面路由。** Lane coverage 不自证、不无条件运行：只有 Make、workflow、
     guard registry、verification lane 或规划器变化才选择；完整 lane-coverage 回执可按同一 run/source
     身份覆盖内部 audit subcheck。规划器和 run-context 分开选测；本地 `make/ci.mk` 选 lane policy
     与 planner 测试，远端仍保留完整 workflow contract。目标 main 更新后必须同步分支、更新 run
     baseline 并重跑受影响本地集合，旧 base 的远端结果失效。
   - **远端前后端按真实 runtime 选测。** 前端 tooling-only 变更保留工具 owner checks，但不运行
     完整前端 runtime；只有实际 `frontend/**` 变更进入 standard/full。`make/ci.mk` 只有在 exact Git
     tree 证明变化仅限三个 `ci.local.*iteration` 目标块或 `verify.ci.scheduled_gates` recipe
     时才跳过远端前端 runtime。后端 focused
     模式仅在全部后端变更均为直接 `tests/test*.py` 变更且选择完整时生效，执行范围收窄到测试文件
     的直接归属模块，未变化依赖消费者不重跑；ORM 执行 changed-test selectors，pure-Python
     只执行精确 changed files；production、helper、删除测试和 mixed 变更仍保留完整受影响模块覆盖。
   - **三层不得互相替代。** `local_targeted` 只证明当前 diff 的受影响面；`remote_integration`
     绑定精确 PR HEAD 与当前 base，普通 PR 按风险选测，PR `ci:candidate` 才执行 full
     candidate；`scheduled_release` 在 `main` 的同槽位 schedule 事件执行公共安全、owned-logic、
     唯一产品事实闭环 ORM、前端构建与发布条件聚合，聚合结果仅为 `candidate_build_eligible`，不授予 PR 合并或部署资格。
     发版需要人工启动全量时使用 `make release.main_full EXPECTED_MAIN=<exact-sha>`；它触发同一
     四工作流并等待全部成功，但记录为 `operator_full_audit`，不得冒充 `scheduled_mainline`。
   - **车道遥测只陈述事实。** 声明车道的真实耗时、成功率、降级率和失败归因落在
     `.git/codex/evidence/lane_telemetry/`，车道名与覆盖审计仪器
     `scripts/audit/verification_lane_coverage.py` 的 `LANES` 同源，不得新造。
     `make ci.local.quick` 自动上报 local.quick；其余车道由执行者或 CI 通过
     `make lane.telemetry.record`（`LANE`/`ENTRYPOINT`/`STATUS`/`DURATION`，可选 `DEGRADED`/`FAILURE_OWNER`）
     显式登记，`make lane.telemetry.report` 按车道与按版本输出成功率/降级率/完整性失败率，
     `make lane.telemetry.check` 只校验记录完整性（非法记录必须为 0）。遥测是观测，不是门禁：
     记录或报告失败不得改变任何车道的通过结论，也不得替代任何必需检查；仪器自身的单元入口是
     `make verify.lane.telemetry.unit`。
   - **冻结前准备、冻结后只读。** 产品、测试、交付文档完成后，先运行
     `make ci.delivery.freeze.prepare` 刷新并校验内容绑定的生成证据，审阅其差异并随最终提交一起冻结。
     冻结后的 `make pr.push` 只能验证工作树、HEAD 和生成证据，不得再刷新 tracked 文件；若验证失败，
     返回冻结前准备入口，不允许边推送边制造新候选。
   - **候选启动必须短路健康检查。** 登录或页面等待前先验证服务健康、候选 SHA、数据库/dbfilter、
     公司、角色和凭据身份；任一前提失败立即归为 `environment_defect`，不得进入长超时。
   - **一次失败只留一次证据。** 页面加载、单交互、候选启动必须使用受管入口的明确超时；超时后停止
     当前层，不得通过延长等待、循环重跑或扩大矩阵掩盖根因。
   - **结果必须可判定。** 每项记录层级、精确入口、阶段身份（日常HEAD/dirty、最终完整指纹）、承接的源身份、
     `passed/failed/not_run`、适用时的非零测试数、失败责任层与下一个最早合法步骤；仅退出码为零、
     日志不完整或测试数未知不能判定通过。

4. **正式运行态串行**
   - 模块升级、fixture reset、正式 acceptance 数据库写入和业务写路径必须串行。
   - 只允许使用 profile 冻结的 project、database/dbfilter、ports、volumes 和 credential authority。
   - 禁止直接调用 `docker compose`、底层 up/down、Odoo CLI 或手工导入容器凭据替代正式 Make 入口。
   - 禁止在业务专题中新增 acceptance profile；只有明确授权的 P4 环境专题可以修改环境底座。

5. **验收与发布**
   - 验收先验证 normalized contract/权限/状态事实，再执行六态和真实用户任务闭环。
   - 已知静态、后端、身份或 normalized-contract 阻断未关闭时，禁止重复跑完整浏览器验收。
   - 最终交付报告绑定 exact HEAD、完整候选指纹、适用的数据库/公司/角色/action/menu/URL/视口及证据哈希。
     批次产品复核只需明确候选、代表页面和行为结果；未变页面证据在最终交付引用，不为补绑定重跑。
   - 生成报告必须在最终提交与 Quick 之前刷新并审核；独立复核、Quick receipt、PR HEAD 与远端检查
     必须绑定同一冻结候选。发布只能走 `make pr.push`，Ready/merge 继续要求精确 SHA 和人工授权。

### 先诊断收敛，再进入交付（Hard Lock）

本节细化分层验证，不增加报告模板、审批步骤或运行环境。已有结果索引就是执行状态的唯一汇总，原始日志仍是事实证据。

1. **已知交付阻断未关闭，不进入最终交付。** 干净提交、补齐文档不等于候选就绪。
   在现有索引核对必需前层结果；明确的非阻断例外必须引用独立审查裁决及范围，不能自行改为通过。
   阻断仍在时，生成准备、最终 Quick、候选 CI dispatch 均保持待执行。
2. **同层独立失败先收齐，再统一修复。** fail-fast 首次失败后先复用已有 CI 结果，
   仅补查前提已通过、与本次变更相关、此前被短路的已登记低成本检查；依赖失败项的后层继续停止。
   禁止为每个同类断言循环“整理证据→冻结→Quick→推送”，也不扩展为全仓盘点。
3. **只补诊断信息不得启动交付循环。** 日志、截图、报告排版或采集改进，只能先做定向验证，
   不能以取得更多诊断信息为由运行完整发布流程。诊断使用已有受管最小入口；缺失能力归为明确范围的 P4 工具改进，
   不临时拼装环境，也不借全量门禁代替诊断。
4. **一个结果索引，原始证据只引用。** 执行时随手记录命令、候选与环境身份、状态、耗时及日志路径；
   新结果仅更新对应条目，承接结果引用阶段源身份和影响分析；日常不要求源完整指纹，不复制日志或维护多份叙述报告。
   当前报告只说明变化、阻断和下一步；不得为了整理材料重跑已通过检查。
5. **收敛后一次整理，冻结后不补跟踪材料。** 产品与工具阻断关闭后，集中更新交付文档并运行
   `make ci.delivery.freeze.prepare`，审阅、提交、冻结，再执行最终 Quick 和受管发布。
   receipt、CI 状态等后续结果使用现有非跟踪证据位置和 PR 文本，不单为同步结果制造新 HEAD。
6. **一次是成功复用，不是禁止修复后重验。** 同候选已通过则复用；失败后有明确修复或环境恢复事实、
   受影响定向检查已通过，才能重新形成最终候选。取消记录为未完成，不签发通过 receipt。
   已有授权覆盖合理的修复后重验，不重复申请确认；必需的最终 Quick、远端门禁和审查不减少。
7. **合并与发布分车道。** 仅合并主线时，`pr.push` 后读取当前 HEAD 的 required checks，
   复用普通 PR 事件的检查；不得追加 `candidate.required_checks.dispatch`／`ci:candidate`，
   以免取消普通检查并升级为完整发布验收。只有明确的候选发布任务才触发该入口。
   `release_candidate_gate` 不额外作为合并前置；已观测到的产品失败仍须修复或独立裁决，
   不能通过切换车道、改标签或覆盖状态掩盖。

现有基线策略守卫只锁定规则文本和入口关系，不读取业务阻断状态。执行者必须按结果索引判断准入，不能将策略守卫通过宣称为交付就绪。

### 以产品结果组织工作树（Hard Lock）

工作树、运行环境与最终验收围绕一个可独立验收的 PFL 产品结果组织。P0、P1、P2、P3、P4
仍是强制责任标签和代码归属边界，但责任层不同不构成拆工作树、拆分支、拆 PR 或重复运行环境
的理由。同一产品目标中允许按责任层形成多个清晰提交，并在一次集成用户旅程中验收。

只有下列五项同时成立时，才允许建立独立工作树：

1. 候选可以独立合并并独立产生用户或平台价值；
2. 候选不依赖另一个专题才能完成验收；
3. 候选不修改另一专题的同一批文件；
4. 候选不争用同一个受控运行环境或共享写入数据；
5. 候选失败时能够独立回滚，不破坏另一专题的可验收结果。

缺少任一条件时，继续使用现有产品交付工作树；通过提交边界、范围清单、专项门禁和独立复核
维持 P0/P1 责任分离。禁止因发现一个新的责任层问题就自动派生 `-p0-*`、`-p1-*` 子工作树。

同时活跃工作树硬上限为两个：

- 一个产品交付工作树；
- 一个真正独立、满足上述五项条件的平台或环境专题工作树。

超过两个时必须暂停创建，先通过治理入口完成、冻结或清理现有工作树。只读审查者绑定同一
冻结指纹，不因审查身份另建候选工作树。产品交付完成后再单独执行无业务改动的工作树清理。

### 禁止混用的身份域

- `dev`、`test`、`acceptance`、`prod-sim` 是不同身份域，凭据、project、database、volume 与端口不得
  交叉注入。
- acceptance 凭据不得注入 dev/test project；test 数据库不得在 acceptance project 中临时创建；
  dev 数据库不得被专项测试入口重建。
- 新 project/network/database 的创建必须来自已登记入口及明确任务授权。普通 P0-P3/PFL 专题无此授权。

### 失败分流

- 入口或身份失败：归 P4，只修治理入口；业务候选保持冻结。
- normalized contract/通用装配失败：归 P0，禁止在 P1/PFL 写特判。
- 行业模型、字段、状态、权限能力失败：归 P1，禁止进入通用前端。
- 验收定位器或证据采集失败：只修验收工具，不改变产品合同以迁就脚本。
- 每次只修当前责任层；新发现但不阻断本专题的数据安全/权限越权问题除外，其余登记待办。

## 强制执行步骤（每次开始改动前）
1. **工作目录校验**
   - 必须执行：`pwd`
   - 必须执行：`git rev-parse --show-toplevel`
   - 结果必须指向当前仓库根目录。

2. **分支校验**
   - 必须执行：`git branch --show-current`
   - 分支必须匹配 allowlist：`feature/*`、`fix/*`、`refactor/*`、`audit/*`、`release/*`、`codex/*`。
   - 若不匹配，立即停止执行。
   - 例外：人工监督的生产部署协助允许 `main`、tag 或冻结 commit，但仅限只读检查和
     生产策略允许的 Makefile target，禁止任何写文件或 Git 写操作。

3. **仓库标识校验**
   - 必须执行：`git status --short`
   - 必须执行：`git rev-parse --short HEAD`
   - 在执行日志中记录当前分支与短 SHA，作为本轮上下文锚点。

4. **目标模块存在性校验**
   - 变更前必须确认目标模块路径存在（例如 `addons/smart_core`、`frontend/apps/web`）。
   - 若路径不存在，立即停止执行并报告“疑似错误仓库/路径”。

## 执行中防漂移规则
- 每次大批量 `apply_patch` 前，必须再次执行：
  - `git branch --show-current`
  - `git rev-parse --show-toplevel`
- 若与本轮起始锚点不一致，立即停止并回报。

## 并行工作区

- 只有满足“以产品结果组织工作树”五项拆分条件的并行任务，才使用独立工作区和独立合规
  分支；同一 PFL 内的 P0/P1 修改继续留在同一产品工作树，不得机械拆分。
- 不得在同一目录切换多个任务分支；同一候选工作树仍只能有一个写入者。
- 禁止直接执行 `git worktree`；创建必须使用 `make workspace.worktree.create`，
  清理必须使用 `make workspace.worktree.cleanup`。
- 交付工作树清理前，必须先通过 `make workspace.evidence.archive` 把交付摘要、候选身份、
  关键截图和独立复核报告复制到工作树外的既有 `.codex-evidence/workspace-archives`
  目录。摘要、身份、截图和复核报告必须满足各自文件类型并绑定同一候选 HEAD；归档入口逐文件
  重读并校验 SHA256。清理入口还会重读本批清单，只接受候选路径、精确 HEAD、文件角色和哈希
  全部匹配的外部 verified receipt。不得用任意文件、重跑或补造文件替换原候选证据。
  以上 receipt 要求只约束**删除分支**的普通清理路径；`CLEAN_WORKTREE_KEEP_BRANCH=1`
  的 detach 路径保留原分支引用、不要求 receipt（传入时仍逐文件校验），是受保护
  `release/*` 工作树唯一的目录移除通道，普通清理路径按设计不删除 `release/*` 分支。
- 合入方式为 squash 的历史工作树，其 HEAD 不在 `origin/main` 祖先链上，因此整体清理除
  已合并 PR 精确 `headRefOid` 外，还要求该 PR 的 merge commit 位于 `origin/main`、为单亲
  提交，且其树与工作树 HEAD 的树逐字节一致。仅当这些条件全部成立时才允许清理，`gh`
  不可用或查询失败按无证明处理。
- 从未归档交付证据的历史工作树（证据在归档机制生效前即已丢失）不得补造证据；只能凭仓库内
  被 Git 跟踪的治理记录（显式声明 `evidenceStatus=absent`、原因、合并 PR／merge commit／
  tree 与恢复 bundle 路径及 SHA-256）配合外部恢复 bundle 与精确确认短语整体清理。该记录以
  提交在 `HEAD` 的 blob 为准：未提交的改动被忽略（既不能扩大也不能缩小一次退役），仅 staged
  而未提交的新记录文件一律拒绝；退役时入口以一次 `git ls-remote` 读取真实远端状态（读取失败
  即拒绝），远端已漂移到非记录 HEAD 时拒绝，与记录 HEAD 完全一致时按精确
  `--force-with-lease` lease 删除。全部校验先于任何破坏性动作完成，其后依次为远端 lease 删除、
  移除工作树、删除本地分支；若某个本地步骤在远端删除之后失败，入口会在拒绝信息中列出已完成
  的破坏性步骤，重跑会完整重做校验且不会发出第二次远端删除。被硬拒绝（远端漂移、远端／`gh`
  不可读、lease 过期）时，恢复远端可读性后重跑，或对残留引用使用
  `make branch.cleanup.feature`。
- 创建入口默认 dry-run；实际创建要求精确 40 位基线 SHA、仓库同级受控路径、
  未占用的合规分支和显式确认短语。
- 创建后的工作区必须再次执行本文件规定的完整 preflight，才能开始写入。
- 已完成本地责任提交但尚未发布的合规分支，如需同步最新 main，只能使用
  `make workspace.branch.sync-main`。该入口要求完整 expected branch/head/old
  base/main 身份、clean worktree、无开放 PR/远端分支和可验证 recovery bundle；
  禁止裸 `git rebase`、`git merge`、`git cherry-pick` 和任何 force push。
  当目标工作树仍使用缺少该 target 的旧基线时，可从主工作树调用同一 Make
  target，并显式传入 `WORKSPACE_BRANCH_SYNC_ROOT=<absolute-linked-worktree-path>`。
  入口会在目标目录执行，并要求目标与调用者共享同一 Git common directory。
  若 rebase 唯一冲突是正式 delivery context log，且 main 与本地候选都仅在
  相同旧基线后追加内容，入口可确定性地保留 main 追加项后再追加候选项；其他
  任意冲突仍自动 abort 并恢复原 head。
  若前置依赖已 squash 合入，可同时指定 `DEPENDENCY_PR`、完整
  `DEPENDENCY_HEAD` 与 `DEPENDENCY_MERGE`。入口从权威仓库读取已合并 PR，
  核对 source head、main 目标及 merge commit，并要求源树与 squash 树完全一致、
  依赖 head 是候选祖先、merge 是目标 main 祖先。`EXPECTED_OLD_BASE` 仍表示
  实际共同祖先；仅重放 dependency head 之后的责任提交。原有未发布限制、
  recovery bundle、提交数、路径及 patch identity 校验与失败恢复全部保留。
  当旧分支前缀已通过 squash 进入 main、但候选仍保留旧祖先时，可在 extended
  入口同时指定 `COVERED_PREFIX` 与 `COVERED_MERGE`。入口要求 prefix 是候选祖先、
  merge 是 main 祖先且为单父 squash 提交，并证明 prefix 的每个变更路径都由该
  merge 覆盖；只重放 prefix 之后的未集成提交。该模式仍要求精确提交数、恢复
  bundle、稳定路径集与 patch identity；普通 PR 集成不以本地 Quick 为前置，
  不能用于跳过未集成的产品或业务冲突。
- 仓库所有者明确批准的 13—64 提交冻结候选可使用
  `make workspace.branch.sync-main.extended`。除普通同步全部门禁外，入口要求精确
  提交数和独立确认短语；只允许正式交付日志的纯追加冲突，以及登记为可重新生成
  的证据文件冲突。本地 Quick 不是普通 PR 集成或 main 重放的前置；正式交付或
  用户显式要求时，Quick 必须绑定重放后的新 HEAD。生成证据冲突统一采用新 main
  版本完成历史重放，并显式标记为失效；因此仅修改这些已确认冲突文件的责任提交
  可在重放时变为空提交。入口仍以稳定路径集合和 patch identity 证明产品责任没有
  丢失。随后必须刷新生成证据并执行受影响验证，形成新的 clean HEAD。

## 长时命令的启动与存活校验（后台日志为空事故）

**对照实验结论**：在执行器会话里用 `nohup <cmd> &` 启动后台任务、随后启动 shell 立即退出时，
任务会被清理——`nohup` 只忽略 SIGHUP，挡不住会话结束时对整个进程组的清理。表现是"日志文件为空、
进程消失、看起来像卡住"，极易被误判成"任务还在跑"或"任务太慢"。同一实验里
`setsid nohup <cmd> &` 存活。

因此：

1. **默认留在会话内执行**，不要脱离会话后台化长时命令；需要并发时优先使用执行器自带的
   可持续轮询会话句柄，边跑边取输出，而不是 `&` 之后立刻退出。
2. **确需脱离会话时**，命令必须四要素齐全：
   `setsid nohup <cmd> > <log> 2>&1 </dev/null &`。
   `setsid` 承载存活、重定向承载证据、`</dev/null` 避免占用输入。
3. **启动后必须校验存活，不得假设成功**：
   - 断言日志在增长（或心跳文件在更新）。**空日志当场判失败并排查**，不许当作"还在跑"。
   - 判定进程存活时禁止用会匹配到包装 shell 自身的模糊匹配：`pgrep -f <脚本名>` 会把包裹它的
     那条命令行也匹配上，产生假阳性。应记录 PID，或用唯一标记 + 精确匹配校验。
   - 任务产出的中间态文件（如 run 回执的 `.pending.json`）可用于佐证起步是否成功。
4. **长时任务的证据只认原始日志**：日志为空即等于无证据；重跑前先记录失败分类与恢复事实，
   不重复提交未变的失败。

## 并行执行与本地资源利用

**先看事实，再决定并发。**"多开执行器"本身不是效率来源；效率来源是减少重复工作与缩短关键路径。

本机实测（18 核 / 15 GiB，`sc-local-dev` 容器常驻）：

- 并发有两层，别混为一谈。**组级**并发由 `scripts/ci/trusted_scan_group.py:resolve_jobs` 决定，取
  `min(cpu//2, available_bytes//3GiB, members)`；实测 `available_bytes`≈10 GiB、`members=3`，故上限是 **3**。
  **成员内部**再由 `scripts/ci/parallel_scan.py:resolve_workers` 按整机预算 `min(cpu-2, MemAvailable//512MiB)`
  除以组并发分配（`SC_TRUSTED_SCAN_GROUP_JOBS` 由组入口写入），实测每个成员约 5 个 worker。并行化前是
  单进程逐 blob spawn、单线程正则，CPU 大量空闲（实测 load average 0.3—3.1）。
- **分片不是杠杆（已实测）。** 重切同一份覆盖集合只产生噪声级差异：同一条车道上 4 分片实测
  `328s / 16s / 105s / 8s`（墙钟 328s），8 分片实测
  `72.0 / 7.7 / 9.1 / 6.0 / 338.5 / 8.0 / 111.6 / 1.3s`（worker 链 347.5s）；更细的分片只买恢复粒度。
- **但"最慢的那条扫描不可再切"是错的，已复核证伪，不得再作为放弃并行的理由。** 曾把 quick 的 315.5s
  地板归因为 `security.trusted_scan_group` 里最慢的 `repository.clean_history.scan` 无法再切。复核发现该地板是
  **实现低效**：三个扫描对**每个 blob 单独** spawn `git cat-file blob`（实测 2.74 ms/次 × 约 23.9k blob ≈ 66s
  纯进程创建），且正则匹配是单线程（1.17 GB @ 9 MB/s，约 130s，17 核空闲）。共享机制
  `scripts/ci/parallel_scan.py`（常驻 `git cat-file --batch` + 有界 worker 池、结果按输入序回填、缺对象
  fail-closed）接入三个扫描后，同一受管入口 `make security.trusted_scan.group` 实测 **315.5s → 85.01s**，
  且输出逐字节等价（findings 完全一致）。判定"不可再分"前，必须先排除逐对象 spawn、单线程 CPU 这类
  **可在扫描内部消除**的串行成本。
- 真正的杠杆是**该候选能否复用已验证的祖先扫描回执**。本机在 HEAD `02b6fe28` 上运行
  `python3 scripts/ci/trusted_scan_scope.py`，三个 kind 全部落在增量复用：
  `mode=incremental base=02b6fe28e40972e3f6dbf70bb24e143517307bbe`、
  `reason=verified_ancestor_coverage_unchanged_authority`、`changed_worktree_paths=0`。
  而那一次 Quick 之所以付全量，根因是该候选自身改了
  `scripts/ops/local_quick_evidence.py`——它属于 `scripts/ci/trusted_scan_scope.py:COMMON_AUTHORITY`，
  于是没有任何祖先回执携带新权威摘要，`select_scope` 落到 `scan_authority_changed`，三个扫描全部重跑，
  地板从数十秒抬到约 315s。结论：**减少重复工作（权威改动分候选 + 复用未变输入的回执）仍是第一杠杆**；
  其次是把扫描内部的串行成本并行化（本次 315.5s→85.01s）。加分片不是杠杆。
- 扫描权威集合（改动即强制全量）：`Makefile`、`scripts/ops/local_quick_evidence.py`、
  `scripts/ci/trusted_scan_scope.py`、`scripts/dev/local_dev_frontend_quick.py`、各 kind 自己的
  `AUTHORITY` 文件，以及**能够改写受管扫描目标声明的 `make/` 片段**。

固化为规则：

1. **唯一写入者。** 一个候选工作树同一时刻只有一个写入者；需要并行时，只并行互不写同一对象的工作。
2. **允许并行的三类分工：**
   - 独立取证并行——同一冻结身份上互不依赖的验证层可以同时跑；
   - 独立验证层并行——无依赖关系的 L1/L2 定向入口可以同时跑；
   - 独立产品结果并行——满足"以产品结果组织工作树"五项拆分条件时，可以在独立工作区并行。
3. **禁止并行：** 共享数据库写入（acceptance、fixture 重置等落库动作必须串行）、争用同一端口或卷、
   以及在同一回执身份下互相失效的写入。
4. **回执与并行。** 并行产出的每份证据都必须绑定同一冻结身份；并行不得成为放宽门禁、跳过某一层
   或让旧身份成功迁移到新候选的理由。
5. **判定顺序。** 并行前先回答：当前关键路径是什么、内存上限是多少。关键路径若是一条不可再分的
   长任务，先复用未变输入的回执、减少重复工作，再考虑调配；不得用"多开"掩盖重复劳动。
6. **瞬态 spawn 失败的处理边界。** 宿主层的进程创建可能瞬态失败（`EAGAIN`/`ENOMEM`/`EFAULT`）。
   允许对"尚未启动任何子进程"的 spawn 做有次数上限的重试，并保留可见诊断；
   不得把重试扩大到已经产生副作用的动作，也不得用重试掩盖同因失败。
7. **扫描权威改动单独开候选。** 触及上述权威集合的改动会让该候选的三次受管扫描全量重跑
   （全量实测：并行化前约 315s，并行化后约 85s，见上）。应把这类改动与无关业务/文档改动分到不同候选，或接受一次全量代价后
   在其后代候选上恢复增量复用；不得为了"快"而放宽扫描权威绑定或缩短扫描范围。

## 禁止行为
- 未完成上述校验即直接改文件。
- 在未确认仓库与分支的情况下执行连续迭代。

## 失败处理
- 一旦发现上下文错位：
  1. 立即停止改动。
  2. 输出当前 `pwd`、`git branch --show-current`、`git rev-parse --show-toplevel`。
  3. 等待人工确认后再继续。

## 审计要求
- 每个批次在一份持续更新的迭代记录中记录以下内容；已有专题记录时不再重复追加完整叙述到
  `docs/ops/iterations/delivery_context_switch_log_v1.md`，需要导航时仅留引用：
  - 当前分支
  - 当前短 SHA
  - 本轮 Layer Target / Module / Reason


## 统一续跑入口（所有执行器）

遵循 `AGENTS.md` 的 Unified Executor Resume Entry。首次登记 goal/run 后，交互执行器、
后台控制器和接替执行器均使用 `make agent.run.resume`；日常 `ci.local.iteration` 同样接线。
续跑只核对当前身份、选定 run 和变化的依赖。缺失或不符时修复具体上下文，不重做全量盘点。
格式与工具限制见 `.agent/README.md`；结果引用原始证据，不能把本地建议回执当作交付门禁。

### 已发布专题同步 main

已有远端分支或 PR 时使用 `make workspace.branch.merge-main` 的 start/finish 两阶段。
沿用精确身份、干净起点和恢复 bundle，保留已发布提交；冲突由当前唯一执行者在
本工作树审查解决。finish 拒绝远端漂移、未解决冲突、未暂存和无关路径写入。
不得用未发布分支的 rebase 入口规避上述边界；普通候选仍需当前输入精准验证及远端 CI。
