# #1498 旧草稿 PR 运行时载体清理

## 身份与边界

- Branch: `audit/retire-1498-superseded-20270101`
- Base main: `6e97fe9a5024be4defac1cbb3ff730f7071c2921`
- Formal Product Layer: P4 governance cleanup
- Scope: `.agent` 活动索引、历史 run/goal 生命周期和本迭代记录
- Exclusions: 产品运行码、ACL、数据库、远端分支删除、生产部署

## 清理事实

正式运行态审计已由 PR #1544 合并进 main，Issue #1498 已关闭。历史产品实现 run
和 goal 标记为 `superseded`；已交付审计 run 和 goal 标记为 `completed`。
Activity 索引只保留当前清理分支的活动映射。

旧 Draft PR #1509 与 #1541 均已通过 `make pr.close.superseded` 归档关闭。
#1541 的源分支 `feature/project-progress-1498` 此前仍被历史 run 和活动索引
引用，因此本批先移除这两个运行时载体引用，再通过同一受管流程关闭 #1541。
两次关闭都只创建恢复 bundle 并关闭 PR，不删除本地或远端分支。

## 验证

- `verify.agent.ledger.unit` 必须证明活动索引与 run/goal 生命周期一致。
- `verify.pr.close.superseded` 必须通过关闭工具的负例与归档测试。
- 候选必须通过精确 HEAD 的四项受保护 PR 检查。
