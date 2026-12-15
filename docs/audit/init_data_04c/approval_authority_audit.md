# INIT-DATA-04C-01 企业标准审批事实审计报告

## 1. 结论摘要

本批共盘点 **72** 个含审批、专业控制或办理信号的自研业务记录模型，其中 **50** 个显式接入 `tier.validation`，**22** 个存在审批/确认/状态办理方法但未通过统一审批策略执行。

源码声明 **15** 条审批策略，其中 **7** 条默认启用；**7** 套 Python 用户可见模板在首次安装时覆盖对应 XML 策略和步骤。最终初始步骤 **35** 条，其中 **7** 条 XML 源步骤 XMLID 被替换删除，**27** 条安装步骤不带 XMLID。

本次运行态状态：**本次隔离安装回读完成**。隔离安装统计为策略 `15`、步骤 `35`、无 XMLID 步骤 `27`、Tier Definition `42`；清理状态 `removed`。

按当前 35 条有效步骤应映射 35 条 Tier Definition；运行态实际存在 42 条，其中 35 条与当前步骤全字段匹配、字段差异 0 项、步骤缺少真实定义链接 0 条、重复链接 0 条、异常启用定义 0 条、7 条为已停用孤儿定义，启用 23 条。

50 个统一审批模型的生命周期字段已全部完成源码提取：**50** 个为 `STATIC_ONLY`，**0** 个为 `NOT_VERIFIED`。提交、审批实例、审批通过、驳回、专业执行、终态和无规则直接推进已分列，不再合并为一个历史状态集合。

成本管理和会计账务补充识别 **4** 个专业控制/执行路径：成本管理 3 个，会计账务 1 个。它们均不冒充业务审批；是否纳入统一审批留给后续产品裁定。

隔离标准安装后，17 个审批岗位均没有有效用户，已有人选的岗位为 0 个。这意味着模块安装本身不提供审批人员，必须先完成企业人员与系统角色授权；当前运行时不会因岗位为空而在提交前给出配置阻断。

### 四个优先问题的直接回答

1. **采购审批岗位没有标准角色承接。** `purchase_manager` 在 18 个标准角色的 `approval_scopes` 中为空；采购经办角色不能自然获得采购审核资格。
2. **合同重复岗位属实。** `contract_user` 与 `operation_user` 映射到同一个 `group_sc_cap_contract_user`，而默认合同模板把两步连续排列。
3. **项目负责人审批尚未绑定当前项目负责人。** `project_manager` 只映射能力组，OCA Tier Review 把该组全部用户代入 `reviewer_ids`，没有 `project.user_id` 过滤。后续记录规则仍可能拒绝多数用户打开单据，但审批资格分配本身不是项目动态身份。
4. **XML/Python 双生产是 7 条缺失 XMLID 的直接根因。** 首次安装先建 XML 步骤，随后 `apply_user_visible_approval_templates()` 删除这些步骤并按模板重新创建无 XMLID 步骤；`noupdate=1` 只阻止升级重播，不保留被删除步骤的 XMLID。

## 2. 证据状态

| 状态 | 含义 |
|---|---|
| `VERIFIED` | 已由本次隔离安装后的数据库回读确认。 |
| `STATIC_ONLY` | 由当前源码、XML、角色矩阵或既有测试实现确认，本批未重新运行业务行为。 |
| `NOT_VERIFIED` | 源码可见实现意图，但本批没有足够证据确认运行结果。 |
| `GAP` | 已确认的配置、权限、生命周期或初始化缺口，本批只登记不修复。 |

## 3. 审批权威与业务语义

本报告没有把所有出现 `approve`、`confirm` 或 `submit` 的模型一概判为业务审批。分类如下：

- `业务审批`：业务提交后由 `sc.approval.policy` 判定并生成 `tier.review`。
- `统一审批已接入但默认关闭`：代码已接入 Tier Validation，但安装策略 `approval_required=0`。
- `业务单据直接审批（未接入统一规则）`：由业务模型的确认/生效方法直接判断，当前批次不得视为统一审批覆盖。
- `专业整改/闭环状态确认`：质量、安全等整改与闭环状态，不等同于业务经营者审批。
- `专业校验与版本发布`：成本计划校验、发布和调整版本；`版本控制`包括预算版本切换与归档；`成本期间控制`锁定/解锁成本期间。
- `会计过账`：自研 `account.move` 扩展调用原生 `action_post` 后写入项目成本事实，不等同于企业业务审批。
- `平台发布/运维审批`：平台维护、发布快照，不进入企业 18 角色目录。

当前检测到未接入统一规则且含直接业务审批动作的模型：`sc.contract.change`, `sc.site.variation`。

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

## 4. 初始化来源与 7 条缺失 XMLID

7 套 Python 用户可见模板对应的策略为：`general_contract_approval`, `payment_request_approval`, `project_contract_approval`, `purchase_order_approval`, `receipt_income_optional_approval`, `settlement_adjustment_optional_approval`, `settlement_order_approval`。

安装顺序与结果如下：

```text
approval_policy_seed.xml（noupdate=1）
  -> 创建 15 条策略和 15 条源步骤
approval_policy_tier_sync.xml（noupdate=1）
  -> apply_user_visible_approval_templates()
     -> 对 7 条模板策略删除原步骤
     -> 被删步骤对应的 7 条 Tier Definition 仅停用，不删除
     -> 新建 27 条步骤，未写 ir.model.data XMLID
  -> sync_tier_definitions()
     -> 当前 35 条步骤对应 35 条定义；另有 7 条停用孤儿定义
升级时
  -> noupdate 种子不重播
  -> sync_all_tier_definitions() 仍会刷新生成的 Tier Definition
```

这能解释此前审计中的数字同时成立：15 条策略、35 条步骤、27 条无 XMLID 步骤、7 条源 XMLID 安装后缺失。源码与隔离回读的逐项结果见 `approval_initialization_inventory.csv` 和 `approval_runtime_evidence.json`。

安装后缺失的 7 个源 XMLID 为：`smart_construction_core.approval_step_general_contract_10`, `smart_construction_core.approval_step_payment_request_10`, `smart_construction_core.approval_step_project_contract_10`, `smart_construction_core.approval_step_purchase_order_10`, `smart_construction_core.approval_step_receipt_income_10`, `smart_construction_core.approval_step_settlement_adjustment_10`, `smart_construction_core.approval_step_settlement_order_10`。这些步骤由 Python 模板重新创建，因此最终 7 条模板策略生效的是 Python 步骤集合；其余 8 条策略继续使用 XML 步骤。被删除步骤在 `ScApprovalStep.unlink()` 中只把对应 Tier Definition 设为停用，故数据库留下 7 条停用孤儿定义。

当前可识别的多生产来源：

- `approval_policy_seed.xml` 同时声明 7 套会被 Python 模板整体替换的步骤；
- `approval_policy_seed.xml` 把记录种子置于 `noupdate=1`，但尾部嵌套 `search/write` 位于该数据块之外，因此每次升级都会再次覆盖一般合同审批规则名称；
- Python `USER_VISIBLE_APPROVAL_TEMPLATES` 在首次安装时删除并重建步骤；
- `approval_policy_tier_sync.xml` 与 `action_groups_patch.xml` 都调用 `sync_all_tier_definitions()`；
- 业务配置处理器在每次规则或步骤保存后再次调用 `sync_tier_definitions()`。

初始化来源扫描覆盖 3 个非权限/非测试 CSV 文件，发现审批初始化生产者 0 个；覆盖 15 个 manifest hook，发现直接审批初始化 hook 0 个。

后续 INIT-DATA-04C-03 可选择的收敛方向是：最终审批链只保留一个初始化所有权；名称直接写种子字段而不使用嵌套函数；升级时只保留一个覆盖全部组与 Action 补丁后的 Tier Definition 同步入口。本批不选择默认审批规则，也不修改上述任何来源。

## 5. 18 个标准角色与 17 个审批岗位

| 岗位 | 标准角色 | 重复执行组 | 标准角色为空 |
|---|---|:---:|:---:|
| `business_admin` 配置审批执行人 | — | 否 | 是 |
| `contract_manager` 合同审核人 | contract_manager, operation_manager | 否 | 否 |
| `contract_user` 合同经办人 | contract_manager, operation_manager, operation_user | 是 | 否 |
| `cost_manager` 成控审核人 | cost | 否 | 否 |
| `cost_user` 成本经办人 | cost, pm | 否 | 否 |
| `executive` 管理层/总经理终审 | executive | 否 | 否 |
| `finance_manager` 财务审核人 | finance | 否 | 否 |
| `finance_user` 财务经办人 | finance, finance_user | 否 | 否 |
| `material_manager` 物资审核人 | material_manager, pm | 否 | 否 |
| `operation_user` 经营审核人 | contract_manager, operation_manager, operation_user | 是 | 否 |
| `partner_manager` 客商资料审核人 | operation_manager, operation_user, partner_manager | 否 | 否 |
| `project_manager` 项目负责人 | pm | 否 | 否 |
| `project_user` 项目部/工程部经办 | pm, project_member | 否 | 否 |
| `purchase_manager` 采购审核人 | — | 否 | 是 |
| `settlement_manager` 结算审核人 | contract_manager, operation_manager, settlement_manager | 否 | 否 |
| `settlement_user` 结算经办人 | contract_manager, operation_manager, operation_user, owner, pm, settlement_manager, settlement_user | 否 | 否 |
| `temporary_finance` 受限财务 | executive, finance, finance_user, pm | 否 | 否 |

标准角色中为空的审批岗位：`business_admin`, `purchase_manager`。

其中 `business_admin` 的种子说明明确要求独立任命，不等同于业务配置管理员，因此它是保留特殊岗位而非自动标准角色。`purchase_manager` 没有对应标准角色，也没有同等标准授权路径，构成可执行性风险。

岗位名称不一致：`business_admin` 真实岗位为“配置审批执行人”，配置页显示为“业务配置管理员”。

重复执行组：`contract_user` / `operation_user` -> `smart_construction_core.group_sc_cap_contract_user`。

审批资格只是“能进入该审批步骤候选人集合”。最终是否能够打开并办理单据，仍由目标模型 ACL、记录规则、当前公司和工作台 `authorize_review_origin` 共同裁决。本报告不把岗位资格等同于任意单据审批权。

## 6. 配置管理员实际能力

| 能力 | 状态 | 当前行为 |
|---|---|---|
| 查看全部可配置审批业务 | SUPPORTED | 审批规则 selection 提供 50 个业务模型，规则页按业务模型读取当前公司或共享规则。 |
| 启用、关闭审批 | SUPPORTED | approval_required/mode 归一化后保存，并同步 Tier Definition。 |
| 增加审批步骤 | SUPPORTED | steps_set 对缺少 id 的步骤创建新 sc.approval.step，并重写 sequence。 |
| 删除审批步骤 | PARTIAL | 低代码 steps_set 对缺失步骤执行 active=false，不物理 unlink；原生表单可删除 one2many 行。 |
| 调整审批顺序 | SUPPORTED | steps_set 按提交数组重写 sequence，Tier Definition 使用负向优先级同步。 |
| 设置审批岗位 | SUPPORTED | 步骤仅允许 17 个已声明 scope_key，并映射到对应 res.groups。 |
| 设置金额条件 | SUPPORTED | 按模型声明的金额字段生成 Tier domain；未声明金额字段时拒绝金额条件。 |
| 查看岗位对应人员 | SUPPORTED | 原生审批岗位人员菜单只读展示 17 岗位、人数及授权用户；人员仍由系统角色授权生成。 |
| 识别无有效人员的岗位 | PARTIAL | 岗位人员列表显示 user_count=0，但审批规则保存只校验岗位存在，不阻止选择没有有效用户的岗位。 |
| 设置不同企业审批规则 | SUPPORTED | 配置写当前公司规则；运行时本地公司规则优先于共享规则。 |
| 保存后同步运行规则 | PARTIAL | 保存后会调用 sync_tier_definitions，但该同步原地修改 Tier Definition，可能影响已存在的审批实例。 |
| 配置管理员不因维护审批配置获得业务审批权 | SUPPORTED | business_config_admin 标准角色的 approval_scopes 为空；配置处理器使用 sudo 代理维护规则，不自动授予审批组。 |

配置管理员能够维护规则、步骤、顺序、岗位、金额条件和公司覆盖规则，也能通过只读“审批岗位人员”页面看到每个岗位的实际人员。当前缺口不是完全看不到空岗位，而是保存规则时不阻止选择没有有效人员的岗位，也不在运行时对空候选人给出明确配置错误。

## 7. 审批执行闭环

审批回调来源对账：49 个 Tier 模型映射到 98 个源码声明的 Server Action，缺失映射 XMLID 0 个、未归属 Tier 回调 0 个。没有独立 Server Action 的 Tier 模型为 `sc.business.role.change`；其中模型自身覆写了 `validate_tier/_validate_tier`，采用模型回调路径。

Tier Definition 严格对账：35 条步骤全部通过真实 `tier_definition_id` 反查；逐项比较 `tier_definition_id`、`name`、`model`、`company_id`、`active`、`sequence`、`approve_sequence`、`review_type`、`reviewer_group_xmlid`、`definition_type`、`definition_domain`、`server_action_xmlid` 与 `rejected_server_action_xmlid`，字段差异 0、缺少链接 0、重复链接 0、异常启用定义 0。

本次回读写入按随机数据库名隔离的 attempt 目录；期望数据库 `sc_init_std_d9b5915e12c7`，回读数据库 `sc_init_std_d9b5915e12c7`，身份匹配 `True`。源码摘要只在数据库身份匹配且一次性数据库删除回读成功后绑定。

| 节点 | 当前实现与结论 | 状态 |
|---|---|---|
| 业务单据提交 | unified 50-model subset uses the common policy entry | `STATIC_ONLY` |
| 统一审批策略判定 | company rule wins over shared; absent/disabled rule returns false | `STATIC_ONLY` |
| 直接推进 | no approval instance is generated | `STATIC_ONLY` |
| 生成审批实例 | zero matching definitions raises a configuration error | `STATIC_ONLY` |
| 确定有效审批人 | global group membership; no project-owner or company filter at assignment | `GAP` |
| 进入工作台待办 | workbench filters through record ACL/rule and business scope | `STATIC_ONLY` |
| 打开业务单据 | unauthorized reviewer receives no valid open authority | `STATIC_ONLY` |
| 审批处理 | validate/reject requires current can_review; reject can persist a reason | `STATIC_ONLY` |
| 前端审批办理契约 | action availability combines business state, preconditions and current authorization; role hints are informational and never grant authority | `STATIC_ONLY` |
| 审批结果回写 | payment has dedicated decision/complete methods; other models consume validated reviews through callbacks or _assert_submission_approved | `STATIC_ONLY` |
| 下一审批步骤 | sequential order is enforced; duplicate reviewers or same person are not de-duplicated | `GAP` |
| 驳回后重新提交 | a live review cannot be silently restarted | `STATIC_ONLY` |
| 继续专业业务办理 | implemented per model; two enterprise business approvals still bypass the unified policy | `GAP` |
| 专业控制与会计过账（审批闭环之外） | these methods execute professional controls and accounting facts without a tier.review; they are not classified as default business approval | `STATIC_ONLY` |

工作台待办并不是直接相信 `reviewer_group_id`：`CurrentWorkItemService` 和 `authorize_review_origin` 还会检查当前记录读取 ACL、记录规则、当前公司、业务范围和 `can_review`。但是审批实例的候选人集合本身仍是组级候选，不存在项目负责人动态绑定、空岗位阻断或审批中配置快照。

## 8. A01-A16 运行行为

| 编号 | 场景 | 实际行为 | 结论 |
|---|---|---|---|
| A01 | 没有审批规则 | get_active_policy returns empty; _start_submission_review returns false; handling gate can inline the submit transition | `STATIC_ONLY` |
| A02 | 规则关闭 | inactive policy is excluded; approval_required=false or mode=none makes is_approval_required false | `STATIC_ONLY` |
| A03 | 规则启用但没有步骤 | request_validation creates no tier.review; _start_submission_review raises UserError explicitly | `STATIC_ONLY` |
| A04 | 步骤存在但没有审批人 | tier.review is created from reviewer_group_id.users; no runtime check rejects an empty active user set | `GAP` |
| A05 | 存在多个审批人 | all users in reviewer_group_id are reviewer_ids; one reviewer decision completes the tier review | `STATIC_ONLY` |
| A06 | 连续步骤为同一人员 | sync creates one sequential Tier Definition per step without reviewer de-duplication | `GAP` |
| A07 | 申请人与审批人为同一人 | no submitter-versus-reviewer exclusion is present in policy approval helper or OCA reviewer selection | `GAP` |
| A08 | 当前项目负责人审批 | project_manager scope maps to the capability group; OCA selects all group users and does not query project.user_id | `GAP` |
| A09 | 其他项目负责人 | other users in the same capability group receive reviewer_ids; workbench/record-rule access may filter some records but assignment is not project-local | `GAP` |
| A10 | 跨公司人员 | Tier Definition/request are company-scoped; reviewer group membership is global; final access is checked by record ACL/rules and workbench company gate | `STATIC_ONLY` |
| A11 | 审批中修改审批规则 | sync_tier_definitions updates the existing tier.definition referenced by tier.review; reviewer_group_id is related to that mutable definition | `GAP` |
| A12 | 审批中撤销人员角色 | reviewer_ids is computed from reviewer_group_id.users and decision methods require current can_review membership | `STATIC_ONLY` |
| A13 | 驳回后重新提交 | live pending/waiting review blocks resubmission; rejected or validated instances are reset and rebuilt from current policy | `STATIC_ONLY` |
| A14 | 审批完成后执行业务 | business methods call _assert_submission_approved or consume the validated review before terminal transitions | `STATIC_ONLY` |
| A15 | 重复提交及重复审批 | live review refuses duplicate start; validated instance returns None on a repeated approval helper call; terminal business idempotency remains model-owned | `NOT_VERIFIED` |
| A16 | 金额条件未匹配 | Tier Definitions use declared amount domains; zero matched definitions causes _start_submission_review to raise instead of silently approving | `STATIC_ONLY` |

A01-A16 以源码追踪为主要依据，未在本批创建 16 组通用 ORM 行为矩阵。凡无法由当前静态路径和无业务写入的安装回读确定的终态幂等性，均保留为 `NOT_VERIFIED`，而不是写成通过。

## 9. 问题登记

| 编号 | 优先级 | 问题 | 影响业务 |
|---|---|---|---|
| G-001 | P1 | 采购审批岗位无标准企业角色承接 | purchase.order |
| G-002 | P1 | 合同模板连续步骤共享同一执行组 | construction.contract,sc.general.contract |
| G-003 | P1 | 项目负责人审批资格未绑定当前项目负责人 | project_manager approval steps |
| G-004 | P1 | 有效审批组为空时仍可生成无法办理的审批实例 | all enabled approval policies |
| G-005 | P1 | 审批规则同步会原地修改进行中审批所用的 Tier Definition | all pending tier.review records after configuration change |
| G-006 | P2 | XML 与 Python 双重初始化删除 7 个源 XMLID 步骤、生成 27 个无 XMLID 步骤并留下 7 条停用孤儿定义 | 7 template-backed approval policies |
| G-007 | P2 | 两项企业业务审批未接入统一审批规则 | sc.contract.change,sc.site.variation |
| G-008 | P2 | 连续步骤未去重同一审批人 | multi-step policies |
| G-009 | P2 | 未禁止申请人审批本人单据 | all unified policies |
| G-010 | P2 | 审批人组本身不按公司过滤 | multi-company organizations |
| G-011 | P2 | 业务配置审批岗位的配置页显示名称与岗位真实名称不一致 | business_admin approval position |
| G-012 | P2 | 升级时嵌套 XML function 会再次覆盖一般合同审批规则名称 | sc.general.contract approval policy |

本轮 R1 补强的是审计证据提取：生命周期分列、成本/会计覆盖和 Tier Definition 全字段对账。这些问题属于审计口径修正，不回写为产品缺陷；产品缺口仍以上表为准，本批不改审批策略或角色。

## 10. 覆盖边界与下一步

源码扫描覆盖 16 个自研模块、1391 个生产 Python/XML/CSV 文件；未依赖 15 条初始化策略反推业务范围。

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
- 未修改任何产品源码、初始化数据、18 角色、审批岗位、权限、前端或 Practice。
- 默认审批链是否应启用、精简或改为可选模板，属于下一阶段产品裁定；本报告只给出事实、风险和决策入口。
- 所有审计结果应在 `INIT-DATA-04C-02` 中逐项裁定，未裁定的模型不得由执行器自行设定默认审批。

## 11. 交付物

- `approval_business_inventory.csv`
- `approval_initialization_inventory.csv`
- `approval_role_scope_matrix.csv`
- `approval_runtime_behavior.csv`
- `approval_configuration_surface.csv`
- `approval_execution_closure.csv`
- `approval_gap_register.csv`
- `approval_authority_matrix.json`
- `approval_runtime_evidence.json`
