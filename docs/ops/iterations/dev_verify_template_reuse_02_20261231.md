# DEV-VERIFY-TEMPLATE-REUSE-02 跨工作树产品安装模板复用治理

状态：只读归因完成；PR-01 身份可观测性及独立终审 R1/R2/R3 已实施并通过本地精准
验证，等待 R3 候选的精确 HEAD 远端 PR 集成。PR-02 共享不可变资产库尚未开始。
归属 P4；基线为
`143db07d86596394b0eb2c14a8464acb5a22bbe5`。本专题没有修改产品源码或降低验证
门槛。

## 结论

模板复用确实存在长期成本，但最近样本把三个问题拆成了不同结论：

1. **工作树路径已经不是当前产品模板身份的一部分。** 当前模板数据库槽由
   `template_module` 决定，`template_key` 也不包含工作树路径。工作树差异造成的
   重建表现为目标工作树实例中 `template_missing`，不是同一产品安装事实得到不同
   `template_key`。
2. **模板资产仍被存储在工作树专属 PostgreSQL 实例中。** Compose project、数据库
   卷和锁按工作树隔离，因而即使两个工作树算出完全相同的产品模板身份，另一个实例
   仍找不到该数据库。完全相同身份已有实际重复安装证据。
3. **身份范围仍有结构性过宽风险。** `schema_fingerprint` 扫描全部
   `addons`、`demo_addons` 和 `addons_external` 安装文件；而
   `smart_construction_core` 当前声明依赖闭包只有 16 个模块。最近 20 次中的身份
   变化这次都带来了新 schema，且已核对的部分差异包含 core 模型或视图，因此本次
   不能把 7 次身份变化直接判为无关误失效。
4. **现有归档不是通用共享通道。**
   `product_test_template_archive.py` 仍要求 GitHub Actions、指定仓库和
   `SC_PRODUCT_TEMPLATE_ARCHIVE=1`；执行器只在
   `module=smart_construction_core` 且 `template_module=smart_construction_scene`
   时进入共享归档路径。`smart_construction_core` 模板本身不经过该通道。
5. **精确文件归因尚未形成可追溯证据。** 回执保存最终 `template_key` 和
   `schema_fingerprint`，但不保存 `installation_sources` 摘要、进入身份的路径清单
   或各部分比较结果。历史脏工作树快照也不再保留，所以当前无法从最近 20 次回执
   无歧义回答“哪一个安装文件导致这次失效”。

这不是继续只优化安装速度的理由。应先建立“产品安装身份、模板资产存储、测试执行
隔离”三项边界，再用数据验证收益。

## 最近 20 次操作

样本取自同一 Git 仓库现存全部 worktree 的
`.runtime/test-baseline/<时间身份>/receipt.json`，筛选
`template_module=smart_construction_core`，按操作时间倒序取 20 次。样本覆盖
2026-12-30 04:14 UTC 至 2026-12-31 04:44 UTC，共 5 个工作树。20 次均有完整
`template_and_clone_seconds` 和 `clone_seconds`；以下省略工作树根
`/home/lidefend/workspace/`。

| 代号 | 工作树 |
| --- | --- |
| W1 | `sce-backend-odoo-native-view-config-01-pc-config-closeout-01a` |
| W2 | `sce-backend-odoo` |
| W3 | `sce-backend-odoo-dev-verify-perf-01-employee-role-1455-1456-capability-1469-field-status-delivery-material-stock-1496` |
| W4 | `sce-backend-odoo-org-01-relation-auxiliary-1503` |
| W5 | `sce-backend-odoo-dev-verify-perf-01-demo-seed-1459-r1-order-project-purchase` |

`template_module` 全部为 `smart_construction_core`。下表键值显示前 12 位可读前缀，
完整值保存在对应回执。`安装源` 是
`product_template_installation_sources` 的身份；现有回执均未保存，不能由最终
`template_key` 反向还原。

| 时间 UTC | 工作树 | 回执编号 | template_key | schema | 安装源 | rebuild reason | 准备/克隆秒 |
| --- | --- | --- | --- | --- | --- | --- | ---: |
| 12-31 04:44:19 | W1 | `1798692259721408580` | `84c9aac5e861` | `1933b8b5a303` | 未记录 | `reuse` | 6.758 / 0.674 |
| 12-31 04:38:25 | W1 | `1798691905642444760` | `84c9aac5e861` | `1933b8b5a303` | 未记录 | `rebuild:template_identity_changed` | 274.800 / 0.686 |
| 12-31 04:31:45 | W1 | `1798691505727677944` | `c0aaa6a357b9` | `6b8da3c82201` | 未记录 | `rebuild:template_missing` | 268.174 / 0.687 |
| 12-30 15:05:13 | W2 | `1798643113322670917` | `6a49f664239d` | `ae34d74986dd` | 未记录 | `rebuild:template_identity_changed` | 274.576 / 0.713 |
| 12-30 07:52:43 | W3 | `1798617163299158501` | `4ed98cb25792` | `8b85b5669a27` | 未记录 | `rebuild:template_identity_changed` | 258.019 / 0.683 |
| 12-30 07:41:20 | W3 | `1798616480397104095` | `5ac6a29f5e06` | `0c98b7632526` | 未记录 | `rebuild:template_identity_changed` | 241.149 / 0.762 |
| 12-30 07:31:09 | W3 | `1798615869345618782` | `2db48d2ad98f` | `7fb70363dfa9` | 未记录 | `rebuild:template_identity_changed` | 285.092 / 0.711 |
| 12-30 05:41:05 | W3 | `1798609265990123826` | `b3eaea0c95c2` | `d4a733403c7c` | 未记录 | `reuse` | 7.204 / 0.837 |
| 12-30 05:39:30 | W3 | `1798609170811333723` | `b3eaea0c95c2` | `d4a733403c7c` | 未记录 | `reuse` | 8.526 / 2.278 |
| 12-30 05:29:49 | W3 | `1798608589605775893` | `b3eaea0c95c2` | `d4a733403c7c` | 未记录 | `rebuild:template_identity_changed` | 286.477 / 0.798 |
| 12-30 05:21:06 | W4 | `1798608066424524780` | `e305e71a743d` | `2fc2e64151ec` | 未记录 | `reuse` | 6.936 / 0.654 |
| 12-30 05:18:33 | W4 | `1798607913950312307` | `e305e71a743d` | `2fc2e64151ec` | 未记录 | `reuse` | 6.705 / 0.757 |
| 12-30 05:11:31 | W4 | `1798607491547588765` | `e305e71a743d` | `2fc2e64151ec` | 未记录 | `rebuild:template_missing` | 277.727 / 0.766 |
| 12-30 05:09:44 | W3 | `1798607384976658292` | `f55dae78c0d7` | `1359dd75eaf7` | 未记录 | `reuse` | 6.825 / 0.656 |
| 12-30 05:08:42 | W3 | `1798607322211264173` | `f55dae78c0d7` | `1359dd75eaf7` | 未记录 | `reuse` | 6.980 / 0.676 |
| 12-30 05:02:47 | W3 | `1798606967860011057` | `f55dae78c0d7` | `1359dd75eaf7` | 未记录 | `rebuild:template_identity_changed` | 250.159 / 0.845 |
| 12-30 04:38:41 | W5 | `1798605521829569295` | `3748331ad269` | `2fc2e64151ec` | 未记录 | `reuse` | 12.599 / 1.318 |
| 12-30 04:37:24 | W5 | `1798605444987559977` | `3748331ad269` | `2fc2e64151ec` | 未记录 | `reuse` | 8.692 / 1.786 |
| 12-30 04:30:34 | W5 | `1798605034010002831` | `3748331ad269` | `2fc2e64151ec` | 未记录 | `rebuild:template_missing` | 306.407 / 0.726 |
| 12-30 04:14:03 | W3 | `1798604043469507539` | `8cf1236fce6f` | `2e6ef64eb67f` | 未记录 | `reuse` | 11.182 / 2.730 |

### 汇总

| 类别 | 次数 | 准备时间（含克隆） | 范围 |
| --- | ---: | ---: | ---: |
| `rebuild:template_identity_changed` | 7 | 1,870.272 秒 | 241.149–286.477 秒 |
| `rebuild:template_missing` | 3 | 852.308 秒 | 268.174–306.407 秒 |
| `reuse` | 10 | 82.407 秒 | 6.705–12.599 秒 |
| 合计 | 20 | 2,804.987 秒 | — |

重建共 10 次，占样本准备时间 97.06%；其中克隆合计 7.377 秒，`reuse` 场景克隆
合计 12.366 秒。重建准备中位数为 274.688 秒，复用准备中位数为 7.092 秒。样本
共出现 11 个 `template_key` 和 10 个 schema；没有同键、同工作树在成功后再次重建
的情况。

| 工作树 | 操作 | 重建 | 复用 | 准备时间 |
| --- | ---: | ---: | ---: | ---: |
| W1 | 3 | 2 | 1 | 549.732 秒 |
| W2 | 1 | 1 | 0 | 274.576 秒 |
| W3 | 10 | 5 | 5 | 1,361.613 秒 |
| W4 | 3 | 1 | 2 | 291.368 秒 |
| W5 | 3 | 1 | 2 | 327.698 秒 |

### 成本归类

| 归类 | 最近 20 次结果 | 证据边界 |
| --- | --- | --- |
| 首次准备成本 | 3 次 `template_missing`，852.308 秒 | 这 3 个完整 key 在本样本之前未在其他工作树出现，属于这三条产品身份在其目标实例中的首次安装。 |
| 同工作树重复准备成本 | 7 次 `template_identity_changed`，1,870.272 秒 | 7 次都产生新 schema；已抽查的连续差异包含 `smart_construction_core` 模型/视图，因此样本内不能归为无关误失效。 |
| 跨工作树重复准备成本 | 本窗口内按完整 key 计为 0 次 | “本窗口未观察到”不等于机制已成立；下述窗口外证据直接证明其存在。 |
| 可复用但未复用成本 | 本窗口内不可判定 | 安装源与文件清单未落盘，且没有本窗口内的同 key 重复，不能补造比例。 |
| 真正产品变化成本 | 7 次身份变化均引入新 schema | 当前证据支持其是安装变化驱动；是否还能缩小到更窄的真实依赖，需要下一版身份清单验证。 |

### 窗口外直接补证

2026-12-29 14:00:24 UTC，主工作树先为完整 key
`447259898194571859dd9e8bb0392d94ecfe856ee25164ee606fcc7cdf656927` 重建，
耗时 360.654 秒。14:04:15 UTC，另一个工作树在相同 HEAD
`af84fd7f69aa880f4e2d4af64cc7115b90baa7a5` 上识别出相同 key，却仍以
`rebuild:template_missing` 再安装 414.575 秒。相同身份在同一仓库的两个工作树
之间没有形成可取用资产，第二次安装无法用产品变化解释。

## 当前实现与结构判断

`scripts/dev/local_test_runner.py` 当前事实如下：

- `worktree_key` 用于 Compose project、卷、锁和 attempt 数据库；
  `template_database_name()` 只由模块名生成，`template_key_inputs` 不含工作树路径。
- 模板数据库仍位于工作树专属 PostgreSQL 实例。于是同一产品身份在新工作树中
  只能表现为模板缺失，当前没有跨实例资产管理。
- `schema_fingerprint()` 扫描三个 addon 根下的安装 Python 和数据，不按目标模板的
  依赖闭包收敛。当前 `smart_construction_core` 的 manifest 依赖闭包为 16 个模块。
- 模板键还混入完整 `schema_fingerprint`、安装源、profile 摘要、镜像和模块名。
  缺少分项证据时，身份变化只能报告 `template_identity_changed`，不能判断是哪一个
  必要安装输入变化。
- 本地模板标记只保存当前 key、schema、upgrade schema、镜像、profile 和未读 helper
  清单；不保存模板身份的分项摘要和安装文件清单。
- `product_test_template_archive.py` 已有的归档校验、镜像校验、恢复和 dump 完整性
  机制应继续复用。它的入口限制和执行器中的固定模块组合必须改成同一产品身份规则，
  而不是另建第二套 dump 格式。

当前问题不是“工作树绝对路径被写进产品身份”，而是：

```text
产品安装身份
  └─ 已按内容计算，但范围过宽且分项不可追踪

不可变模板资产
  └─ 仍只存在模板数据库内，随工作树专属 PostgreSQL 实例隔离

测试执行数据库
  └─ attempt 隔离正确，应继续保持
```

## 建议的最小改造范围

第一步只做 P4 观测闭环，不改验证语义：

1. 形成派生的模板身份清单，分别记录模块闭包、实际安装输入的分项摘要、候选文件
   路径与内容摘要、Odoo/PostgreSQL 运行身份、profile 中真正影响安装的字段，以及
   最终 `template_key`。
2. 回执记录工作树路径、工作树 key、模板资产查找范围、命中/缺失、旧资产身份、当前
   身份及逐项差异。它只复述既有身份输入，不成为业务事实的平行权威。
3. 通过正反例证明：安装闭包内相关变化必失效；闭包外、测试文件、未参与安装的静态
   资产和运行时无关 profile 字段不失效；真正影响安装的数据必须失效。

第二步再接通共享通道：

1. 沿用现有 `product_test_template_archive.py` 的导出、校验和恢复格式，建立本机
   跨工作树不可变资产库；本地与 CI 使用同一个产品身份规则。
2. 资产键只描述“已验证的产品安装”，不可工作树路径或可变测试数据库。缓存查找
   不得依赖 GitHub Actions 环境变量，也不得只对某两个模块组合开放。
3. 每个工作树匹配身份后只恢复或取得只读模板资产，再在其自己的 PostgreSQL 实例
   中克隆 `sc_test_<worktree>_<attempt>`；不共享可变数据库、filestore、session
   或锁。
4. 发布采用临时文件、完整性校验和同身份锁，失败不得驱逐已有有效资产。
5. 用同一 HEAD、同一完整身份在两个独立工作树回放：第一个只安装一次；第二个必须
   恢复后克隆且不执行模块安装；同时证明两工作树 attempt 数据库、锁和可变状态仍
   完全隔离。

本次数据不支持“先缩小全部指纹再共享”。应先让身份分项和文件范围可审计，再对相同
身份跨工作树复用；否则无法证明一次提前重建究竟由必要产品变化、无关文件还是存储
缺失造成。

## 排除项

- 不改变任何产品模型、契约、安装数据或测试断言。
- 不降低镜像、模块安装、schema、dump 完整性或 requested module 校验。
- 不共享可变测试数据库、filestore、session、凭据或工作树锁。
- 不发版、不部署、不写持久开发库、样本库、验收库或生产库。
- 不把现有归档身份直接删减后当成新权威；扩大存储通道前先证明身份闭包正确。

## PR-01 实施结果

PR-01 只增加模板身份观测，不改变当前 `template_key` 公式、模板复用判断、模块
安装集合、attempt 隔离或测试选择。

每次可复用尝试在自身
`.runtime/test-baseline/<attempt>/` 下原子写出：

- `template-identity.json`：精确 `template_key`、原始 key inputs、schema、安装源、
  Odoo/PostgreSQL 镜像、profile 摘要与非敏感配置、模板模块、依赖闭包、实际参与文件
  清单和带原因的排除清单。
- `template-rebuild.json`：当前决策、前/后 key、清单可用性、逐项 changed/added/
  removed 差异、依赖闭包与安装闭包是否变化，以及不能完整归因时的明确缺口。

发布成功时，现有模板标记同时保存完整身份文档，供下一次身份变化比较；回执只保存
文件路径、SHA-256、分项摘要和差异报告，不复制 475 KB 级源清单。凭据字段只保留
`[redacted]` 和字段名，不写入原值。

三个要求的失效边界均有非零单测：

1. 无关 addon 文件变化进入现有全局身份导致 key 变化时，报告明确标为
   `in_template_dependency_closure=false`，且 `dependency_closure_changed=false`、
   `installation_closure_changed=false`，不会冒充当前安装闭包变化。
2. `smart_construction_core` 的真实安装文件变化输出该路径及前后摘要，并标记
   `installation_closure_changed=true`。
3. 文件删除、新增依赖、Odoo 镜像、PostgreSQL 镜像和 profile 摘要变化分别进入
   `removed_inputs`、`added_inputs` 或 `changed_inputs`。

另有回归证明新包装仍生成与旧规则逐字节相同的 `installation_sources` 摘要，并验证
身份文档、模板标记和下次读取的原子落盘闭环。

### 独立终审 R1/R2/R3：历史模板身份补建与完整性校验

模板复用仍只以数据库 comment 和 requested module 状态为裁决依据，sidecar 不参与
命中决定。成功识别 `reuse` 后：

- sidecar 缺失、损坏、与数据库 `template_key` 不一致或缺少 identity 时，使用当前
  已验证身份补建；
- sidecar 与数据库身份一致时保留其历史构造观测，不因当前 PostgreSQL 镜像观测不同
  覆盖旧资产真实构造记录；
- 后端记录 `template_identity_marker_action`，区分
  `backfill_missing`、`replace_database_identity_mismatch`、
  `replace_invalid`、`verified_existing` 和新模板发布。

回归覆盖“旧模板无 sidecar → 按数据库身份复用 → 补建 sidecar → 后续真实安装输入
变化 → 完整文件级差异”，并证明错误的 sidecar 不会改变复用判断。

R2 在 sidecar 被认定为可复信前增加完整派生一致性校验：

- 由 `key_inputs` 重新计算并核对 `template_key`；
- 核对 key inputs 与 components 的 schema、安装源、profile、Odoo 镜像和模板模块；
- 核对 `source_manifest.digest` 与 `components.installation_sources`；
- 由 `source_manifest.inputs` 重建底层 `source_digest`；
- 再由 source digest、隐藏测试目录和观察到的 unread 输入重建最终
  `installation_sources`；
- 任一字段、摘要或结构不一致都返回 `replace_invalid`，重新生成 sidecar；数据库
  comment 仍是复用权威，校验失败不会改变 `reuse` 决策；
- 悬空符号链接先按 symlink 判定为 `replace_invalid`，不再因 `exists()` 为假误归为
  `backfill_missing`。

篡改回归分别修改 key inputs、manifest digest、source digest、输入文件摘要和
components 安装源摘要，要求全部拒绝；补建后的同一身份再验证通过。R1 真实运行时
生成的身份文档也已通过 R2 校验，无需改变文档 schema 或模板 key。

R3 进一步把非权威诊断依据 `dependency_closure` 绑定到独立
`observation_digest`：

- 摘要按固定 schema 和排序后的依赖闭包计算；
- 该校验不进入 `key_inputs`，不改变 `template_key`、数据库 comment 或复用判断；
- dependency closure 或 observation digest 被篡改时，sidecar 返回
  `replace_invalid`，由已通过数据库身份验证的当前观测重新生成；
- 缺少 observation digest 的 R2 sidecar 同样只触发 sidecar 替换，不触发模板重建。

单测证明改变独立依赖摘要不会改变 `template_key`，而相同 key 下的闭包或摘要篡改
均被拒绝，补建后恢复为可信 sidecar。

PostgreSQL 镜像已经作为观测组件落盘，但尚未进入既有 `template_key_inputs`。这属于
现有身份规则的独立审查面，登记为后续专项候选；本 PR 和 PR-02 均不夹带该改动。

### 本地验证

- `verify.changed.odoo.tests.unit`：R3 后 84 项非零通过；覆盖 runner、archive helper、
  输入清单、changed tests、生产 profile 与 run wrapper（最终计数见 run 回执）。
- `make ci.local.iteration`：通过，路径分类无越界，`verify.agent.ledger.unit`、
  生命周期和 ORM guard 自测均通过。
- `verify.extension.runtime_context.orm`：12 项通过，模板直接 `reuse`；准备/克隆
  7.341 秒，`previous_manifest_available=true`，前后 key 相同，所有差异列表为空。
  证据为 `.runtime/test-baseline/1798695364749599274/receipt.json`。
- `verify.local.test.template.bundle.orm`：模板身份文件、模板发布、attempt 克隆和
  身份回执均完成，但产品测试最终 2/24 失败，分别为
  `menu_sc_my_approval` 直接入口声明为假，以及直接业务菜单 `131 != 128`。产品源码
  与基线一致，分类为既有 `product_defect`，不记作该目标通过，也不由本 P4 专题
  修改。首次构造证据为
  `.runtime/test-baseline/1798694073544539232/receipt.json`。

### PR-02 进入条件

PR-02 从 PR-01 合并后的主线独立分支开始，不改写本 PR 的身份规则。实现前必须使用
本阶段的身份文档证明共享键只由不可变安装事实构成；本地资产发布、恢复、并发和清理
继续遵守本报告前文列出的五项工程要求与 A/B 隔离验收。
