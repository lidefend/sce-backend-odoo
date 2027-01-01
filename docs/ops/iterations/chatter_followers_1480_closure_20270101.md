# #1480 停用员工关注者读取精准验证闭环

## 身份与边界

- Branch: `audit/chatter-followers-1480-20270101`
- Base main: `4ce6162f15b9719ca6ec4c99e0a97383c7d1c96f`
- Formal Product Layer: P4 verification tooling and governance closure
- Exclusions: 产品运行码、ACL、记录规则、数据库迁移、生产部署

## 产品事实

#1480 已由主线提交 `798c4ce9e` 修复。`ChatterFollowersListHandler` 在默认活跃
范围拒绝后仅对读取显式尝试 `active_test=False`，保留原生读取 ACL、记录规则、
伙伴规则和公司范围；停用记录不广告关注写操作，更新请求继续被拒绝。

现有 `test_chatter_followers_boundaries.py` 覆盖活跃目标、停用读取、公司范围、
读取 ACL、记录规则、伙伴规则与更新拒绝。本批只新增受管精准入口及选择登记，
不修改产品行为。

## 验收结果

- `verify.smart_core.chatter_followers.unit`：8 tests PASS；入口已纳入
  `ci.professional.backend.shard-verify`。
- 路径归属将 `chatter_followers.py` 与边界测试登记为 `backend_runtime`，
  精准绑定 followers 单元目标。
- 增量规划器与对应测试确认两个文件都会选择
  `verify.smart_core.chatter_followers.unit`。
- `verify.ci.path_ownership.unit`：38 tests PASS。
- `verify.frontend.dev.incremental.unit`：401 tests PASS。
- `verify.ci.workflow.contract`：768 tests PASS。
- `verify.product.fact_closure.orm`：1/1 PASS。
- `verify.agent.ledger.unit`：18 tests PASS。
- `make ci.delivery.freeze.prepare`：PASS；只刷新两份由源码行数派生的复杂度报告。

未修改产品运行码、ACL、记录规则、数据库或部署环境。
