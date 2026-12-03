# Published Merge Commit Range 01 / 2026-12-03

## 问题

`workspace.branch.merge-main` 用于保留已发布 PR 历史并把当前 main 合入候选。
该入口会传入 `--allow-extended-history`，但验证器把 extended 路径的
“至少 13 个责任提交”下限同时应用到了 published merge。

PR #1107 从 Base 到 HEAD 只有 8 个提交，因此在任何实际 Git 操作前被拒绝：

```text
extended responsibility commit count must be within 13..64
```

这会阻止短小的已发布分支使用唯一允许的历史保留同步路径。

## 规则修正

- 普通 extended rewrite：继续要求 13..64 个提交。
- 已发布历史 merge：允许精确的 `1..64` 个提交。
- 两种模式都继续要求精确 `EXPECTED_COMMIT_COUNT`。
- 精确 main、远端源 HEAD、open PR 和恢复 bundle 校验保持不变。
- `workspace.branch.merge-main` 支持从治理工作树通过
  `WORKSPACE_BRANCH_SYNC_ROOT` 操作目标发布工作树，使修复本身不必先进入
  待同步候选。

## 验证

已执行：

- 一提交的 published merge 在 extended 参数下通过验证。
- 一提交的普通 extended rewrite 仍被拒绝。
- published merge start/finish 保留两个精确父提交。
- `verify.workspace.branch.sync-main`：61 项测试通过。
- `ci.local.iteration`：通过。

## 主线集成

PR #1112 已合并。源 HEAD
`7c8f8462c90276e1c22614917c73a53f87bc4f2d`，squash 合并提交
`c3b87a3c6efb322008b7dc1b114180fdcb571f7b`。当前批次完成主线集成；
未涉及部署或用户验收。
