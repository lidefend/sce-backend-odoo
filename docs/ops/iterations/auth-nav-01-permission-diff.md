# AUTH-NAV-01 权限差分与拆分前评审

## 裁定与范围

基线 `dea353410d10fb6482ecdbd9618dbf90405ffdca`。2026-12-28 在同版隔离环境对注册企业执行 PostgreSQL 强制只读事务，逐个读取原生 Action、菜单、ACL、角色版本与当前用户的有效导航。用户使用非 sudo 环境，未提交业务数据。未访问生产账号。保留[原 237 对分类](auth-nav-01-role-entry-coverage.md)。

本轮仅恢复收入、支出合同的直接经办入口和复验两项结算。日常合同、合同变更、项目签证、分包签证、结算各由其自身业务职责授予。原生组与 ACL 的调整须独立评审。任何一项导航结果都不能证明提交、审批或金额读取成功。

## 原生配置与运行

菜单在安装时由 `data/menu_action_group_parity.xml` 消费 Action 的组。本次十对全部一致。组名省略 smart_construction_core.group_sc_cap_ 前缀。序号供下表引用。

|序号|入口|原生 Action|模型|允许的组，满足任一|
|---|---|---|---|---|
|1|收入合同|action_construction_contract_income|construction.contract.income|contract_manager, contract_read, contract_user|
|2|支出合同|action_construction_contract_expense|construction.contract.expense|contract_manager, contract_read, contract_user|
|3|日常合同|action_sc_general_contract|sc.general.contract|business_initiator, contract_manager, contract_read, contract_user|
|4|合同变更|action_sc_contract_change|sc.contract.change|contract_read|
|5|签证变更|action_sc_product_site_variation_v1|sc.site.variation|contract_manager, contract_read, contract_user|
|6|分包签证费用|action_sc_product_subcontract_variation_v1|sc.site.variation|contract_manager, contract_read, contract_user|
|7|收入结算|action_sc_settlement_order_income|sc.settlement.order|settlement_manager, settlement_read, settlement_user|
|8|支出结算|action_sc_settlement_order_expense|sc.settlement.order|settlement_manager, settlement_read, settlement_user|
|9|日常合同结算|action_sc_product_general_contract_settlement_v1|sc.settlement.order|contract_manager, contract_user, settlement_manager, settlement_read, settlement_user|
|10|结算单|action_sc_settlement_order|sc.settlement.order|finance_read, settlement_manager, settlement_read, settlement_user|

企业设置在新建角色时选择 initial_capability_group_ids，编辑版本使用 draft_capability_group_line_ids。版本发布后，人员分配经过 sc.business.role.change 审批才生效。已有人员按其获批版本授权，不能以角色最新版代替。自定义版本记录所选能力，产品默认版本的 capability_group_xmlids 来自整个原生闭包，必须同时看身份根组。经营方式、公司、原生记录规则和字段限制仍参与实际请求。

- contract_user 直接继承 contract_read 与 settlement_user。settlement_user 又继承 contract_read 和 settlement_read，contract_read 继承 settlement_read。删除一条继承边仍会留下其他读来源。contract_manager 同时继承 contract_user 和 settlement_manager。
- 合同经办对日常合同与合同变更的新增、修改来自 ir.model.access.csv 的 access_sc_general_contract_user 和 access_sc_contract_change_user。对结算的新增、修改来自 settlement_user。只撤销另一份独立结算授权不会消除继承路径。
- 两个签证 Action 在 security/action_groups_patch.xml 被改为合同组。模型的经办来自 project_user，审批来自 project_manager，查看来自 project_workspace_read。分包签证费用的 Action domain 仅限定 variation_scope=subcontract，签证变更未排除该范围。仅按入口划分无法实现同模型的数据隔离。

## 角色、用户与单能力对照

下表按有效组和安装态原生 ACL 合并。R/W/C/D 分别指读、改、建、删，横线表示无权。收支合同两模型逐项核对相同。签证两入口及结算四入口分别共用模型。动作列仅列通过组条件的序号，尚需模型、菜单祖先、企业启用、场景、数据规则等条件。金额列为经营和资金组，不外推每条记录或每个金额字段。单能力行按基础内部用户与该能力闭包计算，未写入用户。

|角色或匿名账号|收支合同|日常合同|合同变更|两类签证|四类结算|动作组通过|金额|
|---|---|---|---|---|---|---|---|
|C01|—|—|—|—|—|—|—|
|C02|—|—|—|—|—|—|—|
|C03|—|—|—|—|—|—|—|
|C04|—|—|—|—|—|—|—|
|C05|—|—|—|RWCD|—|—|—|
|C06|—|—|—|—|—|—|—|
|C07|—|—|—|—|—|—|—|
|C08|—|—|—|—|—|—|—|
|accounting|—|—|—|R|—|—|经营、资金|
|business_config_admin|—|—|—|—|—|—|—|
|contract_manager|RWCD|RWCD|RWCD|R|RWCD|1–10|经营|
|cost|—|—|—|R|R|—|经营|
|executive|R|R|R|R|R|1–10|经营、资金|
|finance|—|R|—|R|R|10|经营、资金|
|finance_user|—|R|—|R|R|10|资金|
|material_manager|—|—|—|R|—|—|—|
|material_user|—|—|—|R|—|—|—|
|office_admin|—|—|—|—|—|—|—|
|operation_manager|RWCD|RWCD|RWCD|R|RWCD|1–10|经营|
|operation_user|RWC|RWC|RWC|R|RWC|1–10|经营|
|owner|R|R|R|R|RWC|1–10|经营、资金|
|partner_manager|—|—|—|—|—|—|—|
|pm|R|R|R|RWCD|RWC|1–10|经营、资金|
|project_member|—|—|—|RWC|—|—|—|
|purchase_manager|—|—|—|R|—|—|—|
|purchase_user|—|—|—|R|—|—|—|
|safety_quality_manager|—|—|—|—|—|—|—|
|settlement_manager|R|R|R|R|RWCD|1–10|经营、资金|
|settlement_user|R|R|R|R|RWC|1–10|经营、资金|
|单组 business_initiator|RWC|RWC|—|—|RWC|3|—|
|单组 contract_manager|RWCD|RWCD|RWCD|—|RWCD|1–10|—|
|单组 contract_read|R|R|R|—|R|1–10|—|
|单组 contract_user|RWC|RWC|RWC|—|RWC|1–10|—|
|单组 project_manager|—|—|—|RWCD|—|—|—|
|单组 project_user|—|—|—|RWC|—|—|—|
|单组 settlement_manager|R|R|R|—|RWCD|1–10|—|
|单组 settlement_user|R|R|R|—|RWC|1–10|—|
|单组 subcontract_user|—|—|—|—|—|—|—|
|U01 system_admin|—|—|—|—|—|—|—|
|U02 business_config_admin|—|—|—|—|—|—|—|
|U03 purchase_user|—|—|—|—|—|—|—|
|U04 purchase_user|—|—|—|—|—|—|—|
|U05 purchase_user|—|—|—|—|—|—|—|
|U06 finance|—|R|—|—|R|10|—|
|U07 pm|—|—|—|RWCD|—|—|—|
|U08 purchase_user|—|—|—|—|—|—|—|
|U09 purchase_user|—|—|—|—|—|—|—|
|U10 restricted|—|—|—|—|—|—|—|

## 用户实测与差分

21 个默认角色、8 个企业自定义角色、10 个活跃内部账号。C 和 U 为本次匿名编号。6 条生效分配均指向当前版本。未记录登录名、联系方式或业务单据。10 个账号的原生 check_access_rights 与组 ACL 推导一致，最终导航均未交付上述十对。此样本没有直接分配合同经办的实际用户，不能据此断言其他企业无影响。

|自定义角色|直接选项|生效人员|
|---|---|---|
|C01|project_read, purchase_user|—|
|C02|purchase_user|—|
|C03|purchase_user|U03|
|C04|purchase_user|U04|
|C05|project_manager|U07|
|C06|purchase_user|U05|
|C07|purchase_user|U08|
|C08|purchase_user|U09|

- U06 有财务来源的日常合同和结算读取资格，原生菜单中有结算单，最终导航没有。U07 经 C05 获得项目审批组，签证模型可读写新增删除，有效表单有提交、确认、驳回，两个签证 Action 均缺组资格。U01 属系统管理且来源状态未确认，不能据此补推业务授权。未在这些账号下执行写操作。
- 默认项目成员拥有签证写权限，成本管理仅有签证读取权限。另一隔离事务用正式授权流程分别叠加合同经办，原有 9 和 14 对主路由各新增 6 对。除收支合同，还出现日常合同、合同变更、签证变更、分包签证费用。项目成员的签证写资格原已存在，成本管理新增入口后仍只有读资格。两组均未达到仅新增两项的验收要求。
- 默认经营经办和项目经理均另有 settlement_user 来源。默认结算经办、结算主管有合同只读来源。应保留独立来源及其他既有合法查看者，不能把原生组匹配结果直接等同于应撤销的权限。

## 办理、审批与金额的独立来源

|业务|办理及条件|审批或确认|金额字段举例|
|---|---|---|---|
|收支合同|专业模型委托 construction.contract.action_confirm，须有项目及合同方|合同审批策略与当前 tier 审核人，未启用审批时按业务条件生效|received_amount 受资金组保护|
|日常合同|business_initiator、contract_user、contract_manager 有写建 ACL，action_confirm 校验业务锚点。必填金额限制会影响实际创建|sc.general.contract 的审批策略及审核人|amount_total 为经营，paid_amount 为资金|
|合同变更|action_submit 校验 contract_user 和草稿|action_effective 有审核时走审核实例，否则检查 contract_manager|amount_delta 为经营|
|两类签证|action_submit 校验 project_user 和草稿。subcontract_user 本身无签证写 ACL|action_confirm 有审核时走审核实例，否则检查 project_manager|estimated_amount_delta 为经营|
|四类结算|action_submit 校验 business_initiator 或 settlement_user，并校验合同、明细与业务条件|action_approve 检查 settlement_manager 及审核实例|settlement_amount 为经营，requested_fund_amount 为资金|

样本企业的角色授权启用财务审核，合同、日常合同及结算的业务审批策略为 none，未查到本企业签证和合同变更专属策略。无需审批时的自动生效不能算用户获授审批权。金额由企业版本的独立选项及原生组确定，保留字段和记录级二次校验。

## 独立整改的评审边界

1. 逐条区分原生组中的合同读取依赖、合同经办、结算经办。对旧版本、直接授权和多来源授权分别模拟撤权，核对保留来源后才能改组。
2. 日常合同和合同变更分别审定写建 ACL、按钮组及服务端动作。保留业务发起人、合法只读及独立授权，防止只关菜单仍可直接调用。
3. 签证按项目与分包业务核对同模型的数据范围、写入及提交资格，先解决组和模型资格错位，避免打开分包入口后可改其他签证。
4. 对照管理员所见的职责、变更预览、审批快照、最终用户入口和实际办理回执。四个额外入口的零增量仍是验收条件，本差分不构成拆分或上线批准。

## 01A 来源复核与拆分模拟

PR 附件提供两次只读导出、匿名用户分配来源、无过滤实验日志片段、失败回执、校验摘要与模拟脚本。两次导出的共有字段逐项核对。模板实验仅使用合成账号，失败样例保留原断言。临时黑名单实验已排除。附件 delta.csv 以安装态 group_xmlids 或自定义选择的原始组为起点，先验证闭包与快照根组闭包一致，再按单边、双边、只读和默认角色补偿分别重放。R/W/C/U 分别表示读、写、建、删，表中仅比较结算单 ACL。

|主体|当前|仅去掉合同经办到结算经办|再去掉合同审批到结算审批|两条边均去掉，原默认主管显式保留结算审批|
|---|---|---|---|---|
|单独合同经办|RWC|R|R|R|
|单独合同审批|RWCU|RWCU|R|R|
|合同查看|R|R|R|R|
|合同与结算独立经办|RWC|RWC|RWC|RWC|
|默认经营经办、项目经理、企业负责人|RWC|RWC|RWC|RWC|
|默认经营主管、合同管理员|RWCU|RWCU|R|RWCU|
|其余 16 个企业默认角色、8 个样本自定义角色|各自原值|不变|不变|不变|

单独合同经办的结算写建完全来自继承。默认经营经办、项目经理、企业负责人有独立结算经办来源。默认经营主管及合同管理员当前通过合同审批间接取得结算审批。建议把两项职责明确配置在这两个默认角色上，保持既有业务组合。若再移除合同只读到结算只读的边，单独合同读、经办和审批均失去结算读取，这一模拟不进入本次变更。结算经办所需的合同只读依赖保持。

样本 6 条人员授权中，5 条来自采购经办、1 条来自项目审批，另有原生内部用户和数据用途组。10 个账号中没有因本次两条边变化而失去结算写建的账号。该结论仅适用于本次只读样本，不能替代目标库升级前对账。

### 不可变版本与重新编辑

- 默认经营经办、经营主管和合同管理员即使能力集合保持，原生继承图仍变化。不能用“权限数量没变”跳过 graph 或 ACL 校验。已发布版本、已批人员版本和原始审批记录都应保留。
- 自定义版本只复制用户直接勾选的组。重新编辑默认角色时，应按经核验的来源识别独立职责。旧闭包中的结算能力不能在编辑保存后自动变为管理员主动选择。已有草稿、来源缺失或旧映射漂移必须逐项处理。
- 生产升级前需按目标库核对所有受影响的活动授权、待审核批次、原生独立来源和目标版本。差异未获批准时不得静默重写或切换。审批前后的预览、按版本重新授权与同会话撤销分别复验。01A 只提交模拟，不宣称完成升级。

### 严格差分回执

无过滤的开发实验在 `d631885b2` 加本地候选源码上执行，源码指纹为 `e2ae13184826a3a0d8438912ec5eadb0d58919f4f41b8c8c3d2cf5ae56eaa091`。企业角色经管理入口和分配向导发起，独立审批。合同及结算各自出现两对，合并四对，预热后撤销合同剩两对结算。两种兼任各额外出现四对，主路由和最终导航树各失败一次。唯一 ORM 方法最终四处断言失败、零执行异常，隔离库已清理。此结果用于定位问题，不构成产品通过回执。
