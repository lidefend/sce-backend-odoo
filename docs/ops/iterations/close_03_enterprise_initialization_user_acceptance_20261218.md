# CLOSE-03 空企业初始化用户验收

基线：`87b4b3ccae0cc6270fc6ae7446652b9007d9cf4c`

本批次从正式平台开通路径开始，以客户管理员身份通过自定义前端执行企业初始化；不使用后台补写业务数据。
产品声明的标准数据必须在租户安装后可以直接使用，可选岗位/材料模板、Demo 和验收夹具不能替代正式安装事实。

当前状态：**批次验收完成（本地用户验收）**。正式平台开通、客户公司先于行业初始化、标准数据直接落客户公司、
企业专属配置、项目经理首次立项及 12 个初始化领域回读均已通过。未提交、未推送、未合并、未部署；
主线集成和正式发布资格分别由后续流程判断。

## 一、已完成的产品整改

### 1. 正式租户开通与建库反馈

平台建库向导不再在平台 Web 进程中同步安装全部产品模块，也不使用第二套任务模型。

- 复用现有 `sc.ops.job` 作为建库台账，增加 `namespace_id`、`progress`、`current_stage`、`status_message` 和 `heartbeat_at`。
- 向导同步初始化数据库后立即进入正式的运营任务表单；产品模块由独立 Odoo 工作进程安装。
- 每分钟 cron 作为后台进程启动失败或中断时的恢复入口；PostgreSQL advisory lock 保证同一任务只有一个执行者。
- 每安装一个模块提交一次进度；失败任务保留错误并允许从尚未完成的模块继续安装。
- 租户表单展示最近建库任务、状态、进度、阶段和说明；运营任务表单提供“刷新进度”“重试安装”“查看租户”。
- 所有入口返回现有正式 Action，不再返回临时 action ID，消除 `entry.runtime.menu_0_action_0` 和由此产生的 HTTP 409。

### 2. 企业初始化办理链

- 企业初始化入口进入正式的 `/admin/enterprise-initialization` 页面，不再跳到不可编辑的普通公司表单。
- 未授权目标读取返回 403，不再出现 500。
- 后端授权问题动作和维护动作携带正式 Scene/Action 入口身份，前端直接消费后端裁决。
- 默认表单关系搜索不再错误拒绝自身；产品默认角色的首次分配可从已完成安装的 ACL 事实形成不可变版本。

## 二、用户视角验收证据

### 1. 正式平台开通

在隔离平台 `http://127.0.0.1:18092/t/platform` 完成真实租户开通：

- 租户：`CLOSE-03 最终反馈验收`
- 入口别名：`close03fb`
- 租户库：`sc_close03_feedback_20261218`
- 建库任务：`sc.ops.job` ID `2`

实际页面过程：

1. 提交租户登记后返回正式租户表单，无冲突和 409。
2. 提交建库后约 15 秒返回运营任务表单，页面显示 `排队中 / 10 / 数据库已初始化`。
3. 刷新进度后显示 `执行中 / 21 / 安装产品模块 / 正在安装标准产品模块 2/10`。
4. 后台工作进程继续完成十个产品模块，任务达到 `已完成 / 100 / 完成`。
5. 租户页同时显示建库状态“已完成”、进度 `100` 和完成说明。
6. 刷新进度及查看租户均使用正式 Action 路由，无 409。
7. 失败反例显示明确错误及“重试安装”，重试后任务可恢复。

原始证据：

- `.runtime/close-03/platform-feedback-final-flow.json`
- `.runtime/close-03/platform-job-refresh-progress.json`
- `.runtime/close-03/platform-feedback-final-readback.json`
- `.runtime/close-03/platform-job-official-action-refresh.json`
- `.runtime/close-03/platform-provision-retry.json`

### 2. 平台建库时的直接安装事实（历史问题发现）

平台新建数据库完成模块安装后的回读结果如下。此时数据库主公司仍是技术载体
`is_platform_bootstrap_company=True`，这组事实不能直接作为客户业务公司已经可用的证明。
该生命周期问题已经通过“先安装 `smart_core`、建立客户公司、再安装行业模块”关闭，以下数据保留为问题发现证据：

| 安装事实 | 结果 |
|---|---:|
| 初始管理员产品分组 | `smart_construction_core.group_sc_cap_business_config_admin` |
| 标准业务角色 | 19 |
| 业务字典 | 34 |
| 成本科目 | 29 |
| 材料分类 | 13 |
| 计量单位 | 28 |
| 审批策略 | 15，必需/启用数量为 0 |
| 已发布产品场景 | 49 |
| 日记账 | 8 |
| 项目/付款业务记录 | 0 |
| 验收夹具 | 未安装 |
| Demo 模块 | 不存在 |

客户公司必须通过已签名的客户 bootstrap/tent payload 边界创建并登记 customer 数据空间。
该步骤会创建独立业务公司并导入标准业务角色，但不会把技术载体公司上的公司级科目和日记账
迁移到新客户公司。因此，标准角色、字典、成本科目、分类、单位、审批策略和场景已经落地，
“客户公司可直接使用的会计科目与日记账”尚未落实。

32 个岗位和 23 条材料数据仍是明确的选导入模板，不登记为强制标准安装数据。

## 三、历史租户绑定与问题复现

### 1. 复用现有客户前端运行时

平台控制入口 `/t/platform` 按设计只承载平台控制库，不承载客户业务库。本次没有新增工作树、
Compose 项目或第二套运行时，而是：

1. 暂停现有 `sc-local-clean` 的 Odoo/Nginx；
2. 备份原 `sc_clean` 数据库与 filestore，并验证归档可读；
3. 从正式平台租户库 `sc_close03_feedback_20261218` 导出数据库与 filestore；
4. 恢复到现有 `sc-local-clean` 的 `sc_clean`，通过现有 `local.clean.entry_identity.ensure`
   绑定 `clean` 命名空间；
5. 重建当前工作树前端并启动现有运行时。

备份、导出与恢复证据位于：

- `.runtime/close-03/official-tenant-binding-20261219/`

恢复后数据库与前端工作树均为当前源码；运行容器元数据中的 `SC_SOURCE_REVISION` 仍是旧值
`742d15ba...`，这是复用既有容器时的展示标签限制，不作为当前候选发布身份的证明。

### 2. P0/P1 定点修正

- 平台建库 worker 新增租户环境身份绑定：模块安装后按平台登记写入
  `sc.environment.role` 和 `sc.tenant.bound_tenant_key`；已有不同绑定直接拒绝。这样后续客户
  bootstrap/运行时投影不再因未绑定 tenant key 失败。
- 人员维护集合允许当前已授权的业务配置管理员维护自己的员工档案，同时继续排除其他特权用户。
  修复前正式开通管理员虽是唯一员工，却被自己的 Action 域过滤，员工档案显示 0 条。

### 3. 客户空间 bootstrap

为当前租户 `close03_feedback_20261218` 生成并验签专属 bootstrap 清单后，通过仓库现有签名
bootstrap 程序执行，结果：

- 客户公司：`CLOSE-03 验收企业`
- customer 数据空间登记：1 条，active
- 新产品默认角色：19 个
- 管理员：`admin`，绑定客户公司及业务配置管理员能力
- 项目、任务、合同、结算、付款五类受保护业务模型：执行前后均为 0

证据：

- `.runtime/close-03/customer-bootstrap-20261219/manifest.json`
- `.runtime/close-03/customer-bootstrap-20261219/signature`
- `.runtime/close-03/customer-bootstrap-20261219/apply-receipt.json`

### 4. 客户管理员与项目经理真实办理

| 用户操作 | 结果 |
|---|---|
| 管理员打开 `D-02` 并创建“系统管理”部门 | HTTP 200，D-02 就绪 |
| 管理员创建“项目工程师”岗位 | HTTP 200，D-03 就绪 |
| 管理员创建 `pm_close03` 用户并补齐员工部门/岗位 | HTTP 200，D-04 就绪 |
| 管理员为 `pm_close03` 分配“项目经理”角色并生效 | HTTP 200，D-05 就绪 |
| 管理员创建工程资料大类/细类字典 | HTTP 200，D-07 就绪 |
| 项目经理登录并保存“CLOSE-03 首次立项项目” | HTTP 200，项目 ID 1，经理为本人，状态草稿 |

主要原始证据：

- `.runtime/close-03/department-initialization-official-tenant.json`
- `.runtime/close-03/employee-organization-official-tenant.json`
- `.runtime/close-03/project-manager-onboarding-customer-company.json`
- `.runtime/close-03/role-assignment-activation-customer-company.json`
- `.runtime/close-03/dictionary-initialization-customer-company.json`
- `.runtime/close-03/project-manager-first-initiation-customer-company.json`
- `.runtime/close-03/initialization-inventory.json`

旧生命周期租户的问题面板状态（用于复现历史缺口，已在最终生命周期验收中全部关闭）：

| 已就绪 | 尚未配置 |
|---|---|
| D-01、D-02、D-03、D-04、D-05、D-06、D-07、D-08、D-12 | D-09 材料档案、D-10 会计科目/日记账、D-11 项目成员数据范围 |

## 四、前期定向验证（保留）

- `make ci.local.iteration`：11/11 个受影响目标通过；唯一产品 ORM 为
  `VERIFIED`，字段范围 `mapping_status=ready`。
  - 增量回执：`.runtime/frontend-dev-validation/executions/20261219T003356Z-3950612-506760818/receipt.json`
  - ORM 回执：`.runtime/test-baseline/1797640444758389637/receipt.json`
- `TestRuntimeUserManagement`：37 项通过，包含管理员自维护正例和其他特权用户拒绝反例：
  - `.runtime/test-baseline/1797639229547654052/receipt.json`
- 平台建库即时返回、进度推进与失败重试 3 项 ORM 回归通过：
  - `.runtime/test-baseline/1797639679239351784/receipt.json`
- 字段范围生产器 24 项测试通过；新增及修改的 11 个任务/租户字段全部进入精准对账。
- 装配器缓存输入重新固定为 `ui-contract-v2-demand-driven-snapshot-v289`，装配器守卫通过。

## 五、新生命周期租户最终验收

在隔离平台 `http://127.0.0.1:18092/t/platform` 通过正式入口创建并完成新租户：

- 租户：`CLOSE-03 生命周期验收`
- 租户 key：`close03_lifecycle_20261219`
- 入口别名：`close03life`
- 租户库：`sc_close03_lifecycle_20261219`
- 客户公司：`CLOSE-03 生命周期企业`
- 建库任务：`sc.ops.job` ID `3`

新安装链路先安装 `smart_core`，再将主公司转为客户公司，随后安装行业模块。建库完成和签名
bootstrap 后，数据库始终只有客户公司 ID 1：

| 安装事实 | 结果 |
|---|---:|
| 客户公司 | 1 个，非技术载体公司 |
| 标准角色 | 19 |
| 会计科目 | 47 |
| 日记账 | 8 |
| 材料分类 | 13 |
| 计量单位 | 28 |
| 仓库 / 内部库位 | 1 / 1 |
| 项目、合同、付款申请 | 0 / 0 / 0 |
| 客户数据空间 | active，purpose=customer |

生命周期原始证据：

- `.runtime/close-03/lifecycle-platform-create.json`
- `.runtime/close-03/lifecycle-platform-database-create.json`
- `.runtime/close-03/lifecycle-bootstrap-20261219/apply-receipt.json`
- `.runtime/close-03/lifecycle-frontend-binding-20261219/`

## 六、真实用户初始化办理结果

本轮只通过自定义前端执行企业专属办理，没有用后台补写业务数据：

| 领域 | 用户办理 | 最终结果 |
|---|---|---|
| D-01 | 客户公司名称、币种、付款条件、成本来源随安装生效 | ready |
| D-02 | 公司组织部门已存在 | ready |
| D-03 | 管理员创建“项目工程师”岗位 | ready |
| D-04 | 管理员创建 `pm_close03`、`material_close03` 并补齐部门/岗位 | ready |
| D-05 | 管理员为项目经理、物资经办分配角色并授权生效，返回正式 Action | ready |
| D-06 | 15 条审批策略默认关闭，按原流程办理 | ready |
| D-07 | 管理员创建工程资料大类、细类字典 | ready |
| D-08 | 29 项标准成本科目随安装生效 | ready |
| D-09 | 物资经办从首页“材料档案”入口创建“螺纹钢 HRB400 Φ12” | ready |
| D-10 | 47 项科目、8 个日记账、7 项税配置随客户公司安装生效 | ready |
| D-11 | 项目经理完成首次立项；管理员在数据权限中维护项目成员范围 | ready |
| D-12 | 已发布、启用、授权及可交付场景均成立 | ready |

本轮关闭的实际产品缺口：

1. 客户公司先于行业初始化建立，公司级标准数据直接落在客户公司。
2. D-09/D-10 说明准确告知具备物资、会计资格的用户办理。
3. `ScSelect` 下拉打开不再依赖搜索事件才发出 `popup-visible-change`；D-11 内联项目关系
   可以加载可选项目。
4. 角色授权生效返回正式 `action_business_role_change` Action，不再落到临时路由。
5. 材料档案菜单纳入产品发布源和既有“材料需求、采购申请与询比价”场景；物资经办可从
   首页和菜单直接进入，不再需要直接输入路由。
6. D-11 说明与实际权限归属一致：项目成员数据范围由业务配置管理员在现有数据权限入口维护。

用户办理与回读证据：

- `.runtime/close-03/lifecycle-create-users-flow.json`
- `.runtime/close-03/lifecycle-assign-employee-org-flow.json`
- `.runtime/close-03/lifecycle-dictionary-flow.json`
- `.runtime/close-03/lifecycle-role-assignments-flow.json`
- `.runtime/close-03/lifecycle-material-user-d09-flow.json`
- `.runtime/close-03/lifecycle-project-manager-first-project-flow.json`
- `.runtime/close-03/lifecycle-admin-d11-member-scope-flow.json`
- `.runtime/close-03/lifecycle-initialization-inventory.json`

最终配置管理员前端回读为 12/12 个领域 `ready`、0 个问题。

## 七、最终验证与结论

- `make ci.local.iteration`：53 个受影响目标通过，唯一产品事实 ORM 为 `VERIFIED`。
  - 增量回执：`.runtime/frontend-dev-validation/executions/20261219T030637Z-1138846-735813224/receipt.json`
  - ORM 回执：`.runtime/test-baseline/1797650106085672528/receipt.json`
- `TestEnterpriseInitializationJourney.test_enterprise_initialization_configuration_journey`：
  1 项定向 ORM 通过，覆盖 D-11 业务配置管理员动作及说明。
  - 回执：`.runtime/test-baseline/1797648772795969082/receipt.json`
- 产品菜单组织、场景投影、发布清单及机制选测测试通过；生成 JSON 不再污染安装事实范围。

本批次剩余阻断为 0。后续不再扩展初始化机制；只有实际业务办理出现可复现的自有逻辑、权限或
契约缺口时，才按具体问题补充验证。

当前源码仍在工作树中，未提交、未推送、未合并、未部署。
