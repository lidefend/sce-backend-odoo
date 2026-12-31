# DEV-DELIVERY-PERF-01 PR-01B 车道级遥测

状态：实现和离线验证完成，等待独立审阅。

归属 P4，基线为
`34d7c988b93aecb68e7612d985daef0b09afc989`。本批只为本地迭代建立真实
时间区间和失败归属，不优化或跳过产品事实闭环，不修改目标选择、执行顺序、模板身份、
数据库隔离或验证断言。

## 目标

PR-01A 已让本地增量回执保存 `deliveryCost`。本批继续补齐三个边界：

1. `ci.local.iteration` 的完整墙钟必须包含 Make 前置步骤、所有 recipe 和增量执行器；
2. 并行目标必须按真实 start/end 区间的并集计算墙钟，不能用目标耗时之和替代；
3. 失败责任、模板恢复/重建/克隆和锁获取时间必须形成可追溯字段，观测失败不得改变
   验证结论。

## 实现方式

- 外层 `ci.local.iteration` 通过受管包装器调用保留原命令的
  `ci.local.iteration.execute`，测量完整子进程墙钟并实时透传输出。
- 子进程使用独立进程组；包装器收到 SIGINT/SIGTERM 时把信号转发给整个子进程组，
  宽限期后升级终止并执行 `wait` 回收。
- 包装器或子进程因取消信号结束时统一记录 `cancelled`，不归入产品失败或验证工具
  失败；已经产生并出现在输出中的执行回执仍会关联，遥测写入失败不覆盖取消退出码。
- 包装器向现有 `lane.telemetry` 写入完整墙钟、状态和失败归属；遥测写入失败只输出警告，
  原进程退出码保持不变。
- lane 记录可选引用仓库内执行回执，旧记录无需迁移。
- 每个实际执行目标保存 epoch start/end；派生层计算区间并集，复用行不参与本次执行时间。
- 失败归属优先读取执行回执中的明确分类；没有回执的前置失败记为
  `validation_tool_defect`，启动命令不可执行记为 `environment_defect`。
- `local.test` 保留原 `template_and_clone_seconds` 总边界，新增互不混淆的
  `template_restore_seconds`、`template_rebuild_seconds`、
  `template_asset_publish_seconds`、`clone_seconds` 和锁获取时间。

## 当前边界

- 当前 `local.test` 使用非阻塞工作树锁；取得锁后记录获取耗时，锁冲突会立即阻断，
  不会把非阻塞尝试伪造成等待时长。
- 浏览器资源队列不属于当前 `ci.local.iteration` 执行路径。只有实际参与本地迭代的
  目标才进入区间统计；没有调用队列时，不填写虚构的排队时间。
- 所有时间字段只作观测，不用于选测、通过判定或自动重试。

## 验证

离线回归通过：

| 检查 | 结果 |
| --- | ---: |
| `make verify.lane.telemetry.unit` | 25 项通过 |
| `make verify.frontend.dev.incremental.unit` | 401 项通过 |
| `make verify.changed.odoo.tests.unit` | 93 项通过 |
| `make verify.baseline.iteration.execution.policy` | 24 项通过 |
| `make ci.local.iteration` | 通过 |

真实脏工作树样本中，外层包装器记录：

- 完整车道墙钟：148.572 秒；
- 内部增量执行器：138.245 秒；
- 增量执行器外部的 Make 前置与静态步骤：10.327 秒；
- 目标实际区间并集：136.458 秒。

目标记录时间为 136.457 秒，与区间并集相差 0.001 秒，是独立四舍五入造成的显示差异；
数据实现分别保存两者。此次样本没有实际 ORM 目标，因此模板操作列表为空；模板恢复、
重建、资产发布、克隆和锁获取字段由单测覆盖，待进入实际 ORM 迭代后形成样本。

首次接入时出现一个未登记的包装脚本路径，执行器正确返回
`validation_tool_defect`，外层包装器仍写出失败车道记录；补登记路径后同一入口通过，
证明遥测能暴露选测接线缺口且不会把工具失败误报为产品成功。

R1 新增真实进程测试覆盖：包装器 SIGINT、包装器 SIGTERM、子进程外部 SIGTERM 和普通
异常退出。测试确认信号会转发或识别、子进程被回收、取消记录没有失败归属、已有回执仍
可关联；普通异常退出保持失败状态，不误报为取消。
