# NATIVE-FIELD-01 逐项裁决

主线基线为 `4f7a85e6d7118fb1aa096cfece791870558ad87e`，与 #1336 获批候选内容一致。原清单的 31 项声明均在此基线重新定位。原生定义来自 Odoo `17.0.20260630`，同时核对模块依赖、中文翻译、视图与当前消费者。安装态辅助证据只读取旧版隔离开发库的字段元数据和列定义，不将其当作当前候选的安装凭证。此轮未修改业务源码、产品配置或数据库。

同模型的同名字段可合并原生属性，但显式定义可以遮蔽通过委托继承取得的字段。核对时区分直接继承、关联字段和独立存储。 [Odoo 字段定义合并](https://github.com/odoo/odoo/blob/17.0/odoo/fields.py) · [Odoo 委托继承](https://github.com/odoo/odoo/blob/17.0/odoo/models.py#L2978-L3004)

| 裁决 | 数量 | 进入下一次改动的条件 |
|---|---:|---|
| 首批候选 | 9 | 原生中文一致，显式关系参数或地区域等价。先确认默认语言、客户和供应商视图、搜索、导出与跟踪对账。 |
| 迁移标签后收敛 | 13 | 保留业务标签或帮助的生效渠道，逐个核对现有原生视图、模型元数据及契约的消费范围。 |
| 保留现状 | 5 | 保留阶段约束、权限、税号行业语义与工程公司一致性。 |
| 专项验证 | 4 | 存储、只读性、原生选择、索引或公司设置可能改变。验证后单独裁决。 |

## 31 项同名声明

| 编号 | 模型与字段 | 裁决 | 依据和验收 |
|---:|---|---|---|
| 1 | [`project.project.stage.mail_template_id`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/core/project_core.py#L39) | 迁移标签后收敛 | 本地只改显示名和说明。保留原生邮件模板模型筛选，并对照阶段邮件实际说明再决定标签与帮助的承载位置。 |
| 2 | [`project.project.stage_id`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/core/project_core.py#L407) | 保留现状 | 行业必填和默认阶段参与新建。保留原生分组展开等继承属性，并验证行业项目初始阶段。 |
| 3 | [`project.project.user_id`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/core/project_core.py#L416) | 迁移标签后收敛 | 用户关联和默认负责人仍由原生字段提供。项目列表已经显式展示项目负责人，需对账通用搜索、导出和审批中的角色语义。 |
| 4 | [`project.project.analytic_account_balance`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/core/project_core.py#L563) | 保留现状 | 行业限定成本利润组和计算权限。移除声明会使余额权限及计算上下文回到原生默认。 |
| 5 | [`res.partner.company_type`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L86) | 专项验证 | 本地覆盖选择文字并声明索引。辅助库显示该字段仍为非存储计算，需核对 person/company 的计算和逆写、筛选及主体类型名称后再拆。 |
| 6 | [`res.partner.is_company`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L99) | 迁移标签后收敛 | 仅改标签为企业/组织，客户及供应商视图已有显式标签。迁移时保留原生布尔默认值和元数据出口的显示约定。 |
| 7 | [`res.partner.category_id`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L100) | 迁移标签后收敛 | 原生标签的中文为标签，行业称业务分类，客户和供应商视图已使用业务分类。保留原生 default 和关系列，核对通用导出。 |
| 8 | [`res.partner.vat`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L101) | 保留现状 | 字段承担统一社会信用代码语义并被历史协作日志读作元数据。辅助库中的中文标签仍是税项ID，后续统一元数据时需覆盖 mail 的翻译来源。 |
| 9 | [`res.partner.company_registry`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L102) | 迁移标签后收敛 | 工商注册号区别于原生公司 ID。表单已有显式标签，迁移时保持原生计算、存储和写入行为。 |
| 10 | [`res.partner.industry_id`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L103) | 迁移标签后收敛 | 原生中文为工业，正式客户和供应商表单均指定为行业，通用字段描述仍需对账。 |
| 11 | [`res.partner.phone`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L104) | 首批候选 | 原生中文为电话，声明只指定同一标签。原生不去重音以及 mail 跟踪需回读。 |
| 12 | [`res.partner.mobile`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L105) | 首批候选 | 原生中文为手机，声明只指定同一标签。回读原生格式和搜索属性。 |
| 13 | [`res.partner.email`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L106) | 首批候选 | 原生中文为电子邮件，声明只指定同一标签。回读 mail 跟踪和导出。 |
| 14 | [`res.partner.website`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L107) | 迁移标签后收敛 | 原生中文为网站链接，正式表单指定为网站。核对列表、通用导出与非中文显示。 |
| 15 | [`res.partner.street`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L108) | 迁移标签后收敛 | 原生中文为街道，行业表单指定街道地址，列表有地址。核对地址组合和嵌套联系人显示。 |
| 16 | [`res.partner.street2`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L109) | 首批候选 | 原生中文为详细地址，声明只指定同一标签。回读联系地址和表单。 |
| 17 | [`res.partner.city`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L110) | 首批候选 | 原生中文为城市，声明只指定同一标签。回读地址字段和导出。 |
| 18 | [`res.partner.state_id`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L111) | 首批候选 | 原生中文为省/州，声明的国家联动域和原生逐字一致。保持原生删除限制，验证有国家、无国家和切换国家三种状态。 |
| 19 | [`res.partner.zip`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L112) | 首批候选 | 原生中文为邮编，声明只指定同一标签。保留原生 change_default 行为。 |
| 20 | [`res.partner.country_id`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L113) | 首批候选 | 原生中文为国家/地区，关系模型相同。核对原生删除限制及地址联动。 |
| 21 | [`res.partner.child_ids`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L114) | 首批候选 | 原生中文为联系人，关系模型和逆字段相同。核对原生启用联系人域及嵌套编辑。 |
| 22 | [`res.partner.bank_ids`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/partner_business.py#L115) | 迁移标签后收敛 | 原生中文为银行，行业字段称账户。主要视图隐藏字段标签或使用页内布局，仍需核对关系管理和导出标题。 |
| 23 | [`project.project.partner_id`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/project_business.py#L8) | 迁移标签后收敛 | 项目把原生客户字段称为关联单位。保留原生公司域与可选销售模块的计算、存储、可写语义；列表镜像另行验证。 |
| 24 | [`res.company.vat`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/res_company.py#L15) | 保留现状 | 企业档案和历史协作已确定统一社会信用代码元数据。保留与 partner_id.vat 的可写关联和中文翻译。 |
| 25 | [`res.config.settings.is_installed_sale`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/res_config_settings.py#L14) | 专项验证 | 行业直接依赖 purchase_stock，字段不是缺失兜底。原生 get_values 根据 sale 是否已安装赋值，本地增加只读。用 sale 未装和已装两种配置核对消费方式。 |
| 26 | [`res.config.settings.days_to_purchase`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/res_config_settings.py#L20) | 专项验证 | 原生关联 company_id.days_to_purchase，并允许写入；行业声明把它设为只读。核对设置页入口和实际回写权限，不能随标签删除。 |
| 27 | [`res.users.login`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/runtime_user_management.py#L60) | 迁移标签后收敛 | 原生唯一登录字段，多个系统用户视图已有登录账号标签。保留原生必填、登录和 CSV 映射，核对 API 字段描述和导出。 |
| 28 | [`res.users.name`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/runtime_user_management.py#L61) | 迁移标签后收敛 | 原生显式关联 partner_id.name 且可写，隔离元数据已确认。系统用户视图已有姓名，验证联系人同步和通用字段回读。 |
| 29 | [`res.users.phone`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/runtime_user_management.py#L62) | 专项验证 | 原生从 partner_id 委托继承，行业同名字段实际是 res_users.phone 独立存储。先处理两处值的优先级和存量对账，再验证系统用户导入和员工工作电话。 |
| 30 | [`res.users.email`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/runtime_user_management.py#L63) | 迁移标签后收敛 | 原生显式关联 partner_id.email 且可写，隔离元数据已确认。系统用户视图已有邮箱，回读邀请地址、导入及导出。 |
| 31 | [`project.task.project_id`](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/task_extend.py#L16) | 保留现状 | 本地使用 check_company=True 并开启公司一致性校验。保留普通项目和可选工时模块域与跨公司限制。 |

## 镜像字段

| 对象 | 当前裁决 | 当前消费及迁移条件 |
|---|---|---|
| `res.users.sc_user_permission_group_ids` | 可作为独立退役候选 | 与另一个组字段共享计算。未发现现行正向读取。显式拒绝旧导入/写入字段名的服务端保护、边界检查与历史回放仍有意义。退役时保留这些拒绝语义，并对账安装后字段缺失。 |
| `res.users.sc_user_role_group_ids` | 保留 | 演示种子、演示断言和本地会计诊断仍读该字段。迁移这些消费方后再退出。 |
| `project.project.sc_partner_display_name` | 暂留并安排消费迁移 | 项目列表 XML、行业列配置、关系显示策略和搜索字段测试仍引用。先验证把视图和列表改为原生 `partner_id` 后的显示、导出、搜索与保存列偏好。 |
| `res.users.sc_runtime_source_login`、`sc_runtime_company_real_user`、`sc_runtime_user_managed` | 主线已经退役 | 当前引用为退役结果映射、负向断言或历史回放。旧隔离库仍显示部分字段，说明它不可当成主线升级凭证。 |

项目列表、角色只读消费和拒绝入口与当前主线对应。 [项目列表](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/views/core/project_list_views.xml#L12) · [角色字段及写入边界](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/runtime_user_management.py#L12) · [演示读取](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/demo_addons/smart_construction_demo/seed/steps/step_demo_users.py#L163) · [会计诊断读取](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/scripts/verify/local_dev_journal_recovery.py#L211)

## 两处需独立保留的边界

- `res.users.phone` 在主线是本地 Char 声明。旧隔离库确认 `res_users.phone` 和 `res_partner.phone` 都有实体列，用户字段无 related 属性。原生移除同名覆写后才会按 `partner_id.phone` 委托继承。正式导入和员工档案初始化仍消费用户电话。迁移前需确定两个字段的权威、冲突处理和实际租户的存量对账，审计中没有读取电话号码。 [Odoo 原生用户](https://github.com/odoo/odoo/blob/17.0/odoo/addons/base/models/res_users.py) · [员工档案读取](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/models/support/formal_user_management.py#L84)
- `res.partner.vat` 在辅助库仍有 `zh_CN=税项ID`，而 `res.company.vat` 为统一社会信用代码。伙伴字段具有 base 与 mail 的 XMLID，现有协作日志会读取模型字段描述。标签归并批次需重跑中文历史协作回读。此项只证明旧隔离库的元数据差异。 [企业翻译配置](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_construction_core/i18n/zh_CN.po#L138) · [协作日志字段名称](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_core/handlers/chatter_timeline.py#L480)

## 实施顺序

1. 先确认九个重复标签的安装态等价性。纯声明删除的验证结果应为已安装原生字段继续存在、属性保持等价，沿用现有产品事实闭环。当前退役结果用来证明旧字段缺失，两种验证结果应分别表达。 [增量字段裁决](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/scripts/ci/contract_mechanism_impact.py) · [既有安装态对账](https://github.com/lidefend/sce-backend-odoo/blob/4f7a85e6d7118fb1aa096cfece791870558ad87e/addons/smart_core/tests/native_model_field_reconciliation.py)
2. 将 `sc_user_permission_group_ids` 单独作为镜像字段退役批次，使用现有字段缺失结果映射，保留旧格式拒绝验证。
3. 行业标签迁移及四个专项字段分别在验证其消费场景后实施。

逐项来源和辅助元数据可在 [CSV 清单](reviewed-fields.csv) 查询。
