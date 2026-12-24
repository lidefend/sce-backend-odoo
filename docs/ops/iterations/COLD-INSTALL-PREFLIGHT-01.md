# COLD-INSTALL-PREFLIGHT-01

## 原因

主线 `701af4d2a48b9f50e75cdf75409a8f105f6a717e` 在干净库安装
`smart_construction_acceptance_fixture` 时，由施工产品 bundle 的安装钩子发布
`construction.standard`。原生 Action `account.action_move_journal_line`（复现库 ID 296）
进入 `account.move` 的默认原生表单 `account.view_move_form`。视图解析成功，随后
`hydrate_final_field_contexts` 探测新单据的关系域依赖，读取虚拟记录的
`company_id`。Odoo 计算公司时需要通用日记账。原始异常及安装终态如下。

```text
odoo.exceptions.UserError: No journal could be found in company My Company for any of those types: general
SYSTEM_PRODUCT_RELEASE_PREFLIGHT_BLOCKED: construction.standard:source_action_targets[SOURCE_ACTION_CONTRACT_UNRESOLVED]
```

隔离复现日志位于 `.runtime/test-baseline/1798085064488984281/prepare.log`。
同一日志的两条 `NATIVE_ACTION_GUIDANCE_INVALID` 属于项目表单的只读统计按钮回退。

## 修复

关系契约仅在探测试算草稿默认值时，把原生业务前提未满足视为默认值暂不可用。
继续使用已有的草稿输入或保存记录依赖判断。字段拒绝读取仍属未解析，意外的
Python 异常继续上抛。实际候选查询仍执行原生域，实际写入复用 Odoo 原生约束。
发布预检继续检查原生控件及其消费者。组装契约缓存升至 `v321`。

## 验证

- 新增接口回归在修复前复现原生业务异常。修复后 88 项接口边界测试、37 项发布预检测试通过。
- 统一页面契约 v2+ 组装守卫通过。
- 冷装使用隔离测试运行器的新数据库及原始安装钩子。日记账对照由 `TestAcceptanceFixtureDataSpace.test_native_journal_entry_relation_defaults_follow_company_setup` 执行。
