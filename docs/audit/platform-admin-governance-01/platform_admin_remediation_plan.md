# 平台管理员治理整改计划

状态：PR #1200 已合入主线。所有者于 2026-12-11 确认目标身份、授权域和首批能力范围，见 [ADR-007](../../adr/ADR-007-path-namespace-tenant-identity.md)。REM-01 已在本地实现身份判定，待集成。
前置审计：`platform_admin_governance_audit.md`

## 原则

1. 系统维护权与租户业务数据权正交。
2. 平台系统管理员完整维护系统，但不自动获得租户业务数据。
3. 租户系统维护通过受控执行器完成，不赋予交互式租户超级管理员身份。
4. Odoo 原生能力优先，不以第二条权限引擎重写 Odoo。
5. 高风险操作有预检、确认、执行回读和审计。
6. 业务数据访问必须独立授权，不能被系统维护权推导。
7. 本计划确认前不增加 `base.group_system`，不开放完整 Odoo 设置树。

## 整改任务

### REM-01：冻结四类管理身份

- 问题：`ID-01`、`ID-02`。
- 当前源码：`addons/smart_core/security/platform_admin.py`、
  `addons/smart_core/core/platform_duty_contract.py`。
- 当前行为：平台系统维护与平台运营共用平台控制身份；`base.group_system` 只提供
  原生组成员判断，受控技术恢复角色没有独立授权载体。
- 目标行为：平台系统管理员、平台运营管理员、租户配置管理员、技术恢复管理员分别声明、
  分别授权。Odoo 原生系统管理员组与受控技术恢复管理员必须是两个事实：前者只证明原生
  组身份，后者必须具备操作范围、有效期、逐次独立审批、事由、审计和默认无业务数据边界。
- 最小范围：P0 身份谓词、职责声明和测试；不改现有用户。
- 依赖：目标身份矩阵已确认。实施见 [REM-01 批次记录](../../ops/iterations/platform_admin_governance_rem_01_20261211.md)。
- 验收：四种身份的正例、重叠例和交叉拒绝例；不通过组名隐式推导业务权限。
- 数据库变化：否。
- 现有租户影响：新增授权模型后再决定迁移，本项仅设计。

### REM-02：建立平台系统维护授权模型

- 问题：`ID-02`、`BD-02`。
- 当前源码：`PLATFORM_DUTIES`、平台最小导航、原生系统菜单。
- 当前行为：平台系统管理没有独立、完整的能力声明。
- 目标行为：区分平台系统、租户系统、业务数据三个授权域；平台系统能力完整登记，
  但不通过 `base.group_system` 简化授权。
- 最小范围：P0 系统维护 entitlement 和 capability descriptor。
- 依赖：REM-01。
- 验收：平台系统管理员可发现并执行系统能力；无业务 grant 时无法读取业务记录。
- 数据库变化：需要明确的新模型/迁移决策。
- 现有租户影响：默认只影响平台控制库，需单独确认。

### REM-03：拆分平台系统管理员与平台运营管理员

- 问题：`ID-01`、报告第 5.1 节。
- 当前源码：同一 `PLATFORM_DUTIES` 混合两类职责。
- 当前行为：同一平台组获得租户、订阅、发布、维护和模块管理职责。
- 目标行为：运营职责与系统维护职责分别投影；同一自然人可兼任，但授权不合并。
- 最小范围：职责目录、启动身份投影和导航分组。
- 依赖：REM-01、REM-02。
- 验收：只持运营权不能进入技术维护；只持系统权不能管理商业订阅或发布审批。
- 数据库变化：可能无，取决于身份载体。
- 现有租户影响：平台控制面可见性变化，需发布门禁。

### REM-04：建设租户系统维护受控执行器

- 问题：`BD-02`、`PE-07`、`PE-08`。
- 当前源码：
  - `platform_tenant_management.py:264` 的建库/安装执行器；
  - `tenant_payload_operator_policy.py` 的受限服务身份。
- 当前行为：只有建库和载荷导入存在受控执行的完整边界；通用租户升级、配置和技术维护缺失。
- 目标行为：执行器只开放声明操作，不提供通用 ORM；返回结构化读回。
- 最小范围：P0 命令执行接口和 P4 执行适配。
- 依赖：REM-02。
- 验收：升级、配置、备份、巡检各自有允许与拒绝用例；不能执行任意模型查询。
- 数据库变化：可能需要 job/audit 载体，单独决策。
- 现有租户影响：无执行前不应写租户库。

### REM-05：定义系统维护风险分级

- 问题：`BD-01`、`MAINTENANCE_ACCESS` 统一审批。
- 当前源码：`database_governance.py:137`。
- 当前行为：backup/restore/upgrade/inspect/migrate 共用同一独立审批模式。
- 目标行为：低成本只读、普通系统变更、高风险数据/架构操作分级；审批只用于风险要求。
- 最小范围：声明和验证器。
- 依赖：风险分类与最低审批要求依赖 REM-02，可先冻结。各级执行路径验收依赖 REM-04 和 REM-12。
- 验收：只读巡检、普通配置、恢复迁移分别走正确路径；不得降低高风险门禁。
- 数据库变化：否或仅声明载体。
- 现有租户影响：不自动重写历史授权。

### REM-06：平台管理员/支持人员的业务数据授权独立域

- 问题：`BD-03`、`PE-02`、`PE-03`、`PE-09`。
- 当前源码：`has_customer_business_data_scope()` 当前恒假。
- 当前行为：只完成默认拒绝，没有显式 grant。
- 目标行为：为平台管理员或支持人员访问租户业务数据建立独立授权，授权租户、模型、
  记录范围、读写、期限、事由和审计。该 grant 不适用于租户配置管理员使用本租户自有数据。
- 最小范围：P0 业务数据 grant 模型和验证器。
- 依赖：REM-01、REM-02。
- 验收：平台管理员无 grant 时拒绝；有 grant 时只放行声明的数据和操作；维护权不能替代。
  租户配置管理员继续按租户本地 ACL/Rule 使用本租户业务数据。
- 数据库变化：是，需要单独迁移方案。
- 现有租户影响：必须单独确认；不得默认授予。

### REM-07：系统维护间接绕过护栏

- 问题：`PE-F01`。
- 当前源码：`scripts/verify/system_group_business_acl_guard.py`。
- 当前行为：只检查 `base.group_system` 对 `model_sc_*` 的直接 ACL。
- 目标行为：覆盖组继承、Record Rule、Server Action、Automation、Report、sudo、后台任务
  和内部 API 的间接业务数据触达。
- 最小范围：静态/离线验证器和隔离运行探针设计。
- 依赖：REM-02、REM-06。
- 验收：每条攻击路径有正反例；无法静态证明的标记 NOT_VERIFIED。
- 数据库变化：否。
- 现有租户影响：无。

### REM-08：确认租户配置管理员不跨租户

- 问题：`ID-06`、`ID-07`。
- 当前源码：
  - `sc_role_entry_groups.xml`；
  - `sc_capability_groups.xml`；
  - `sc_record_rules.xml`。
- 当前行为：业务配置组可访问本租户自有业务数据；`group_sc_super_admin` 仍是技术组与
  全部业务 manager 组的组合。
- 目标行为：保留租户配置管理员对本租户业务数据的使用能力；只验证其不会进入平台控制库
  或其他租户。技术恢复身份仍默认无业务数据。
- 最小范围：跨租户边界和技术恢复角色组合审计。
- 依赖：REM-01、REM-06。
- 验收：配置管理员只能作用于所属租户并可使用该租户业务数据；技术恢复默认无业务记录。
- 数据库变化：可能涉及组/规则迁移，必须单独确认和 dry-run。
- 现有租户影响：高，需逐租户审查。

### REM-09：Odoo 原生系统管理能力接入

- 问题：`NC-01`、`NC-02`、`NC-03`、`NC-04`、`NC-05`。
- 当前源码：
  - 平台最小导航；
  - `PLATFORM_DUTIES`；
  - ActionView 与 Action renderer registry。
- 当前行为：系统设置树未发布；Report、Client Action、设置和顶层 Server Action 消费不完整。
- 目标行为：按能力族登记发现、授权、投影、消费和执行；不把菜单存在当作交付。
- 最小范围：P0 capability descriptor + frontend generic renderer/native delegate。
- 依赖：REM-02、REM-04。
- 验收：每个能力具有六态证据：发现、声明、授权、接入、执行、验证。
- 数据库变化：可能只增加能力声明，不复制原生模型事实。
- 现有租户影响：发布前无。

### REM-10：精确 head 运行态安全验证

- 问题：当前所有关键运行态结论为 NOT_VERIFIED。
- 当前源码：仓库静态与旧 Registry 快照。
- 当前行为：没有精确 head 的平台/租户运行身份绑定。
- 目标行为：在隔离环境中以真实平台管理员、纯平台组用户、安全管理员、技术恢复用户和
  业务用户执行允许/拒绝矩阵。
- 最小范围：P4 隔离测试入口，不使用真实客户数据。
- 依赖：REM-01 至 REM-09 的对应实现。
- 验收：身份、菜单、Action、ACL、Rule、Handler、执行器和业务数据拒绝全部绑定同一身份。
- 数据库变化：仅隔离测试库。
- 现有租户影响：无。

### REM-11：收口运维任务职责与专用写入边界

- 问题：`BD-06`、报告 `F-D03`。
- 责任模块：`smart_core`。
- 当前源码：
  - `addons/smart_core/views/platform_company_access_views.xml:470`；
  - `addons/smart_core/security/ir.model.access.csv:13`；
  - `addons/smart_core/handlers/api_data_write.py:70`；
  - `addons/smart_core/security/platform_company_access.py:100`。
- 当前行为：`sc.ops.job` 页面和状态 API 只读，但平台管理员 ACL 为 `1,1,1,1`，
  通用 `api.data.write` 又能通过该 ACL 修改全部字段；专用生命周期方法与通用写入口没有
  权责分离。
- 目标行为：
  - 交互式平台管理员只读取任务与结果；
  - 通用 `api.data.create/write/unlink` 拒绝修改 `sc.ops.job`；
  - 创建、完成、失败和取消只通过专用运维执行器或受控生命周期方法；
  - `status`、`started_at`、`finished_at`、`result_json`、`error_message`、`trace_id`
    为系统拥有字段；`job_type`、`payload_json` 只能由受控执行器写入；
  - 执行器和状态机校验来源身份、允许的 `job_type`、允许的状态迁移、幂等和审计。
- 最小范围：`sc.ops.job` ACL、模型字段/状态护栏、Handler 拒绝规则和生命周期测试。
- 依赖：REM-02、REM-04。
- 验收：
  - 正向：专用执行器可从 `running` 进入 `done` 或 `failed`，并返回回读；
  - 反向：平台管理员通用 create/write/unlink、删除、跳转状态和篡改终态均被拒绝；
  - 页面只读、ACL、通用 Handler 和专用执行器的授权结论一致。
- 数据库变化：可能需要审计载体，不做数据迁移前单独确认。
- 现有租户影响：默认不涉及租户业务数据；若共享执行器需逐环境审查。

### REM-12：按 principal 拆分维护访问职责

- 问题：`BD-07`、报告 `F-D01`。
- 责任模块：`smart_core`。
- 当前源码：
  - `addons/smart_core/core/platform_duty_contract.py:66`；
  - `addons/smart_core/controllers/platform_maintenance_access_controller.py:135`；
  - `addons/smart_core/views/platform_company_access_views.xml:331`。
- 当前行为：`platform.maintenance_access` 同时投影 `read` 与 `approve`，但批准/撤销按钮
  和 API 决策入口只允许独立安全管理员；职责声明没有按 principal 绑定。
- 目标行为：
  - 平台控制管理员：申请、读取；
  - 安全管理员：读取、独立批准、驳回、撤销和到期；
  - 任何身份不得批准自己申请的维护访问；
  - 职责投影、导航、按钮可见性、API 授权和模型状态机使用同一 principal/capability
    判定；
  - 审批能力不再作为普通平台控制职责的隐含子能力。
- 最小范围：职责 capability 目录、身份谓词、控制器二次校验和视图按钮投影。
- 依赖：REM-01、REM-02 及 REM-05 已冻结的风险分类与最低审批要求。
- 验收：
  - 平台管理员可申请/读取但不能批准/撤销；
  - 安全管理员可审批但不能自批；
  - 无权限身份既看不到审批动作，也不能调用决策 API；
  - 职责 capability、按钮和 API 的正反向授权结果逐项一致。
- 数据库变化：否。
- 现有租户影响：无；仅影响平台控制库维护访问办理面。

## 建议顺序

1. REM-01、REM-02：先冻结身份和双轴授权，明确原生系统组与受控恢复角色的差异。
2. REM-03、REM-05、REM-12：拆分系统与运营职责。先冻结风险分类与最低审批要求，再按 principal 拆分维护审批。
3. REM-04、REM-06、REM-07、REM-11：建立受控执行器、业务 grant、绕过护栏和运维任务专用写入边界。结合执行器和审批结果完成 REM-05 各级路径验收。
4. REM-08：确认租户配置管理员不跨租户，并拆分技术恢复的全业务组合。
5. REM-09：完善系统管理控制台和原生动作消费。
6. REM-10：最后执行精确 head 运行验证。

## 停止条件

- 四类身份未确认，不修改 Group/ACL。
- 业务 grant 未定义，不把任何系统维护权限扩大为业务访问。
- 间接越权护栏未设计，不开放 Server Action、Automation、Record Rule 等管理入口。
- 精确运行身份未绑定，不宣称任何运行时 PASS。
