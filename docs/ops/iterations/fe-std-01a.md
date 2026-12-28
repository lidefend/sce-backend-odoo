# FE-STD-01A　正式入口与前端渲染审计

主线 `ff7932a2ab4640274a83a438ecd2df48da6b7ce5`。只读范围覆盖正式菜单、原生动作、契约消费、视图分派和组件。未修改业务配置或前端实现。以下为一次性审计快照，不参与授权、路由和运行时配置。

## 结论与复验顺序

[场景清单](../../../config/product_scenario_organization_v1.json)与[入口验收表](../../product/frontend_business_entry_acceptance_v1.csv)按菜单 XMLID 对账。145 个入口包括 144 个动作入口和一个角色首页。数据总览与项目报表共用动作，去重后有 143 个动作。两处入口仍需分别验证上下文与返回路径。

[旧报告](../../frontend_productization/domain-rollout/systemwide-coverage-audit-v1.json)中 93 行有 87 行按菜单 XMLID 命中，6 行只见于旧版。本期另有 58 行未命中。按当前入口验收表交叉核对如下。表内通过仅为历史标记，本轮没有执行租户级验收。

|旧报告|历史通过|历史待验|纯场景|合计|
|---|---:|---:|---:|---:|
|命中|81|6|0|87|
|未命中|2|55|1|58|

1. 已纠正“业务场景”验收目标。[企业菜单](../../../addons/smart_construction_core/views/support/product_scenario_views.xml#L71)指向 `action_sc_product_scenario_business_scope`，由 [平台路由](../../../addons/smart_core/core/navigation_entry_target.py#L16) 交付 [专用管理页](../../../frontend/apps/web/src/views/EnterpriseInitializationView.vue)。需在 [ScenarioActivationPanel](../../../frontend/apps/web/src/components/scene/ScenarioActivationPanel.vue) 验证企业启停、配置保存、目录生效与公司隔离。已保存未生效应保留提示。[共享维护库](../../../addons/smart_construction_core/core_extension.py#L1403) 继续使用 `action_sc_product_scenario`。两个动作没有改动。
2. 优先验证采购订单的列表、表单及明细回读。该入口在当前菜单与安装态范围均存在，旧报告缺行，验收表待验。另核对数据总览、项目报表和成本报表的动作变化，以及税务报表从 pivot,graph,tree 增加 form 后的明细返回路径。历史通过不覆盖新组合。
3. 逐项比对验收表渲染描述和 XML。项目台账还声明 kanban，快速创建项目仅声明 form，企业角色授权记录还声明 form。描述差异不能直接推导页面缺陷。配置专页、我的工作优先核对已发布入口目标。两项 account 外部动作仅有验收表视图依据，留给同一次登录验收回读。
4. 组件检查未发现必须立即替换的依据。下轮优先补证多选键盘交互和报告入口，按结果决定 B～E 顺序。仅在 F 批统一跑真实租户，复用同一条记录与证据。不得用前端判断补充后端业务语义。

## R1 验收映射修正

以 [正式策略](../../../addons/smart_construction_core/data/formal_business_product_menu_policy_v1.json) 的 construction.standard 菜单为基准。用相同菜单 XMLID 关联验收行，逐项核对 action_xmlid、res_model、label 和 group_label。按 [导航匹配函数](../../../scripts/verify/released_navigation_target.mjs) 静态回放，原表命中 143/144，修正后 144/144。回放使用合成正整数 ID，未模拟人员授权。

|验收对象|变动及待验内容|
|---|---|
|业务场景|由共享维护动作改为企业范围专页，按企业回读启用项和生效目录|
|项目看板 → 项目驾驶仓|按项目阶段浏览，回读详情及操作后的看板|
|人员档案 → 系统用户|区分登录账号与员工档案，核对启停、公司和角色|
|企业初始化 → 企业设置|只读入口经企业信息、系统用户、打印样式子动作办理|
|预算类型 → 成本科目|核对原生层级、上下级关系、编码和回读|
|供应商档案、客商黑名单|项目中心移至供应链与资源中心的采购与供应商组，黑名单禁止新增和删除|
|材料入库、材料出库、材料退货|同样移至供应链与资源中心，保留材料收发组，空态不能证明办理|

仅更新这十行。五个中心变更的验收菜单链取自[供应链层级](../../../addons/smart_construction_core/views/menu_product_project_wave1.xml)和[材料收发层级](../../../addons/smart_construction_core/views/menu_product_navigation_v2.xml)。未改变角色投影。其余行的原生组继承未纳入本轮授权审查。验收状态和历史证据原样保留。入口守卫补充同数量下的身份漂移、重复菜单和场景目标反例，未写死菜单或数量。

## 渲染依据

按两个模块的 manifest 顺序解析菜单 action、窗口动作 res_model、view_mode、context。先按菜单 XMLID 连接，再比较动作和有序视图。纯场景单列。视图来自原生声明，专页来自入口声明。列表、看板、分析与活动经 [ActionView](../../../frontend/apps/web/src/views/ActionView.vue) 分派，表单经 [pageEntry](../../../frontend/apps/web/src/app/contracts/v2/pageEntry.ts) 与 ContractFormPage。层级工作表标注来自验收表，实际形态仍以当前记录契约为准。

首轮基线 514eb0491 复用 [#1422 安装态归档](https://github.com/lidefend/sce-backend-odoo/actions/runs/52294505633/artifacts/18051261355)。核对 Git 树、执行日志摘要和 NATIVE_WIDGET_IMPACT 菜单全集，145 项一致，未解析目标与问题列表均为空。该检查证明安装态控件检查范围，不证明每个入口的浏览器交付。

### 逐项对账

[主线安装态归档](https://github.com/lidefend/sce-backend-odoo/actions/runs/52297635981/artifacts/18051811614) 的候选 ae8df674f 与 ff7932a2a 源码树相同。已复算归档与日志摘要。CONFIG_FACT_ALIGNMENT 为 matched，包含 11 个中心、49 个场景和 145 个入口。[安装态断言](../../../addons/smart_construction_core/tests/test_scenario_direct_entry_initialization.py#L2010) 对账菜单、场景键、动作、模型及发布状态。名称和中心由正式策略静态核对。该次 published_snapshot_checked 为 false，未覆盖在线发布快照和按账号可见性。

- 静态列的“已核”指正式声明和验收表对账。外部模块的视图组合仅按表载记录。
- 安装列的“入口”仅指上述入口契约一致。未逐页验证字段、按钮和动态数据。
- 浏览器与办理列按本期证据独立判定。“待验”表示没有本期可绑定的完整证据，不表示检查失败。隔离组件夹具与旧浏览器报告不能替代本期登录和业务回读。历史通过 83 行、待验 61 行，另有一个纯场景。原始范围见验收表 evidence 和 gap 列。
- 已知差异或特殊复验点单列。其余待验项需按角色验证页面与办理边界，纯展示页仅核对查询与返回。下表省略 smart_construction_core 命名空间，动作链接指向原生声明。

#### 产品配置

|入口|菜单|动作|模型|原生视图或场景|前端承载|旧版|历史|静态|安装|浏览器|办理|复验重点|
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|企业设置|menu_sc_enterprise_initialization|[action_sc_enterprise_initialization](../../../addons/smart_construction_core/views/support/enterprise_initialization_views.xml)|res.company|form|只读设置入口|未收录|待验|已核|入口|待验|待验|只读入口及子动作|
|数据字典|menu_sc_dictionary|[action_sc_dictionary_manage](../../../addons/smart_construction_core/views/support/sc_dictionary_views.xml)|sc.dictionary|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|成本科目|menu_sc_project_cost_code|[action_project_cost_code](../../../addons/smart_construction_core/views/core/cost_domain_views.xml)|project.cost.code|tree,form|层级规划/表单|未收录|待验|已核|入口|待验|待验|层级维护|
|阶段要求配置|menu_sc_project_stage_requirement_items|[action_sc_project_stage_requirement_items](../../../addons/smart_construction_core/views/support/project_stage_requirement_item_views.xml)|sc.project.stage.requirement.item|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|企业业务角色|menu_business_role|[action_business_role](../../../addons/smart_construction_core/views/support/business_role_views.xml)|sc.business.role|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|企业角色分配|menu_user_role_assignment|[action_user_role_assignment](../../../addons/smart_construction_core/views/support/business_role_views.xml)|sc.user.role.assignment|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|数据权限|menu_sc_product_data_permission_v1|[action_sc_product_data_permission_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|res.users|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|角色授权调整|menu_business_role_change|[action_business_role_change](../../../addons/smart_construction_core/views/support/business_role_views.xml)|sc.business.role.change|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|企业角色授权记录|menu_business_role_event|[action_business_role_event](../../../addons/smart_construction_core/views/support/business_role_views.xml)|sc.business.role.event|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|表单回读|
|审批岗位人员|menu_sc_approval_scope|[action_sc_approval_scope](../../../addons/smart_construction_core/views/support/approval_scope_views.xml)|sc.approval.scope|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|流程审批配置|menu_sc_approval_policy|[action_sc_approval_policy](../../../addons/smart_construction_core/views/support/approval_policy_views.xml)|sc.approval.policy|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|业务场景|menu_sc_product_scenario_business_config|[action_sc_product_scenario_business_scope](../../../addons/smart_construction_core/views/support/product_scenario_views.xml)|sc.product.scenario|tree|企业范围管理专页|未收录|待验|已核|入口|待验|待验|企业启停与生效目录|
|表单配置|menu_sc_business_config_workbench|[action_sc_business_config_workbench](../../../addons/smart_construction_core/views/support/business_config_workbench_views.xml)|ui.business.config.contract|tree,form|business_config|一致|通过|已核|入口|待验|待验|—|
|字段管理|menu_ui_form_field_policy_business_config|[action_ui_form_field_policy_business_config](../../../addons/smart_construction_core/views/support/form_field_policy_views.xml)|ui.form.field.policy|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|菜单配置|menu_ui_menu_config_policy_business_config|[smart_core.action_ui_menu_config_policy](../../../addons/smart_core/views/ui_menu_config_policy_views.xml)|ui.menu.config.policy|tree,form|menu_config|未收录|待验|已核|入口|待验|待验|—|
|系统参数|menu_sc_product_system_parameter_v1|[action_sc_product_system_parameter_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.product.system.settings|form|system_parameters|一致|通过|已核|入口|待验|待验|—|
|编码规则|menu_sc_product_numbering_rule_v1|[action_sc_product_numbering_rule_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|ir.sequence|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|

#### 会计账务中心

|入口|菜单|动作|模型|原生视图或场景|前端承载|旧版|历史|静态|安装|浏览器|办理|复验重点|
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|会计科目表|menu_sc_account_chart_foundation|[action_sc_account_chart_foundation](../../../addons/smart_construction_core/views/menu_product_accounting_foundation.xml)|account.account|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|日记账|menu_sc_account_journal_foundation|[action_sc_account_journal_foundation](../../../addons/smart_construction_core/views/menu_product_accounting_foundation.xml)|account.journal|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|分析账户|menu_sc_analytic_account_foundation|[action_sc_analytic_account_foundation](../../../addons/smart_construction_core/views/menu_product_accounting_foundation.xml)|account.analytic.account|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|分析分配模型|menu_sc_analytic_distribution_foundation|[action_sc_analytic_distribution_foundation](../../../addons/smart_construction_core/views/menu_product_accounting_foundation.xml)|account.analytic.distribution.model|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|日记账分录|account.menu_action_move_journal_line_form|account.action_move_journal_line|account.move|tree,kanban,form,activity（表载）|列表/看板/表单/活动|未收录|通过|已核|入口|待验|待验|外部动作视图回读|
|日记账项目|account.menu_action_account_moves_all|account.action_account_moves_all|account.move.line|tree,kanban,pivot,graph（表载）|列表/看板/透视/图表|未收录|通过|已核|入口|待验|待验|外部动作视图回读|

#### 供应链与资源中心

|入口|菜单|动作|模型|原生视图或场景|前端承载|旧版|历史|静态|安装|浏览器|办理|复验重点|
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|供应商档案|menu_sc_supplier_partner|[action_sc_supplier_partner](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|res.partner|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|客商黑名单|menu_sc_product_partner_blacklist_v1|[action_sc_product_partner_blacklist_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|res.partner|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|材料档案|menu_sc_material_catalog|[action_sc_material_product_template](../../../addons/smart_construction_core/views/support/product_extend_views.xml)|sc.material.catalog|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|材料计划|menu_project_material_plan|[action_project_material_plan](../../../addons/smart_construction_core/views/core/material_plan_views.xml)|project.material.plan|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|采购申请|menu_sc_material_purchase_request|[action_sc_material_purchase_request](../../../addons/smart_construction_core/views/core/material_acceptance_views.xml)|sc.material.purchase.request|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|询比价|menu_sc_material_rfq|[action_sc_material_rfq](../../../addons/smart_construction_core/views/core/material_acceptance_views.xml)|sc.material.rfq|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|材料进场验收|menu_sc_material_acceptance|[action_sc_material_acceptance](../../../addons/smart_construction_core/views/core/material_acceptance_views.xml)|sc.material.acceptance|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|采购订单|menu_sc_purchase_order|[action_sc_purchase_order](../../../addons/smart_construction_core/views/core/purchase_extend_views.xml)|purchase.order|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|订单与明细|
|材料入库|menu_sc_material_inbound|[action_sc_material_inbound_handling](../../../addons/smart_construction_core/views/core/material_acceptance_views.xml)|sc.material.inbound|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|材料出库|menu_sc_material_outbound|[action_sc_material_outbound](../../../addons/smart_construction_core/views/support/user_confirmed_formal_list_alignment_views.xml)|sc.material.outbound|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|材料调拨|menu_sc_material_transfer|[action_sc_material_transfer](../../../addons/smart_construction_core/views/core/material_acceptance_views.xml)|sc.material.outbound|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|材料退货|menu_sc_product_material_return_v1|[action_sc_material_supplier_return](../../../addons/smart_construction_core/views/core/material_supplier_return_views.xml)|sc.material.supplier.return|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|材料损耗|menu_sc_material_loss|[action_sc_material_loss](../../../addons/smart_construction_core/views/core/material_acceptance_views.xml)|sc.material.outbound|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|材料结算|menu_sc_material_settlement|[action_sc_material_settlement](../../../addons/smart_construction_core/views/core/material_acceptance_views.xml)|sc.material.settlement|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|劳务计划|menu_sc_labor_plan|[action_sc_labor_plan](../../../addons/smart_construction_core/views/core/labor_management_views.xml)|sc.labor.plan|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|劳务申请|menu_sc_labor_request|[action_sc_labor_request](../../../addons/smart_construction_core/views/core/labor_management_views.xml)|sc.labor.request|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|劳务结算|menu_sc_labor_settlement|[action_sc_labor_settlement](../../../addons/smart_construction_core/views/core/labor_management_views.xml)|sc.labor.settlement|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|设备计划|menu_sc_equipment_plan|[action_sc_equipment_plan](../../../addons/smart_construction_core/views/core/equipment_management_views.xml)|sc.equipment.plan|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|设备申请|menu_sc_equipment_request|[action_sc_equipment_request](../../../addons/smart_construction_core/views/core/equipment_management_views.xml)|sc.equipment.request|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|设备结算|menu_sc_equipment_settlement|[action_sc_equipment_settlement](../../../addons/smart_construction_core/views/core/equipment_management_views.xml)|sc.equipment.settlement|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|租赁计划|menu_sc_material_rental_plan|[action_sc_material_rental_plan](../../../addons/smart_construction_core/views/core/material_rental_views.xml)|sc.material.rental.plan|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|租赁单|menu_sc_material_rental_order|[action_sc_material_rental_order](../../../addons/smart_construction_core/views/core/material_rental_views.xml)|sc.material.rental.order|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|租赁结算|menu_sc_material_rental_settlement|[action_sc_material_rental_settlement](../../../addons/smart_construction_core/views/core/material_rental_views.xml)|sc.material.rental.settlement|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|分包计划|menu_sc_subcontract_plan|[action_sc_subcontract_plan](../../../addons/smart_construction_core/views/core/subcontract_management_views.xml)|sc.subcontract.plan|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|分包申请|menu_sc_subcontract_request|[action_sc_subcontract_request](../../../addons/smart_construction_core/views/core/subcontract_management_views.xml)|sc.subcontract.request|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|分包结算|menu_sc_subcontract_settlement|[action_sc_subcontract_settlement](../../../addons/smart_construction_core/views/core/subcontract_management_views.xml)|sc.subcontract.settlement|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|

#### 合同中心

|入口|菜单|动作|模型|原生视图或场景|前端承载|旧版|历史|静态|安装|浏览器|办理|复验重点|
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|收入合同|menu_sc_p1_income_contract|[action_construction_contract_income](../../../addons/smart_construction_core/data/contract_execution_component_profile_data.xml)|construction.contract.income|tree,form|层级工作表/表单|一致|通过|已核|入口|待验|待验|—|
|支出合同|menu_sc_p1_expense_contract|[action_construction_contract_expense](../../../addons/smart_construction_core/data/contract_execution_component_profile_data.xml)|construction.contract.expense|tree,form|层级工作表/表单|一致|通过|已核|入口|待验|待验|—|
|日常合同|menu_sc_p1_daily_contract|[action_sc_general_contract](../../../addons/smart_construction_core/views/core/general_contract_views.xml)|sc.general.contract|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|合同变更|menu_sc_p1_contract_change|[action_sc_contract_change](../../../addons/smart_construction_core/views/support/variation_change_views.xml)|sc.contract.change|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|收入结算|menu_sc_p1_income_settlement|[action_sc_settlement_order_income](../../../addons/smart_construction_core/data/payment_settlement_component_profile_data.xml)|sc.settlement.order|tree,form|层级工作表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|支出结算|menu_sc_p1_expense_settlement|[action_sc_settlement_order_expense](../../../addons/smart_construction_core/data/payment_settlement_component_profile_data.xml)|sc.settlement.order|tree,form|层级工作表/表单|一致|通过|已核|入口|待验|待验|—|
|日常合同结算|menu_sc_product_general_contract_settlement_v1|[action_sc_product_general_contract_settlement_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.settlement.order|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|结算单|menu_sc_settlement_order|[action_sc_settlement_order](../../../addons/smart_construction_core/views/core/settlement_views.xml)|sc.settlement.order|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|

#### 工作台

|入口|菜单|动作|模型|原生视图或场景|前端承载|旧版|历史|静态|安装|浏览器|办理|复验重点|
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|角色首页|menu_sc_workspace_home|—|—|workspace.home|工作台|未收录|场景|已核|入口|待验|待验|场景直达|
|我的工作|menu_sc_my_work|[action_sc_my_work](../../../addons/smart_construction_core/views/support/my_work_views.xml)|project.project|tree,form|我的工作|未收录|待验|已核|入口|待验|待验|—|
|待办事项|menu_sc_workbench_my_todo_fact|[action_sc_workbench_task_center](../../../addons/smart_construction_core/views/menu_product_workbench_wave1.xml)|sc.workbench.item|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|消息通知|menu_sc_product_message_notification_v1|[action_sc_product_message_notification_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|mail.notification|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|数据总览|menu_sc_operating_metrics_project|[action_sc_product_operating_report](../../../addons/smart_construction_core/views/menu_product_reporting_wave1.xml)|sc.operating.metrics.project|tree,form,pivot|列表/表单/透视|动作变化|待验|已核|入口|待验|待验|新动作与返回路径|
|项目驾驶仓|menu_sc_project_kanban|[action_project_dashboard](../../../addons/smart_construction_core/actions/project_native_action_overrides.xml)|project.project|kanban,tree,form|看板/列表/表单|一致|通过|已核|入口|待验|待验|阶段与看板|

#### 成本中心

|入口|菜单|动作|模型|原生视图或场景|前端承载|旧版|历史|静态|安装|浏览器|办理|复验重点|
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|目标成本计划|menu_sc_p1_project_budget|[action_project_budget](../../../addons/smart_construction_core/views/core/project_budget_views.xml)|project.cost.plan|tree,form|列表/表单|一致|待验|已核|入口|待验|待验|—|
|成本计划编制|menu_sc_p1_cost_plan|[action_project_cost_plan](../../../addons/smart_construction_core/views/core/cost_plan_views.xml)|project.cost.plan|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|成本归集|menu_sc_p1_cost_ledger|[action_project_cost_ledger](../../../addons/smart_construction_core/views/core/cost_domain_views.xml)|project.cost.ledger|tree,form,pivot,graph|列表/表单/透视/图表|一致|通过|已核|入口|待验|待验|有数据时复验|
|项目盈亏分析|menu_sc_p1_profit_analysis|[action_project_profit_compare](../../../addons/smart_construction_core/views/core/cost_domain_views.xml)|project.profit.compare|tree,form,pivot|列表/表单/透视|一致|通过|已核|入口|待验|待验|有数据时复验|

#### 报表中心

|入口|菜单|动作|模型|原生视图或场景|前端承载|旧版|历史|静态|安装|浏览器|办理|复验重点|
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|项目报表|menu_sc_project_operation_statistics_report|[action_sc_product_operating_report](../../../addons/smart_construction_core/views/menu_product_reporting_wave1.xml)|sc.operating.metrics.project|tree,form,pivot|列表/表单/透视|动作变化|待验|已核|入口|待验|待验|新动作与返回路径|
|成本报表|menu_sc_comprehensive_cost_statistics_report|[action_sc_product_actual_cost_report](../../../addons/smart_construction_core/views/menu_product_reporting_wave1.xml)|sc.comprehensive.cost.summary|tree,form,pivot,graph|列表/表单/透视/图表|动作变化|待验|已核|入口|待验|待验|新动作与返回路径|
|资金报表|menu_sc_fund_daily_summary|[action_sc_fund_daily_summary](../../../addons/smart_construction_core/views/projection/fund_daily_views.xml)|sc.fund.daily.summary|tree,form,pivot,graph|列表/表单/透视/图表|一致|待验|已核|入口|待验|待验|—|
|税务报表|menu_sc_product_tax_report_v1|[action_sc_product_tax_report_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.tax.filing|pivot,graph,tree,form|透视/图表/列表/表单|视图变化|通过|已核|入口|待验|待验|有数据时复验|
|劳务分包报表|menu_sc_product_labor_subcontract_report_v1|[action_sc_product_labor_subcontract_report_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.labor.subcontract.report|pivot,graph,tree,form|透视/图表/列表/表单|一致|通过|已核|入口|待验|待验|—|

#### 税务中心

|入口|菜单|动作|模型|原生视图或场景|前端承载|旧版|历史|静态|安装|浏览器|办理|复验重点|
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|外经证|menu_sc_tax_certificate_registration_user|[action_sc_tax_certificate_registration_user](../../../addons/smart_construction_core/views/core/tax_certificate_registration_views.xml)|sc.tax.certificate.registration|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|预缴登记|menu_sc_invoice_prepaid_tax_user|[action_sc_invoice_prepaid_tax_user](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|sc.invoice.registration|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|开票申请|menu_sc_invoice_application_user|[action_sc_invoice_application_user](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|sc.invoice.registration|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|销项开票|menu_sc_invoice_registration_user|[action_sc_invoice_registration_user](../../../addons/smart_construction_core/views/support/user_confirmed_formal_list_views.xml)|sc.invoice.registration|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|发票红冲|menu_sc_output_invoice_change_registration|[action_sc_output_invoice_change_registration](../../../addons/smart_construction_core/views/core/output_invoice_adjustment_views.xml)|sc.output.invoice.adjustment|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|进项发票|menu_sc_invoice_input|[action_sc_invoice_input](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|sc.invoice.registration|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|税额抵扣|menu_sc_tax_deduction_registration_user|[action_sc_tax_deduction_registration_user](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|sc.tax.deduction.registration|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|项目专项抵扣|menu_sc_product_project_tax_deduction_v1|[action_sc_product_project_tax_deduction_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.tax.deduction.registration|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|税务申报|menu_sc_product_tax_filing_v1|[action_sc_product_tax_filing_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.tax.filing|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|

#### 行政中心

|入口|菜单|动作|模型|原生视图或场景|前端承载|旧版|历史|静态|安装|浏览器|办理|复验重点|
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|部门管理|menu_sc_organization_department|[action_sc_organization_department](../../../addons/smart_construction_core/views/support/organization_department_views.xml)|hr.department|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|岗位管理|menu_sc_product_job_management_v1|[action_sc_product_job_management_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|hr.job|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|员工档案|menu_sc_employee_management|[action_sc_employee_management](../../../addons/smart_construction_core/views/support/runtime_user_management_views.xml)|res.users|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|系统用户|menu_sc_runtime_user_management|[action_sc_runtime_user_management](../../../addons/smart_construction_core/views/support/runtime_user_management_views.xml)|res.users|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|账号与角色|
|社保公积|menu_sc_product_social_fund_v1|[action_sc_product_social_fund_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.hr.payroll.document|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|工资薪酬|menu_sc_payroll_management|[action_sc_payroll_management](../../../addons/smart_construction_core/views/menu_product_administration_wave1.xml)|sc.hr.payroll.document|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|证书管理|menu_sc_certificate_registration|[action_sc_certificate_registration](../../../addons/smart_construction_core/views/core/document_admin_document_views.xml)|sc.document.admin.document|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|制度文件|menu_sc_product_policy_document_v1|[action_sc_product_policy_document_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.document.admin.document|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|办公资产|menu_sc_product_office_asset_v1|[action_sc_product_office_asset_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.office.asset|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|

#### 财务中心

|入口|菜单|动作|模型|原生视图或场景|前端承载|旧版|历史|静态|安装|浏览器|办理|复验重点|
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|收款登记|menu_sc_receipt_income|[action_sc_receipt_income](../../../addons/smart_construction_core/views/core/receipt_income_views.xml)|sc.receipt.income|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|公司收入|menu_sc_user_income|[action_sc_receipt_income_user_income](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|sc.receipt.income|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|工程进度款收入登记|menu_sc_engineering_progress_income|[action_sc_receipt_income_engineering_progress](../../../addons/smart_construction_core/views/support/user_confirmed_formal_list_views.xml)|sc.receipt.income|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|付款申请|menu_sc_user_payment_apply|[action_payment_request_user_payment_apply](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|payment.request|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|实付登记|menu_sc_payment_execution|[action_sc_payment_execution_actual_outflow](../../../addons/smart_construction_core/data/payment_settlement_component_profile_data.xml)|sc.payment.execution|tree,form|层级工作表/表单|一致|通过|已核|入口|待验|待验|—|
|公司支出|menu_sc_company_finance_expense|[action_sc_payment_execution_company_finance_expense](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|sc.payment.execution|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|费用报销|menu_sc_reimbursement_request|[action_sc_expense_claim_reimbursement_request](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|sc.expense.claim|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|备用金|menu_sc_advance_fund|[action_sc_expense_claim_advance_fund](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|sc.expense.claim|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|公司&项目扣款|menu_sc_deduction_bill|[action_sc_expense_claim_deduction_bill](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|sc.expense.claim|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|往来款登记|menu_sc_product_current_account_v1|[action_sc_product_current_account_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.current.account.workspace|form|表单|一致|通过|已核|入口|待验|待验|—|
|公司&项目退款|menu_sc_product_company_project_refund_v1|[action_sc_product_company_project_refund_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.company.project.refund.workspace|form|表单|一致|通过|已核|入口|待验|待验|—|
|资金汇总|menu_sc_funding_plan_summary|[action_project_funding_baseline_summary](../../../addons/smart_construction_core/views/core/funding_baseline_views.xml)|project.funding.baseline|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|支付台账|menu_payment_ledger|[action_payment_ledger](../../../addons/smart_construction_core/views/core/payment_ledger_views.xml)|payment.ledger|tree,form|列表/表单|一致|待验|已核|入口|待验|待验|—|
|资金台账|menu_sc_treasury_ledger|[action_sc_treasury_ledger](../../../addons/smart_construction_core/views/projection/treasury_ledger_views.xml)|sc.treasury.ledger|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|

#### 项目中心

|入口|菜单|动作|模型|原生视图或场景|前端承载|旧版|历史|静态|安装|浏览器|办理|复验重点|
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|客户档案|menu_sc_customer_partner|[action_sc_customer_partner](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|res.partner|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|新项目立项|menu_sc_project_initiation|[action_project_initiation](../../../addons/smart_construction_core/views/menu.xml)|project.project|form|表单|一致|通过|已核|入口|待验|待验|—|
|快速创建项目|menu_sc_project_quick_create|[action_project_initiation_quick](../../../addons/smart_construction_core/views/menu.xml)|project.project|form|表单|未收录|待验|已核|入口|待验|待验|独立表单|
|项目启停管理|menu_sc_product_project_lifecycle_v1|[action_sc_product_project_lifecycle_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|project.project|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|项目台账|menu_sc_project_project|[action_sc_project_list](../../../addons/smart_construction_core/actions/project_list_actions.xml)|project.project|tree,kanban,form|列表/看板/表单|一致|通过|已核|入口|待验|待验|看板切换|
|招标信息|menu_sc_product_tender_information_v1|[action_sc_product_tender_information_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|tender.opportunity|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|投标项目|menu_sc_project_tender|[action_tender_bid](../../../addons/smart_construction_core/views/support/tender_views.xml)|tender.bid|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|标书管理|menu_sc_product_tender_document_v1|[action_sc_product_tender_document_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|tender.document|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|投标报名费申请|menu_sc_tender_registration_fee|[action_sc_tender_registration_fee](../../../addons/smart_construction_core/views/support/tender_views.xml)|tender.doc.purchase|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|投标保证金|menu_sc_tender_guarantee|[action_sc_tender_guarantee](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|tender.guarantee|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|开标记录|menu_sc_tender_opening|[action_sc_tender_opening](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|tender.opening|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|中标管理|menu_sc_tender_won|[action_sc_tender_won](../../../addons/smart_construction_core/views/menu_business_taxonomy.xml)|tender.bid|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|计划管理|menu_sc_plan|[action_sc_plan](../../../addons/smart_construction_core/views/core/plan_management_views.xml)|sc.plan|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|计划汇报|menu_sc_plan_report|[action_sc_plan_report](../../../addons/smart_construction_core/views/core/plan_management_views.xml)|sc.plan.report|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|施工日志|menu_sc_construction_diary|[action_sc_construction_diary](../../../addons/smart_construction_core/views/support/user_confirmed_formal_list_views.xml)|sc.construction.diary|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|施工进度|menu_sc_construction_progress|[action_project_progress_entry](../../../addons/smart_construction_core/views/core/cost_domain_views.xml)|project.progress.entry|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|工程资料|menu_sc_project_documents|[action_sc_project_document](../../../addons/smart_construction_core/views/support/document_views.xml)|sc.project.document|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|签证变更|menu_sc_product_site_variation_v1|[action_sc_product_site_variation_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.site.variation|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|质量标准|menu_sc_quality_standard_v2|[action_sc_check_standard](../../../addons/smart_construction_core/views/core/quality_management_views.xml)|sc.check.standard|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|质量验收|menu_sc_product_quality_acceptance_v1|[action_sc_product_quality_acceptance_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.quality.acceptance|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|质量检查|menu_sc_quality_issue|[action_sc_quality_issue](../../../addons/smart_construction_core/views/core/quality_management_views.xml)|sc.quality.issue|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|现场影像|menu_sc_quality_site_photo_v2|[action_sc_site_photo_batch](../../../addons/smart_construction_core/views/core/quality_management_views.xml)|sc.site.photo.batch|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|质量整改|menu_sc_quality_rectification|[action_sc_quality_rectification](../../../addons/smart_construction_core/views/core/quality_management_views.xml)|sc.quality.rectification|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|质量复验|menu_sc_quality_recheck|[action_sc_quality_recheck](../../../addons/smart_construction_core/views/core/quality_management_views.xml)|sc.quality.recheck|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|风险库|menu_sc_safety_risk_library_v2|[action_sc_risk_library](../../../addons/smart_construction_core/views/core/safety_management_views.xml)|sc.risk.library|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|危险源|menu_sc_safety_hazard_source_v2|[action_sc_hazard_source](../../../addons/smart_construction_core/views/core/safety_management_views.xml)|sc.hazard.source|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|安全方案|menu_sc_safety_plan_v2|[action_sc_safety_plan](../../../addons/smart_construction_core/views/core/safety_management_views.xml)|sc.safety.plan|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|安全交底|menu_sc_safety_disclosure_v2|[action_sc_safety_disclosure](../../../addons/smart_construction_core/views/core/safety_management_views.xml)|sc.safety.disclosure|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|安全巡检|menu_sc_safety_patrol_v2|[action_sc_safety_patrol_task](../../../addons/smart_construction_core/views/core/safety_management_views.xml)|sc.safety.patrol.task|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|安全检查|menu_sc_safety_issue|[action_sc_safety_issue](../../../addons/smart_construction_core/views/core/safety_management_views.xml)|sc.safety.issue|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|安全整改|menu_sc_safety_rectification|[action_sc_safety_rectification](../../../addons/smart_construction_core/views/core/safety_management_views.xml)|sc.safety.rectification|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|安全复验|menu_sc_safety_recheck|[action_sc_safety_recheck](../../../addons/smart_construction_core/views/core/safety_management_views.xml)|sc.safety.recheck|tree,form|列表/表单|未收录|待验|已核|入口|待验|待验|—|
|劳务实名制|menu_sc_product_labor_realname_v1|[action_sc_product_labor_realname_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.labor.worker|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|劳务成本登记|menu_sc_product_labor_cost_v1|[action_sc_product_labor_cost_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.labor.usage|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|—|
|劳务扣款明细|menu_sc_product_labor_deduction_v1|[action_sc_product_labor_deduction_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.labor.deduction|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|机械台班登记|menu_sc_product_equipment_shift_v1|[action_sc_equipment_usage](../../../addons/smart_construction_core/views/core/equipment_management_views.xml)|sc.equipment.usage|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|分包成本登记|menu_sc_product_subcontract_cost_v1|[action_sc_subcontract_register](../../../addons/smart_construction_core/views/core/subcontract_management_views.xml)|sc.subcontract.register|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|分包签证费用|menu_sc_product_subcontract_variation_v1|[action_sc_product_subcontract_variation_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.site.variation|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|班组借/扣款登记|menu_sc_product_team_loan_deduction_v1|[action_sc_product_team_loan_deduction_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.team.loan.deduction.workspace|form|表单|一致|通过|已核|入口|待验|待验|—|
|薪资核算清单|menu_sc_product_project_payroll_v1|[action_sc_product_project_payroll_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.hr.payroll.document|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|
|薪资发放登记|menu_sc_product_project_salary_payment_v1|[action_sc_product_project_salary_payment_v1](../../../addons/smart_construction_core/views/menu_product_contract_completion_v1.xml)|sc.hr.salary.payment|tree,form|列表/表单|一致|通过|已核|入口|待验|待验|有数据时复验|

旧版独有项为付款分摊审计、历史业务主体对照、合同执行态势、成本台账、执行结构、资金计划实际付款分配。未据此推断删除或回归。

## 组件与交互

[驱动清单](../../frontend_productization/rendering-detail/component-driver-takeover-inventory-v1.json)登记 71 类组件，33 个必需驱动均有适配器，缺失与未消费均为零。两个通过桥接层直接使用的点仍要与交互证据分开核对。

|使用点|已验证|仍需确认|
|---|---|---|
|[NativeNodeComponent](../../../frontend/apps/web/src/components/template/NativeNodeComponent.vue) 的 TDesignAlert|节点组件测试覆盖提示与普通说明的区别、错误角色、旧声明拒绝|正式页面主题对比度和读屏播报，避免重复提示|
|[ProfessionalManyToManySelect](../../../frontend/apps/web/src/components/professional-fields/ProfessionalManyToManySelect.vue) 的 TDesignSelect|嵌入控件 Chromium 夹具验证标签移除、追加、自动保存命令和回读。保留现有 TagInput 配置|有搜索词时用方向键和 Enter 选中高亮项，核对无多余标签、候选隔离和保存后回显|

## 契约消费索引

[来源台账](../../architecture/frontend_contract_basis_ledger.json)含 48 条绑定、25 个行为测试文件和 24 个不同检查目标。逐条核对声明位置、消费符号、缺失处理与测试文件。守卫中已登记的开放缺口为零。完整的缺失处理语义以来源台账为准。

|消费面|声明来源|消费符号|测试|检查目标|
|---|---|---|---|---|
|正式 Scene 页面视图分派|[_base_contract](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[resolveScenePageView](../../../frontend/apps/web/src/app/contracts/v2/pageEntry.ts)|[contract_v2_runtime_policy_test.ts](../../../frontend/apps/web/scripts/contract_v2_runtime_policy_test.ts)|verify.frontend.contract_projection_authority.unit|
|HierarchicalWorksheet|[_inject_native_hierarchical_worksheet](../../../addons/smart_core/app_config_engine/services/assemblers/page_assembler.py)|[requireDeclaredPageSize(sheet)](../../../frontend/apps/web/src/app/action_runtime/hierarchicalWorksheetDataSource.ts)|[hierarchical_worksheet_load_stage.test.ts](../../../frontend/apps/web/scripts/hierarchical_worksheet_load_stage.test.ts)|verify.frontend.scene_contract.consumption.guard|
|ActionView/ListPage 每页条数面|[get_search_contract](../../../addons/smart_core/app_config_engine/models/app_search_config.py)|[resolveContractV2SearchContract](../../../frontend/apps/web/src/app/runtime/actionViewListPageSizeRuntime.ts)|[action_view_list_page_size_runtime_test.ts](../../../frontend/apps/web/scripts/action_view_list_page_size_runtime_test.ts)|verify.frontend.action_view_page_size_runtime.unit|
|ActionView surface 展示形态（tree/kanban/analysis 与全部展示数据）|[createContractV2Store](../../../frontend/apps/web/src/app/contracts/v2/store.ts)|[resolveActionViewSurfaceDisplayState](../../../frontend/apps/web/src/app/runtime/actionViewSurfaceGateRuntime.ts)|[action_view_surface_gate_runtime_test.ts](../../../frontend/apps/web/scripts/action_view_surface_gate_runtime_test.ts)|verify.frontend.action_view_surface_gate_runtime.unit|
|关系字段候选取数规模（relation_entry.options_limit / options_search_limit）|[_build_relation_entry_for_field](../../../addons/smart_core/app_config_engine/services/assemblers/page_assembler.py)|[relationOptionsLimit(entry](../../../frontend/apps/web/src/pages/contractForm/relationDescriptor.ts)|[relation_entry_option_limits_test.ts](../../../frontend/apps/web/scripts/relation_entry_option_limits_test.ts)|verify.frontend.professional_relation_field.unit|
|ActionView 集合/选择动作面（collection_capabilities.actions）|[build_collection_capabilities](../../../addons/smart_core/utils/collection_action_capability.py)|[resolveDeclaredCapabilities](../../../frontend/apps/web/src/app/runtime/actionViewCollectionCapabilityRuntime.ts)|[collection_action_capability_test.ts](../../../frontend/apps/web/scripts/collection_action_capability_test.ts)|verify.frontend.collection_action_capability.unit|
|主从关系明细集合每页记录数（relation_entry.page_size）|[_build_relation_entry_for_field](../../../addons/smart_core/app_config_engine/services/assemblers/page_assembler.py)|[resolveDetailCollectionPageSize](../../../frontend/apps/web/src/components/template/detailCollectionPagination.ts)|[detail_collection_pagination_test.ts](../../../frontend/apps/web/scripts/detail_collection_pagination_test.ts)|verify.frontend.collection_action_capability.unit|
|表单布局跨度（layout span / 24 栅格单元）|[normalize（containerTree span 投影）](../../../addons/smart_core/handlers/ui_contract_v2_projection.py)|[requireDeclaredLayoutSpan](../../../frontend/apps/web/src/components/template/layoutSpan.ts)|[frontend_form_canvas_layout_contract_test.ts](../../../scripts/verify/frontend_form_canvas_layout_contract_test.ts)|verify.frontend.form_canvas_layout.unit|
|正式记录入口意图与写权限（entry_target.record_entry）|[_build_record_entry](../../../addons/smart_core/core/navigation_entry_target.py)|[raiseRecordEntryGap](../../../frontend/apps/web/src/app/runtime/recordEntryContract.ts)|[record_entry_contract_test.ts](../../../frontend/apps/web/scripts/record_entry_contract_test.ts)|verify.frontend.collection_view_semantics.unit|
|契约权限级别枚举（none/read/edit/admin）|[permission_auth_level](../../../addons/smart_core/core/unified_page_contract_v2_permissions.py)|[requireContractAuthLevel](../../../frontend/apps/web/src/app/contract/contractAuthLevel.ts)|[record_entry_contract_test.ts](../../../frontend/apps/web/scripts/record_entry_contract_test.ts)|verify.frontend.collection_view_semantics.unit|
|route_authority.admin_surface_entry_target|[navigation_entry_target.py](../../../addons/smart_core/core/navigation_entry_target.py)|[adminSurfaceTarget](../../../frontend/apps/web/src/services/actionRoutePolicy.ts)|[route_authority_guard_test.ts](../../../frontend/apps/web/scripts/route_authority_guard_test.ts)|verify.nav.pro01r.route_authority.unit|
|route_authority.contract_shape|[menu_service.py](../../../addons/smart_core/delivery/menu_service.py)|[normalizeRouteAuthorityContract](../../../frontend/apps/web/src/app/routeAuthority.ts)|[route_authority_guard_test.ts](../../../frontend/apps/web/scripts/route_authority_guard_test.ts)|verify.nav.pro01r.route_authority.unit|
|product.configuration.capability.catalog（登录首屏 6 区块 / 配置工作台 8 卡 / 能力清单）|[industry_product_configuration_capability.py](../../../addons/smart_construction_core/handlers/industry_product_configuration_capability.py)|[projectLoginHomeBlocks](../../../frontend/apps/web/src/app/productCapabilityCatalogProjection.ts)|[product_capability_catalog_test.ts](../../../frontend/apps/web/scripts/product_capability_catalog_test.ts)|verify.frontend.product_capability_catalog.unit|
|sc.product.system_parameter（受控系统参数目录 / 影响预览 / 变更记录）|[product_system_parameter_catalog.py](../../../addons/smart_construction_core/handlers/product_system_parameter_catalog.py)|[projectSystemParameterCatalog](../../../frontend/apps/web/src/app/productSystemParameterProjection.ts)|[product_system_parameter_test.ts](../../../frontend/apps/web/scripts/product_system_parameter_test.ts)|verify.frontend.product_system_parameter.unit|
|公共与启动错误状态、权限拒绝与恢复动作|[build_error_state_contract](../../../addons/smart_core/core/error_state_contract.py)|[requireErrorStateContract(declaration)](../../../frontend/apps/web/src/app/productErrorState.ts)|[test_error_state_contract.py](../../../scripts/verify/test_error_state_contract.py)|verify.frontend.delivery_hardening.guard|
|Analysis pivot/graph 字段标题与枚举显示|[_analysis_field_metadata](../../../addons/smart_core/app_config_engine/services/view_Parser/parsers Kanban Pivot Graph.py)|[validMetadata](../../../frontend/apps/web/src/app/contracts/actionViewAnalysisContract.ts)|[action_surface_renderer_registry_test.ts](../../../frontend/apps/web/scripts/action_surface_renderer_registry_test.ts)|verify.frontend.action_surface_renderer_registry.unit|
|Native Action ordered View Set|[build_native_action_contract](../../../addons/smart_core/core/native_action_contract.py)|[declaredNativeActionViews](../../../frontend/apps/web/src/app/contracts/actionViewSurfaceContract.ts)|[native_action_contract_consumption_test.ts](../../../frontend/apps/web/scripts/native_action_contract_consumption_test.ts)|verify.frontend.native_action_contract_consumption.unit|
|Native Action-bound Search identity|[build_search_native_identity](../../../addons/smart_core/core/native_action_search_view.py)|[hasSearchIdentity && !contract.search](../../../frontend/apps/web/src/app/contracts/v2/schema.ts)|[native_action_contract_consumption_test.ts](../../../frontend/apps/web/scripts/native_action_contract_consumption_test.ts)|verify.frontend.native_action_contract_consumption.unit|
|Native View occurrence identity|[build_native_occurrence_identity](../../../addons/smart_core/core/native_view_occurrence.py)|[decodeNativeOccurrenceIdentity(](../../../frontend/apps/web/src/app/contracts/v2/schema.ts)|[contract_v2_occurrence_authority_test.ts](../../../frontend/apps/web/scripts/contract_v2_occurrence_authority_test.ts)|verify.frontend.contract_v2_occurrence_authority.unit|
|Embedded native Widget node|[node_semantics](../../../contracts/registry/semantic.yaml)|[key === 'sc.unsupported.native_node'](../../../frontend/apps/web/src/app/presentation/nodeComponentPresentation.ts)|[node_component_consumption_test.ts](../../../frontend/apps/web/scripts/node_component_consumption_test.ts)|verify.frontend.node_component.unit|
|Native field Widget provenance|[build_widget_provenance](../../../addons/smart_core/core/native_widget_profile.py)|[decodeWidgetProvenance(](../../../frontend/apps/web/src/app/contracts/v2/schema.ts)|[native_widget_provenance_test.ts](../../../frontend/apps/web/scripts/native_widget_provenance_test.ts)|verify.frontend.native_widget_provenance.unit|
|Project native View widget payload|[smart_core_native_view_widget_payload](../../../addons/smart_construction_core/core_extension.py)|[kind: 'insight_summary'](../../../frontend/apps/web/src/app/presentation/nodeComponentPresentation.ts)|[node_component_consumption_component_test.mjs](../../../frontend/apps/web/scripts/node_component_consumption_component_test.mjs)|verify.frontend.node_component.component|
|Money precision when an authoritative current-record currency fact exists|[_strict_field_descriptor](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[if (digits !== undefined && !declaredDigits)](../../../frontend/apps/web/src/app/presentation/businessValuePresentation.ts)|[business_semantics_consistency_test.ts](../../../frontend/apps/web/scripts/business_semantics_consistency_test.ts)|verify.frontend.business_semantics.unit|
|Percentage and duration declared precision|[_strict_field_descriptor](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[requireDeclaredBusinessDigits(](../../../frontend/apps/web/src/app/presentation/businessValuePresentation.ts)|[business_semantics_consistency_test.ts](../../../frontend/apps/web/scripts/business_semantics_consistency_test.ts)|verify.frontend.business_semantics.unit|
|Attachment relation role|[_strict_field_descriptor](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[relation === 'ir.attachment' && !attachmentRole](../../../frontend/apps/web/src/app/contracts/v2/fieldDescriptor.ts)|[p0_contract_producer_p0a_test.ts](../../../frontend/apps/web/scripts/p0_contract_producer_p0a_test.ts)|verify.p0_contract_producer.p0a.unit|
|Kanban declared title field|[govern_standard_list_for_user](../../../addons/smart_core/utils/contract_governance_list_surface.py)|[String(listProfile.primary_field &#124;&#124; '').trim()](../../../frontend/apps/web/src/app/action_runtime/useActionViewContractShapeRuntime.ts)|[contract_shape_projection_test.ts](../../../frontend/apps/web/scripts/contract_shape_projection_test.ts)|verify.frontend.contract_shape_projection.unit|
|Date and datetime temporal kind and timezone authority|[project_declared_field_temporal](../../../addons/smart_core/utils/native_field_descriptor.py)|[resolveDeclaredTemporal(](../../../frontend/apps/web/src/app/presentation/businessValuePresentation.ts)|[business_semantics_consistency_test.ts](../../../frontend/apps/web/scripts/business_semantics_consistency_test.ts)|verify.frontend.business_semantics.unit|
|Percentage and duration declared unit|[_strict_field_descriptor](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[requireDeclaredBusinessUnit(](../../../frontend/apps/web/src/app/presentation/businessValuePresentation.ts)|[business_semantics_consistency_test.ts](../../../frontend/apps/web/scripts/business_semantics_consistency_test.ts)|verify.frontend.business_semantics.unit|
|Canonical form selection options|[_strict_field_descriptor](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[declaredSelectionOptions(field)](../../../frontend/apps/web/src/pages/contractForm/canonicalFormRenderer.ts)|[canonical_form_presenter_test.ts](../../../frontend/apps/web/scripts/canonical_form_presenter_test.ts)|verify.frontend.canonical_form_presenter.unit|
|Relation target identity consistency|[_strict_field_descriptor](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[function relationModel(descriptor?: FieldDescriptor)](../../../frontend/apps/web/src/pages/contractForm/relationDescriptor.ts)|[relation_entry_option_limits_test.ts](../../../frontend/apps/web/scripts/relation_entry_option_limits_test.ts)|verify.frontend.professional_relation_field.unit|
|Relation option display label authority|[_build_relation_entry_for_field](../../../addons/smart_core/app_config_engine/services/assemblers/page_assembler.py)|[function relationOptionFromRow(row: Record<string, unknown>, descriptor?: FieldDescriptor)](../../../frontend/apps/web/src/pages/contractForm/relationDescriptor.ts)|[relation_entry_option_limits_test.ts](../../../frontend/apps/web/scripts/relation_entry_option_limits_test.ts)|verify.frontend.professional_relation_field.unit|
|Generic float declared precision|[_strict_field_descriptor](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[formatNumericFieldValue(](../../../frontend/apps/web/src/utils/fieldSemantics.ts)|[business_semantics_consistency_test.ts](../../../frontend/apps/web/scripts/business_semantics_consistency_test.ts)|verify.frontend.business_semantics.unit|
|Plain text value-shape boundary|[_strict_field_descriptor](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[function presentDeclaredPlainValue(](../../../frontend/apps/web/src/app/presentation/businessValuePresentation.ts)|[business_semantics_consistency_test.ts](../../../frontend/apps/web/scripts/business_semantics_consistency_test.ts)|verify.frontend.business_semantics.unit|
|Canonical relation target authority|[_strict_field_descriptor](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[function relationModel(widget: ContractV2Widget): string](../../../frontend/apps/web/src/app/presentation/contractFormPresenter.ts)|[canonical_form_presenter_test.ts](../../../frontend/apps/web/scripts/canonical_form_presenter_test.ts)|verify.frontend.canonical_form_presenter.unit|
|Canonical field semantic carrier|[_strict_field_descriptor](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[const descriptorRecord = asRecord(field.fieldDescriptor);](../../../frontend/apps/web/src/pages/contractForm/canonicalFormRenderer.ts)|[canonical_form_presenter_test.ts](../../../frontend/apps/web/scripts/canonical_form_presenter_test.ts)|verify.frontend.canonical_form_presenter.unit|
|Effective field status consistency|[_strict_field_descriptor](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[function validateDeclaredFieldStatus(](../../../frontend/apps/web/src/app/presentation/contractFormPresenter.ts)|[canonical_form_presenter_test.ts](../../../frontend/apps/web/scripts/canonical_form_presenter_test.ts)|verify.frontend.canonical_form_presenter.unit|
|ActionView list-column field semantic authority|[decodeContractV2FieldDescriptor](../../../frontend/apps/web/src/app/contracts/v2/fieldDescriptor.ts)|[function listColumnTransportConfig(](../../../frontend/apps/web/src/app/action_runtime/useActionViewContractShapeRuntime.ts)|[contract_shape_projection_test.ts](../../../frontend/apps/web/scripts/contract_shape_projection_test.ts)|verify.frontend.contract_shape_projection.unit|
|Native form bridge field semantic metadata|[decodeContractV2FieldDescriptor](../../../frontend/apps/web/src/app/contracts/v2/fieldDescriptor.ts)|[const descriptor = field.fieldDescriptor](../../../frontend/apps/web/src/pages/contractForm/canonicalNativeFormBridge.ts)|[canonical_form_presenter_test.ts](../../../frontend/apps/web/scripts/canonical_form_presenter_test.ts)|verify.frontend.canonical_form_presenter.unit|
|Record-form schema field widget identity and options|[decodeContractV2FieldDescriptor](../../../frontend/apps/web/src/app/contracts/v2/fieldDescriptor.ts)|[function resolveRecordFormFieldWidget(](../../../frontend/apps/web/src/pages/contractForm/useRecordFormFieldSchemas.ts)|[contract_v2_occurrence_authority_test.ts](../../../frontend/apps/web/scripts/contract_v2_occurrence_authority_test.ts)|verify.frontend.contract_v2_occurrence_authority.unit|
|Batch assignee option query|[govern_standard_list_for_user](../../../addons/smart_core/utils/contract_governance_list_surface.py)|[function resolveDeclaredAssigneeQuery(](../../../frontend/apps/web/src/app/runtime/actionViewAssigneeOptionsContract.ts)|[contract_shape_projection_test.ts](../../../frontend/apps/web/scripts/contract_shape_projection_test.ts)|verify.frontend.contract_shape_projection.unit|
|Relation inline-create declaration|[_build_relation_inline_create_contract](../../../addons/smart_core/app_config_engine/services/assemblers/page_assembler.py)|[export function relationInlineCreate(](../../../frontend/apps/web/src/pages/contractForm/relationDescriptor.ts)|[relation_entry_option_limits_test.ts](../../../frontend/apps/web/scripts/relation_entry_option_limits_test.ts)|verify.frontend.professional_relation_field.unit|
|ActionView Kanban title field selection|[_extract_kanban_semantics](../../../addons/smart_core/handlers/load_contract.py)|[function resolveDeclaredKanbanTitleField(](../../../frontend/apps/web/src/app/runtime/actionViewKanbanTitleField.ts)|[contract_shape_projection_test.ts](../../../frontend/apps/web/scripts/contract_shape_projection_test.ts)|verify.frontend.contract_shape_projection.unit|
|ActionView filter presentation budgets|[_ensure_native_surface_policies](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[function resolveDeclaredSurfaceBudget(](../../../frontend/apps/web/src/app/runtime/actionViewSurfacePolicyBudget.ts)|[contract_shape_projection_test.ts](../../../frontend/apps/web/scripts/contract_shape_projection_test.ts)|verify.frontend.contract_shape_projection.unit|
|ActionView primary presentation-tier budget|[_ensure_native_surface_policies](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[function resolveDeclaredSurfaceBudget(](../../../frontend/apps/web/src/app/runtime/actionViewSurfacePolicyBudget.ts)|[contract_shape_projection_test.ts](../../../frontend/apps/web/scripts/contract_shape_projection_test.ts)|verify.frontend.contract_shape_projection.unit|
|Page effective record capabilities and render profile|[_ui_contract_permission_rights](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[resolveContractV2EffectiveFormCapabilities](../../../frontend/apps/web/src/pages/ContractFormPage.vue)|[frontend_contract_record_action_state.test.mjs](../../../scripts/verify/frontend_contract_record_action_state.test.mjs)|verify.frontend.contract_record_action_state.unit|
|Platform form persistence action|[_append_standard_form_save_action](../../../addons/smart_core/core/unified_page_contract_v2_assembler.py)|[const contractSaveAction = computed](../../../frontend/apps/web/src/pages/ContractFormPage.vue)|[contract_header_action_presentation_test.ts](../../../frontend/apps/web/scripts/contract_header_action_presentation_test.ts)|verify.frontend.product_page_header.unit|
|Collection metric-field presence and membership|[apply](../../../addons/smart_core/utils/contract_governance_list_surface.py)|[resolveContractV2MetricFields](../../../frontend/apps/web/src/app/contracts/v2/store.ts)|[contract_shape_projection_test.ts](../../../frontend/apps/web/scripts/contract_shape_projection_test.ts)|verify.frontend.contract_shape_projection.unit|
|Collection action presentation-tier grouping|[$defs.actionPresentation / $defs.actionRule.presentationPriority](../../../docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json)|[resolveContractPrimaryTierActions](../../../frontend/apps/web/src/app/action_runtime/useActionViewActionGroupingRuntime.ts)|[contract_shape_projection_test.ts](../../../frontend/apps/web/scripts/contract_shape_projection_test.ts)|verify.frontend.contract_shape_projection.unit|

## 验证与交接

使用 make 执行以下现有目标，未使用练习租户。所有本地调用正常退出。组件浏览器检查使用隔离夹具。没有据此更新历史验收状态。

- verify.frontend.business_entry.matrix.universe 核对入口并集、重叠和缺项。verify.frontend.contract_basis.unit 核对绑定，执行来源台账中去重后的 regressionGuard，已执行的投影守卫复用同一结果。
- verify.frontend.component_driver_takeover.unit、verify.frontend.view_type_render_coverage.guard、verify.frontend.contract_consumption_verdicts.unit、verify.frontend.product_page_pattern.unit 和 verify.frontend.professional_component_registry.unit 对账驱动与渲染能力。
- 补跑 verify.frontend.contract_v2_runtime_policy.unit、verify.frontend.hierarchical_worksheet.unit 和 verify.frontend.contract_header_action.unit，覆盖来源台账与检查目标间接引用的行为测试。

## 原始回执定位

保留首轮提交 `db05dc963238d7b06fc0f0a4095f406b84342d1d`，原回执只证明首轮候选。19 个增量目标通过，隔离库契约复验 9 项通过，已清理。R1 验证独立记录在 PR 正文。

|原回执|文件 SHA-256|
|---|---|
|.runtime/frontend-dev-validation/executions/20261228T125954Z-3863681-721634061/receipt.json|`5a630ebb494e82006838365f528bb30ee769fcbde5d0332a95c761862c368b3a`|
|.runtime/test-baseline/1798464034001709369/receipt.json|`f4a81ce71452cc7e8f43d347ceb823c4cc3843ce230d59f6ea5804a170d7b0e0`|

已同步 #1423 并保留两线登记。未改动产品源码。后续 B 批只读追踪组件调用，租户验收统一调度。
