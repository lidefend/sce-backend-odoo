# PR Backlog Triage 01 / 2026-12-03

## 目标

把仓库的 15 个 open PR 整理为“一个当前候选 + 已封闭历史积压”：

- 关闭 14 个已陈旧、冲突或被后续实现取代的历史 PR；
- 保留每个 PR 的源分支和精确 HEAD，不删除远端或本地分支；
- 在任何远端关闭前，生成并验证包含全部候选对象的恢复 bundle；
- 保持 #1107 `CONTRACT-REVALIDATION-01` 开放，完成本批后从当前 main
  重新进入该产品专题。

## 分类依据

2026-12-03 对 main `a6d08ed7def9f844e7ea767d7f8c8fb786ef9035` 的只读盘点：

| PR | 分支 | 当前判断 |
|---|---|---|
| #851 | `fix/closed-pr-salvage-20261109` | 后续治理、动作和前端收敛已接管；原分支冲突 |
| #866 | `fix/scheduled-ci-performance-20261110` | 后续性能与 CI 收敛已接管；原分支冲突 |
| #895 | `audit/capability-explorer-05-d03-20261116` | 历史审计记录；后续能力实现已推进 |
| #896 | `audit/entitlement-01-20261116` | 历史只读审计；后续权限与能力工作已推进 |
| #897 | `audit/cp00-20261116` | CP-00 调研已由后续能力产品化路径吸收 |
| #902 | `audit/native-scene-01-a01-a04-20261116` | 由 #904/#905 及后续 Native Scene 实现链继续 |
| #903 | `audit/native-scene-01-b-semantic-conversion-20261116` | 由 #904/#905 及后续 Native Scene 实现链继续 |
| #931 | `audit/frontend-contract-business-journey-research-20261118` | 研究输入已被后续前端契约交付吸收 |
| #960 | `fix/frontend-delivery-performance-20261122` | 后续启动与性能修复已接管 |
| #962 | `fix/mainline-performance-02-scene-facts-20261122` | 后续 system.init 与性能收敛已接管 |
| #965 | `audit/fe-expression-03b-cross-page-20261122` | 后续 FE-EXPRESSION-03B 实现已推进 |
| #1020 | `audit/verify-system-closeout-01-20261127` | 由 #1024/#1037 后续验证体系修复继续并完成 |
| #1028 | `audit/contract-execution-boundary-20261127` | 后续原生视图、QWeb 与执行边界审计已接管 |
| #1070 | `feature/p1-native-view-frontend-main-afd7720d` | 后续 Native View、QWeb、Contract V2 交付已接管 |

这些 PR 均与当前 main 冲突，且没有有效 review。它们不能作为直接合并候选；
关闭 PR 不删除分支，也不声称其中任何研究或失败候选已经合并。

## 执行约束

- 关闭清单必须绑定 PR 编号、分支、完整 HEAD、当前 main 和 owner authorization。
- Dry-run 先验证全部条目；任一身份漂移、跨仓、Base 变化或对象缺失都必须整体拒绝。
- Apply 模式要求 manifest SHA-256、恢复 bundle 和明确确认短语。
- 恢复 bundle 在任何 `gh pr close` 之前创建、校验并记录 SHA-256。
- 关闭后逐个回读 `CLOSED` 和原 HEAD；分支引用保持不变。
- #1107 不进入本清单，继续保持 open。
- 批量模式复用已登记的 `pr.close.superseded` 受管入口；单 PR 替换关闭路径保持不变。

## 本地验证

- `verify.pr.close.superseded`：15 项单元测试通过。
- `verify.frontend.dev.incremental.unit`：336 项测试通过。
- `ci.local.iteration`：通过，覆盖账本、分支治理、路径 ownership、
  verification-lane coverage、工具单测和增量选测。
- 真实 dry-run：14 个历史 PR 全部匹配分支、HEAD 和 Base；
  PR #1107 保持 open；未调用任何关闭命令。
- 恢复 bundle 演练：14 个精确 HEAD 全部可读取、
  `git bundle verify` 通过，临时恢复 ref 在结束后为空。

清单 SHA-256：
`c4a2c8c0b54b53caadc0ae3acfb8b9c252fc550e3c2b4396386803cd43b27176`。

## 主线应用与最终回读

工具 PR #1110 在源 HEAD
`e505d0765bf041396e5a6606084c5d0bc18fed97` 上通过四项必需检查，
由独立身份 `Leedefend` 提交 APPROVE，并 squash 合并为
`10c332861a5d876eef9ce8eddf60bd6e37ac89a2`。

从该 main 执行 apply 后：

- 14 个历史 PR 已关闭：851、866、895、896、897、902、903、931、960、
  962、965、1020、1028、1070。
- 全部关闭回读保持原 HEAD、原分支和 `main` Base。
- 14 个远端源分支均仍存在，没有删除任何分支。
- 恢复 bundle 已验证，包含全部 14 个 HEAD，SHA-256 为
  `bb77988df5ee65940314700b6eff6a0071f465f19ba4ae850792fb414126256c`。
- 最终 open PR 清单严格为 `[1107]`。

## 当前状态

PR 积压清理完成，仓库现在只有一个开放候选 #1107。
后续从当前 main 继续 `CONTRACT-REVALIDATION-01`，不再保留已清理 PR 的活动索引。
本批未执行版本发布、部署或用户验收。
