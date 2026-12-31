# 稳定版合同审批验收

保留合同原生 validate_tier 和 reject_tier 的身份、准入、按钮状态、办理与回读断言。付款审批保留显式语义断言。

## 主线合并与登记收口

PR #1516 已通过精确候选 `1dd136efa4b5dfc4673db0cfc1065e50dd024668`
上的四项必需远端检查，并以 squash merge commit
`9362d700c0b6424b79b226af778f80b783344296` 合并到 `main`。主线中的
`addons/smart_construction_core/tests/test_approval_contract_closure.py`
与候选文件 SHA-256 均为
`2f9d2081301d5dfd5858d87d9dd740f5d392699544b2e2111034b5a06c0c8f59`。

本次仅收口活动登记：删除已合并分支
`fix/v2-native-approval-proof` 在 `.agent/active-runs.json` 中的活动绑定，
并将本 run 与 goal 标为 `completed`。未修改产品代码、测试、发布配置、
数据库或生产环境。
