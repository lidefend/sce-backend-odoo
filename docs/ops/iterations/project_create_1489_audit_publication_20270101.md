# #1489 合并后运行态审计工具发布

## 范围

- Branch: `audit/custom-frontend-1489-runtime-20270101`
- Formal Product Layer: P4 ops delivery tool
- Owned surface: `verify.local.clean.project_create_1489`、浏览器探针、覆盖登记、运行态 PASS 记录
- Exclusions: 产品运行码、ACL/record rule、数据空间策略、数据库写入、生产部署

## 证据复用

产品修复已由 PR #1535 合并且四项必需检查成功。#1489 的合并后运行态验收已通过，
最终受管浏览器 receipt 为：

- source revision: `daf917f31d278f9fff055ae1515e987e8a59065e`
- frontend build SHA256: `c06854ab86eccabd80b0d7e3f9d9055e6b69bb7e5c884738bb6c025eaaac797e`
- database: `sc_clean`
- ordinary project manager: UID 12 / `fixture_role_project_manager_1489`
- create: HTTP 200, record ID 7
- authoritative readback and ledger reopen: PASS

本发布只把这套已通过的 P4 验收工具和记录纳入主线，不重新执行数据库写入或产品修复。

## 当前动作

登记发布 run 后，先通过受管入口同步精确 main，并在当前精确候选上执行 P4 覆盖、
账本与增量检查，再经受保护 PR 完成远端精确 HEAD 门禁和合并。

受管同步结果：旧 HEAD `3d321c1a14ab12dd4f13e505f376793ac22dbab5` 基于
`daf917f31d278f9fff055ae1515e987e8a59065e`，重放到主线
`e882056b3502388c42f4cfb40628166b0ce7ddde` 后得到
`8fac9ec4c4fbf045d4048816954a85df7e8d8256`；无语义冲突。

`ci.local.iteration` 进一步发现新 clean 探针尚未进入既有增量路径映射，导致分类器
要求无关的宽验证面。发布候选将两个探针脚本登记到现有 clean probe Rule 及对应
回归测试，验证它们只选择生命周期与 Playwright 耦合检查，不扩大到产品运行检查。
