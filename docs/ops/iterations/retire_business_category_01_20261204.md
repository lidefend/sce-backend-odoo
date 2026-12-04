# Retire Business Category 01 - 2026-12-04

## Product Result

Retire the development-phase `sc.business.category` artifact after product
scenarioization. Product scenario definitions and their native menu/action entries
become the only user-facing handling directory. Contract V2 becomes the only
maintained form-structure source.

## Layer Boundary

| Item | Declaration |
| --- | --- |
| Formal Product Layer | P1 construction product definition with P0 contract consumption |
| Layer Target | Product scenario directory, native business fields, Contract V2 assembly |
| Module | `smart_core`, `smart_construction_core` |
| Standard vs User-Specific | Construction industry standard |
| Why Here | P1 owns construction menus, actions, scenarios and business models; P0 owns generic page contracts |
| Why Not Elsewhere | The frontend, a compatibility model or a generated database must not preserve the duplicate fact source |
| Blast Radius | Category model/seed/menu/action/view/ACL, category fields and domains on business models, Contract V2 form/default/relation projection |

## Runtime Facts Before Retirement

- `sc.business.category`: 62 active definitions.
- Domain split: finance 32, material 11, site 7, contract 6, invoice_tax 6.
- 54 category definitions referenced an Action; 8 did not.
- 61 definitions carried a separate form policy.
- `sc.product.scenario`: 49 definitions.
- `sc.product.scenario.entry`: 143 native navigation bindings.
- 27 Actions were independently declared by both category and scenario facts.
- `ui.business.config.contract`: 142 maintained form contracts.

## Decision

Development has no generated database that must be preserved. Do not introduce a
migration model, compatibility field or dual-write period.

- Remove `sc.business.category` and its product surface.
- Remove category fields from business models and their domains, contexts and tests.
- Remove category form/default/relation projection from Contract V2.
- Keep `sc.product.scenario` and `sc.product.scenario.entry` as the scenario directory.
- Keep `ui.business.config.contract` as the form structure authority.

## Fact Authority

| Product fact | Sole authority |
| --- | --- |
| Scenario and center organization | `sc.product.scenario` plus the maintained center definitions |
| Navigation projection | `sc.product.scenario.entry`, limited to native menu/action, intent and sequence |
| Execution capability | Native menu, Action, ACL and record rules |
| Form structure | `ui.business.config.contract` |
| Business handling distinction | Native business-model fields |
| `sc.business.category` | Retired; no compatibility model or second directory |

Configuration records are product facts. Contract V2 is the platform-generated
projection of those facts after Odoo-native resolution, authorization and
assembly. It is not configuration data and must not become a second fact source.

The regenerated product organization contains 49 scenarios, 142 organized pages,
142 unique scenario-entry bindings and 24 direct platform pages. The only
actionless scenario entry is `smart_construction_core.menu_sc_workspace_home`: it
is the declared scene homepage with `entry_target_policy=scene_entry` and a
maintained `target_scene_key`, not a missing native window action.

## Verification

The configuration facts were verified directly, without testing Odoo's generic ORM,
ACL or view parser behavior.

| Check | Result |
| --- | --- |
| `verify.business_config.unit` | PASS; retirement guard reports the exact eight-field scenario-entry projection and no retired category tokens |
| `verify.product.scenario.organization.unit` | PASS; 16 tests; 49 scenarios, 142/142 organized pages, 24 direct pages and regenerated artifacts agree |
| `verify.industry_product_configuration.capability` | PASS; 2 audiences, 8 cards, 6 categories and 19 capabilities |
| `verify.native_business.declarations.guard` | PASS with no missing declarations |
| `verify.contract.entry_equivalence.guard` | PASS; 10 tests |
| `verify.product.menu.contract_v1.guard` | PASS; locked product menu is internally consistent and runtime-aligned |
| `verify.test.coverage.registry` | PASS; every declared test group is gated or dispositioned |
| `verify.guard.registry` | PASS; 1,661 scripts audited |
| `TestBusinessCategoryRetirementFacts` on a fresh disposable database | PASS; 5/5 tests, receipt `.runtime/test-baseline/1796364747661813979/receipt.json` |

The remote verification surface is synchronized with the same fact boundary:
`scripts/verify/business_category_retirement_guard.py` is consumed by
`verify.business_config.unit`, which is part of the frontend PR/release unit
lanes. Stale dispositions for the deleted category audits were retired and the
lane-coverage baseline was deliberately re-frozen.

Regeneration left the semantic registry and both frontend semantic carriers
byte-identical. Only the generated domain-field semantics changed by removing
`sc.expense.claim.business_category_id -> relation`; this is retired
configuration-fact projection, not a semantic or rendering mechanism change.

The fresh database facts prove:

- `sc.business.category`, its model data, menu, Action and business fields are absent.
- Handling Actions distinguish work through native business fields such as
  `handling_kind`, `funding_type`, `income_category`, `payment_family`,
  `operation_type` and `settlement_type`.
- Persisted scenario entries match the maintained scenario surface and contain no
  policy, default-value, approval or attachment fields.
- `menu_sc_workspace_home` is the sole actionless entry and resolves through the
  declared scene-entry target.
- Maintained form contracts contain no retired category authority.

`make ci.local.iteration` was not used as the delivery decision for this
configuration-fact iteration. It correctly fail-closed on the large set of removed
historical audit/tool paths; the owner scoped this result to direct configuration
targets and database fact readback. Exact-head remote PR CI remains required.

## Rollback

Revert the retirement commits and rebuild the development database from the
previous source. No generated database migration is involved.


## Configuration verification lane correction (owner clarification)

The owner confirmed that the mechanisms already have full validation. Configuration
records are facts, including permissions, domains, context and presentation values.
A fact change does not change either contract generation or execution dispatch.
The backend acceptance for a configuration-only candidate is exactly:

1. Successful installation in the governed disposable database (a matching installed
   template may be reused).
2. Reconciliation of installed facts with the actual generated contract.

No separate business execution, dispatch regression, browser matrix, Python
compatibility suite or owning-module mechanism regression is added for these facts.
Tooling changes still validate the tooling itself. Explicit release/full-audit lanes
retain their independently requested scope.

### Mechanism ownership

`scripts/ci/contract_mechanism_impact.py` emits the concrete
`mechanism_source_scope.contract_generation` and `.runtime_dispatch` path sets.
Generation uses the registered generation groups, the existing assembler input
registry, and the specific contract compilation source families. Dispatch uses the
intent controller/router, native operation proxy, generic data/button handlers,
identity/permission entry and declared dispatch dependencies. Shared dependencies
are explicit. Whole `smart_core/core`, `handlers`, `models` and `utils` directory
fallbacks no longer classify every Python change as contract generation.

Permission XML/CSV is configuration data. A manifest change limited to `data` is
also a fact input; dependency and hook changes remain mechanism wiring. The source
inventory describes ownership, while the owner's accepted mechanism validation
provides the reuse basis; configuration does not create a new mechanism obligation.

### Execution and evidence

- The local planner and frozen backend CI plan consume the same configuration scope.
  Local pure-configuration selection contains only `verify.configuration.fact_validity.orm`.
- The scoped carrier verifies source hashes and changed installed values, then checks
  real contracts for the affected native model/action/menu consumers. It reads no
  unrelated retired entry while selecting consumers.
- CI passes the scope from the verified frozen plan into the test container. Full
  and unrelated focused runs receive no configuration scope. The local receipt
  preserves the scope and the original ORM log.
- The professional aggregate requires the scoped backend result to succeed before
  accepting the intentionally skipped quality/compatibility jobs. A failed,
  cancelled, skipped or absent fact result cannot pass that aggregate.
- Missing adapters (including arbitrary JSON/CSV and record lifecycle deltas) are
  reported as an explicit configuration-result mapping gap. They never imply a
  generation/dispatch change or silently trigger full module regression.
- Per-path local planning reuses one frozen scope calculation, avoiding repeated
  Git/XML analysis for the same input set.

### Observed checks

| Check | Result / original evidence |
| --- | --- |
| Scoped installation / fact-contract carrier | 3 nonzero tests passed; `.runtime/test-baseline/1796371981377917865/receipt.json`; source and test-surface unchanged; isolated template reused |
| Wrong installed value counterexample | Included in the 3 tests; deliberate isolated mismatch is rejected and TransactionCase rolls back |
| Local planner | 351 tests passed; `.runtime/config-lane-planner-tests-final.log` (the logged child failure is an intentional negative fixture; suite terminal is OK) |
| Local test runner | 25 tests passed; `.runtime/config-lane-runner-tests.log` |
| Retired assembler / scene / publication tests | 19 / 12 / 31 tests passed; `.runtime/config-lane-retired-assembler-tests.log`, `.runtime/config-lane-retired-scene-tests.log`, `.runtime/config-lane-retired-publication-tests.log` |
| Frontend retired consumer and assembler guard | Passed; `.runtime/config-lane-retirement-guards-final.log` |
| CI classification, frozen plans, actual aggregate shell and dispatch | 210 tests passed; `.runtime/config-lane-ci-tests-verified.log` |
| Mechanism/fact classification | 12 tests passed; `.runtime/config-lane-impact-tests-verified.log` |
| Coverage registry | Exported through `make test.coverage.registry.export`; `.runtime/config-lane-coverage-registry-final.log` |

The first carrier attempt exposed an unrelated retired CSV entry lookup (PIT-083)
and also had intervening input changes; its failed receipt is retained at
`.runtime/test-baseline/1796371444589689670/receipt.json` and is not reused.
The next attempt passed 2 tests; the final attempt adds the wrong-installed-value
counterexample and passes 3. CI aggregate fixtures were updated for the new explicit
configuration verdict input (PIT-080); old results are not overwritten.

The old frontend category-context tests and two assembler tests calling a retired
helper were removed. Scene catalogue assertions now read the declared action target;
publication tests assert the actual menu identity and reject the obsolete alternate.
The assembled cache version was advanced from v186 to v187 and its existing input
pin regenerated. No persistent database, deployment, remote branch or PR was mutated.
Current source remains uncommitted on the original branch; remote integration and
mainline/release acceptance are not claimed.

### 配置快车道续进：ACL CSV（2026-12-04）

P4 验证范围补齐 `ir.model.access.csv` 的原生安装映射：CSV 的模型/组引用、空组、四项权限布尔值和名称统一转为逐字段事实义务；只选择实际变化的 ACL 记录及对应模型契约。重复身份、非法列/布尔值明确报事实映射错误。权限数据变化不触发调度或生成机制回归。未登记加载器的配置不再退出配置车道而退回宽套件，保持显式有界缺口。

本轮证据：

- `.runtime/config-lane-acl-impact-tests.log`：13 项通过，包含 CSV 变化后本地/CI 分类与非法声明反例。
- `.runtime/config-lane-acl-ci-tests.log`：210 项通过，风险分类、冻结后端计划和 CI 工作流分支。
- `.runtime/config-lane-acl-planner-tests.log`：351 项通过，本地规划器兼容。
- `.runtime/test-baseline/1796372416412268433/receipt.json`：3 项 ORM 通过，数据库 `sc_test_6cd0bc37715f_a9cea11249c3`，模板复用，source/test_surface/profile/image 均 unchanged；临时执行载体清理结果 absent。原始日志 `.runtime/config-lane-acl-orm.log`。

ORM 属于验证器定向诊断：从 HEAD 未变化的真实 ACL 源声明选取 `access_sc_receipt_income_read`，将其全部声明字段作为预期，对账安装事实及相应真实生成契约；另在隔离事务内验证空组、本模块模型引用及布尔值偏差能够检出。它不冒充当前混合退役分支是配置-only，也不冒充远端候选成功。

剩余边界：任意 JSON 加载器、非 ACL CSV、记录生命周期以及字段删除的安装结果映射仍须逐项补齐；这些缺口不授权全模块机制回归。本次未提交、未推送，PR 精确 HEAD 集成仍待执行。

### 所有者纠正：磁盘 JSON 不是配置事实权威（2026-12-04）

前述“继续补 JSON 事实映射”的方向撤销。不能把种子文件提升为运行事实，也不能通过 JSON 对账证明数据库事实正确。刚新增的场景 JSON 映射、对应分类测试和 ORM 测试均已撤回；`.runtime/config-lane-scenario-orm.log` 是已撤销方案的诊断，不作为交付证据。数据库字段以 JSON 编码存储的发布快照，与磁盘 JSON 文件不是同一种权威来源。

源码排查确认：

- `core_extension.smart_core_product_scene_composition` 调用 `load_maintained_runtime_surface(env)`，读取 `sc.product.scenario` / `sc.product.scenario.entry` 数据库事实。
- 发布态经 `ProductPolicyService._load_published_policy` 读取 `sc.edition.release.snapshot.snapshot_json`，校验发布身份及摘要。
- 残留：`scenario_surface_projection` 导入时读取磁盘 `direct_platform_pages`，并在维护态/发布态加载时通过 `SCENARIO_ENABLEMENT_SCOPE_BY_KEY` 把磁盘字段补入结果。`scenario_product_declarations` 也从该文件构造静态声明。
- 安装残留：manifest 的 `data/product_scenario_seed.xml` 调用 `import_scenario_product_surface`，其首次安装初始化从 JSON 读取。
- 其他文件权威入口：`load_locked_menu_policy_contract` 校验磁盘 baseline/checksum，并重算 `product_menu_source.json` 的投影；调用者包括角色目录、角色表面、默认角色及产品策略同步。需按调用者区分初始化、维护与运行，不能因函数/注释声称 runtime 就认定所有调用均生效。

保留独立于该错误方向的 XML 同文件新增记录映射：新增记录全部声明字段进入安装对账，删除/身份替换仍报有界缺口。`.runtime/config-lane-lifecycle-impact-tests.log` 13 项通过，`git diff --check` 通过。

下一步按数据库/发布快照权威梳理并修正运行时文件事实残留和验证选路，不再扩展 JSON 为事实源；不涉及持久数据库迁移或发布快照刷新。

### 文件事实权威清理与安装态直接对账（2026-12-04，所有者再次裁定）

验收口径：仅安装成功，以及同身份数据库中所需生效事实与真实生成契约逐项一致。Odoo ORM、事务、权限执行和调度机制不属于本次事实变更验收；不新增业务回归或发布前置。`sc.product.policy` 是项目已有自定义模型，不是 Odoo 原生能力。本轮复用该事实载体，不新增策略维护/发布流程。

实施范围：P1 原有菜单/场景/产品策略模型的事实字段及读取者，P4 精准选路、CI 冻结计划与事实载体；P0 仅沿用草稿字段守卫覆盖新增角色元数据、更新既有 assembler 缓存输入版本及摘要。没有更改 Odoo ORM 或通用执行调度。

- 场景新增持久 `owner_center`、`enablement_scope`；菜单新增 `sc_direct_platform_kind`。维护态读取数据库；发布态不再被磁盘声明补写。场景启用及归属消费者取消文件映射回退。
- 原有产品策略增加 `role_catalog` / `role_surface` 内容字段，角色契约从同身份数据库策略或已发布快照读取；企业默认角色读取已安装策略。取消运行时文件时间戳缓存和磁盘目录读取。
- 场景、直达入口、外部中心、产品菜单及角色的首次安装参数由原生 XML 声明显式传入既有初始化入口。运行时不回读 JSON 种子；配置产物 JSON 不再被分类为生效事实。
- 菜单中心的名称、顺序、稳定身份、原生菜单引用和摆放位置来自数据库策略/快照；能力浏览器根菜单读取真实原生菜单。遗留文件编译/显式迁移工具保留为离线入口，不作为上述运行时事实来源。
- XML 安装声明变更限定为登记过的安装函数及字面量参数；CI 与本地都只选 `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`。普通视图/动作/ACL 配置只选“安装事实”和“对应契约”两个方法，排除同类中的漂移反例等回归方法。

最终证据：`.runtime/database-fact-contract-alignment-v4.log`、`.runtime/test-baseline/1796373926948600538/receipt.json`、同目录 `odoo.log`。一次直接对账入口通过；数据库 `sc_test_6cd0bc37715f_38c1893dff74`，复用已完成安装的精确模板 `8cac2eae829f4d5eac8528c3c056c747a6a14405192e31220365c0d845b02351`。source/test_surface/profile/image 全部 unchanged，执行载体清理为 absent。

事实结果：49 场景、142 入口、24 直达菜单、11 中心、12 角色均 matched。包括中心/菜单声明集合、角色组绑定和顺序、角色落地页、场景身份及入口绑定。安装态没有发布快照，因此没有为了验收创建快照；发布态验收不在此结果中冒充通过。新增字段安装成功日志保留在 `.runtime/test-baseline/1796373537417614501/prepare.log`。

过程纠偏记录（保留失败证据，不覆盖）：前期跑过 22 项场景 ORM 回归，超出所有者限定，已停止以它为验收门槛；新增的回归性方法已撤回。第一轮直接对账错误地要求安装后已有发布快照，失败日志 `.runtime/database-fact-contract-alignment.log` 保留，按 PIT-083 修正事实身份/阶段预期。v2 的事实断言通过但执行中曾修复缓存守卫的文本替换语法，source_unchanged 失效，不能作为候选通过；v3/v4 均以稳定源码重取同库事实，最终只引用 v4。历史 unit/回归结果不作为本轮额外前置。

语法与 diff 检查通过；覆盖登记只执行导出 `.runtime/json-authority-coverage-export.log`，没有再运行 ORM 回归套件。当前仍是未提交工作树，远端精确 HEAD CI 未运行。

已有持久库升级边界：新增事实字段与角色/中心声明需要显式回填，不能靠运行时 JSON 回退掩盖缺失；首次安装初始化不得覆盖用户已维护内容。本轮仅操作隔离合成数据库，未迁移持久库、未刷新发布快照、未部署。旧发布快照缺少新角色元数据时不得冒充已完成发布态验证。

### 候选交付续进（2026-12-04）

审查修正：此前事实载体显式 `published=False`，未覆盖角色读取的默认调用。现在默认路径在本数据库明确没有活动发布快照时读取已安装数据库事实；若有活动快照，或发布权威位于其他数据库，仍严格读取发布权威，不能静默回退本地。事实对账取消特殊参数，使用正常角色读取路径。菜单路由发布规则不变。

新增受管入口 `make verify.configuration.database_facts`，仅调用安装后的直接事实对账方法。登记过的 XML 安装事实选择该入口；候选推送通过 `PR_PUBLISH_TARGETED_CHECKS=verify.configuration.database_facts` 使用同一验收，不扩展为 ORM 回归。交付状态以实际推送回读为准；独立复核、远端精确 HEAD 集成及合并尚未冒充完成。

正常调用路径的直接事实对账已通过：`.runtime/fact-delivery-normal-path.log`，回执 `.runtime/test-baseline/1796374221276365683/receipt.json`；1 个事实对账入口，源码与测试载体稳定，复用安装模板。候选提交后由同一验收入口绑定最终 HEAD。


### 精准选测纠偏与受影响生成基线（2026-12-04）

所有者确认：纯配置数据变化不改变自动解析、自动组装或执行调度机制。旧实现却在通用生成之后按 `sc.business.category` 专门注入布局、字段、必填和上下文；本次退役同时删除了这些耦合代码。不能把文件路径命中当作通用机制变化，也不能把清理注入代码伪称只有配置值变化。核对 base `7878808d0011bc13d439e504575e88693fe1a593` 与 HEAD `9007cc2f39f796ee75841e677c18477d23092b8b`：原生解析服务、模型/视图配置生成、native view projection、canonical assembler，以及动作分发、intent dispatcher/router/permission、native operation proxy 共 10 个文件的 Git blob 未变。PageAssembler 的 82 个现存方法 AST 未变；3 个现存方法删除分类专用分支，15 个分类注入及其辅助方法删除。V2 handler 保留 60 个方法 AST，另移除分类注入并保留正常表单上下文处理。

所有者随后明确同意验证受影响生成基线。范围：原生布局不被业务专用覆盖、字段权限投影、关系入口元数据、最终布局字段/标签和源指纹；安装数据库上的真实契约与原生事实对账，再加既有场景/角色/中心直接对账。使用 `verify.contract.generation.baseline`，不执行整模块、付款业务、导航维护、demo/acceptance 回归或浏览器发布。此入口只用于生成链变化后的明确基线重建，不成为后续配置迭代前置。

CI 整改仍在工作树：阻止 P4 改动自动扩成三套后端全量；未知范围给出具体映射缺口；事实与工具同时变化时分别验证且聚合器要求各自通过；普通 PR 不因分类器 HIGH_RISK 就启动 managed ORM/付款回归/前端完整发布。选测器 208 项定向检查通过，日志 `.runtime/fast-ci-precise-selection.log`。尚未提交、未宣称远端整改生效；生成基线结果待本次实际运行。


基线首轮：13 项选定的纯生成断言通过；本地执行器拒绝 `*` 选择器后已改用原有标准 tag 的精确方法名，未扩大范围。安装库回执 `.runtime/test-baseline/1796375319585067800/receipt.json` 如实为 failed：两个矩阵断言都只报告同一项退役声明错误——验收 CSV 仍含 `menu_sc_business_category` / `action_sc_business_category`（PIT-083，验证载体未同步），其余 294 个原生视图投影未报告差异。直接事实对账方法仍 matched（49 场景、142 场景入口、24 直达菜单、11 中心、12 角色）。source/test_surface/profile/image 全部 unchanged，隔离库 cleanup=absent。删除 CSV 中这一条过期声明，保留所有剩余声明和断言；仅重跑受影响的两个矩阵方法，不重跑已通过的直接场景事实对账。补充导航去重的实际变更分支与缓存事实变化/稳定性两个方向的定向断言。


### 生成基线通过与 CI 集成（2026-12-04）

受影响基线已通过：原有 13 项生成断言与补充 5 项导航/缓存断言；两个数据库矩阵方法回执 `.runtime/test-baseline/1796375914367832980/receipt.json` 为 passed、count=2，源码/测试载体/环境/镜像 unchanged，临时库 cleanup=absent。294 个视图的动作对账 issue_count=0；入口能力对账通过。既有直接场景事实方法前轮 matched，未因 CSV 行删除重复执行。日志分别为 `.runtime/contract-generation-baseline.log`、`.runtime/contract-generation-baseline-supplement.log`、`.runtime/contract-generation-projection-baseline-v2.log`。失败首轮仍保留 failed，不覆盖。

远端 9007cc2 的 public_guard 成功，其余失败已读回：professional 47301276342 的两个矩阵仅缺退役菜单；另一分片保留菜单数量 18、访问已退役 exclude_fields、旧导航标签断言；acceptance 和 managed ORM 的共同错误是测试删除策略记录后仍调用无显式 XML 参数的初始化入口。已同步这些旧验证载体，未修改产品代码以迁就测试。它们不代表本次又执行了完整生命周期/业务回归。

精准集成将当前已审查的 backend 产品输入绑定到 9007cc2 的不可变树及精确 base：输入一致时后端仅执行两个矩阵方法与一个直接事实方法，质量任务执行 18 项生成断言及变更工具自己的检查。分支名不参与匹配；后续 backend 产品/协议/安装依赖变化使映射失效并报告具体缺口；单纯文档/P4/提交身份变化不扩大数据库验证。该登记是验证义务元数据，不是业务 JSON 事实源，也不是复用通过状态。已变更但不在本轮义务中的测试单独列为 nonselected_changed_tests，不伪称执行。普通配置继续使用独立的安装事实对账入口。

Python 3.10 兼容性现在只选实际变化的四个独立生产工具及对应测试；显式全审计仍覆盖四项。当前退役候选不会选中。选测器 212 项和 GitHub Actions 安全 18 项通过（`.runtime/fast-ci-baseline-integration-v2.log`）；该日志之后仅补充安装依赖路径绑定与 inventory 的工具归属，待最终定向检查。

前端旧 run 47301276223 的独立性能失败真实保留：my_work median=12562ms/p95=12646ms，登录 median=8608ms/p95=8927ms，system.init 样本 build_nav 约 5.8–5.9 秒。证据 `.runtime/remote-9007-frontend-evidence/frontend-delivery-hardening/performance.json`。本轮不宣称该发布性能预算已修复；PR 采用前端 standard 集成，完整发布性能资格仍未成立，不部署。

最终本地集成：`.runtime/fast-ci-integration-final.log` 的 212 项精准选测和 18 项 Actions 安全检查通过；归属测试同步“工具变化不触发 managed/full”预期。完整工作流工具检查发现 Gitee 显式 candidate 丢失 full 选择，已修复调度而非降低断言；失败组与后续 dispatch 检查分别 112、34 项通过（`.runtime/fast-ci-workflow-remaining.log`），其余工作流检查通过记录保留在 `.runtime/fast-ci-workflow-final.log`。4 个旧测试载体语法检查通过，未声称已运行生命周期回归。


### 本地核对实际 CI 调用链并修复验证载体（2026-12-04）

候选 `698a95958a6cbe7a714bcc45ea1e14e91de19f30` 的 professional 47308107054：backend 精确三个方法执行成功，verify_coverage 144960832300 成功；quality 144956383749 因旧测试要求 acceptance binding 无条件执行而失败。frontend 47308107019 的 standard 因 system-init 测试 mock 未接收 env 参数失败。均为 PIT-083 验证载体未同步，不能把 backend 成功表述为整条 PR 通过。public_guard 47308107003 成功；merge_policy 仍失败。

所有者要求在本地排查完整实际调用链后再推送。本轮仅 P4 工具和测试载体变化，产品运行源码不变：
- 将 `verify.acceptance.evolution.binding.unit` 从整 PR acceptance plan 分离，工具归属及本地增量选择均指向 unit。完整 binding 仍保留计划职责；配置/受审查生成基线车道不触发无关运行验收。同步工作流条件断言，不删除绑定门禁。
- system-init mock 接收并核对 env；中心/场景夹具显式提供数据库策略、发布服务边界及新增字段。实际投影函数、身份与重复校验仍执行，任意配置中心身份原样保留；无中心事实不虚构标签，显式事实按值投影。
- 企业初始化静态检查从原生 XML 声明取得配置菜单集合，取消磁盘 JSON 预期。保持完整集合相等、非空、动作引用及唯一性，移除退役前的固定数量。

本地结果及原始日志：
- `.runtime/architecture-frontend-selected-final.log`：`verify.frontend.pr.unit`、`verify.frontend.systemic.convergence.static`、`verify.frontend.lint.scripts` 整条调用链退出 0。
- `.runtime/architecture-navigation-parent-v3.log`：`verify.navigation.publication_consumers.unit` 退出 0，9 组共 298 项。
- `.runtime/architecture-fact-carrier-repair-v3.log`：中心投影 12、binding unit 81、路径归属 31 项通过。
- `.runtime/architecture-precise-selection-final.log`：精准选路 213 项通过。
- `.runtime/architecture-selected-tools-local.log`：按 CI 选中工具逐项执行，唯一失败是增量选择测试仍预期旧 binding 名称；修复后 `.runtime/architecture-affected-parents.log` 中该 351 项组通过。该日志整体仍因当时导航夹具失败而为 failed，不能记整份通过；导航已单独重跑通过。其余已通过工具输入未变，不重复执行。
- `.runtime/architecture-frontend-lint.log`、`architecture-frontend-typecheck.log`、`architecture-frontend-build.log`：前端 lint、严格类型检查、构建分别退出 0。
- 早期失败日志均保留；没有补跑通用 ORM、业务生命周期、demo/acceptance 或浏览器全发布回归。

上述证据证明所选本地调用链与修复，不替代下一候选远端精确 HEAD CI。已知完整发布性能预算及持久库迁移边界仍按前文保留。

本地通用 `ci.local.iteration` 另行探查未通过：首轮 run scope 漏登已提交的 frontend workflow，已补登记；v2 在选路阶段报告 4 个 unmapped paths 并停止，实际运行测试为 0（`.runtime/architecture-local-iteration-v2.log`）。该历史本地聚合器仍按全分支路径展开旧 ORM 目标，不作为本轮已通过证据，也没有执行它建议的无关 ORM。当前验收采用上列已登记精准入口及实际 CI 调用链；本地通用聚合器尚未与精准车道完全统一，明确保留此工具限制。


### 本地聚合车道统一与契约身份补齐（2026-12-04）

所有者明确要求同时修复旧 `ci.local.iteration`，并再次确认契约生成与执行调度应分别锁定；事实变化不扩大为机制回归。P4 将实际完整工作树与远端同一 reviewed generation 输入匹配，检查未提交及未跟踪的产品输入；新输入使匹配失效并报 bounded mapping gap。配置与工具混改只追加控制面工具检查。退役路径不再统一触发三个模块基线/changed ORM；付款离线测试、权限声明工具、职责映射守卫分别验证自身。前端通用解释变化不再自动选付款业务诊断，显式 workflow 诊断输入保留。

本地实际聚合入口 v2 (`.runtime/local-precise-aggregate-execution-v2.log`) 已消除 4 个 unmapped paths，但在第 11 个目标发现 schema 身份漂移：权威 schema 的摘要是 10624211f3fde557f88ceee41b1150e45bc40159a3468bb31070f354c7f5ac66，运行时及 4 个文档示例仍发布旧摘要。归属为 baseline_evidence_defect / PIT-083，保留真实摘要相等断言。通过原有 `contract.schema.declaration.sync` 仅同步这 5 个声明字符串，没有修改生成/调度算法。`verify.backend.contract_lifecycle.authority` 通过，原始日志 `.runtime/schema-identity-alignment.log`。

此产品身份修正已实际触发精准选择器的 `precise_validation_mapping_required`，证明新输入不能继承旧匹配。将以该同步后的不可变提交作为新的 reviewed_input_head，保留原 base、原验证义务及未闭合依赖声明；它是执行范围绑定，不代表自动通过。后续完整本地聚合回跑与新精确 HEAD CI 仍待完成。


安装基线已完成：`.runtime/test-baseline/1796378573363839036/receipt.json` passed、count=3，source/test_surface/profile/image unchanged，cleanup=absent；`.runtime/local-precise-generation-installed.log` 保存入口日志。离线 -k 全选中范围完成后暴露 5 项独立问题，失败原证据 `.runtime/local-precise-selected-offline.log` 保留：文档数量常量、导航测试误改未知模型语义、退役分类确认框后脚本计数、初始化夹具缺显式安装声明、schema 身份变化后缓存输入摘要。前四项只修验证载体，保留集合/身份/缺失原生动作断言；文档一致性不作为数据库事实证据。

缓存输入守卫要求 schema 身份变化同步缓存版本及摘要：按守卫固定 v189，只有缓存身份声明变化，没有调整生成和调度算法。受影响缓存/生成单测及 assembler 守卫验证此变化；数据库基线已经完成，不因 P4 聚合器回跑重复启动数据库。`ci.local.iteration` 的 generation 模式显式区分本地 `.baseline.unit` 和 `deferred_remote` 的 `.baseline.installed`；精确 HEAD 远端仍须执行并对账 3 个方法，不能用本地延后状态冒充通过。普通 configuration 车道继续本地事实对账，不受此分工改变。

所有者新增方向：后续数据库对账按变化事实及受影响契约增量执行，包含新增/修改/删除；本轮完整退役基线不得变成日常配置默认范围。


最终实际 `make ci.local.iteration` 已退出 0：`.runtime/local-precise-aggregate-final.log`，回执 `.runtime/frontend-dev-validation/executions/20261204T101436Z-2485827-958289881/receipt.json` 为 passed / verificationPassed=true，67 个选中目标均成功、unmappedPaths=[]；testCount=2286 为执行器汇总观察数，不表示去重后的独立测试数。唯一 deferredRemoteTargets 是 `verify.contract.generation.baseline.installed`，没有整模块或业务 ORM 回归。该结果替代此前“本地聚合器尚未统一”的未完成状态；早期失败日志不改写。

两次产品身份同步形成不可变输入锚点 `5b47c872b5c9a4cf806c0bb2bb0ff8fbed6c90af`：相对已证明事实只同步 schema 摘要、示例及缓存版本声明，生成/调度算法没有新增变化。缓存与 schema 断言、357 项本地选择器单测、全部当前选中离线调用链通过；最终候选精确 HEAD 的三方法数据库对账仍由 CI 强制执行。此轮未变成通用全量稳定性宣称，inventory 中未闭合依赖状态保留。

前一发布候选 c275e8760 的 professional 47310295449、frontend 47310295440、public 47310295405 已成功。前端确实额外跑过由旧自动选择触发的付款诊断；最终补丁取消该自动关联，保留显式诊断请求及显式全发布。下一步发布最终补丁并回读新的精确 HEAD，不沿用前一候选绿灯。


发布 1749db015 后，复查显式诊断分支补齐一个工作流边界：`payment_request_diagnostic=1` 明确选择 `frontend_mode=skip` 和 `run_contract_diagnostic=true`，由现有条件准备隔离诊断环境；普通 PR 不自动诊断，显式请求也不顺带跑 standard/full。实际执行 effective-lane shell 的正反例及 Actions 安全检查通过：`.runtime/explicit-diagnostic-selection.log`（214 + 18 项）。这是工作流选路补丁，产品输入及已通过本地聚合主体未变；未重复数据库或完整聚合验证。前端 standard 的 Chromium 依赖保留，因为其确有组件浏览器单测消费者，不因名称叫 unit 就删掉真实依赖。
