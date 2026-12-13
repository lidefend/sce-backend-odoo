# INIT-DATA-04 企业组织、岗位与业务角色初始化盘点

## 批次目标

在不修改产品行为的前提下，盘点标准企业首次使用时获得的组织、岗位、业务角色、人员、项目成员范围和审批角色引用事实，提交逐项治理建议，等待产品裁定。

## 合并前置

MATERIAL-UOM-01 已通过 PR #1261 合并：

- Review source head：`e7b32c7c9299db148133d9ca529a885cf9517f0b`
- Main / squash commit：`2238cd78ffd03a4f135c500489bf8c35509e9992`
- Exact-head CI：13 success、4 skipped、0 failed
- Daily main worktree：fast-forwarded to `2238cd78ffd03a4f135c500489bf8c35509e9992`，clean

本批审计候选基于上述 main。

## 责任层

- Formal Product Layer：P1 construction industry organization and role initialization facts
- Module：`smart_construction_core`
- Standard data：产品可选岗位、默认业务角色和审批岗位定义
- Tenant data：企业部门、员工、用户、角色分配、项目成员范围和审批责任人
- Why here：行业默认岗位、业务角色和建筑施工职责属于 P1；原生 HR、用户、组和 ACL 机制继续由 Odoo P0 底座承担

## 盘点方法

本轮只使用已有源码、产品声明和已提交的初始化安装事实：

- `addons/smart_construction_core/data/formal_business_product_menu_policy_v1.json`
- `addons/smart_construction_core/data/product_default_roles.xml`
- `addons/smart_construction_core/models/support/business_role.py`
- `addons/smart_construction_core/models/support/organization_department.py`
- `addons/smart_construction_core/models/support/product_job.py`
- `addons/smart_construction_core/models/support/formal_user_management.py`
- `addons/smart_construction_core/core_extension_system_init_rows.py`
- `addons/smart_construction_core/data/approval_scope_seed.xml`
- `addons/smart_construction_core/data/approval_policy_seed.xml`
- `addons/smart_construction_core/security/sc_role_groups.xml`
- `docs/audit/init_data_01/installed_facts_standard.csv`
- `docs/audit/init_data_01/installed_facts_demo.csv`

未运行新的数据库安装、Demo 重建、Practice 写入或 Odoo 原生权限机制验证。

## 主要结论

1. 标准安装没有部门、岗位、员工和演示业务用户，符合“企业真实组织由企业自行建立”的原则。
2. 演示企业包含 13 条岗位，但缺少岗位编码、职责和任职要求，不能直接作为行业标准模板。
3. 产品默认角色目录有 12 个角色；安装/升级会为当时已存在的公司物化角色，普通后建公司未发现自动物化钩子。
4. `system_admin` 与 `experience` 混入企业业务角色目录；`business_full` 与 `business_config_admin` 都声明全部 41 项业务能力。
5. 22 个 SC 角色组中有 9 个未进入当前 12 个默认角色的身份根或能力闭包。
6. `sc.project.member.assignment` 是项目数据范围，不是岗位或业务角色，职责边界应保持。
7. 17 个审批岗位均能解析到现存权限组；经营审核和合同经办共享同一能力组，需要业务裁定。
8. 企业初始化中的部门与用户就绪状态当前为硬编码 `pending`，没有读取目标企业实际事实。

完整事实和治理建议见：

- `docs/audit/init_data_04/org_job_role_fact_inventory.md`
- `docs/audit/init_data_04/org_job_role_fact_inventory.csv`

## 待产品裁定

- 是否交付可选行业岗位参考模板，以及岗位目录范围。
- 平台管理员、体验用户是否从 P1 企业业务角色目录移出。
- 业务配置管理员是否保留全业务操作和审批能力。
- 9 个未进入默认角色目录的 SC 角色组如何处置。
- 经营审核人是否应继续与合同经办人共用执行组。
- 新企业角色物化由哪个受控开通入口负责。
- 项目负责人 `user_id` 与项目经理 `manager_id` 是否为不同职责。
- 企业初始化就绪状态的事实来源。

## 执行边界

- 不修改组织、岗位、业务角色、权限组、审批规则或初始化实现。
- 不预制虚构部门、人员、员工、用户、审批人或经营事实。
- 不把岗位、业务角色、权限组和项目数据范围合并为同一概念。
- 不重构权限体系和审批机制。
- 不执行历史迁移。
- 不部署，不宣称用户验收。

## 验证

本候选为文档与台账变更，验证责任如下：

| 层 | 入口 | 结果 |
| --- | --- | --- |
| Local targeted | `make verify.init_data.fact_inventory.static` | PASS，17 tests，5,336 facts |
| Local targeted | `make verify.agent.ledger.unit` | PASS，18 tests |
| Local targeted | `make verify.docs.links` | PASS，5 tests |
| Remote integration | exact-head four required PR checks | pending |
| Scheduled release | excluded | 本批不选择发布版本 |

静态初始化事实更新后的共享来源摘要为
`9598abb1af9cdb4ba9d7a1226108d3d6833b642cb71a30afa18817f5646b1fa3`。

产品事实闭环、标准库安装审计、Demo 库安装审计和浏览器矩阵均不因本批文档变化重新运行。

## 下一步

发布纯审计 PR，等待 D01-D08 产品裁定。裁定确认后再创建定点实现批次；本轮不直接进入实施。
