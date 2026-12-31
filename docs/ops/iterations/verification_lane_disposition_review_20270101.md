# 验证车道 disposition 到期复核（2027-01-01）

## 范围

`audit.verification.lane_coverage.check` 在 2027-01-01 阻止提交，原因是
`scripts/audit/verification_lane_dispositions.json` 中有 35 条既有登记在
`2026-12-31` 到期。它们是 2026-12-31 前冻结的网关外运行面，不涉及产品配置、
审批运行或 PC-04-R2。

本批复核这些登记继续保留的依据、更新复核期限，并重新冻结当前静态测量：

- disposition、owner 或原因；
- 任何 Make、脚本、产品、前端或授权事实；
- 任何目标的接线、退役或功能验收状态。

## 复核结果

当前静态测量仍确认这 35 个目标不属于常驻验证车道，因此维持原来的按需登记：

| disposition | 数量 | 保留依据 |
| --- | ---: | --- |
| `ops_runbook` | 16 | 依赖明确环境、写租约、确认或恢复门禁，不能由无目标环境的 CI 自动执行 |
| `local_diagnostic` | 7 | 只服务持久本地开发载体的诊断、状态或恢复入口 |
| `browser_acceptance_probe` | 4 | 受管浏览器验收或增量选测入口，动态选择不能由静态矩阵展开 |
| `demo_runbook` | 2 | 受管 demo 场景重置与推进入口，仅由 demo 迭代运行手册调用 |
| `diagnostic_cli` | 2 | 只读能力发现探针，面向上线前按需诊断 |
| `ops_tooling` | 2 | 运维人员使用的集成与数据库生命周期入口 |
| `history_probe_runbook` | 1 | 保留在运行手册中的历史探针，尚未到退役或接线裁决点 |
| `product_tooling` | 1 | 产品配置能力清单守卫，由产品运行手册按需调用 |

35 条登记分别属于 `platform-team`（27）、`demo-team`（6）和
`construction-product`（2）。没有登记因本次复核被删除、改类或扩大为自动通过。

## 处置与验证

将上述 35 条登记的 `review_by` 从 `2026-12-31` 更新为 `2027-03-31`，保留每类
已有的触发条件作为真正复核依据；日期只是硬期限，不代表这些目标获得功能验收
能力。

经授权的 `--write-baseline` 同步刷新了既有测量字段：定义目标
`2696 -> 2703`、未从锚点到达目标 `2402 -> 2409`；零引用目标允许上限
`638 -> 637`，并移除已不再处于零引用集合的
`verify.frontend.cost_code.hierarchy.browser` 冻结身份。计数变化没有增加允许额度；
各项登记遗漏、过期和不一致仍必须为零。

验证入口：

- `python3 scripts/audit/verification_lane_coverage.py --check`
- `python3 -m unittest scripts.audit.test_verification_lane_coverage`

本治理变更先于并独立于 PC-04-R2 产品提交存在。回滚本提交会同时恢复登记复核期限
和重新冻结前的基线；不会触碰任何产品、脚本接线或审批事实。
