# Odoo 测试文件不使本地测试模板冷建

- 分支：`fix/local-test-template-upgrade-fix-20270102`
- 主线基线：`0f42e6aec30904c75ebd2581801bda24a285a148`
- Formal Product Layer：P4
- Layer Target：本地 ORM 测试模板身份与兼容升级入口
- Module：`scripts/dev`
- Reason：模板安装源过滤、历史兼容分类和日常 changed-tests 入口均属于验证工具基础设施。

## 范围

本批修复本地测试模板身份、兼容分类和 `verify.changed_tests.orm` 的升级开关。
存在完整旧模板 marker 时，优先按当前规则重新生成兼容描述，避免旧紧凑资产摘要中混合的
测试控制项误阻断兼容升级；缺少完整旧身份时仍保守冷建。

不修改数据库内容、基线登记、P0-P3 产品逻辑、正式产品事实门禁或正式/显式 fresh 模式的升级关闭边界。

工作树准备环境与纯工具选测的治理改动已独立转移到
`fix/worktree-selection-governance-20270102`，不在本候选范围内。

## 验证

- `make verify.changed.odoo.tests.unit`：112 项通过，1 项既有条件跳过。
- `make verify.local.test.template.bundle.orm`：环境计划为 `reuse`，模板键
  `3bc5577e2c95ebfe65db79866456e9dbec916f1db5ac843c2296cc17bbe59718`；
  旧 helper 运行整类后 24 项中 2 项未改场景目录断言失败，原始回执保留为诊断，
  不记作通过，也不归因于模板复用逻辑。
- `make ci.local.iteration`：通过，精确治理回执为
  `.runtime/frontend-dev-validation/executions/20270102T052054Z-2813691-319846343/receipt.json`；
  只选择治理目标，3 项目标复用、4 项执行，没有进入前端或后端产品验证。
- 远端精确 HEAD 必需检查：待候选发布后绑定。
