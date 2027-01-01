# DEV-VERIFY-TEMPLATE-REUSE-03

以 #1533 合并时间及其提交祖先关系过滤各工作树 local.iteration.jsonl，通过既有 schema 校验并关联实际存在的执行回执，按回执路径去重。快照含 9 条通过、18 条失败、4 条取消。门槛按有完整墙钟的通过或失败迭代计算，取消单列。

本专题在已合并 #1547 的主线完成首轮真实研究迭代，新增第 10 条成功样本，回执编号 20270101T043214Z-3827555-793649206，完整墙钟 16.034 秒。

## 独立历史窗口

PR-02 合并至 attempt 1798776436607854802，共 175 条决策，直接复用 124，共享恢复 3，禁用 20，缺模板 10，身份变化 18。

| Attempt | 模板模块 | 准备及克隆秒 | 差异证据（安装输入路径） |
|---|---|---:|---|
| 1798706214860246112 | smart_construction_scene | 277.749 | `scripts/dev/local_test_runner.py`, `scripts/dev/product_test_template_archive.py` |
| 1798713086895839663 | smart_construction_scene | 277.735 | 旧清单缺失，无法判定具体输入 |
| 1798713851031168518 | smart_construction_scene | 299.926 | `addons/smart_construction_scene/views/enterprise_scenario_activation_views.xml` |
| 1798713944491192120 | smart_construction_scene | 308.084 | `addons/smart_core/handlers/ui_contract_v2.py` |
| 1798719845379881530 | smart_construction_scene | 331.993 | `addons/smart_construction_scene/views/enterprise_scenario_activation_views.xml` |
| 1798721715417192462 | smart_construction_scene | 279.314 | `VERSION`, `addons/smart_construction_core/core_extension.py`, `addons/smart_core/handlers/ui_contract_v2.py`, `addons/smart_core/identity/identity_resolver.py` |
| 1798728457212573966 | smart_construction_core | 277.426 | `addons/smart_construction_core/data/approval_policy_seed.xml` |
| 1798728787659356807 | smart_construction_scene | 263.032 | `addons/smart_construction_core/data/approval_policy_seed.xml` |
| 1798730622928975043 | smart_construction_scene | 293.499 | `scripts/dev/local_test_runner.py` |
| 1798734412084715047 | smart_construction_scene | 306.532 | `scripts/dev/local_test_inputs.py`, `scripts/dev/local_test_runner.py`, `addons/smart_construction_core/migrations/17.0.0.204/pre-migrate.py` |
| 1798734609008806480 | smart_construction_acceptance_fixture | 1110.157 | 旧清单缺失，无法判定具体输入 |
| 1798738027285073805 | smart_construction_scene | 257.798 | `addons/smart_core/models/ir_rule_company_authorization.py` |
| 1798738339244727928 | smart_construction_core | 248.317 | `addons/smart_core/models/ir_rule_company_authorization.py`, `scripts/dev/local_test_inputs.py`, `scripts/dev/local_test_runner.py`, `addons/smart_construction_core/migrations/17.0.0.204/pre-migrate.py` |
| 1798760231560927244 | smart_construction_core | 374.347 | 旧清单缺失，无法判定具体输入 |
| 1798760437579277969 | smart_construction_scene | 379.83 | `addons/smart_construction_core/models/core/cost_domain.py`, `addons/smart_construction_core/models/support/base_dictionary.py`, `addons/smart_construction_core/models/support/project_stage_requirements.py`, `scripts/dev/local_test_inputs.py`, `scripts/dev/local_test_runner.py` |
| 1798764621662269000 | smart_construction_scene | 354.988 | `addons/smart_construction_core/models/core/cost_domain.py`, `addons/smart_construction_core/models/support/project_stage_requirements.py` |
| 1798774523109452876 | smart_construction_acceptance_fixture | 1415.623 | `addons/smart_core/core/unified_page_contract_v2_assembler.py`, `addons/smart_core/handlers/ui_contract_v2.py`, `addons/smart_core/handlers/ui_contract_v2_authority.py`, `addons/smart_core/handlers/ui_contract_v2_projection.py`, `addons/smart_core/core/contract_section_result.py` |
| 1798775187353983564 | smart_construction_scene | 343.463 | `addons/smart_construction_core/core_extension_system_init_rows.py`, `addons/smart_construction_core/migrations/17.0.0.205/post-migrate.py`, `addons/smart_construction_core/models/support/base_dictionary.py`, `addons/smart_construction_core/services/enterprise_initialization_diagnosis.py`, `addons/smart_construction_core/views/support/sc_dictionary_views.xml`, `addons/smart_core/core/dictionary_scope_projection.py`, `addons/smart_core/core/system_init_dictionary_data_helper.py` |

1798719845379881530 与 1798760231560927244 的完整资产身份均在更早回执中有成功发布记录；当时资产是否仍在磁盘上无法追溯。其余 16 条未检出同身份的更早发布。

仅工具文件变化的两次重建值得审计。执行器和归档工具能够影响安装方式，文件级差异本身不能证明安装结果等价。保留现有身份公式。旧清单缺失的三次不计入误失效。

## 本机有效遥测索引

| 执行回执编号 | 状态 | 完整墙钟秒 |
|---|---|---:|
| 20261231T152228Z-1428985-380063901 | passed | 420.383 |
| 20261231T155409Z-1850440-900460496 | failed | 11.529 |
| 20261231T155516Z-1864204-878482551 | cancelled | 435.316 |
| 20261231T155521Z-1869528-371400182 | passed | 513.244 |
| 20261231T160630Z-2040824-499977569 | passed | 50.054 |
| 20261231T161530Z-2163153-79641576 | failed | 15.148 |
| 20261231T161532Z-2163919-895161881 | failed | 138.417 |
| 20261231T162007Z-2222541-461208216 | passed | 148.779 |
| 20261231T162242Z-2257927-917019483 | failed | 16.709 |
| 20261231T162326Z-2269451-368703201 | failed | 781.652 |
| 20261231T163601Z-2463586-608536908 | passed | 16.235 |
| 20261231T164931Z-2631034-701832308 | cancelled | 40.264 |
| 20261231T183209Z-3886659-580884773 | failed | 1162.61 |
| 20261231T185454Z-4177759-865772469 | cancelled | 45.231 |
| 20261231T210923Z-1429135-319813162 | failed | 183.819 |
| 20261231T211530Z-1538816-254988741 | passed | 367.741 |
| 20261231T211557Z-1546580-895461817 | failed | 3.975 |
| 20261231T212249Z-1685967-134374534 | failed | 273.122 |
| 20261231T214345Z-1974648-369927544 | passed | 455.731 |
| 20261231T233345Z-3556114-664165721 | failed | 16.355 |
| 20261231T233418Z-3563082-664947900 | failed | 10.802 |
| 20261231T233456Z-3574274-906451953 | failed | 249.933 |
| 20261231T235916Z-3935053-123295700 | failed | 647.946 |
| 20270101T001637Z-1537-116498799 | failed | 663.755 |
| 20270101T002907Z-201140-826743540 | failed | 471.351 |
| 20270101T004926Z-499180-445694694 | failed | 813.284 |
| 20270101T013253Z-1110417-655769359 | cancelled | 35.52 |
| 20270101T021611Z-1741171-133214201 | failed | 1390.214 |
| 20270101T035255Z-3153846-925529478 | passed | 1161.479 |
| 20270101T041745Z-3575051-921567548 | passed | 68.123 |
| 20270101T042142Z-3640321-954928094 | failed | 134.608 |

## 配对验收与安装范围审计

同一工作树、同一 profile、同一 smart_core 模板和 verify.smart_core.file_download.orm；每行均执行相同 17 项测试，回执中的 attempt 数据库各异。B 临时修改 smart_construction_scene 的 enterprise_scenario_activation_views.xml 中搜索视图标题，结束后逐字节还原。B 的清单只列出这一项安装源差异，in_template_dependency_closure=false，安装日志没有装载该场景模块。该输入确实能使这个 smart_core 模板失效。扩大到其他模块前需要单独论证自动安装依赖和安装钩子。

| 步骤 | Attempt | 资产前缀 | 重建秒 | 恢复秒 | 克隆秒 | ORM 入口墙钟秒 | ci.local.iteration 墙钟秒 |
|---|---|---|---:|---:|---:|---:|---:|
| A 资产缺失 | 1798778057579244398 | 145ac5b66b3e | 31.201 | — | 0.382 | 70.175 | 71.933 |
| B 资产缺失 | 1798778204162665537 | 7ded64ba24f2 | 34.538 | — | 0.425 | 73.92 | — |
| B→A 共享恢复 | 1798778280147360874 | 145ac5b66b3e | — | 8.937 | 0.395 | 48.598 | 12.275 |
| A 直接复用 | 1798778342828098008 | 145ac5b66b3e | — | — | 0.422 | 39.502 | — |

A 首次安装后发布完整身份 145ac5b66b3ea912083ae419f2ee8732e9cde5d5ce0b652701857e06b9c85c50；B→A 通过既有 manifest、dump 摘要和两个模块安装态校验后恢复同一资产，回执中重建耗时为空，未生成 prepare.log。旧模板在恢复期间保持可用；在工作树锁内用一次 PostgreSQL 事务交换已验证数据库与旧槽，然后清理旧数据库。正常测试仍从当前模板克隆独立 attempt。

工作树清单记录的未读 helper 属于上一安装。恢复后的 A 使用覆盖全部输入的保守 key，将被替换模板的 212 项未读提示清零；后续 A 直接命中。资产身份在 A 两次运行中完全相同。

单对样本中，A 的模板操作减少 22.264 秒，完整 ORM 入口减少 21.577 秒。两次均随后执行完整 ci.local.iteration，串行两入口合计分别 142.108 秒和 60.873 秒。后者复用了增量验证回执，整轮差值包含这部分影响，不能外推为平均收益。

原始 ORM 回执以表中的 attempt 编号位于本工作树 .runtime/test-baseline/<attempt>/receipt.json。完整车道回执分别为 20270101T043522Z-3907494-700123611 与 20270101T043842Z-3962972-992766578。离线目标 verify.changed.odoo.tests.unit 通过 95 项。

## R1：恢复模板与数据库身份原子发布

同步主线 `aed95d338`。工作树内交换三个数据库名称及写入新模板身份的 COMMENT 均在同一个 PostgreSQL 事务内完成。命令返回后清理 attempt 名称：提交成功时它指向旧模板；回滚时它仍指向恢复的临时副本。空槽恢复沿用原身份写入路径。

96 项定向单测通过。故障注入分别在第二次重命名和 COMMENT 时模拟 SQL 失败，核对旧模板内容及其身份均保留。真实隔离 ORM 路径另行验证了 B→A 的提交成功，以及下次从数据库读回同一身份直接复用；四个 attempt 每次均通过 17 项。完整回执编号和摘要见本批 run.json。R1 验证范围为事务正确性。
