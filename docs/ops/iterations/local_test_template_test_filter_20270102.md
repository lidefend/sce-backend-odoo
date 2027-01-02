# Odoo 测试文件不使本地测试模板冷建

- 分支：`fix/local-test-template-upgrade-fix-20270102`
- 主线基线：`e9ada5259789b9f57918d96a1e5e6ffb66b61aa9`
- Formal Product Layer：P4
- Layer Target：本地 ORM 测试模板身份与兼容升级入口
- Module：`scripts/dev`
- Reason：模板安装源过滤、历史兼容分类和日常 changed-tests 入口均属于验证工具基础设施。

## 范围

本批修复本地测试模板身份、兼容分类和 `verify.changed_tests.orm` 的升级开关。

不修改数据库内容、基线登记、P0-P3 产品逻辑、正式产品事实门禁或正式/显式 fresh 模式的升级关闭边界。

工作树准备环境与纯工具选测的治理改动已独立转移到
`fix/worktree-selection-governance-20270102`，不在本候选范围内。

## 验证

- `make verify.changed.odoo.tests.unit`：111 项通过，1 项既有条件跳过。
- `make ci.local.iteration`：受旧宽选测计划影响，在无关产品目标失败；原始回执保留，不作为模板候选通过证据。
- 远端精确 HEAD 必需检查：待候选发布后绑定。
