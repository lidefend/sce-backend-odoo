# INIT-DATA-04B-04A 项目经营信息授权分层

## 批次目标

将项目基础信息、履约信息、经营金额、资金金额和成本利润分别授权，避免普通项目成员
因项目基础读取而自动获得全部项目经营金额。

## 责任层

- Formal Product Layer：P1 construction-industry project role authority
- Module：`smart_construction_core`
- Standard facts：项目信息类别、默认角色能力组合和字段读取权限
- Tenant facts：真实项目成员、公司范围、经营模式范围和额外业务角色
- Underlying native mechanisms：`res.groups`、字段 `groups`、记录规则和原生模型 ACL

## 产品裁定

| 信息类别 | 内容 |
| --- | --- |
| 项目基本信息 | 名称、编码、组织、人员、状态 |
| 项目履约信息 | 任务、进度、质量、安全、资料 |
| 项目经营信息 | 合同、计量、结算、收付款 |
| 项目成本利润 | 预算、实际成本、毛利、资金余额、清单计价 |

默认授权以角色职责为准。项目成员只获得项目基本信息和履约办理；项目经理及独立授权
的财务、成本职责按需获得经营、资金和成本利润类别。所有访问继续受公司和项目数据范围约束。

## 开工验证责任

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| exact base/head identity | required | `dd1d251ba2eaa948bca4306a333710000edf2b75` | main after PR #1266 |
| owning module baseline coverage | reusable or targeted | product fact closure and affected registered targets | P1 role and field behavior |
| existing affected test families | required | role authority, role capability, role surface and product fact targets | changed groups and contract projection |
| focused changed tests | required | product fact closure | project member/manager/admin cases |
| contract/schema/consumer | required | role surface and Contract V2 assertions | restricted fields must be omitted |
| frontend lint/type/build | excluded | not applicable | no frontend source change |
| runtime/browser journey | excluded | not applicable | native backend contract and field authorization only |
| remote required gates | required | exact-head PR CI | publication and merge |

## 明确不做

- 不新增 18 个标准业务角色。
- 不改变原生权限引擎、审批机制或项目记录规则语义。
- 不修改前端运行时。
- 不执行历史迁移。
- 不修改 Practice，不部署。

## 实现结果

- `group_sc_cap_project_read` 不再隐含项目金额能力。
- 新增项目经营信息、项目资金金额、项目成本利润三个独立能力组。
- 原 `group_sc_cap_project_financial_read` 保留为受控汇总组，并隐含上述三类能力。
- 30 个 `project.project` Monetary 字段分别归入单一业务类别。
- `project_member` 仅保留项目基础及任务履约组合；产品能力声明同步移除合同、成本、物资、
  结算和通用数据读取。
- `pm`、`owner`、`executive`、`finance`、`accounting` 和 `business_full` 保留完整项目金额能力。
- `operation_user` 获得经营信息能力但不获得资金和成本利润；`cost` 获得经营和成本利润，
  不获得资金；`group_sc_role_finance_user` 仅获得资金能力。
- 新增能力组保持 `sc_assignable_user_permission=0`，不能由普通用户配置入口直接分配。

全部受影响的角色组与字段权限均由维护中的 XML 产品事实生成，JSON 产品策略与
`scripts/verify/baselines/` 内容绑定文件已同步刷新。

### R1 授权与范围收口

- 普通项目成员不再通过项目基础组或项目工作区组获得 BOQ 版本、导入批次、分摊、结算、
  工资、资金往来、融资费用、标书、经营指标、外经证和劳务分包报表的访问权限。
- BOQ 行仅保留参与项目的工程量读取；单价、合价、差异、计价基数与费率统一由项目成本
  利润能力控制。BOQ 行、版本、导入批次和分摊均按项目关系与公司范围收敛。
- 项目任务、WBS 和执行范围上的关联金额字段纳入同一项目金额能力组；工程签证预计价款
  要求项目经营信息能力。
- 项目成员通过真实 `sc.project.member.assignment` 关系获得项目读取，项目负责人由另一
  个实际具备项目经理角色的用户担任，不再把测试成员写成项目负责人规避成员范围规则。
- 项目经理、薪资、资金、结算、经营指标、外经证和班组借扣款的原生入口按专业能力收口；
  项目成员的契约表面不再宣告合同中心和班组借扣款上下文入口。
- 合同汇总计算在内部使用受控来源环境，只有已获相应字段权限的用户能取得结果；
  项目成员不会因读取项目表单而获得合同明细访问。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| `make verify.product.fact_closure.orm` | 最终候选通过，1 个唯一产品事实用例 |
| `make verify.role_capability_group_authority.unit` | 通过，13 个用例 |
| `make verify.role_surface.landing.contract.unit` | 通过，35 个用例 |
| `make verify.init_data.role_authority_matrix.audit` | 通过 |
| `make verify.docs.links` | 通过，5 个用例 |
| `make ci.local.iteration` | 未重复执行；其唯一受影响产品目标就是已完成的唯一产品事实闭环 |

产品事实闭环在最终产品事实集合上实测：

- 配置管理员通过正式成员关系添加项目成员；成员与项目负责人是不同用户。
- 项目成员可读参与项目基本资料和 BOQ 工程量，并创建项目任务。
- 项目成员读取 30 个项目金额字段、未参与项目的 BOQ 和工作包金额字段全部拒绝。
- BOQ 计价字段、结算、工资、资金往来、融资费用、标书及经营报表均拒绝。
- 项目成员的 Contract V2 表单保留基础字段并省略受限金额字段。
- 通过产品角色增加成本能力后预算及清单计价可读，资金金额继续拒绝；撤销后恢复边界。
- 项目经理读取授权项目金额成功。
- 配置管理员继续配置项目成员且金额读取拒绝。
- `business_full` 保持完整项目金额能力。

原始日志位于：

```text
.runtime/test-baseline/1797243239359905452/odoo.log
```

隔离测试回执：

```text
.runtime/test-baseline/1797243239359905452/receipt.json
```

`role_surface_exposure_declaration` 静态守卫在本批父提交上即因
`menu_sc_organization_department` 仍绑定已移除的 `group_sc_cap_data_read` 而失败，
本批复跑只出现同一条错误；该项属于既有配置菜单基线，不纳入本项目角色字段闭环，
也未借本批改动放宽或重写其声明。

本批未执行历史迁移、Practice 修改、部署或用户验收。

## 主线收口

PR #1267 精确 HEAD `ee53e4a44e33ab7300a1ec181eb9aa0a5a45a3bb` 的
`public_guard`、`professional_quality_gate`、`frontend_release_gate` 和
`merge_policy_gate` 全部成功，已通过受保护流程 squash 合并为 main：

```text
3baa88da53680a3ea7f671e103272996804d2e9b
```

合并后已回读 PR 为 `MERGED`，daily main worktree 与该提交一致且 clean。
04B-04A 批次、goal 与 run 已标记完成。本次合并不触发部署，也不构成用户验收。
