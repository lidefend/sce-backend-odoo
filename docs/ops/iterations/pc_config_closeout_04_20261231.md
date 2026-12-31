# PC-CONFIG-CLOSEOUT-04：审批配置产品化与在途审批边界收敛

## 当前身份

- 基线：`d9d40ad03c44df8f8827dedbf93d6d5f9ca48f77`
- 分支：`fix/pc-config-closeout-04-20261231`
- 产品层：P1 施工产品配置；配置事实映射属于 P4
- 模块：`smart_construction_core`

## 目标

不重建审批引擎，收敛并验证以下既有责任边界：

- 产品默认审批策略真实归属；
- 企业覆盖策略隔离；
- 在途审批链不随规则变更被改写；
- 审批岗位人员由现有有效角色和真实用户派生；
- 审批配置入口同时承载策略维护和运行结果回读。

## 源码事实与处置

1. `approval_policy_seed.xml` 继续作为 15 条产品默认规则的首次安装来源，规则以
   `company_id=False` 表示。标准的 `_check_rule_company` 已拒绝非超级用户创建、
   修改或删除共享规则及其步骤；`get_active_policy` 已按“公司专属优先、共享默认回退”
   解析。配置 Handler 也只为当前公司查找或创建规则。本批不重复实现这套机制，只补
   真实非超级用户、批量写入和公司覆盖回读测试。
2. `sc.approval.scope` 的 `user_ids` 是 `res.groups` 当前成员投影；反向写入和旧用户向导
   均明确拒绝授权。项目经理资格在提交与决策时再次限定为单据所属项目负责人。原种子
   说明仍声称“不自动限定”，现已与新建设置同源修正，避免向企业展示错误规则。
3. 在途审批使用已经创建的 `tier.review` 与 `tier.definition` 实例。步骤变化只为后续
   提交建立新的定义，不覆盖原定义的审批组、条件、顺序或回调；原审批人撤权后也不会
   替换为新审批人。本批只增加可见的回归覆盖，不改变运行时实现。
4. `config.approval` 现有正式入口保持不变：
   `menu_sc_approval_scope` 改为“回读/查看”，因为人员不能在审批岗位页直接设置；
   `menu_sc_approval_policy` 保持办理，明确企业保存公司专属规则、共享默认规则只读回退。
   变更从 `product_policy_menu_sync.xml` 权威产品事实生成到场景、导航与文档投影。
5. 产品事实门禁最初无法消费本次 `approval_scope_seed.xml` 的说明变化，报
   `outside native configuration facts`。补齐的唯一映射是把 `sc.approval.scope` 列入
   既有原生配置模型集合，并由消费映射指向其正式菜单/模型；不增加第二套配置或验证通道。

## 非目标

- 不整改 PC-05 或 PC-06。
- 不新增审批模型、角色权威、权限体系或前端规则。
- 不部署，不写入练习租户或持久业务数据。
- 不改变现有 ACL、Record Rule、审批执行入口或产品菜单 XMLID。

## 验证

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| `make verify.product.scenario.organization.unit` | PASS，20 tests | `.runtime/frontend-dev-validation/executions/20261231T135517Z-115793-870549088/verify.product.scenario.organization.unit.log` |
| `make verify.product.menu.contract_v1.guard` | PASS，9 tests | 当前候选命令回执 |
| `make verify.ci.precise_selection.unit` | PASS，266 tests | 当前候选命令回执 |
| `make ci.local.iteration` | PASS；最终候选执行 2、复用 15 个必需目标 | `.runtime/frontend-dev-validation/executions/20261231T140629Z-314818-966679452/receipt.json` |
| `make verify.product.fact_closure.orm` | PASS，1/1；安装态事实与生成契约一致 | `.runtime/test-baseline/1798726002370829128/receipt.json` |
| `make verify.changed_tests.orm` | PASS，9/9；真实非超级用户拒绝、公司覆盖、在途定义和撤权复验 | `.runtime/test-baseline/1798725951622326614/receipt.json` |

失败记录与分类：

- 首次 `ci.local.iteration` 在产品事实对账前失败：
  `ValueError: outside native configuration facts`。根因是 P4 配置事实映射漏列
  `sc.approval.scope`，已补映射及负向单元测试；原日志：
  `.runtime/test-baseline/1798724712491598749/odoo.log`。
- 旧 `verify.local.dev.system_permission.approval_scope.orm` 使用未升级持久开发库，
  类初始化因缺少 `res_users.sc_tenant_owner_company_authority` 列而失败，0 tests。
  分类为 `environment_defect`；未改动持久数据库，改用 `verify.changed_tests.orm`
  的隔离测试库完成相同类。
- 隔离类首次执行时，一处测试错误使用 Odoo 不支持的异常元组；修正后真实拒绝已生效，
  但测试误把 OCA 内部状态固定为 `waiting`，实际拒绝前后均为 `pending`。最终断言改为
  拒绝前后状态不变，9/9 通过。

## 交付状态

- 本地批次：验证通过，待提交独立 PR 和精确 HEAD 远端 CI。
- 主线集成：未完成。
- 部署：未执行。
- 用户验收：未执行，且本批不部署。

## 主线同步

首次 Draft PR 发布后，远端 `main` 前进到
`34d7c988b93aecb68e7612d985daef0b09afc989`。通过受管
`workspace.branch.merge-main` 保留已发布提交历史并生成普通双亲同步提交，
无冲突；当前 run 基线随后更新为该精确 `main`。主线提交自带选测工具变化，
因此同步后的候选需要重新执行受管增量验证，不能复用同步前选测器的通过结论。

R1 推送后 `main` 再次前进到
`f9c975a902e39a948e7d0728b0a9d05975cdf7f2`，再次通过同一受管入口无冲突合入，
run 基线更新到该精确提交；同步带入的本地增量执行器变化按新选测输入重新验证。

## PC-04-R1 双公司隔离补证

独立终审要求增加公司 A/B 的规则隔离反例。新增测试首先暴露了一个产品默认数据
归属缺口：15 条首次安装策略未显式写入 `company_id=False`，安装时因此被 ORM
默认公司填充为当前公司，企业 B 无法回退到所谓的共享默认策略。

按审批配置原有职责，只对 `approval_policy_seed.xml` 的 15 条策略显式声明
`company_id=False`；未修改审批模型、解析机制、授权体系、OCA 审批链、菜单或场景身份。
重建隔离模板后，以下断言通过：

- 公司 A 返回 A 的专属规则，公司 B 返回共享默认规则；
- 修改公司 A 的专属规则后，公司 B 的有效规则仍为原共享默认规则；
- 公司 B 的普通业务配置管理员不能读取或修改公司 A 的专属规则。
- P4 配置事实映射同步识别 `sc.approval.policy` 及其 `sc.approval.step` 安装记录，
  已由 266 项精确选测单元验证；未改变授权或业务解析逻辑。

本轮结果：

- `verify.changed_tests.orm`：9/9 PASS，
  回执 `.runtime/test-baseline/1798728457212573966/receipt.json`；
- `verify.product.fact_closure.orm`：1/1 PASS，
  回执 `.runtime/test-baseline/1798728787659356807/receipt.json`。
