# Enterprise Role Related Write 01

日期：2026-12-08

## 问题

角色页面的职责调整通过可写关联字段提交。原生联动修复后，子表计算已经成功，
但浏览器保存仍以角色父记录写入 `draft_capability_line_ids`，角色模型的写守卫只
允许名称和职责说明，最终返回无写入权限。

## 归属

修复属于 `smart_construction_core`。角色模型只允许当前表单声明的三个草稿字段：

- `draft_capability_line_ids`
- `draft_company_scope_mode`
- `draft_operation_strategy_scope`

写入前必须确认角色存在同一角色的草稿版本；其他版本、状态和系统维护字段继续拒绝。
不修改平台联动机制，不新增平行反指关系，也不在前端做模型特判。

关联字段的 Odoo inverse 在保存现有明细时还会回写同一个 `version_id`。能力明细
守卫只接受指向自身当前草稿版本的 no-op 回写，并继续拒绝任何跨版本或跨公司转移。
该行为已登记为 PIT-123。

## 验证

- `make verify.business_role.orm`
- `make ci.local.iteration`
- 受保护 PR 精确 HEAD 必需检查
- 主线部署后的真实角色保存、发布和人员更新
