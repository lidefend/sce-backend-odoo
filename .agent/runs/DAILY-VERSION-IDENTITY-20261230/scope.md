# 日常部署版本统一

基线 `9b841658bde565a0da6acdeea6be2fa8b5f25d84`，初始工作树干净。P4 通用日常部署工具以指定提交的 VERSION 为准，正式版本另核受管发布原件。范围为版本准备、日常编排、前端构建、逐职责回读和构建回执。保留旧回执供审计。禁止改 VERSION、正式发布工具、产品源码、运行配置或业务数据。本轮只做离线验证，不推送或部署。

## 身份与恢复

- 版本取自完整目标 SHA 对应的 VERSION。原有 Make 确认口令与参数保留，传入版本仅作一致性校验。服务端历史 RC 数字不参与选号。构建环境记录提交，职责刷新后允许省略重复的部署 SHA，逐职责的运行版本和提交必须一致。
- 正式版要求候选提交和树与既有发布完成报告、关联清单及其校验值一致，并读回双端附注标签和正式 GitHub Release。发布工具提交和发布时主线不能代替候选提交。使用仓库既有 artifacts/release/candidates/<version>/publications 目录，证据缺失或有歧义时停止。
- 热修保留原顺序，不增加调整版本的步骤。恢复时按目标版本重核已跳过的步骤，含前端、刷新、升级和逐职责回读。旧版本回执可审计，不能拿来恢复其他版本。配置备份和故障恢复路径不变。
- 旧主线 9949faaf9 归档按当时观察值相符，按源版本校验发现前端、两个后端及部署回执共同漂移，三个职责的回读和旧 RC 恢复均被拒绝。离线回放前后原件摘要一致。
- 稳定版正例复用正式工具生成的清单与发布说明，标签与 Release 以离线替身代替。未对真实正式制品、服务器或新部署作验收。正式发布工具合入后需要按其输入变更复核。

## 定向回归

| 行为 | 断言 | Make 入口 |
|---|---|---|
| 旧编号不能决定新版本 | test_new_revision_uses_frozen_version_even_after_a_higher_daily_rc、test_override_cannot_change_source_or_cause_remote_writes | verify.daily.runtime.product_version.unit |
| 正式来源与精确发布证据 | test_publication_proves_the_exact_source_even_when_tool_and_main_differ、test_unpublished_child_or_wrong_tree_cannot_inherit_a_stable_version、test_one_stale_tag_or_prerelease_or_wrong_release_body_fails_closed | verify.daily.runtime.product_version.unit |
| 旧回执、热修和正式恢复 | test_resume_after_upgrade_checks_target_revision_and_recovery、test_stable_resume_accepts_only_the_verified_source | verify.daily.runtime.deployment_identity.unit |
| 各面均核源版本和提交 | test_both_build_reports_must_match_frozen_version_and_sha、test_each_duty_must_serve_the_commit_version_and_revision、test_matching_carriers_do_not_override_the_source_version | verify.daily.runtime.deployment_identity.unit |

离线版本 18 项、部署身份 68 项及前置平台身份 2 项通过。版本守卫、工具链选测和注册检查单列。受管刷新只更新编排及测试文件的复杂度行数和排序。日志位于本工作树 .runtime/daily-version/。远端 CI、真实发布、部署和回滚未执行。
