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

## 验证结果

| 检查 | 结果 |
| --- | --- |
| `make verify.product.fact_closure.orm` | 通过，1 个唯一产品事实用例 |
| `make verify.role_capability_group_authority.unit` | 通过，13 个用例 |
| `make verify.role_surface.landing.contract.unit` | 通过，35 个用例 |
| `make verify.init_data.role_authority_matrix.audit` | 通过 |
| `make ci.local.iteration` | 通过 |

产品事实闭环在最终产品事实集合上实测：

- 项目成员可读基本资料并创建项目任务。
- 项目成员读取 30 个金额字段全部拒绝。
- 项目成员的 Contract V2 项目表单省略全部受限金额字段。
- 直接授予成本利润能力仅开放该类别，撤销后恢复拒绝。
- 项目经理读取授权项目金额成功。
- 配置管理员继续配置项目成员且金额读取拒绝。
- `business_full` 保持完整项目金额能力。

原始日志位于：

```text
.runtime/init-data-04b-04a/product-fact-closure.log
```

本批未执行历史迁移、Practice 修改、部署或用户验收。
