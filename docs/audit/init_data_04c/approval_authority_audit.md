# INIT-DATA-04C 企业标准审批事实审计报告（03R 更新）

## 1. 结论摘要

本批共盘点 **72** 个含审批、专业控制或办理信号的自研业务记录模型，其中 **52** 个显式接入 `tier.validation`，**20** 个存在审批/确认/状态办理方法但未通过统一审批策略执行。

XML 声明 **15** 条审批策略，其中默认启用 **0** 条、关闭 **15** 条；`mode=none` 为 **15** 条，保留恰好一个建议步骤的策略为 **15** 条，当前有效源步骤共 **15** 条。

Python 用户可见审批模板为 **0** 套，模板常量存在=`false`，首次安装替换函数存在=`false`；被替换删除的 XML 源步骤 **0** 条，预计无 XMLID 步骤 **0** 条。

本次运行态状态：**本次隔离安装回读完成**。隔离安装统计为策略 `15`、步骤 `15`、无 XMLID 步骤 `0`、Tier Definition `15`、初始审批实例 `0`；清理状态 `removed`。

按当前 15 条有效步骤应映射 15 条 Tier Definition；运行态实际存在 15 条，其中 15 条与当前步骤全字段匹配、字段差异 0 项、步骤缺少真实定义链接 0 条、重复链接 0 条、异常启用定义 0 条、0 条为已停用孤儿定义，启用 0 条。

52 个统一审批模型的生命周期字段已全部完成源码提取：**52** 个为 `STATIC_ONLY`，**0** 个为 `NOT_VERIFIED`。提交、审批实例、审批通过、驳回、专业执行、终态和无规则直接推进已分列，不再合并为一个历史状态集合。

成本管理和会计账务补充识别 **4** 个专业控制/执行路径：成本管理 3 个，会计账务 1 个。它们均不冒充业务审批；是否纳入统一审批留给后续产品裁定。

隔离标准安装后，17 个审批岗位均没有有效用户，已有人选的岗位为 0 个。这意味着模块安装本身不提供审批人员，必须先完成企业人员与系统角色授权；规则草稿可以保存；规则启用后，没有当前有效原审批人的提交或办理会明确失败关闭，不生成新审批实例，也不修改已有业务事实。

问题登记结果：当前关闭 **12** 项，仍开放 **0** 项。状态从统一缺口登记和当前安装回读共同派生，不按单次批次手写结论。

### 四个优先问题的直接回答

1. **采购审批岗位已有唯一标准角色来源。** 安装后的 19 个标准企业角色中，`purchase_manager` 绑定既有采购审核能力组；采购经办和物资主管不因此获得采购审核资格。
2. **合同岗位映射相同但不再形成重复审批层。** `contract_user` 与 `operation_user` 仍映射到同一个能力组；相邻且审批组、金额条件相同的启用步骤共享一个定义和一层审批，任一条件不同则保持独立定义。
3. **项目负责人审批已绑定当前项目负责人并持续复核。** `project_manager` 步骤只分配给当前 `project.user_id`，且该负责人必须仍是资格组内启用、归属当前公司的成员；审批期间负责人变化时，原审批人失去办理资格，系统不会自动替换为新负责人。
4. **初始化重复来源已关闭。** XML 是唯一首次安装来源，Python 模板和替换函数均已移除；安装后步骤 XMLID、Tier Definition 与清理结果逐项匹配。

## 2. 证据状态

| 状态 | 含义 |
|---|---|
| `VERIFIED` | 已由本次隔离安装后的数据库回读确认。 |
| `STATIC_ONLY` | 由当前源码、XML、角色矩阵或既有测试实现确认，本批未重新运行业务行为。 |
| `NOT_VERIFIED` | 源码可见实现意图，但本批没有足够证据确认运行结果。 |
| `GAP` | 已确认的配置、权限、生命周期或初始化缺口，本批只登记不修复。 |
| `CLOSED` | 已由当前源码事实及对应安装回读对账关闭，作用范围仅限该登记缺口。 |

## 3. 审批权威与业务语义

本报告没有把所有出现 `approve`、`confirm` 或 `submit` 的模型一概判为业务审批。分类如下：

- `业务审批`：业务提交后由 `sc.approval.policy` 判定并生成 `tier.review`。
- `统一审批已接入但默认关闭`：代码已接入 Tier Validation，但安装策略 `approval_required=0`。
- `业务单据直接审批（未接入统一规则）`：由业务模型的确认/生效方法直接判断，当前批次不得视为统一审批覆盖。
- `专业整改/闭环状态确认`：质量、安全等整改与闭环状态，不等同于业务经营者审批。
- `专业校验与版本发布`：成本计划校验、发布和调整版本；`版本控制`包括预算版本切换与归档；`成本期间控制`锁定/解锁成本期间。
- `会计过账`：自研 `account.move` 扩展调用原生 `action_post` 后写入项目成本事实，不等同于企业业务审批。
- `平台发布/运维审批`：平台维护、发布快照，不进入企业 19 角色目录。

当前检测到未接入统一规则且含直接业务审批动作的模型：无。

另有 `sc.workflow.instance` 历史流程引擎实现，但运行入口要求 `allow_legacy_workflow_runtime`，默认关闭；本批不把它计作现行业务审批。

### 3.1 生命周期状态口径

| 字段 | 含义 |
|---|---|
| `submit_state` | 调用 _start_submission_review 后，单据进入审批等待时的业务状态字段值；未改状态时记录调用前允许状态。 |
| `review_state` | 审批实例自身状态，包括 validation_status 与 tier.review.status；不等同于业务单据状态。 |
| `approved_state` | 审批通过回调或 tier.validation 的 _state_to 确认后的业务状态。 |
| `rejected_state` | 审批驳回回调写入的业务状态；回调只写原因而不改业务状态时明确为 state_unchanged_by_review。 |
| `execution_state` | 审批之后由专业执行/确认方法产生的状态；与审批通过状态分开记录。 |
| `terminal_state` | 明确的完成、关闭或过账等终态；没有明确终态时标记 NOT_DEFINED。 |
| `no_policy_state` | _start_submission_review 返回 false 时，源码所走无审批分支的目标状态。 |

字段中的逗号分隔值表示多个源码入口或分支均可产生该结果，不表示一次办理依次经过全部列出的状态；无法从当前方法边界证明的分支不会合并进审批通过状态。

评审指出的六个歧义样例已按源码拆分如下：

| 模型 | 提交 | 审批通过 | 驳回 | 专业执行 | 终态 | 无规则 |
|---|---|---|---|---|---|---|
| `construction.contract` | `draft` | `confirmed` | `draft` | `closed,running` | `closed` | `confirmed` |
| `payment.request` | `submit` | `approved` | `rejected` | `done` | `done` | `approved` |
| `project.material.plan` | `submit` | `approved` | `draft` | `done` | `done` | `approved` |
| `project.task` | `draft` | `ready` | `draft` | `done,in_progress` | `done` | `ready` |
| `sc.settlement.order` | `submit` | `approve` | `draft` | `done` | `done` | `approve` |
| `sc.material.settlement` | `submitted` | `approved` | `draft` | `confirmed` | `NOT_DEFINED` | `approved` |

`review_state` 统一引用 OCA 的 `validation_status` 与 `tier.review.status` 选择值。审批回调、执行动作和终态动作各自由对应方法闭包提取；仅角色授权调整批次会在批准时同步执行，因此其 `done/failed` 同时属于审批后执行与终态。

### 3.2 成本、预算、期间及会计过账

| 模型 | 业务分类 | 专业执行方法 | 执行结果状态 | 说明 |
|---|---|---|---|---|
| `account.move` | 会计过账（原生专业执行，非业务审批） | `action_post,button_draft` | `posted (native account.move.action_post delegation)` | `STATIC_ONLY` |
| `project.budget` | 预算版本控制（未接入统一审批） | `action_archive_version,action_copy_version,action_set_active` | `is_active=false,is_active=true` | `STATIC_ONLY` |
| `project.cost.period` | 成本期间控制（未接入统一审批） | `action_lock_period,action_unlock_period` | `locked=false,locked=true` | `STATIC_ONLY` |
| `project.cost.plan` | 专业校验与版本发布（未接入统一审批） | `action_publish,action_start_adjustment,action_validate` | `adjusting,archived,published,validated` | `STATIC_ONLY` |

成本计划发布同时归档旧版本并生成新发布版本，成本期间通过 `locked` 布尔值控制，预算通过 `is_active` 管理生效版本；`account.move` 的自研覆盖调用原生 `super().action_post()` 后同步项目成本事实。这些路径均是专业执行事实，不因审计纳入而自动变成审批业务。

## 4. 初始化来源与 04C-02A 收敛结果

当前检测到 0 套 Python 用户可见模板，首次安装替换函数存在=false。

当前首次安装顺序与目标事实如下：

```text
approval_policy_seed.xml（noupdate=1）
  -> 创建 15 条策略和 15 条带 XMLID 的建议步骤
approval_policy_tier_sync.xml（noupdate=0）
  -> sync_all_tier_definitions()
     -> 为 15 条步骤维护生成定义；默认启用 0 条
升级时
  -> noupdate 策略与步骤种子不重播、不补齐企业已删除的步骤
  -> sync_all_tier_definitions() 仅同步现有步骤对应的 Tier Definition
```

G-006 当前状态为 `CLOSED`；G-012 当前状态为 `CLOSED`。源码与隔离回读的逐项结果见 `approval_initialization_inventory.csv` 和 `approval_runtime_evidence.json`。

被替换删除的 XML 源步骤为：无。

当前初始化所有权事实：

- `approval_policy_seed.xml` 是策略、建议步骤和中文名称的唯一首次安装来源；
- Python 用户可见模板、标记和首次安装删除重建方法均不再存在；
- `approval_policy_seed.xml` 不再通过 XML function 在升级时重写企业维护的策略名称；
- `approval_policy_tier_sync.xml`、组补丁及配置保存后的 `sync_*` 调用只同步生成定义，不创建或恢复策略步骤；
- 策略与步骤的 `noupdate=1` 语义保留，企业删除的步骤不会因模块升级重新出现。

初始化来源扫描覆盖 3 个非权限/非测试 CSV 文件，发现审批初始化生产者 0 个；覆盖 15 个 manifest hook，发现直接审批初始化 hook 0 个。

本批检查的 G-006、G-011、G-012 状态依次为 `CLOSED`、`CLOSED`、`CLOSED`；审批引擎、审批岗位授权关系及仍开放的 0 项缺口不随本批改变。

## 5. 19 个标准角色与 17 个审批岗位

| 岗位 | 标准角色 | 重复执行组 | 标准角色为空 |
|---|---|:---:|:---:|
| `business_admin` 配置审批执行人 | — | 否 | 是 |
| `contract_manager` 合同审核人 | contract_manager, operation_manager | 否 | 否 |
| `contract_user` 合同经办人 | contract_manager, operation_manager, operation_user | 是 | 否 |
| `cost_manager` 成本审核人 | cost | 否 | 否 |
| `cost_user` 成本经办人 | cost, pm | 否 | 否 |
| `executive` 管理层审核人 | executive | 否 | 否 |
| `finance_manager` 财务审核人 | finance | 否 | 否 |
| `finance_user` 财务经办人 | finance, finance_user | 否 | 否 |
| `material_manager` 物资审核人 | material_manager, pm | 否 | 否 |
| `operation_user` 经营审核人 | contract_manager, operation_manager, operation_user | 是 | 否 |
| `partner_manager` 客商资料审核人 | operation_manager, operation_user, partner_manager | 否 | 否 |
| `project_manager` 项目经理审批资格 | pm | 否 | 否 |
| `project_user` 项目部/工程部经办 | pm, project_member | 否 | 否 |
| `purchase_manager` 采购审核人 | purchase_manager | 否 | 否 |
| `settlement_manager` 结算审核人 | contract_manager, operation_manager, settlement_manager | 否 | 否 |
| `settlement_user` 结算经办人 | contract_manager, operation_manager, operation_user, owner, pm, settlement_manager, settlement_user | 否 | 否 |
| `temporary_finance` 受限财务 | executive, finance, finance_user, pm | 否 | 否 |

标准角色中为空的审批岗位：`business_admin`。

其中 `business_admin` 的种子说明明确要求独立任命，不等同于业务配置管理员，因此它是保留特殊岗位而非自动标准角色。
`purchase_manager` 已由标准角色 `purchase_manager` 承接，且安装后物化角色的授权快照包含 `group_sc_cap_purchase_manager` 与 `purchase.approve`；采购经办和物资主管不继承该审核能力。

岗位名称不一致：无。

重复执行组：`contract_user` / `operation_user` -> `smart_construction_core.group_sc_cap_contract_user`。

审批资格只是“能进入该审批步骤候选人集合”。最终是否能够打开并办理单据，仍由目标模型 ACL、记录规则、当前公司和工作台 `authorize_review_origin` 共同裁决。本报告不把岗位资格等同于任意单据审批权。

## 6. 配置管理员实际能力

| 能力 | 状态 | 当前行为 |
|---|---|---|
| 查看全部可配置审批业务 | SUPPORTED | 审批规则 selection 提供 52 个业务模型，规则页按业务模型读取当前公司或共享规则。 |
| 启用、关闭审批 | SUPPORTED | approval_required/mode 归一化后保存，并同步 Tier Definition。 |
| 增加审批步骤 | SUPPORTED | steps_set 对缺少 id 的步骤创建新 sc.approval.step，并重写 sequence。 |
| 删除审批步骤 | PARTIAL | 低代码 steps_set 对缺失步骤执行 active=false，不物理 unlink；原生表单可删除 one2many 行。 |
| 调整审批顺序 | SUPPORTED | steps_set 按提交数组重写 sequence，Tier Definition 使用负向优先级同步。 |
| 设置审批岗位 | SUPPORTED | 步骤仅允许 17 个已声明 scope_key，并映射到对应 res.groups。 |
| 设置金额条件 | SUPPORTED | 按模型声明的金额字段生成 Tier domain；未声明金额字段时拒绝金额条件。 |
| 查看岗位对应人员 | PARTIAL | 原生审批岗位人员菜单只读展示 17 个岗位的全局启用在岗内部用户数及授权用户；该数量不按当前公司或具体项目资格过滤，实际提交和办理仍以审批守卫的当前资格裁决为准。 |
| 识别无有效人员的岗位 | PARTIAL | 允许保存未配齐人员的审批草稿；规则启用后，提交和每次办理都会重新裁决原审批人的当前资格，无有效审批人时抛出明确配置异常，不生成无法办理的新实例，也不修改已有业务事实。 |
| 设置不同企业审批规则 | SUPPORTED | 配置写当前公司规则；运行时本地公司规则优先于共享规则。 |
| 保存后同步运行规则 | SUPPORTED | 保存后会调用 sync_tier_definitions；无在途审批时按当前排序和语义正确合并或拆分定义，存在在途审批时创建新定义修订且保留旧定义语义，重复同步结果稳定。 |
| 配置管理员不因维护审批配置获得业务审批权 | SUPPORTED | business_config_admin 标准角色的 approval_scopes 为空；配置处理器使用 sudo 代理维护规则，不自动授予审批组。 |

配置管理员能够维护规则、步骤、顺序、岗位、金额条件和公司覆盖规则，也能通过只读“审批岗位人员”页面看到每个岗位的实际人员。岗位页的人数仍是全局启用在岗内部成员数，不按当前公司或具体项目资格过滤；因此它只能辅助配置，不能替代提交和办理时的当前资格裁决。草稿允许保存，启用规则若没有当前有效原审批人则明确失败关闭。

## 7. 审批执行闭环

审批回调来源对账：51 个 Tier 模型映射到 102 个源码声明的 Server Action，缺失映射 XMLID 0 个、未归属 Tier 回调 0 个。没有独立 Server Action 的 Tier 模型为 `sc.business.role.change`；其中模型自身覆写了 `validate_tier/_validate_tier`，采用模型回调路径。

Tier Definition 严格对账：15 条步骤全部通过真实 `tier_definition_id` 反查；逐项比较 `tier_definition_id`、`name`、`model`、`company_id`、`active`、`sequence`、`approve_sequence`、`review_type`、`reviewer_group_xmlid`、`definition_type`、`definition_domain`、`server_action_xmlid` 与 `rejected_server_action_xmlid`，字段差异 0、缺少链接 0、重复链接 0、异常启用定义 0。

本次回读写入按随机数据库名隔离的 attempt 目录；期望数据库 `sc_init_std_a8231635abc4`，回读数据库 `sc_init_std_a8231635abc4`，身份匹配 `True`。源码摘要只在数据库身份匹配且一次性数据库删除回读成功后绑定。

| 节点 | 当前实现与结论 | 状态 |
|---|---|---|
| 业务单据提交 | unified 52-model set uses the common policy entry; contract changes and site variations preserve direct handling only when no policy is configured | `VERIFIED` |
| 统一审批策略判定 | company rule wins over shared; absent/disabled rule returns false | `STATIC_ONLY` |
| 直接推进 | no approval instance is generated | `STATIC_ONLY` |
| 生成审批实例 | zero matching definitions raises a configuration error | `VERIFIED` |
| 确定有效审批人 | assignment stores the original eligible reviewer snapshot; empty, project-unqualified and wrong-company candidates fail closed | `VERIFIED` |
| 进入工作台待办 | revoked or otherwise ineligible assignees receive no action authority and no replacement task | `STATIC_ONLY` |
| 打开业务单据 | unauthorized reviewer receives no valid open authority | `STATIC_ONLY` |
| 审批处理 | ineligible users are denied, no substitute reviewer is discovered, and a missing effective approver raises a configuration error while preserving review and business facts | `VERIFIED` |
| 前端审批办理契约 | action availability combines business state, preconditions and current authorization; role hints are informational and never grant authority | `STATIC_ONLY` |
| 审批结果回写 | payment has dedicated decision/complete methods; other models consume validated reviews through callbacks or _assert_submission_approved | `STATIC_ONLY` |
| 下一审批步骤 | sequential order is enforced; reviewers assigned to the immediately preceding step are excluded, and later membership changes cannot substitute an ineligible original reviewer | `VERIFIED` |
| 驳回后重新提交 | a live review cannot be silently restarted | `STATIC_ONLY` |
| 继续专业业务办理 | all unified models use the common policy path; models without a configured policy retain their declared direct-handling path | `VERIFIED` |
| 专业控制与会计过账（审批闭环之外） | these methods execute professional controls and accounting facts without a tier.review; they are not classified as default business approval | `STATIC_ONLY` |

工作台待办不是直接相信 `reviewer_group_id`：`CurrentWorkItemService` 查询原始分配快照，`authorize_review_origin` 还会检查当前记录读取 ACL、记录规则、当前公司、业务范围，并通过 `can_review` 重新裁决当前资格。失效审批人不会继续获得办理权，也不会自动出现替代人员。

## 8. A01-A16 运行行为

| 编号 | 场景 | 实际行为 | 结论 |
|---|---|---|---|
| A01 | 没有审批规则 | get_active_policy returns empty; _start_submission_review returns false; handling gate can inline the submit transition | `STATIC_ONLY` |
| A02 | 规则关闭 | inactive policy is excluded; approval_required=false or mode=none makes is_approval_required false | `STATIC_ONLY` |
| A03 | 规则启用但没有步骤 | request_validation creates no tier.review; _start_submission_review raises UserError explicitly | `STATIC_ONLY` |
| A04 | 步骤存在但没有审批人 | tier.validation rejects a group step with no active reviewer before creating tier.review | `VERIFIED` |
| A05 | 存在多个审批人 | all users in reviewer_group_id are reviewer_ids; one reviewer decision completes the tier review | `STATIC_ONLY` |
| A06 | 连续步骤为同一人员 | each adjacent review excludes reviewers assigned to the immediately preceding step | `VERIFIED` |
| A07 | 申请人与审批人为同一人 | the requester is excluded from stored reviewers, self-only groups fail before creation and direct approve/reject calls are denied | `VERIFIED` |
| A08 | 当前项目负责人审批 | project_manager steps select the current project's owner when that owner is in the active company-qualified group | `VERIFIED` |
| A09 | 其他项目负责人 | other project managers in the capability group and unowned projects do not receive reviewer assignment | `VERIFIED` |
| A10 | 跨公司人员 | tier.review stores only enabled users allowed in the record company; the same filter gates submission | `VERIFIED` |
| A11 | 审批中修改审批规则 | sync creates a new definition revision for future submissions while leaving the old definition's reviewer, domain and callback semantics unchanged | `VERIFIED` |
| A12 | 审批中撤销人员角色 | reviewer_ids is the original assignment snapshot; every approve/reject re-adjudicates enabled state, role membership, company, current project owner and adjacent-step exclusion for those original reviewers, with no automatic substitute | `VERIFIED` |
| A13 | 驳回后重新提交 | live pending/waiting review blocks resubmission; rejected or validated instances are reset and rebuilt from current policy | `STATIC_ONLY` |
| A14 | 审批完成后执行业务 | business methods call _assert_submission_approved or consume the validated review before terminal transitions | `STATIC_ONLY` |
| A15 | 重复提交及重复审批 | live review refuses duplicate start; validated instance returns None on a repeated approval helper call; terminal business idempotency remains model-owned | `NOT_VERIFIED` |
| A16 | 金额条件未匹配 | Tier Definitions use declared amount domains; zero matched definitions causes _start_submission_review to raise instead of silently approving | `STATIC_ONLY` |

A01-A16 的每行状态独立取自当前源码和对应隔离回读：有完整运行探针的显示 `VERIFIED`，只有源码路径的显示 `STATIC_ONLY`，仍缺证明的保留 `NOT_VERIFIED`。终态幂等性等未充分覆盖的行为不会被写成通过。

## 9. 问题登记

| 编号 | 状态 | 优先级 | 问题 | 影响业务 |
|---|---|---|---|---|
| G-001 | `CLOSED` | P1 | 采购审批岗位无标准企业角色承接 | purchase.order |
| G-002 | `CLOSED` | P1 | 合同模板连续步骤共享同一执行组 | construction.contract,sc.general.contract |
| G-003 | `CLOSED` | P1 | 项目负责人审批资格未绑定当前项目负责人 | project_manager approval steps |
| G-004 | `CLOSED` | P1 | 有效审批组为空时仍可生成无法办理的审批实例 | all enabled approval policies |
| G-005 | `CLOSED` | P1 | 审批规则同步会原地修改进行中审批所用的 Tier Definition | all pending tier.review records after configuration change |
| G-006 | `CLOSED` | P2 | 审批策略步骤存在重复初始化来源 | approval policy initialization |
| G-007 | `CLOSED` | P2 | 两项企业业务审批未接入统一审批规则 | sc.site.variation,sc.contract.change |
| G-008 | `CLOSED` | P2 | 连续步骤未去重同一审批人 | multi-step policies |
| G-009 | `CLOSED` | P2 | 未禁止申请人审批本人单据 | all unified policies |
| G-010 | `CLOSED` | P2 | 审批人组本身不按公司过滤 | multi-company organizations |
| G-011 | `CLOSED` | P2 | 业务配置审批岗位的配置页显示名称与岗位真实名称不一致 | business_admin approval position |
| G-012 | `CLOSED` | P2 | 升级时嵌套 XML function 会再次覆盖一般合同审批规则名称 | sc.general.contract approval policy |

上表是唯一缺口状态来源；报告正文、执行闭环和岗位矩阵都从同一登记及当前运行证据派生。未取得完整运行证明的项保持开放，不以源码存在、旧回执或生成文件相互一致代替行为证明。

## 10. 覆盖边界与下一步

源码扫描覆盖 16 个自研模块、1398 个生产 Python/XML/CSV 文件；未依赖 15 条初始化策略反推业务范围。

### 业务领域覆盖

| 业务领域 | 审计模型数 | 说明 |
|---|---:|---|
| 企业治理 | 2 | 已纳入业务清单。 |
| 项目管理 | 6 | 已纳入业务清单。 |
| 市场经营 | 3 | 已纳入业务清单。 |
| 合同管理 | 4 | 已纳入业务清单。 |
| 成本管理 | 3 | 已纳入成本计划、成本期间和预算版本控制；属于专业校验/版本控制，不自动视为业务审批。 |
| 采购管理 | 3 | 已纳入业务清单。 |
| 物资管理 | 6 | 已纳入业务清单。 |
| 租赁管理 | 7 | 已纳入业务清单。 |
| 结算管理 | 6 | 已纳入业务清单。 |
| 资金管理 | 6 | 已纳入业务清单。 |
| 财务管理 | 4 | 已纳入业务清单。 |
| 税务管理 | 2 | 已纳入业务清单。 |
| 会计账务 | 1 | 已纳入 account.move 自研过账扩展；属于原生会计执行及成本事实同步，不自动视为业务审批。 |
| 行政人事 | 8 | 已纳入业务清单。 |
| 项目履约 | 7 | 已纳入业务清单。 |
| 平台治理 | 4 | 已纳入业务清单。 |

- 本批覆盖全部自研模块中的审批政策模型、显式 Tier Validation 模型、直接审批/确认信号模型，以及标准角色矩阵、配置处理器、工作台和 OCA 审批路径。
- 03R 只整改审批定义同步、动态资格裁决和审计事实一致性；不修改标准角色、ACL、默认审批策略、OCA/原生 Odoo 源码、前端运行时或 Practice。
- 默认审批链是否应启用、精简或改为可选模板，属于下一阶段产品裁定；本报告只给出事实、风险和决策入口。
- 所有审计结果应在 `INIT-DATA-04C-02` 中逐项裁定，未裁定的模型不得由执行器自行设定默认审批。

## 11. 交付物

- `approval_business_inventory.csv`
- `approval_initialization_inventory.csv`
- `approval_role_scope_matrix.csv`
- `approval_runtime_behavior.csv`
- `approval_configuration_surface.csv`
- `approval_configuration_capability_matrix.csv`
- `approval_configuration_gap_register.csv`
- `approval_configuration_usability_audit.md`
- `approval_execution_closure.csv`
- `approval_gap_register.csv`
- `approval_authority_matrix.json`
- `approval_runtime_evidence.json`
