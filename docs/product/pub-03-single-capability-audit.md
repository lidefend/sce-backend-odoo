# PUB-03 单能力只读审计

基线为 `82e6df8f0dff8712ae5a40846dc0703c49ebf93c`。对照 #1398 的隔离发布快照和验收归档，在同一隔离库以只读事务重取原生组、身份解析、模型 ACL、发布入口和记录规则。[#1398 采购验收归档](https://github.com/lidefend/sce-backend-odoo/pull/1398)

共 44 项可选能力，34 项单独闭包解析为 `restricted`。2 项存在候选写权限但没有匹配的正式窗口。入口数是模型 ACL 与组门槛的静态交集，实际可达性还受场景启用、有效公司及记录规则约束。

压缩原始 JSON 随 PUB-03 PR 提供。每项包含完整组继承闭包、主身份、有效身份和匹配依据、菜单／Action／场景、逐模型 CRUD、适用规则及可用账号的只读查询记录。规则表达式保留公司、项目及经营方式条件；实际数据范围由企业分配版本和记录事实共同决定。

模型数依次为读、新增、修改、删除。CRUD 计数来自该能力新引入的组 ACL；身份的 restricted 判定本身不代表模型 ACL 结果。

| 业务能力 | 能力组（同一模块前缀省略） | 有效身份 | 正式窗口候选 | CRUD 模型数 | 实际办理与裁定 |
|---|---|---|---:|---|---|
| 查看项目及项目进度 | `group_sc_cap_project_read` | project_member | 3 | 3/0/0/0 | 办理待实证 |
| 创建、维护并推进项目 | `group_sc_cap_project_user` | project_member | 9 | 59/18/18/7 | 办理待实证 |
| 审批项目业务 | `group_sc_cap_project_manager` | pm, project_member | 20 | 81/42/42/35 | 有查询回执，办理待实证 |
| 查看合同及合同执行 | `group_sc_cap_contract_read` | restricted | 8 | 40/1/1/0 | 办理待实证 |
| 创建、修改并提交合同 | `group_sc_cap_contract_user` | restricted | 8 | 40/11/11/0 | 优先复核，办理待实证 |
| 审批合同业务 | `group_sc_cap_contract_manager` | restricted | 8 | 40/11/11/10 | 办理待实证 |
| 查看成本台账及分析 | `group_sc_cap_cost_read` | project_member | 9 | 48/1/1/0 | 办理待实证 |
| 维护预算、清单和成本业务 | `group_sc_cap_cost_user` | cost, project_member | 9 | 57/15/16/2 | 办理待实证 |
| 审批成本业务 | `group_sc_cap_cost_manager` | cost, project_member | 9 | 58/23/24/22 | 办理待实证 |
| 查看付款及资金业务 | `group_sc_cap_finance_read` | restricted | 19 | 79/1/10/0 | 办理待实证 |
| 办理付款及资金业务 | `group_sc_cap_finance_user` | finance_user | 25 | 85/24/33/4 | 办理待实证 |
| 审批付款及资金业务 | `group_sc_cap_finance_manager` | finance, finance_user | 26 | 86/28/37/27 | 办理待实证 |
| 查看会计账务 | `group_sc_cap_accounting_read` | restricted | 5 | 56/1/1/0 | 办理待实证 |
| 办理会计账务 | `group_sc_cap_accounting_user` | restricted | 6 | 71/31/34/20 | 优先复核，办理待实证 |
| 管理会计账务 | `group_sc_cap_accounting_manager` | restricted | 6 | 86/58/61/42 | 办理待实证 |
| 查看结算业务 | `group_sc_cap_settlement_read` | restricted | 4 | 27/1/1/0 | 办理待实证 |
| 办理结算业务 | `group_sc_cap_settlement_user` | restricted | 8 | 40/4/4/0 | 优先复核，办理待实证 |
| 审批结算业务 | `group_sc_cap_settlement_manager` | restricted | 8 | 40/4/4/3 | 办理待实证 |
| 查看物资业务 | `group_sc_cap_material_read` | restricted | 10 | 50/1/1/0 | 办理待实证 |
| 办理物资出入库及现场业务 | `group_sc_cap_material_user` | restricted | 11 | 88/55/55/9 | 优先复核，办理待实证 |
| 审批物资业务 | `group_sc_cap_material_manager` | restricted | 11 | 119/92/92/62 | 办理待实证 |
| 查看采购业务 | `group_sc_cap_purchase_read` | restricted | 2 | 29/1/1/0 | 办理待实证 |
| 办理采购业务 | `group_sc_cap_purchase_user` | purchase_user | 4 | 48/9/9/4 | 正常，#1398 已验证查询、保存与隔离 |
| 审批采购业务 | `group_sc_cap_purchase_manager` | purchase_user | 4 | 56/19/21/17 | 办理待实证 |
| 查看劳务业务 | `group_sc_cap_labor_read` | restricted | 3 | 33/1/1/0 | 办理待实证 |
| 办理劳务业务 | `group_sc_cap_labor_user` | restricted | 3 | 33/12/12/0 | 办理待实证 |
| 审批劳务业务 | `group_sc_cap_labor_manager` | restricted | 3 | 33/12/12/11 | 办理待实证 |
| 查看分包业务 | `group_sc_cap_subcontract_read` | restricted | 3 | 32/1/1/0 | 办理待实证 |
| 办理分包业务 | `group_sc_cap_subcontract_user` | restricted | 3 | 32/10/10/0 | 办理待实证 |
| 审批分包业务 | `group_sc_cap_subcontract_manager` | restricted | 3 | 32/10/10/9 | 办理待实证 |
| 查看机械设备业务 | `group_sc_cap_equipment_read` | restricted | 3 | 30/1/1/0 | 办理待实证 |
| 办理机械设备业务 | `group_sc_cap_equipment_user` | restricted | 3 | 30/9/9/0 | 办理待实证 |
| 审批机械设备业务 | `group_sc_cap_equipment_manager` | restricted | 3 | 30/9/9/8 | 办理待实证 |
| 查看质量问题 | `group_sc_cap_quality_read` | restricted | 6 | 29/1/1/0 | 办理待实证 |
| 登记、整改并复验质量问题 | `group_sc_cap_quality_user` | restricted | 6 | 29/8/8/0 | 办理待实证 |
| 审批质量业务 | `group_sc_cap_quality_manager` | restricted | 6 | 29/8/8/7 | 办理待实证 |
| 查看安全问题 | `group_sc_cap_safety_read` | restricted | 8 | 31/1/1/0 | 办理待实证 |
| 登记、整改并复验安全问题 | `group_sc_cap_safety_user` | restricted | 8 | 31/10/10/0 | 办理待实证 |
| 审批安全业务 | `group_sc_cap_safety_manager` | restricted | 8 | 31/10/10/9 | 办理待实证 |
| 查看企业业务数据 | `group_sc_cap_data_read` | restricted | 2 | 27/1/1/0 | 办理待实证 |
| 维护客户与供应商资料 | `group_sc_cap_contact_manager` | restricted | 2 | 38/13/13/8 | 办理待实证 |
| 办理行政文档、制度与薪酬 | `group_sc_cap_office_admin` | restricted | 0 | 24/3/3/0 | 优先复核，办理待实证 |
| 发起业务流程 | `group_sc_cap_business_initiator` | restricted | 14 | 37/27/27/0 | 办理待实证 |
| 管理层业务审批 | `group_sc_cap_executive_approver` | restricted | 0 | 2/0/1/0 | 优先复核，办理待实证 |

## 优先复核

- **创建、修改并提交合同**。独立办理候选。回读合同新建、保存及提交链。 静态匹配模型为 `construction.contract.expense`, `construction.contract.income`, `sc.contract.change`, `sc.general.contract`, `sc.settlement.order`。
- **办理结算业务**。独立办理候选。区分结算专用入口与继承的合同窗口。 静态匹配模型为 `construction.contract.expense`, `construction.contract.income`, `sc.contract.change`, `sc.general.contract`, `sc.settlement.order`。
- **办理物资出入库及现场业务**。独立办理候选。回读材料出入库，区分原生 ACL 与场景准入。 静态匹配模型为 `project.material.plan`, `sc.material.acceptance`, `sc.material.catalog`, `sc.material.outbound`, `sc.material.purchase.request`, `sc.material.rental.order`, `sc.material.rental.plan`, `sc.material.rental.settlement`, `sc.material.rfq`, `sc.material.settlement`。
- **办理会计账务**。独立办理候选。回读会计单据、凭证及入账链。 静态匹配模型为 `account.account`, `account.analytic.account`, `account.analytic.distribution.model`, `account.journal`, `account.move`, `account.move.line`。
- **办理行政文档、制度与薪酬**。存在行政文档和薪酬写权限，未匹配正式窗口。需核对组合或办理入口。 静态匹配模型为 空。
- **管理层业务审批**。由审批任务进入的候选能力。需要核对我的工作和审批实例入口。 静态匹配模型为 空。

采购经办是本轮有完整历史办理证据的单能力。其余能力的创建、保存、提交及审批没有在本次只读审计中执行，暂不据静态结果认定产品缺陷。
