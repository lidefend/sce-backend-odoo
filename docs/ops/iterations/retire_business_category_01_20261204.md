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
