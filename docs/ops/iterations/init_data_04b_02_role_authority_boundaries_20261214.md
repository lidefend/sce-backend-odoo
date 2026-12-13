# INIT-DATA-04B-02 企业业务角色授权边界与用户导入模板

## 批次目标

在现有企业业务角色分配、批量调整和审批执行链上补齐企业可分配边界，同时交付一个由
原生命令入口可直接下载、也可直接用于企业自有人员导入的 `res.users` CSV 模板。

## 责任层

- Formal Product Layer：P1 construction industry enterprise role authority and user-maintenance facts
- Module：`smart_construction_core`
- Standard facts：角色授权边界、受控身份排除、用户导入字段结构和标准岗位参考值
- Tenant facts：企业真实用户、部门、岗位选择、公司范围和业务角色分配
- Underlying native mechanisms：`res.users`、`res.groups`、ACL、record rules、tier validation 和 `base_import`

## 产品裁定

1. 业务配置管理员可以为本企业其他人员分配正常企业业务角色，不要求其本人先拥有对应业务办理能力。
2. 普通企业流程不得向本人新增业务角色，也不得通过角色版本调整向本人增加权限。
3. `system_admin`、`experience`、`business_full`、平台技术组、体验身份和受限专项身份不进入普通企业分配面。
4. 审批完成后必须重新核验发起人的当前配置授权；发起人已失权时不得应用已批准的用户授权。
5. 用户导入模板同时是标准字段事实和企业自有数据导入模板。模板不得包含虚构用户、密码或角色授权。
6. `PM-001` 等标准岗位模板导入后，可作为用户导入的岗位参考值；企业仍按实际情况建立部门和选择岗位。

## 标准参考数据与用户导入模板

岗位模板和用户模板遵循同一条事实边界：

- 标准参考数据提供可直接采用的字段结构、岗位编码、岗位名称、职责和任职要求。
- 企业自有 CSV 使用同一用户模板导入真实账号、联系方式、部门、岗位和在职状态。
- 标准产品不预置虚构员工、用户、密码或企业授权，因为这些属于企业经营事实。
- 模板不承载角色授权；账号建立后通过现有企业角色分配和审批链办理。
- 初始密码只通过受控运行时上下文提供，不进入标准模板或导入文件。
- 产品事实闭环中的两名用户及联系方式只存在于可回滚测试事务；public guard 误报按精确
  规则、路径和完整 Git blob SHA 登记为合成夹具，不豁免目录或当前文件后续变化。

## 变更范围

- 企业角色分配创建、激活和本人变更边界。
- 审批完成后由发起人上下文执行授权的失败回读。
- `res.users` 原生导入模板入口及标准 CSV 字段结构。
- 现有唯一产品事实闭环中的角色授权、受控身份、用户导入和标准岗位复用验证。

## 明确不做

- 不实施业务配置管理员降权。
- 不创建 04B-04 的 18 个默认企业业务角色。
- 不修改 ACL、记录规则、权限组继承或审批引擎。
- 不修改前端运行时。
- 不执行历史数据迁移、不修改 Practice、不部署。

## 验证责任

| 层 | 入口 | 状态 |
| --- | --- | --- |
| Local L1-L2 | `make verify.product.fact_closure.orm` | PASS，1 test，0 failed |
| Local L1 | `make verify.agent.ledger.unit` | PASS，18 tests |
| Local L1 | `make verify.docs.links` | PASS，5 tests |
| Local orchestration | `make ci.local.iteration` | PASS，3 个登记检查复用，静态选测规划无阻断 |
| Generated evidence | `make ci.delivery.freeze.prepare` | PASS，生成证据预检一致 |
| Remote integration | exact-head required PR CI | not_run |
| Scheduled release | scheduled mainline CI | excluded |

## 当前状态

实现和本地定向检查已完成。唯一产品事实闭环同时声明并满足
`database_installation` 与 `installed_facts_to_generated_contract`；原始日志为
`.runtime/init-data-04b-02/product-fact-closure.log`。

当前阶段为批次本地验证完成，主线尚未集成、目标环境未部署、用户交付未验收。
