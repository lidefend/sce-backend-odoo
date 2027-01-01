# #1496 项目材料原生库存执行运行态闭环

## 身份与边界

- Branch: `audit/material-stock-1496-runtime-20270101`
- Base main: `d16ce79a441a9abdafffa2acc937d8168c63fa22`
- Formal Product Layer: P1 construction industry standard product
- Layer Target: 项目材料调拨、领用、退库的原生库存执行与项目消耗
- Module: `addons/smart_construction_core`
- Exclusions: #1498 与开放 PR #1509、ACL/规则放宽、手工回填展示字段、生产部署

相关 P1 实现已随 PR #1511 合并进当前 main。本迭代不再次修改产品运行码；它以当前
主线的一次性安装态、持久 `local.dev / sc_dev_demo` 正式浏览器证据和已授权库存流程
关闭 #1496，并发布对应的 P4 验收入口与证据。

## 运行身份与恢复点

- 服务：`sc-local-dev / sc_dev_demo / 18081/t/demo`
- 源码：`d16ce79a441a9abdafffa2acc937d8168c63fa22`
- 前端构建 SHA-256：`538c223a8a260dfcf20d2b4d679086b1dd6414b6b9749544ab19f1523d4b88ba`
- 快照：`artifacts/local-dev/snapshots/20270101T002633Z`
- 数据库 dump SHA-256：
  `6b7e8c294657a0b15318d97396a9b8bce59f07e3ef3e432a57954add4724d49f`
- filestore SHA-256：
  `082a84ab79490caa1f7c5a989ad3e79e969a0b8e4e071819f04c947571aa00ec`

库位 `WH/库存`（ID 8）在授权前原生数量 60、项目材料权威对账数量 60，但状态为
`ordinary`。受管库存管理动作将其从 `ordinary` 经 `pending` 激活为 `protected`，
前后原生数量均为 60、预留为 0。

## 安装态验证

在精确主线 `d16ce79a4` 的一次性 `sc-local-test` 载体执行：

```text
make verify.material.stock_outbound.orm
```

结果：PASS，7/7。覆盖原生调拨、领用、项目退库、成本反转、并发保量、受保护储位
发放、普通库存切换和原生盘点。

## 正式浏览器验证

`demo_full` 从正式“材料出库”入口新建未保存的“领用出库”草稿，选择城东片区安置房
项目、My Company 仓库和受保护 `WH/库存`，在“材料明细”中按 `UAT57163491` 搜索并
选中同一原生商品。材料档案不是领用必填项。

结果：PASS。页面只有一条未保存明细，未发出 create/write/unlink mutation，未出现
失败 intent 或控制台错误，操作前后采购和库存业务指纹不变。

证据：`.runtime/material-1496/browser/receipt.json`。

## 持久 Demo 库存闭环

所有者授权后，在单个受管事务中由真实物资主管 `demo_full` 完成；只有全部断言通过
才提交：

| 动作 | 单据 | 结果 |
| --- | --- | --- |
| 中央仓调拨现场仓 40 | `MO2700008` / picking 11 | issued |
| 现场仓项目领用 30 | `MO2700009` / picking 12 | issued |
| 中央仓项目领用 5 | `MO2700010` / picking 13 | issued |
| 原现场领用退库 5 | `MO2700011` / picking 14 | issued |
| 现场余料调回中央仓 4 | `MO2700012` / picking 15 | issued |
| 现场仓超量领用 12 | `MO2700013` | 服务端拒绝；approved 且无 picking |
| 中央仓调回现场仓 4 | `MO2700014` / picking 17 | issued |

最终回读：

- 中央仓 15、现场仓 15；采购单 `P00020` 原生已收仍为 60。
- 项目消耗台账 3 行，累计数量 30；原现场领用行 `returned_qty=5`。
- 退库移动保留 `origin_returned_move_id`；项目成本按原领用成本冲减。
- 重复确认中央领用 5 返回同一 picking，库存和台账不重复变化。
- 超量领用拒绝后，库存、成本、picking 和估值均恢复到操作前。
- 六张已出库单均绑定 `done` 原生库存移动；三个领用/退库移动均有原生估值层。
  当前 UAT 商品标准价为 0，因此估值金额为 0，但数量、方向和成本反向事实成立。
- 中央仓和现场仓的项目材料候选均精确为商品 `UAT57163491`，未混入其他库存商品。

流程日志：`.runtime/material-1496/flow.log`。
独立回读：`.runtime/material-1496/readback.log`。

## 本地验证与收口

- 探针、受管脚本和回读器语法检查：PASS。
- `verify.verification.lane_coverage`：PASS，77 tests OK；三个公开入口及受管内部
  子目标已显式登记。
- `verify.frontend.dev.incremental.unit`：PASS，401 tests OK。
- `verify.ci.path_ownership.unit`：PASS，37 tests OK。
- `verify.agent.ledger.unit`：PASS，18 tests OK。
- `ci.delivery.freeze.prepare`：PASS，生成报告与内容绑定检查均当前。

安装态 7/7、浏览器选择和持久库存闭环均已通过。P4 脚本、路径分类、增量选测和
验证车道登记经精确 HEAD 必需检查进入主线；合并不改变本次已验证的最终
15/15/30 样本。
