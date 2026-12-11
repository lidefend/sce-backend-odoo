# REM-01 平台管理身份边界

所有者于 2026-12-11 确认[四类身份和三域授权边界](../../adr/ADR-007-path-namespace-tenant-identity.md)。
只读审计已通过 [PR #1200](https://github.com/lidefend/sce-backend-odoo/pull/1200) 合入主线。

## 交付状态

| 项目 | 状态 |
| --- | --- |
| 身份判定器 | P0 `smart_core` 已实现四类职责判定。平台职责匹配主体和命名空间，租户配置复用既有判定，技术恢复额外匹配操作。 |
| 授权事实生产 | 待 REM-02 实现服务端角色授权读取和技术恢复审批验证。 |
| 运行入口 | 尚未接入新判定器。已核对平台运维、维护审批、租户配置和初始化身份投影，当前入口使用既有授权。 |

兼容别名 `user_is_break_glass_technical_admin` 仅表示 Odoo 原生 `base.group_system`
成员资格。受控恢复授权须由真实审批记录验证，调用方不得使用该别名判定恢复授权。

## 验证和接续

本地单元测试覆盖四类职责的正例、独立授权重叠和交叉拒绝。实际授权生产、审批和运行态
隔离验收留待后续批次。[PR #1209](https://github.com/lidefend/sce-backend-odoo/pull/1209)
原候选 `c715910b` 对 `410fe419` 的四项必需 CI 已通过。同步 `73daf270` 后须对新 HEAD
重新运行四项必需 CI，PR 保持打开。

[REM-02](../../audit/platform-admin-governance-01/platform_admin_remediation_plan.md#rem-02建立平台系统维护授权模型)
先建设授权事实与只读巡检闭环。业务数据独立授权和间接访问防护由 REM-06/07 推进。
