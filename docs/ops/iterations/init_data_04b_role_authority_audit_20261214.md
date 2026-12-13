# INIT-DATA-04B-01 企业角色授权事实盘点

## 批次目标

在不修改产品授权的前提下，从现有产品角色目录、SC 角色组、ACL、Record Rule、菜单/Action、
审批岗位映射和受管企业开通代码中构建完整授权矩阵，评估业务配置管理员的两条全业务继承路径，
并完成 18 个候选企业角色的可实现性分类。

## 前置集成

INIT-DATA-04A 岗位模板已通过 PR #1263 合并：

- Source head：`c229b09ac38d847d36df3993b45cf8e218734259`
- Squash/main：`8ee4d4c46c811e9dba22a807c9144f1c45cbbfec`
- Exact-head CI：13 success、4 skipped、0 failed
- Daily main worktree 已同步到同一提交并保持 clean

## 责任层

- Formal Product Layer：P1 construction industry role configuration facts
- Module：`smart_construction_core`
- Standard data：产品默认角色、角色组、能力组和审批岗位声明
- Tenant data：企业角色分配、项目范围和用户有效授权
- 本批只读：不修改角色、原生组继承、ACL、record rule 或审批机制

## 提取方式

新增只读提取器：

`scripts/audit/build_role_authority_matrix.py`

数据直接来自：

- `formal_business_product_menu_policy_v1.json`
- `sc_role_groups.xml`
- `sc_role_entry_groups.xml`
- `sc_capability_groups.xml`
- `ir.model.access.csv`
- `ir.rule` XML 声明
- `ir.ui.menu`、`ir.actions.act_window` 和产品菜单声明
- `approval_policy.py`
- `business_role.py`
- `daily_runtime_tenant_customer_bootstrap.py`

生成文件：

- `docs/audit/init_data_04b/role_authority_matrix.json`
- `docs/audit/init_data_04b/role_authority_matrix_summary.csv`
- `docs/audit/init_data_04b/candidate_role_feasibility.csv`
- `docs/audit/init_data_04b/role_authority_audit.md`

## 核心结果

- 产品默认角色：12
- SC 角色组：22
- 候选企业角色：18
- 静态事实来源摘要：`388d24ccb1de3efd6455b2e2be6a5341ee717e962f854314b373e56b1551f795`

业务配置管理员当前闭包为 68 个组、41 项业务能力、264 个模型权限。

### 两条全业务继承路径

1. `group_sc_role_business_admin` → `group_sc_business_full` → `group_sc_cap_business_full`
2. `group_sc_cap_business_config_admin` → `group_sc_cap_business_full`

单独移除任一条路径均不损失能力或模型权限，因为另一条路径仍提供全业务能力包。

同时移除两条路径后：

- 闭包降至 11 个组
- 业务能力降至 2 项
- 模型权限降至 79 项
- 丢失 39 项经营能力和 185 个模型权限
- 项目、合同、成本、财务、税务五个经营中心退出默认可见面
- 配置中心保持可见

`group_sc_cap_data_read` 仍保留在最小配置闭包内，是否与 D03“不默认授予全企业经营数据查看”
冲突，需要产品裁定。

### 配置管理员最小能力

最小配置闭包仍具备：

- 部门维护：查询、修改、创建、删除
- 岗位维护：查询、修改、创建；无删除
- 员工档案：查询、修改；创建通过受控用户档案服务
- 用户账号：查询、修改、创建；无删除
- 企业角色及版本：查询、修改、创建、删除
- 用户角色分配：查询、修改、创建、删除
- 项目数据范围：查询、修改、创建；无删除
- 审批策略：查询、修改、创建、删除
- 审批岗位：查询、修改、创建；无删除

### 高风险发现

源码中的企业角色分配流程具备以下检查：

- 操作者具有业务配置管理能力
- 目标用户在受管人员范围
- 角色版本已发布
- 角色调整进入受控预览和可选审批

但未发现以下授权上限：

- 授予角色不得超过操作者自身可分配或自身有效授权
- 禁止操作者向本人分配更高权限角色

源码事实表明，业务配置管理员存在向本人分配产品默认高权限角色的潜在路径。该结论来自源码检查，
未实际执行提权。实施角色治理前必须关闭此边界。

### 首个配置管理员

受管企业开通脚本会按企业开通配置显式设置初始管理员的组根，并导入产品默认业务角色。
产品默认角色导入本身不分配真实人员，也不自动任命配置管理员。

### 18 个候选角色

- 现有能力完整，可直接交付：8 个
- 现有能力可以组合：10 个
- 缺少明确行业能力：0 个
- 无实际业务办理面：0 个

“经营主管”需要组合经营经办和合同审核能力；其余物资、采购、合同、结算、财务和客商角色已有
底层能力组，但尚未全部纳入产品默认角色目录。

## 未闭合边界

- 两个 Odoo `account` 原生菜单没有在本仓库 XML 中解析到定义，未计入静态可见菜单。
- `analytic`、`purchase`、`stock` 的部分外部组不在本仓库中出现，保留为外部组引用。
- 可见中心和场景是按 menu/action 组约束推导的静态候选面，不是浏览器实测结果。
- Record Rule domain 原样保留在机器矩阵中，文本标签仅作辅助分类。

## 验证

| 层 | 入口 | 结果 |
| --- | --- | --- |
| Local targeted | `make verify.init_data.role_authority_matrix.audit` | PASS，确定性重跑摘要一致 |
| Local targeted | `make verify.ci.path_ownership.unit` | PASS，33 tests |
| Local targeted | `make verify.agent.ledger.unit` | PASS，18 tests |
| Local targeted | `make verify.docs.links` | PASS，5 tests |
| Local targeted | `make ci.local.iteration` | PASS，5 个受影响目标 |
| Remote integration | exact-head required PR CI | pending |
| Scheduled release | excluded | 本批不选择发布版本 |

本批不运行数据库安装、用户登录、浏览器导航、产品事实闭环或初始化安装审计，因为产品运行源码和
数据库事实均未变化。

## 当前状态

矩阵、报告和台账验证已完成，待发布独立审计 PR。未修改 Practice、未合并、未部署，
不宣称用户验收。
