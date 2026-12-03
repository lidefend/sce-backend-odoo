# Local Test Shared Memory 01 / 2026-12-03

## 现象

`verify.approval.contract_closure.orm` 在一次可丢弃测试尝试中失败：

```text
psycopg2.errors.DiskFull:
could not resize shared memory segment
"/PostgreSQL.xxxx" to 33554432 bytes: No space left on device
```

随后 PostgreSQL 进入 recovery mode，产生 tearDown 连接错误。

## 根因

- 宿主工作盘仍有约 653 GiB 可用，宿主 `/dev/shm` 为 7.7 GiB 且使用率 0%。
- 测试数据库容器 `sc-local-test-8b3b841b24ad-db-1` 的 Docker
  `ShmSize` 是默认 64 MiB。
- 并行 `project_task` 查询需要约 32 MiB 的单个共享内存段；与其他 PostgreSQL
  共享内存和并行 worker 叠加后超过容器配额。

因此这是 `environment_defect`，不是产品测试失败，也不是宿主机磁盘不足。

## 修复

仅在 `docker-compose.test-isolation.yml` 的 `db` 服务中把 `shm_size`
提高到 `256m`。该 override 只由 worktree 隔离的 `local.test` 入口加载，
不影响 dev、sample、clean、acceptance 或 production 数据库。

测试断言、ORM 数据、并行查询配置和模板身份均保持不变。

## 验证

- `verify.local.development_lifecycle.unit`：78 项测试通过。
- `verify.ci.workflow.contract`：560 项测试通过，精确覆盖更新后的 test
  isolation overlay。
- 解析后的 test Compose 数据库配置为
  `db_shm_size=268435456`（256 MiB）。
- 重建后的隔离容器回读：
  `ShmSize=268435456 status=running health=healthy`。
- `verify.approval.contract_closure.orm`：3 个此前受 DiskFull 影响的真实 ORM
  用例全部通过。
- 测试载体：
  `sc_test_57dda2f829f3_686897b8f8e5`。
- `ci.local.iteration`：2 个受影响治理目标通过；有效回执
  `.runtime/frontend-dev-validation/executions/20261203T070651Z-2445108-33078614/receipt.json`。
- `make local.test.down`：停止本 worktree 的 disposable test carrier。

## 主线集成

PR #1114 已合并。最终源 HEAD
`f455062f87f433239742cd81b12f8d419b2f0637`，squash 合并提交
`298cf4831fa854498472531c7302999a3623fafa`。精确 HEAD 的四个 product
后端分片和 `managed_orm` 均成功；demo/acceptance 按策略跳过。当前批次完成
主线集成，未涉及部署或用户验收。
