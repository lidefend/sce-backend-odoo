# INIT-DATA-04A 建筑企业标准岗位模板

## 批次目标

基于原生 `hr.job` 交付 32 条可选建筑企业参考岗位，提供稳定编码、中文名称、专业岗位职责
和任职要求。标准企业仍不预制岗位、部门、员工、用户、角色或审批人。

## 前置裁决

INIT-DATA-04 审计 PR #1262 已通过产品评审和受保护合并：

- Review source head：`a0f92957ec557109059a5f7af56f80dd2cf85b3f`
- Main / squash commit：`eb597c1a181085472059fc2f4b1a833a9e74767f`
- Exact-head CI：10 success、5 skipped、0 failed

产品裁定 D01-D08 已批准，本批只实施 D01 的岗位模板部分。

## 责任层

- Formal Product Layer：P1 construction industry organization facts
- Module：`smart_construction_core`
- Standard data：可选行业岗位参考模板
- Tenant data：企业实际岗位、部门、员工、用户和授权
- Why here：岗位职责和任职要求属于建筑行业 P1 主数据语义；模型、导入和权限继续复用 Odoo 原生能力

## 交付内容

1. 新增 `sc_job_reference_template.csv`，包含 32 条岗位。
2. 岗位编码覆盖 GOV、OPS、PM、ENG、QAS、COM、SUP、FIN、HR 九类专业领域。
3. 每条岗位职责说明实际工作内容、主要交付成果和责任范围。
4. 每条任职要求说明建议专业背景、业务能力和适用资格核验边界，不虚构强制资质。
5. 模板不绑定部门、员工、用户、业务角色、权限组、审批人或项目。

## 实施边界

- 不修改 `hr.job` 模型结构。
- 不把模板加入标准安装的强制数据加载。
- 不修改企业业务角色目录。
- 不修改权限组、ACL、记录规则或审批机制。
- 不新增岗位与权限自动映射。
- 不修改前端通用运行时。
- 不执行历史迁移，不修改 Practice，不部署。

## 验收设计

唯一产品事实闭环覆盖：

- 模板 32 行、32 个唯一岗位编码、九类专业领域。
- 每行四个必填字段完整，职责和任职要求具有实质内容。
- 现有原生岗位菜单、Action、表单和 Contract V2 可交付岗位字段。
- 使用现有 `ApiDataImportHandler` 实跑全部 32 行。
- 所有岗位归属当前公司，部门为空。
- 同幂等键重放返回原结果。
- 换幂等键重复导入由公司内岗位编码唯一约束拒绝，记录仍为 32 条。
- 导入前后部门、员工、用户、权限组、企业业务角色和角色分配数量不变。

## 验证

| 层 | 入口 | 结果 |
| --- | --- | --- |
| Local targeted | `make verify.product.fact_closure.orm` | PASS，1 test，0 failed |
| Local targeted | `make verify.init_data.fact_inventory.static` | PASS，17 tests，5,336 facts |
| Local targeted | `make verify.init_data.standard.orm` | PASS，4,771 record facts，`hr.job=0` |
| Local targeted | `make verify.init_data.demo.orm` | not_run，可选模板不参与 Demo 安装，复用既有安装事实 |
| Local targeted | `make verify.agent.ledger.unit` | PASS，18 tests |
| Local targeted | `make verify.docs.links` | PASS，5 tests |
| Remote integration | exact-head required PR CI | PASS，13 成功、4 跳过、0 失败 |
| Scheduled release | excluded | 本批不选择发布版本 |

## 当前状态

纯模板和数据事实变化不重复重建 Demo 数据库。Demo 安装事实沿用此前有效证据；本次中断的
Demo 重建在模块安装完成前已由受管审计入口清理其隔离数据库。未修改 Practice。

标准库审计确认标准安装仍不创建企业岗位或部门；唯一产品事实闭环确认可选模板通过真实
导入链路进入当前公司。静态事实来源摘要为
`fc90f8327834969fc9e15fb53388cff8b595df844ebd1327a780ce45922e7dca`。

本批已通过 PR #1263 合并为 `8ee4d4c46c811e9dba22a807c9144f1c45cbbfec`。Daily main 已同步，
批次台账关闭；未部署，不宣称用户验收。
