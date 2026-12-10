# PLATFORM-ADMIN-GOVERNANCE-01

## 平台管理员职责与系统维护权限全量只读审计

状态：源码级审计完成并处理首轮独立评审 R1-R4，精确运行时待绑定
基线：`origin/main@12b5938c0c58e5a4dab18d9618ea18bf4fed1111`
分支：`audit/platform-admin-governance-01`
审计性质：只读，不修改产品源码、数据库、Group、ACL、Record Rule、运行环境或部署

## 1. 执行摘要

本次审计得到的核心结论不是“平台管理员需要更多业务权限”，而是：

> 平台控制身份已经与租户业务数据身份分离，但平台系统维护能力尚未形成独立的授权平面，平台系统管理员与平台运营管理员也没有分开。

当前实现同时存在三类事实：

1. 平台控制管理员需要 `group + platform-control instance + platform-admin audience` 三项同时成立。
2. 平台控制组不继承 `base.group_system`，平台身份不会自动变成 Odoo 超级管理员。
3. 当前 `PLATFORM_DUTIES` 只有 10 项，不能代表 Odoo 原生系统管理能力全集。

因此当前系统中的“平台管理员”更准确的名称是“平台控制管理员”，其职责同时混合了：

- 平台运营；
- 租户生命周期；
- 少量系统运维；
- 发布与能力治理。

它既不是一个完整的平台系统管理员，也不是目标模型中的独立平台运营管理员。

## 2. 审计边界与方法

### 2.1 审计范围

- 平台、租户配置、安全审批、技术恢复四类身份及其相关组合。
- `res.groups`、ACL、Record Rule、Handler 自定义授权、`sudo()`、`SUPERUSER_ID`、跨库 Registry。
- Odoo 原生设置、应用、用户、组、技术元数据、自动化和报表能力。
- 当前 10 项平台职责及前端消费状态。
- 维护访问与租户业务数据授权的交叉关系。
- Server Action、Record Rule、模块安装、报表、后台任务等间接越权路径。

### 2.2 本轮未执行

- 未连接当前 head 的平台控制库或租户数据库。
- 未安装或升级模块。
- 未创建、修改或撤销用户、Group、ACL、Record Rule。
- 未创建产品 PR，未部署。
- 未读取任何真实客户业务记录。

### 2.3 证据类型

- 当前源码静态审计。
- 仓库内已提交的 Odoo Registry 只读快照。
- 历史运行记录仅作为背景，不作为当前 head 的运行通过证据。

Registry 快照产生于旧源码 `cb769bd0e7004ab8cff9b3d533ce02987d923f35`，不是当前
`12b5938c0` 的精确运行观测。因此所有依赖当前数据库的授权、菜单、Action、按钮和实际
业务访问结论，未执行的项目统一为 `NOT_VERIFIED`。

## 3. P0-1：管理身份与授权关系

机器可读结果：
[platform_admin_identity_matrix.json](platform_admin_identity_matrix.json)

### 3.1 当前真实身份

| 当前身份 | 判据 | 与目标模型的差异 | 状态 |
| --- | --- | --- | --- |
| 平台控制管理员 | `group_smart_core_admin + 平台控制库 + platform-admin audience` | 同时承担系统维护与平台运营，未拆分 | FAIL |
| 租户配置管理员 | `group_smart_core_admin + 非平台控制库` | 可访问本租户自有业务数据；只需保证不跨租户 | PASS source |
| 安全管理员 | `group_smart_core_security_admin` | 独立存在，可作为维护审批人 | PASS |
| Odoo 原生系统管理员 | `base.group_system` | 原生组身份存在且独立于平台组；这一事实不等于受控技术恢复职责已实现 | PASS source，仅限组成员事实 |
| 受控技术恢复管理员 | 无独立授权载体 | 缺少限定操作范围、有效期、逐次独立审批、完整事由审计和默认无业务数据保证 | FAIL |
| 平台系统管理员 | 无独立载体 | 当前被平台控制职责吸收 | FAIL |
| 平台运营管理员 | 无独立载体 | 当前被同一平台职责目录吸收 | FAIL |
| 平台支持身份 | 仅 `support.diagnostics=planned` | 无独立 P0 身份、权限和执行契约 | FAIL |

### 3.2 Group 关系

`smart_core.group_smart_core_admin` 当前只隐含：

- `smart_core.group_smart_core_user`
- `smart_core.group_smart_core_business_config_admin`

它不隐含：

- `base.group_system`
- `base.group_erp_manager`
- 行业项目、合同、付款等业务组

反过来，`base.group_system` 也不会自动获得 `group_smart_core_admin`。

证据：

- `addons/smart_core/security/smart_core_security.xml:25`
- `addons/smart_core/security/platform_admin.py:21`
- `addons/smart_core/tests/test_platform_admin_boundary.py:229`
- `scripts/verify/platform_company_access_manifest_guard.py:539`

内置 `admin` 同时持有平台组和底层系统权限，是显式分配，不是组继承：

- `addons/smart_core/hooks.py:7`
- `addons/smart_core/security/smart_core_security.xml:44`

平台运行凭据也绑定内置 `admin`：

- `config/ops/daily_runtime_database_duties.v1.json`
- `scripts/ops/daily_runtime_platform_admin_credential.py`

这说明当前还没有一个独立命名的“平台系统管理员”账号载体。内置 `admin` 同时承担平台身份
与 Odoo 技术恢复身份，因此不能用户当前实际权限来证明“纯平台组”的系统维护能力。

### 3.3 ACL 事实

静态统计：

| 组 | `smart_core` ACL 行 | `smart_construction_core` ACL 行 | 结论 |
| --- | ---: | ---: | --- |
| `smart_core.group_smart_core_admin` | 42 | 2 | 平台、配置和旧工作流载体；未发现核心业务模型直接授权 |
| `smart_core.group_smart_core_security_admin` | 5 | 0 | 平台数据库注册、操作审计和维护访问只读 |
| `base.group_system` | 3 | 2 | 组授权来源确认、未解析扩展审计、审计日志和注册限流等技术模型 |

平台组对 `sc.ops.job`、订阅、授权、发布、维护授权等平台模型有直接 ACL，但没有发现对
项目、合同、付款等 P1 核心业务模型的直接 ACL。

### 3.4 高风险身份重叠

#### A. `group_sc_super_admin` 不能作为技术恢复管理员

首先必须区分两个事实：

1. `base.group_system` 是 Odoo 原生系统管理员组，`user_is_break_glass_technical_admin()`
   已能判断用户是否属于该组。
2. 目标“受控技术恢复管理员”要求操作范围、有效期、逐次独立审批、事由和审计，并默认
   无租户业务数据权限；当前源码没有独立载体实现这些约束。

该谓词实际只执行：

```text
base.group_system membership
```

因此它只能证明“Odoo 原生系统管理员身份存在”，不能证明“受控技术恢复管理员已实现”。

`smart_construction_core.group_sc_super_admin` 同时隐含：

- `base.group_system`
- 项目、合同、成本、物资、采购、财务、会计、结算 manager 能力
- 行业配置管理员和业务数据读能力

证据：`addons/smart_construction_core/security/sc_capability_groups.xml:564`

因此它是“全业务超级管理员”，不是“只做故障恢复、默认无业务数据”的技术恢复身份。

#### B. 租户业务配置组可访问本租户自有业务数据

`smart_construction_core.group_sc_cap_business_config_admin` 当前隐含：

- `base.group_allow_export`
- 业务全功能组
- 租户内部用户组
- `smart_core.group_smart_core_business_config_admin`

该组还关联合同、付款、物资、设备、结算等业务的 all-record Record Rule。

证据：

- `addons/smart_construction_core/security/sc_role_entry_groups.xml:11`
- `addons/smart_construction_core/security/sc_record_rules.xml`

按 2026-12-10 所有者澄清，租户配置管理员与租户业务数据不需要再隔离；这些数据本来就是
该租户自己的数据。因此导出和业务记录范围不是平台越权缺陷。剩余约束只有：

- 只能在本租户数据库内生效；
- 不得借此进入平台控制库；
- 不得访问其他租户；
- 平台管理员仍不能因为系统维护身份自动获得这些业务数据。

### 3.5 P0-1 结论

| 结论项 | 结果 |
| --- | --- |
| 平台控制身份三重判据 | PASS，源码成立 |
| 平台组是否隐含系统组 | PASS，不隐含 |
| 平台管理员是否拥有完整系统维护能力 | FAIL |
| 平台系统管理员与运营管理员是否分离 | FAIL |
| Odoo 原生系统管理员组是否存在 | PASS source，仅限组成员事实 |
| 受控技术恢复管理员是否已实现 | FAIL，缺少范围、期限、审批、事由审计和无业务数据保证 |
| 当前运行态用户/组/ACL 闭包 | NOT_VERIFIED |

## 4. P0-2：Odoo 原生管理能力发现

机器可读结果：
[platform_native_capability_inventory.json](platform_native_capability_inventory.json)

### 4.1 总体数量

基于已提交 Registry 快照：

| 事实 | 数量 |
| --- | ---: |
| 全部菜单行 | 720 |
| “设置”菜单子树 | 104 |
| 可执行“设置”菜单 | 81 |
| “设置”容器菜单 | 23 |
| “应用”菜单子树 | 9 |
| 可执行“应用”菜单 | 6 |
| `ir.actions.act_window` | 744 |
| `ir.actions.server` | 173 |
| `ir.actions.client` | 9 |
| `ir.actions.act_url` | 3 |
| `ir.actions.report` | 40 |
| `ir.actions.act_window_close` | 969 |

仓库源码静态 Action 清单另记录：

- 530 个唯一 Action XMLID；
- 其中 Window 427、Server 101、Client 2；
- Python 动态 Action 96 个。

### 4.2 七类能力发现

| 能力族 | 原生事实存在 | 当前平台职责声明 | 当前前端消费 | 结论 |
| --- | --- | --- | --- | --- |
| 身份与安全 | 是 | 零散入口，无完整系统身份 | 未验证 | FAIL |
| 应用与产品生命周期 | 是 | 仅模块管理一项 | 部分、依赖原生授权 | PARTIAL |
| 系统配置与技术元数据 | 是 | 基本未发布 | 未验证 | FAIL |
| 自动化与运行维护 | 是 | 仅运维任务只读 | 部分 | FAIL |
| 租户与基础设施 | 是 | 租户、数据库和维护入口 | 历史本地通过，当前 head 未验证 | PARTIAL |
| 观测、诊断与审计 | 是 | 能力浏览器、场景健康、任务和用量 | 部分 | PARTIAL |
| 业务数据访问 | 是 | 不属于系统管理目录 | 租户 ACL 决定 | 独立域 |

### 4.3 前端消费状态

| Action 族 | 当前状态 |
| --- | --- |
| Window Action | 通用链路存在，仍是主要成熟族 |
| Object Button | 通过 `execute_button` 执行并重验契约、ACL、规则 |
| Server Action 按钮 | 通过按钮执行路径支持 |
| 顶层 Server Action | 无通用菜单执行消费 |
| Client Action | 只明确支持 `display_notification` 等少量结果，无通用 tag renderer |
| Report Action | 后端装配存在；前端未发现 `report_name/report_type` 消费 |
| URL Action | 前端跳转已支持 |
| `act_window_close` | 未发现通用结果消费 |
| `res.config.settings` | 未发现平台路由或专项消费者，当前 ActionView 承接能力未验证 |

## 5. P0-3：现有平台管理链路

### 5.1 当前 10 项职责

`addons/smart_core/core/platform_duty_contract.py:28` 当前声明：

1. 平台首页
2. 新建租户
3. 租户登记
4. 维护访问
5. 申请维护
6. 运维任务
7. 发布运营
8. 平台能力浏览器
9. 模块管理
10. 订阅实例

该目录实际是“产品入口/运营职责目录”，不是完整系统能力目录。

### 5.2 职责与执行一致性

| 职责 | Action/Route 声明 | 实际授权/执行 | 状态 |
| --- | --- | --- | --- |
| 平台首页 | `/` | 平台 duty 投影 | PASS source |
| 新建租户 | 原生 Wizard | platform manager 方法 + SUPERUSER 建库 | PASS source |
| 租户登记 | 原生 Window Action | 平台组 ACL，生命周期方法重验 | PASS source |
| 维护访问 | 原生 Window Action | 读取平台/安全管理员；批准按钮和 API 决策入口仅安全管理员 | FAIL declaration mismatch |
| 申请维护 | 原生 Wizard | 平台组 ACL + 方法重验 | PASS source |
| 运维任务 | 原生 Window Action + 只读状态 API | 视图/API 读取为只读，但模型 ACL 仍为 `1111`，通用 `api.data.write` 可写全部字段 | FAIL semantic mismatch |
| 发布运营 | 专业 SPA | 专用 Handler 重验平台控制身份 | PASS source |
| 能力浏览器 | 专业 SPA | 平台或租户配置身份，仅当前数据库 | PASS source |
| 模块管理 | `base.open_module_tree` | 原生模块动作需要底层技术权限 | NOT_VERIFIED |
| 订阅实例 | 原生 Window Action | 平台组 ACL + 通用 Handler 平台控制 opt-in | PASS source |

### 5.3 已确认的职责声明不一致

#### F-D01：维护访问声明了审批能力，但普通平台管理员没有批准权

`platform.maintenance_access` 声明 `platform.maintenance_access.approve`。

实际批准按钮只对：

- `smart_core.group_smart_core_security_admin`

开放。请求者也不能自批。

`platform.maintenance_access` 的职责投影同时包含 `read` 与 `approve`，但非决策 API 只允许
平台控制管理员或安全管理员读取，决策 API 只允许安全管理员。职责投影没有按 principal
拆分审批能力，造成“看见职责 capability”和“实际可批准”的语义偏差。

目标不是从维护访问职责中简单删除审批，而是拆成 principal-bound 能力：

- 平台控制管理员：申请、读取；
- 安全管理员：读取、独立批准、驳回、撤销和到期；
- 任何身份不得批准自己申请的维护访问；
- 职责投影、按钮可见性和 API 二次授权必须使用同一 identity/capability 判定。

证据：

- `addons/smart_core/core/platform_duty_contract.py:66`
- `addons/smart_core/views/platform_company_access_views.xml:325`
- `addons/smart_core/controllers/platform_maintenance_access_controller.py:135`
- `addons/smart_core/models/platform_database_registry.py:587`

#### F-D02：模块管理职责不能由纯平台组证明

平台组不包含 `base.group_system`，而原生“应用”根入口由 `base.group_system` 控制。

历史本地验收证明允许的内置管理员可以执行模块动作，但没有证明：

```text
只有 smart_core.group_smart_core_admin
没有 base.group_system / base.group_erp_manager
```

的身份可以完成同一条原生模块操作。

#### F-D03：只读运维任务不是底层只读

运维任务视图已经 `create=0/edit=0/delete=0`，但模型 ACL 对平台管理员仍是：

```text
read=1 write=1 create=1 unlink=1
```

同时：

- `api.data.write` 对平台控制管理员开放；
- `sc.ops.job` 没有模型级字段白名单或状态机写保护；
- 只读状态 API `GET /api/ops/job/status` 在通过平台环境校验后使用 `sudo()` 读取；
- 内部 `start_platform_ops_job()` / `finish_platform_ops_job()` 是专用生命周期写入入口。

因此当前事实不是“运维任务整体只读”，而是：

```text
页面读取：只读
状态 API：只读
通用 Handler：可创建、修改、删除全部声明字段
专用生命周期：系统内部创建和完成
```

目标模型应明确：

- 交互式平台管理员通过运维任务页面读取状态；
- 通用 `api.data.create/write/unlink` 不得修改 `sc.ops.job`；
- 创建、启动、完成、失败和取消只能通过专用运维执行器或生命周期方法；
- `status`、`started_at`、`finished_at`、`result_json`、`error_message`、`trace_id`
  为系统拥有的状态/证据字段；`job_type` 和 `payload_json` 也只能由受控执行器写入；
- 生命周期方法校验来源身份、允许的 `job_type`、状态迁移和幂等/审计；
- 正例证明专用执行器可完成 running → done/failed；反例证明显式拒绝通用写、
  删除、跳转状态和篡改终态记录。

## 6. P0-4：平台、租户系统、业务数据三平面

机器可读结果：
[platform_tenant_security_boundary_matrix.json](platform_tenant_security_boundary_matrix.json)

### 6.1 当前可确认的边界

| 边界 | 当前实现 | 状态 |
| --- | --- | --- |
| 平台控制库与租户数据库分离 | 独立 Registry 和 namespace target 校验 | PASS source |
| 平台 token 与租户 token 隔离 | token `db/namespace/audience` 匹配 | PASS source |
| 平台管理员关系不等于业务记录 ACL | 平台组无核心业务模型 ACL | PASS source |
| 跨库 ORM 业务访问 | 未发现通用跨租户 ORM 入口 | PASS source，运行态 NOT_VERIFIED |
| 租户建库/模块安装 | 受控方法 + SUPERUSER 目标库操作 | PASS source |
| maintenance_access 授予业务数据 | 明确恒假 | PASS source |
| 平台管理员/支持人员的独立租户业务数据 grant | 未实现 | FAIL |
| 租户配置管理员使用本租户业务数据 | 由租户本地 ACL/Rule 承载，不需要额外隔离 | PASS source |

### 6.2 受控系统执行器的现状

现有两个受控执行器雏形：

1. 租户建库：校验平台管理员后，在目标 Registry 使用 `SUPERUSER_ID` 安装声明模块和设置
   租户管理员组，随后转移数据库所有权。
2. 历史载荷导入：独立 `group_smart_core_tenant_payload_importer` 服务身份，禁止平台、
   系统、安全和数据操作员组，并要求审批、对象摘要、操作集合和有效期。

这两个执行器都没有形成通用的“租户系统维护”通道。

### 6.3 `maintenance_access` 定位

当前准确语义：

- 是跨数据库系统维护的操作授权台账；
- 有独立审批、期限、撤销和审计；
- 不是业务数据 grant；
- 不代表所有系统维护操作都需要它；
- 当前除载荷导入外，没有找到 `backup/restore/upgrade/inspect/migrate` 的统一执行消费者。

因此后续不能把 `maintenance_access` 直接改造成“业务数据授权”，也不能把所有低风险系统
维护都强制走同一审批链。

## 7. P0-5：间接权限绕过专项

机器可读结果：
[platform_privilege_escalation_audit.json](platform_privilege_escalation_audit.json)

### 7.1 当前源码下未发现明确直通路径

以下控制成立：

- namespace 必须绑定当前实例；
- token 数据库、namespace 和 audience 必须匹配；
- 平台管理员组不隐含系统组；
- maintenance access 不贡献业务公司范围；
- 载荷导入服务身份禁止持有平台、安全和技术管理员组；
- 通用数据接口在租户库中不会因同名平台组自动取得平台控制身份。

因此，本轮没有发现：

```text
平台管理员仅凭平台身份 -> 直接读取租户业务记录
```

的明确源码通路。

### 7.2 仍未闭合的系统维护间接路径

以下路径没有通用机制保证：

1. 修改 Group/ACL/Record Rule 后重新定义数据可见范围；
2. 创建 Server Action 执行任意 ORM；
3. 创建自动化动作读写业务记录；
4. 修改报表模板导出业务数据；
5. 安装或升级模块改变模型、规则和权限；
6. 后台任务或内部 API 使用 `sudo()` 读取业务记录；
7. 通过附件、Chatter、审批正文或导出间接读取业务内容。

现有 `system_group_business_acl_guard.py` 只检查 `base.group_system` 对 `model_sc_*`
的**直接 ACL**，不检查：

- 其他组的间接继承；
- `project.*`、`payment.*` 等非 `model_sc_*` 模型；
- Record Rule；
- Server Action / Automation；
- 报表；
- 后台任务和内部调用。

### 7.3 结论

| 问题 | 结论 |
| --- | --- |
| 当前是否存在已证明的跨租户业务数据直通漏洞 | NOT_VERIFIED |
| 当前源码是否发现明确通用直通入口 | 否 |
| 当前是否已有防间接绕过的完整机制 | FAIL |
| maintenance access 是否已成为业务数据授权 | 否，PASS source |

## 8. P0-6：目标四身份对照

| 身份 | 目标平台系统 | 目标租户系统 | 目标业务数据 | 当前实现 |
| --- | --- | --- | --- | --- |
| 平台系统管理员 | 完整维护 | 受控维护 | 默认拒绝 | 未独立，系统维护桥缺失 |
| 平台运营管理员 | 运营职责 | 运营职责 | 默认拒绝 | 与平台系统管理员合并 |
| 租户配置管理员 | 无 | 本租户配置 | 可使用本租户业务数据 | 组存在；导出和业务规则属于租户自有数据使用 |
| 技术恢复管理员 | 按授权范围 | 按授权范围 | 默认拒绝 | 未实现；`base.group_system` 只证明原生组存在，`group_sc_super_admin` 不能混用 |

## 9. 最终审计结论

### 9.1 三个重点问题

| 问题 | 结论 |
| --- | --- |
| 平台管理员是否真的具备完整系统维护能力 | FAIL：当前只有有限平台职责；纯平台组无完整原生管理面 |
| 平台管理员是否能绕过授权访问租户业务数据 | NOT_VERIFIED：源码未发现明确通用直通，但间接技术路径缺少完整护栏 |
| 当前职责目录是否限制原生能力交付 | FAIL：10 项目录是产品运营面，不是 Odoo 系统能力全集 |

### 9.2 分项状态

| 分项 | 状态 |
| --- | --- |
| 身份和 ACL 源码审计 | PASS |
| 原生管理工作台完整交付 | FAIL |
| 平台系统管理员与运营管理员分离 | FAIL |
| Odoo 原生系统管理员组存在 | PASS source，仅限组成员事实 |
| 受控技术恢复身份及默认无业务数据 | FAIL，尚未实现 |
| 运维任务职责与通用写授权一致 | FAIL，页面只读与模型 `1111`、通用写入口冲突 |
| 维护访问审批按 principal 声明 | FAIL，职责同时声明 read/approve，但审批只属于安全管理员 |
| maintenance access 不作为业务数据 grant | PASS，源码与测试证据成立 |
| 业务数据显式授权模型 | FAIL，尚未实现 |
| 跨租户直接路径源码审计 | PASS，未发现明确通用直通 |
| 间接权限绕过完整保证 | NOT_VERIFIED |
| 当前 head 的运行态身份、菜单、ACL、Action 和业务拒绝矩阵 | NOT_VERIFIED |
| 当前 head 的部署和用户验收 | NOT_APPLICABLE，本轮不部署 |

## 10. 决策门

本轮审计结束后暂停开发。架构负责人需要先确认：

1. 四个目标管理身份及其边界。
2. 系统维护权与业务数据权完全正交。
3. 平台控制面和租户系统维护面的执行方式。
4. Odoo 原生能力按族接管的范围与优先级。
5. 业务数据 grant 是否作为独立 P0 机制建设。

确认后再修订 ADR-007，并另立整改任务。不得直接把
`base.group_system` 加给平台管理员，也不得把当前 `PLATFORM_DUTIES` 直接扩成新的超级管理员目录。
