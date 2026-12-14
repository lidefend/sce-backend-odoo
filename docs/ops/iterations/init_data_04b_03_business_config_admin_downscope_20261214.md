# INIT-DATA-04B-03 业务配置管理员最小权限整改

## 批次目标

将默认业务配置管理员从“全功能业务身份”收口为“企业配置负责人”，复用
Odoo 原生组、ACL、记录规则和审批岗位，不建立第二套授权机制。

## 责任层

- Formal Product Layer：P1 construction-industry enterprise configuration and role authority
- Module：`smart_construction_core`
- Standard facts：默认业务配置管理员的角色声明、能力闭包、配置入口和审批默认资格
- Tenant facts：企业真实人员、补充业务角色、项目范围、审批人员和企业配置
- Underlying native mechanisms：`res.groups`、ACL、record rules、原生 action/menu、tier validation

## 整改前事实基线

依据 `docs/audit/init_data_04b/role_authority_matrix.json`：

| 指标 | 整改前 |
| --- | ---: |
| 权限组闭包 | 68 |
| 业务能力 | 41 |
| 模型权限 | 264 |
| 静态候选中心 | 11 |
| 静态候选场景 | 142 |
| 审批岗位 | 16 |
| 全业务继承路径 | 2 |

原始基线复制保存在
`.runtime/init-data-04b-03/pre-change-role-authority-matrix.json`，摘要
`15bdd882204162cc8adde04eb53514bb3346c4e97547d5b1f93bfa32391c508c`。

## 产品裁定

1. 业务配置管理员默认负责企业基础信息、部门、岗位、员工、用户、企业业务角色、
   项目成员范围、审批规则、基础字典、场景与呈现配置。
2. 项目立项、合同、采购、材料、物资、设备、劳务、成本、结算、财务、会计、税务、
   经营报表和真实经营审批不默认授予。
3. 项目成员范围配置保留选择项目所需的最小项目只读事实，不授予项目立项或办理权。
4. 审批规则可配置，但配置管理员不因配置身份自动成为经营审批人。
5. 企业可为同一人员独立分配经营业务角色；该角色能力正常生效，撤销后恢复配置边界。
6. `business_full`、平台管理员和体验身份的定义保留，不进入企业普通默认授权面。

## 验证责任

| 层 | 入口 | 责任 |
| --- | --- | --- |
| Local L1 | `make verify.init_data.role_authority_matrix.audit` | 静态授权事实前后对账 |
| Local L1 | `make verify.role_capability_group_authority.unit` | 角色组合与原生能力组边界 |
| Local L1 | `make verify.role_surface.landing.contract.unit` | 产品角色及落地契约 |
| Local L1 | `make verify.product.menu.release_manifest_v2.guard` | XML 产品事实到生成制品一致性 |
| Local product closure | `make verify.product.fact_closure.orm` | 安装数据库事实与最终契约逐项对账 |
| Remote | exact-head required PR CI | 当前目标基线的远端集成门禁 |
| Scheduled release | excluded | 本批不部署、不发布 |

Odoo 原生组继承、`has_group`、ACL、Record Rule、原生组分配/撤销及浏览器权限矩阵不作为本轮
产品验证对象。

## 明确不做

- 不新增 18 个标准业务角色。
- 不重构权限模型、ACL 引擎或审批引擎。
- 不改变其他业务角色的既有职责。
- 不修改前端运行时。
- 不执行历史迁移。
- 不修改 Practice，不部署。

## 当前状态

B03 run 已完成角色降权、配置访问、审批默认资格和授权矩阵整改。用户账号与员工档案进一步
按实际模型关系收口为同一 `res.users` 模型上的两个独立 Action/View：

- `action_sc_runtime_user_management` 只维护登录账号与联系方式。
- `action_sc_employee_management` 维护员工关联、部门、岗位、在职状态和档案附件。
- 用户账号导入模板不再包含员工字段，不会隐式创建 `hr.employee`。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| `make verify.product.fact_closure.orm` | 通过，1 个唯一产品事实用例 |
| `make verify.init_data.role_authority_matrix.audit` | 通过 |
| `make verify.role_capability_group_authority.unit` | 通过，13 个用例 |
| `make verify.role_surface.landing.contract.unit` | 通过，35 个用例 |
| `make verify.product.menu.release_manifest_v2.guard` | 通过，23 个用例；143 个唯一入口 |
| `make verify.identity_resolver.landing.unit` | 通过，2 个用例 |
| `make verify.docs.links` | 通过，5 个用例 |
| `make verify.agent.ledger.unit` | 通过，18 个用例 |
| `make ci.local.iteration` | 通过 |
| `make ci.delivery.freeze.prepare` | 通过，生成证据已刷新并校验 |

产品事实闭环过程中曾发现账号模板与员工字段耦合、Scene 准入清单遗漏，以及测试读取员工
计算域时未使用目标公司上下文。前三项分别修正为账号/员工双配置面、重生成准入清单和按
`hr.employee` 目标公司精确回读；最终闭环通过。

## R1 评审整改

- 配置管理员不再继承 `hr.group_hr_user`；员工建档通过行业 ACL 精确授予
  `hr.employee` 与 `resource.resource` 的读、写、创建，不授予删除。
- 项目经营金额字段改由 `group_sc_cap_project_financial_read` 控制；配置管理员只读取
  项目身份、名称、编码、公司和生命周期状态，经营金额读取在安装数据库回读中被拒绝。
- 项目成员配置的关注者同步改为限定对象的服务端副作用，不再要求配置管理员取得项目写权限。
- 员工档案面关闭直接新建，账号面仍负责建立登录账号；员工档案及组织关系批量导入登记为
  `EMPLOYEE-IMPORT-01`。
- 授权矩阵纳入 `smart_core` 仓库内 ACL，并按实际闭包回读为 8 个组、71 个模型权限；
  全业务继承路径为 0，未授权经营模型权限为 0。
- 用户导入测试联系方式改为非个人信息占位值，避免历史扫描误报。

精确 HEAD 远端 PR CI 尚待完成。
