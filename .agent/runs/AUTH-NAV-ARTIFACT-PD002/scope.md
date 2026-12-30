# 历史制品编号误报复核

仅处理 #1424 成功运行在历史集成回执中留下的一项制品编号。使用原有四元组登记，PD002 与 RH018 共用同一条记录。回滚仅移除该条登记。

核验 GitHub 制品所属运行、成功结论及获审提交，保留脱敏摘要。原记录须通过，变更版本、路径、规则或分类须继续拦截。若发现其他命中，单独报告。保留原有历史、引用与扫描范围，不启动发布资格或部署。

## 选测与证据

- PD002 由 `ci.local.iteration` 选中 `security.personal_data_scan`，覆盖 `PersonalDataScanTests.test_exact_false_positive_suppresses_only_matching_blob_and_path`。
- RH018 由 `verify.repository.clean_history.unit` 覆盖 `RepositoryCleanHistoryGuardTests.test_exact_registered_synthetic_mobile_history_is_suppressed`、`test_false_positive_with_wrong_blob_does_not_suppress`、`test_false_positive_with_wrong_path_does_not_suppress` 与 `test_registered_mobile_does_not_suppress_other_personal_data`。
- 候选祖先不含原命中提交，另用现有 `repository.clean_history.scan` 核对公开引用范围。脱敏原件与正反例放在本地 `.runtime/agent-runs/AUTH-NAV-ARTIFACT-PD002/`，远端资格仍待正式安排。
