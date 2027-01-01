# #1495 材料进场验收实际数量运行态验收

## 身份与边界

- Branch: `audit/material-actual-1495-runtime-20270101`
- Base main: `8b6ce5f1798e78ca2644bdab30e97276df2f0c6d`
- Formal Product Layer: P1 construction industry standard product
- Layer Target: 材料进场验收本次实到、合格、拒收及分批来源数量
- Module: `addons/smart_construction_core`
- Runtime: existing governed `local.dev / sc_dev_demo`
- Exclusions: #1496 库存全链、ACL/规则放宽、手工回填展示字段、生产部署

产品修复已随材料联合批次 PR #1511 合并到当前主线。本迭代只完成合并后运行态
复验，并把可复用的 P4 验收入口与治理登记发布为主线工具；不再次修改 P1 产品代码，
不写入持久业务样本，不扩大公司或角色范围。

## 运行态身份与受管准备

在所有者授权的持久 `local.dev / sc_dev_demo` 范围内执行：

1. `make local.dev.snapshot` 创建并校验恢复点
   `artifacts/local-dev/snapshots/20261231T222321Z`；数据库 dump SHA-256 为
   `b24b19f78f7b919c670fd54b3db2e5de6f61f636e2074d49c47b0b9cc9e26dc9`，
   filestore SHA-256 为
   `082a84ab79490caa1f7c5a989ad3e79e969a0b8e4e071819f04c947571aa00ec`。
2. `make local.dev.frontend` 构建当前源码 `8b6ce5f1798e78ca2644bdab30e97276df2f0c6d`，
   前端构建 SHA-256 为
   `2eae4efa4854e542e2a24c845203772cf45c406cc02c84abbc9599163498bc06`。
3. `make local.dev.up` 重绑受管服务；`make local.dev.upgrade MODULE=smart_core
   CODEX_NEED_UPGRADE=1 CODEX_MODULES=smart_core` 完成依赖闭包、数据库迁移和
   Demo authority 校验，未要求二次升级。
4. `make local.dev.health` 返回 PASS，运行身份为
   `sc-local-dev / sc_dev_demo / 18081/t/demo`。

原始日志：

- `.runtime/material-1495/local-dev-snapshot.log`
- `.runtime/material-1495/local-dev-frontend-main.log`
- `.runtime/material-1495/local-dev-up-main.log`
- `.runtime/material-1495/local-dev-upgrade-smart-core-r2.log`

## 保留样本

- 普通物资经办：`mat1`，UID 11；持有
  `smart_construction_core.group_sc_cap_material_user`，不持有物资主管能力。
- 采购单：`P00020`，ID 20，项目 ID 3，供应商 ID 12。
- 目标采购行：ID 34，产品 ID 7，编码 `UAT57163491`，采购数量 100，原生已收 60。
- 既有已验收单据：`MA2600001` / ID 2 与 `MA2600002` / ID 3。
- 浏览器前后业务指纹均为
  `f53e8992658b860895732a2938ee6ad5f77dd13598757f982ced5a17803abb57`。

## 正式浏览器验收

唯一登记入口：

```text
make ENV=dev ENV_FILE=/home/lidefend/workspace/sce-backend-odoo/.env.dev \
  EXPECTED_HEAD=8b6ce5f1798e78ca2644bdab30e97276df2f0c6d \
  verify.local.dev.material_acceptance_1495
```

探针以真实 `mat1` 登录，从正式导航“材料进场验收”进入新建表单并选择 `P00020`。
选择只触发原生 onchange；探针不点击保存或提交，只读取正式控件：

```json
{
  "planned_qty": 100,
  "received_qty": 0,
  "accepted_qty": 0,
  "rejected_qty": 0
}
```

- 结果：PASS。
- 正式入口和动作：菜单 ID 495 / 动作 ID 623 / `sc.material.acceptance`。
- 页面恰好生成一条验收明细，采购品项控件值为 `UAT57163491`。
- 浏览器未观察到数据 mutation、失败 intent 或控制台错误。
- 前后业务指纹一致，采购单与既有验收样本未改变。
- 结论：第二次验收保留原采购计划数量 100，但本次到场、合格和拒收均从本次事实
  默认为 0，不再误填首批或原订全量。

权威回执：

- `.runtime/material-1495/browser/receipt.json`
- `.runtime/material-1495/browser/screenshots/01-purchase-order-defaults.png`
- `.runtime/agent-runs/MATERIAL-ACTUAL-ACCEPTANCE-1495-RUNTIME-20270101/material_acceptance_runtime.json`

## 本地验证

- 探针语法、shell 语法、目标解析器编译及三个治理 JSON 解析：PASS。
- `verify.verification.lane_coverage`：PASS，77 tests OK；新入口使零执行引用
  登记从 638 增至 639，已同步审核后冻结计数。
- `verify.frontend.dev.incremental.unit`：PASS，401 tests OK。
- `verify.ci.path_ownership.unit`：PASS，37 tests OK。
- `verify.agent.ledger.unit`：PASS，18 tests OK。
- `ci.delivery.freeze.prepare`：PASS，生成报告与内容绑定检查均当前。

原始日志位于 `.runtime/material-1495/`，对应 run receipt 均由
`make agent.run.record` 生成且当前为 `reusable`。远端 PR 集成与主线发布资格
仍分别由精确 HEAD 必需检查和定时主线车道负责，不能用这些本地证据替代。

## P4 发布面

本次发布只包含已通过的 P4 浏览器探针、目标解析器、受管 Make 入口、路径归属、
增量选测、验证车道登记和本记录。探针以正式组件发出的行级验证目标读取四类数量，
不修改产品契约或前端运行码。

本地定向验证和目标保护 PR 的精确 HEAD 必需检查完成后，才可合并本工具提交；
合并与 #1495 issue 关闭不构成生产部署或整体产品交付。
