# PC-CONFIG-CLOSEOUT-01A：标准配置能力组收敛与编码规则写入安全修复

## 范围

- 基线：`143db07d86596394b0eb2c14a8464acb5a22bbe5`
- 分支：`fix/pc-config-closeout-01a-20261231`
- 产品层：P1 施工产品配置；验证登记属于 P4
- 模块：`smart_construction_core`

## 目标

新数据权限、系统参数和编码规则入口只依赖当前标准业务配置管理员能力。
历史配置能力 XML-ID 与单向继承继续保留。编码规则的字段白名单、产品序列边界和
只读/无创建限制由模型层统一执行，覆盖直接 RPC 与原生批量写入。

## 非目标

- 不重构企业角色、公司范围、项目范围和金额权限模型。
- 不改动 PC-02 至 PC-07。
- 不改前端、不部署、不写入企业业务数据。
- 不建立第二份授权或编码规则事实。

## 验收

- 标准业务配置管理员可进入三个产品配置入口并维护合法企业序列格式。
- 历史能力组仍可凭既有单向继承获得相同能力。
- 非产品序列以及产品序列的非白名单字段在 create、write、unlink 和批量写入中被拒绝。
- 合法企业序列仍可配置前缀、后缀、补零、增量和当前序号。
- 既有企业角色生命周期、撤权、公司及项目范围语义无回归。

## 历史治理 ACL 兼容登记

以下历史 ACL 属于现网治理身份兼容事实，由 `smart_construction_core` 和安全治理维护，
不得作为新菜单或新 Action 的授权依赖，也不得因新标准能力上线而删除：

| 历史 ACL XML-ID | 所有权和用途 |
| --- | --- |
| `access_sc_product_system_settings_config_admin` | 历史配置组与超级管理员治理链访问系统参数承载模型 |
| `access_sc_product_system_parameter_change_config_admin` | 历史治理身份只读审计系统参数变更事实 |
| `access_ir_sequence_sc_config_admin` | 历史配置治理身份保留产品业务序列维护兼容 |

新产品授权只引用 `group_sc_cap_business_config_admin`，并使用对应的三条标准 ACL、标准组
Record Rule 和模型写入保护。历史 ACL 与标准 ACL 分属两条身份路径，兼容事实存在不表示
新产品入口可以把历史组重新列为授权条件。

超级管理员治理组继续通过既有历史配置组继承链承载审计和治理职责。新产品入口不再引用
历史组，因此不会把历史组新增为授权条件。

## 验证责任

| 门禁 | 状态 | 入口 | 说明 |
| --- | --- | --- | --- |
| 身份与所有权 | required | preflight / run receipt | 绑定精确基线和候选 |
| 静态与增量 | required | `make ci.local.iteration` | 受影响静态、检查与产品事实范围 |
| 定向 ORM 正反例 | required | `verify.changed_tests.orm` | 标准/历史组、直接 RPC、批量、跨公司和越权序列 |
| 产品事实闭环 | required | `make verify.product.fact_closure.orm` | 安装事实与生成契约对账 |
| 远端四项 CI | required | exact-head PR | 绑定最终提交 |
| 部署与用户验收 | excluded | — | 本批不部署 |

## 本轮实测

- `verify.user_permission_view_contract_boundary.unit`：12 项通过。
- `verify.changed_tests.orm`：3 个受影响测试类、17 项通过，覆盖标准组、历史组、
  历史 ACL 双路径、合法字段、受保护字段、创建/删除、批量写入、跨公司和越权序列。
- `verify.product.fact_closure.orm`：唯一方法通过，安装后数据库事实与生成契约一致；
  业务 63、配置 8、固定 0、控件 2 个契约对账。
- `ci.local.iteration`：按 17 个改动路径选择 6 个目标，全部退出 0；包含产品事实闭环、
  产品配置工作台、系统参数目录、覆盖登记和验证车道守卫。
- 提交钩子刷新并核对复杂度预算与拆分队列两份受控派生报告；报告内容由仓库生成器产生，
  不承载新的产品事实。
- 运行态 ORM 回执未携带独立环境 readback，按运行索引规则显示为 `stale`；原始命令退出 0
  和非零结果仍保留在上面的日志中，最终合并资格继续由精确 HEAD 的四项远端 CI 决定。

## 未纳入本批的验证事实

- `verify.runtime_user_management.orm` 曾在一次诊断性尝试中执行：33 项中 1 项因既有
  `test_profile_only_payload_does_not_touch_account_or_authorization_facts` 仍发送已停用的
  `phone` 字段而报错。该测试及对应产品代码在本批没有改动，失败与序列边界无关，已从
  本批必需检查移除，不在本批修复。
- `verify.business_role.orm` 在运行中被主动取消：本批未修改企业角色、金额、公司或项目
  范围模型，按增量验证原则不保留整类回归结果，也不把它作为通过证据。

## 回滚

回退本分支即可恢复原菜单/能力组引用、序列 ACL、Record Rule、模型保护和测试；
本批不引入数据库迁移或持久数据变化。
