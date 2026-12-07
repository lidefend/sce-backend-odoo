# Practice Payment Approval Closure 01

日期：2026-12-08

## 产品结果

关闭 Practice 真实付款业务中暴露的两个产品阻断：

1. 新建合同记录点击“添加合同明细”时，`line_ids` 的原生 Context
   `{'default_contract_id': contract_id}` 无法解析，前端收到原始 Python 字符串并
   fail-closed。
2. 系统参数把审批模式发布为 `single` 后，自动创建的付款审批策略没有任何审批步骤；
   再次提交付款申请返回 `BUSINESS_RULE_FAILED`。

## 责任层与修复

- P0 `smart_core`：新建记录没有数据库快照时，字段 Context 中引用到的已知模型字段按
  Odoo 空值语义解析为 `False`；未知符号仍保持原字符串并 fail-closed。
- P1 `smart_construction_core`：`approval_mode=single` 自动生成一个
  `finance_manager` 财务审核步骤；`multi` 自动生成产品声明的四步审批链。已存在但
  为零步骤的启用策略，在下一次受管发布时自动修复。

## 验收

- Contract V2 / node component：276 通过。
- 付款审批参数 ORM：22 通过。
- 测试覆盖注册表：21 通过。
- UI Contract V2 revalidation ORM：2 通过。
- stable projection：14 通过。
- business config unit：204 通过。
- unified page contract assembler：57 通过，缓存版本提升为
  `ui-contract-v2-demand-driven-snapshot-v203` 并重钉输入哈希。
- backend suite planner：94 通过；补充付款参数审计与 field-context runtime 输入映射。
- 后端契约边界守卫：0 错误。
- `make ci.local.iteration`：PASS，3 个受影响目标执行，5 个有效回执复用。
- 远端 PR：待精确 HEAD 检查。
- Practice 部署验收：待合并部署后执行合同明细、人工提交与财务审批闭环。

本地诊断 `make local.dev.verify_realistic` 在既有 demo carrier 上返回
`REALISTIC_DEV_DEMO_CARRIER_INSTALLED`，按 environment/diagnostic 处理，不作为本批
证据；ORM 运行环境身份由 `make local.dev.ready` 回读。

## 历史踩坑

- `PIT-119`：新建记录的字段 Context 必须只为目标模型中真实存在的空字段注入
  `False`，未知符号继续 fail-closed。
- `PIT-120`：启用付款审批时必须同时物化可执行审批步骤，不能只修改策略模式字段。

## 边界

不修改 Scene 所有权、ACL、Record Rule、业务能力目录、角色组合或持久数据库结构。
不通过脚本伪造审批事实；现有策略修复只通过产品系统参数发布入口发生。
