# #1480 停用员工关注者读取精准验证闭环

## 身份与边界

- Branch: `audit/chatter-followers-1480-20270101`
- Base main: `b2ec15f461c104760589c33d80a408b303e3c64c`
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

## 主线同步

PR 检查期间主线由 `4ce6162f1` 前进到 `b2ec15f461`。已通过
`workspace.branch.merge-main` 的 start/finish 两阶段入口保留已发布提交历史，
生成无冲突的本地同步提交 `2fb4bf88d34cf19f021d856055364aedb3bdef06`。

主线同时更新本地测试运行器，因此只重跑真实受影响的两项：同步后的
`verify.product.fact_closure.orm` 为 1/1 PASS，
`verify.agent.ledger.unit` 为 18 tests PASS；其余四项输入未变，继续复用。

未修改产品运行码、ACL、记录规则、数据库或部署环境。
