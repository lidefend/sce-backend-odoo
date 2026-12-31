# PC-CONFIG-CLOSEOUT-02：企业设置与人员权限职责收敛

## 范围

- 基线：`5b4760e316ab6f6b9c54d39b9885247e3c03e63b`
- 分支：`fix/pc-config-closeout-02-20261231`
- 产品层：P1 施工产品配置；验证登记属于 P4
- 模块：`smart_construction_core`

## 目标

在不改变现有授权模型、业务办理模型和六个产品配置场景的前提下，明确企业设置、
系统用户、企业角色分配、数据权限和组织管理各自负责的事实。

## 非目标

- 不新增或合并产品场景。
- 不重构角色、ACL、Record Rule、公司范围或项目范围模型。
- 不改前端，不部署，不写入持久数据库或企业业务数据。

## 实施结果

- `config.enterprise_initialization` 继续承接企业设置，并把现有
  `menu_sc_runtime_user_management` 系统用户入口纳入本场景；企业信息、系统用户账号
  生命周期和打印样式均由该场景表达。
- `config.enterprise_access` 保留企业业务角色、角色分配、角色授权调整、授权记录和数据
  权限；不再把系统用户入口列为人员权限场景页面。
- 系统用户新建时选择初始企业角色的现有能力保持不变，并与后续角色授权共用
  `sc.user.role.assignment`。已有用户不能通过系统用户表单直接改写角色；直接写原生
  `groups_id` 也不能绕过统一授权链。
- 数据权限入口仍为 `res.users` 原生组合页：维护允许公司与项目成员数据范围，业务角色
  改变继续进入既有企业角色分配动作，不建立第二套角色关系。
- 组织、岗位和员工档案继续归行政中心；打印样式继续由 `base.document.layout` 原生
  集成承载。
- 原生处理目录复用既有只读导航方法白名单，使“企业信息”这类返回原生 Action 的对象
  按钮可进入目录投影；普通对话框对象按钮（如打印样式）不伪装为导航菜单，仍在原生表单
  契约中直接执行。

## 验证结果

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.product.menu.contract_v1.guard` | PASS，9 项 | 产品菜单与场景事实、生成投影一致 |
| `verify.product.scenario.organization.unit` | PASS，20 项 | 六个产品配置领域及场景页面归属一致 |
| `verify.nav01.native_authority.unit` | PASS | 原生处理目录、导航投影和来源权威检查通过，含新增对象导航正反例 |
| `verify.product.fact_closure.orm` | PASS，1 项 | 安装后产品事实与生成契约一致；企业角色新建初始角色与打印样式保存回读均在事实闭环内 |
| `verify.enterprise.initialization.journey.orm` | PASS，3 项 | 企业设置、系统用户、打印样式、场景启停、数据范围与角色导航真实办理通过 |
| `ci.local.iteration` | PASS | 最终主线上选择 2 个目标执行、15 个未变目标复用；receipt 为 `.runtime/frontend-dev-validation/executions/20261231T083638Z-72219-70726168/receipt.json` |
| `verify.changed_tests.orm` | 诊断场景，不作为候选证据 | 旧基线上的类级选择器报 7/43 失败，包含下述与本批无关的既有主线基线问题；rebase 后未重跑该宽泛选择 |
| `verify.business_role.orm` | 取消，不作为证据 | 宽粒度角色套件运行约 17 分钟后手工停止；本批所改目录行为已有精准单测、初始化旅程和产品事实闭环通过，不将取消记录记为通过 |

产品事实闭环原始回执：
`.runtime/test-baseline/1798706214860246112/receipt.json`。

企业初始化旅程原始回执：
`.runtime/test-baseline/1798706690904630890/receipt.json`。

## 已登记的主线既有问题

以下问题由宽粒度类回归暴露，和 PC-02 的职责收敛无直接关系；本轮实现直接依赖的
企业设置原生对象按钮兼容已同步修复，其余登记到后续独立治理专题，不从本批失败记录中
抹除：

1. `TestDataPermissionNativeLowcode.test_the_create_profile_delivers_the_same_field_plane_as_edit`
   仍要求 `surfacePolicies` 为空，而当前通用运行时已携带附件策略事实。
2. `TestNativeContextConfigurationRegression.test_native_context_regression_entries`
   对 `my_work` 与 `project_dashboard` 的夹具未满足当前通用动作指导记录身份约束。
3. `TestProductCapabilityContractMatrix` 的通用矩阵以单一配置管理员身份审计全部业务
   模型，当前对安全、劳务、质量、设备、分包等 32 个域存在既有 ACL/发布范围失败。
4. `TestScenarioDirectInitialization.test_fresh_install_declares_shell_and_platform_direct_entries`
   仍把当前无动作的 `menu_sc_my_approval` 当作有 ActWindow 的入口。
5. `TestScenarioDirectInitialization.test_installed_catalog_delivers_and_toggles_every_direct_business_menu`
   仍把当前发布场景关联数硬编码为 128；当前实际为 131。
6. 宽粒度 `verify.business_role.orm` 包含大量与本批无关的产品默认角色物化与迁移场景，
   不适合作为此类场景组织小幅整改的本地默认门禁；后续应增加方法级或按真实输入精确
   选择，而不是让执行器用整类回归或完整模块套件替代精准验证。

## 验证责任

- 本地精准验证：`make ci.local.iteration`、产品事实闭环、企业初始化旅程和原生目录单元
  检查。
- 远端 PR 集成：四项必需检查必须绑定最终 PR HEAD 与当前 `main`。
- 定时主线发布：本批不声明定时主线发布资格。
- 部署与用户验收：本批不部署，不计为已完成。

## 发布与回滚

- 先提交独立分支并发布 Draft PR，等待四项必需 CI 与独立终审；不自行合并。
- 回滚路径为撤回本批提交，恢复此前场景归属、说明、目录兼容判定和测试断言。本批未引入
  数据库结构或持久业务数据迁移。
