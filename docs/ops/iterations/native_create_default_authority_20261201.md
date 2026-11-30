# Native Create Default Authority

## Identity

- Baseline: `8cb31392be2002433dbaae9e6aa77396b097b2ed`
- Branch: `fix/native-create-default-authority-20261201`
- Layer: P0 generic `api.data` create preparation
- Affected product surface: `sc.business.role`

## Evidence

The daily form contract declared `form.save` with `intent=api.data`,
`operation=create`, `allowed=true` and `requiredRight=create`. The same request
was denied by the handler with `PERMISSION_DENIED`.

Native diagnostics established:

- `the business configuration administrator` has `group_sc_cap_business_config_admin`.
- The model ACL grants create.
- A direct user-scoped `create()` with name, code and company succeeds.
- The handler adds readonly defaults such as `state` and `source_kind`.
- The business role model correctly rejects those system-owned fields.

## Decision

Generic create may merge normal writable defaults, but must not materialize
unsupplied readonly defaults into the caller payload. The native model
`create()` remains the owner of those defaults and of all lifecycle validation.

## Validation

Default boundary: 42 tests passed with the real default merge helper.
The first ORM attempt passed its 51 cases but its candidate receipt failed because
source bytes changed during execution; retained as invalid evidence.
The second stable attempt passed 53 cases, including actual role create and
rejection of explicit system-owned fields. This result predates proxy convergence.

Expanded execution-chain validation is pending: real request permission, Registry
resolution, router, BaseIntentHandler, native proxy, response normalization and
readback. Only the authenticated HTTP carrier is supplied by the test; this is not
a browser/token/HTTP end-to-end claim.

Independent review is excluded by the owner's explicit instruction.

## Unified intent convergence audit and change

The actual web createRecord/writeRecord functions use api.data with an op payload.
Previously this handler called ORM create/write directly and was omitted from the
closed generic-intent guard. api.data.create/write separately used the native proxy.
The initial/retry create and write now use NativeOperationProxy, and api.data is
registered in the guarded surface. AST negative tests reject a direct ORM mutation
even when another call in the same class uses the proxy.

Public envelopes remain distinct: api.data.create/write include an idempotency
protocol; api.data retains the existing form/list envelope. Shared native execution
does not by itself establish complete protocol convergence.

Owner follow-up retires all twelve model-bound public intents. Payment lifecycle
uses the existing native methods; settlement operations and BOQ quantity operations
are exposed by native model methods. Live consumers resolve current V2 action
identity and call execute_button. The migration allowance is deleted; no aliases
or compatibility dispatcher remain. Historical blocked probes are not runtime
coverage and remain blocked by the existing probe lifecycle registry.

Known evidence limitation: the generic guard proves declared call sites, not all
Python control flow. Authenticated ORM request-chain tests complement it. Browser,
namespace/token transport, remote integration and deployment remain separate gates.

## Final default and retry boundary

Model-owned fields are excluded after fallback hooks as well as before default_get.
A NOT NULL retry cannot manufacture a model-owned default either. Explicit caller
values remain subject to the native model's rejection. The real fallback test uses
a readonly user_id with a current-user fallback, ordinary writable defaults,
explicit values and the industry skip hook.

The authenticated request-chain iteration passed all 54 business-role tests before
this final fallback hardening. Final affected iteration and mutation rollback tests
will bind the resulting candidate inputs.

## Dispatcher test collection closure

The combined atomicity/dispatcher selection executed only the 12 atomicity cases.
The existing dispatcher test group was explicitly unwired and its module absent
from smart_core.tests. It is now imported and has a dedicated governed ORM target
and on-demand coverage disposition. That target executed all 4 tests successfully;
no claim is based on the earlier combined-tag success. The final request-chain
journey also follows the frontend's separate api.data.unlink intent.

Permission execution follow-up (owner requested immediate unification): remove
the duplicate request-middleware group gate and converge the four legacy run
overrides onto BaseIntentHandler.run. Keep request scope/navigation and native
ACL/record checks. Verify one real policy decision per authenticated CRUD call,
fresh denial on a subsequent execution, and uniform run inheritance across the
installed handler registry. Prior 24-target iteration passed at receipt
`.runtime/frontend-dev-validation/executions/20261130T175837Z-4176350-354627928/receipt.json`;
this predates the permission follow-up and is not evidence for the new candidate.

Follow-up evidence: 58 permission/legacy-body unit tests, 5 dispatcher/registered
handler ORM tests, 54 business-role ORM tests (including one real decision per
CRUD execution), and 101 capability ORM tests passed. Incremental selection
initially lacked three legacy-handler mappings; those paths now select the
registered permission target. The next iteration stopped at a stale design
source hash for intent_permission.py (baseline/evidence defect, PIT-057). Native
permission ownership remains unchanged in that design; only its source fingerprint
was refreshed. Full remaining incremental validation and remote CI are pending.

The resumed iteration passed 23 executed targets before the assembled-cache pin
guard rejected the changed authorization inputs (PIT-009). Bump the existing
assembled contract cache from v159 to v160 and re-pin source evidence so stale
permission projections cannot survive the change. No authorization-decision cache
was introduced. Validate the repaired guard and remaining affected checks.

Final local follow-up: repaired cache/assembler, contract design, stable projection
and generated-evidence preparation all passed. The final cache-version-only
follow-up uses targeted checks; no full final iteration pass is claimed. Earlier
54 business-role, 101 capability, 5 registry/dispatcher and 58 permission unit
cases establish the unchanged authorization behavior. Exact-head remote
integration and deployed browser/token acceptance remain pending.


## Retirement follow-up verification

The real native action tests exposed missing required_params in the canonical
runtime action projection (PIT-061). Fixed the shared assembler, retaining rejection
of undeclared parameters. Initial test template preparation also exposed model
import ordering; the extension now loads after its base models. The next real run
executed 34 tests: business chains passed, with two permission-test assertion errors
(no production authorization bypass); corrected both to the observed native
AccessError. The final rerun passed 34 tests: `.runtime/test-baseline/1796064691080029836/receipt.json`.
A subsequent work-card source fix is validated separately below.

Local passed: 203 payment state-machine cases, 158 V2 assembly cases, 17 BOQ service
cases, strict frontend type checks, settlement amount browser unit, five native
client cases, 314 incremental selector cases, backend authority map, cache v161
assembler guard. Logs are under `.runtime/native-create-default-authority/retirement-*`.

Known independent baseline failure: platform_company_access_manifest.guard reaches
unchanged pack_controller.py usage-counter access and fails its existing token
exclusion. This change does not modify that controller or widen company access.
The preceding stale workflow group expectation was corrected to the already
published capability group in ACLs and native menus. Do not report the whole guard
or full local iteration as passed until their actual final results are available.

Remote exact candidate integration remains required; no persistent database upgrade,
deployment or user acceptance is claimed.


Work-card follow-up passed 16 ORM cases with template reuse:
`.runtime/test-baseline/1796064905673330094/receipt.json`. Existing payment review
cards now carry the validated current tier.review source for both detail and
native execution, avoiding an added menu-access requirement. Header action
production/consumption and My Work static guards passed in
`.runtime/native-create-default-authority/retirement-work-ui.log`.

Final supporting checks: 14 probe/tool unit cases and frontend static production build passed. Source-derived intent catalogs were regenerated after retirement. Existing catalog inferred-example validation fails for 12 unrelated intents; canonical snapshot also reveals 13 existing intents missing from the previous export baseline. These failures remain explicit, without accepting unrelated baseline changes. The P1 field completeness declaration guard also fails existing model/form expectations. No complete local iteration pass is claimed.


## 交接记录（2026-12-01，所有者要求准备交接）

### 精确工作区与当前状态

- 仓库：`/home/lidefend/workspace/sce-backend-odoo-enterprise-center-lifecycle-20261130`。
- 分支：`fix/native-create-default-authority-20261201`；HEAD：`855942e1c44c858581c335a96d508ce0aeed811c`。
- 基线：`8cb31392be2002433dbaae9e6aa77396b097b2ed`。
- 本轮退役改动仍在工作树，尚未提交或推送。全部范围见同一 run.json 的 scope；不要重置或清理。
- PR #1089 仍 OPEN，远端 HEAD 为上述旧 HEAD；不代表当前未提交改动的集成验证。
- 所有者明确不要求独立复核。本次交接不扩展任务、不发布、不部署。

### 已实现的结果与关键文件

12 个模型绑定公共意图直接退役：删除五个旧 handler 文件及注册、删除迁移预算文件，不保留别名或兼容转发。业务能力保留为原生模型方法，通过统一 execute_button 调用。

- P0：`BaseIntentHandler.run` 统一意图组校验（已在当前 HEAD）；本轮补齐 `unified_page_contract_v2_assembler.py` 的动作 required_params 传递，execute_button 保留结构化业务错误码，契约缓存升至 v161。
- P1：`models/support/native_business_operations.py` 承接结算查询、预览、引入及 BOQ 数量修改；必须在基础模型注册后导入。`services/native_business_action_contract.py` 负责声明；付款生命周期继续调用既有原生方法。新的投影/结算/BOQ service 不再是 intent handler。
- 权限职责：公共入口校验意图组；执行器校验当前动作身份和来源；原生 ACL、记录规则、业务状态约束继续执行。没有授权缓存或客户端权限兜底。
- 工作台：已有付款卡片也绑定当前有效 tier.review 来源，避免额外要求菜单权限。
- 前端：`api/executeModelAction.ts` 每次读取当前契约身份并调用 executeButton；付款、结算对话框和 BOQ 消费统一入口，缺失/歧义/拒绝的动作立即停止。
- P4：更新有效探针、退役守卫和增量选测映射。已标记 blocked_legacy 的历史探针未恢复运行。

### 可复用证据与未完成项

详细日志见本记录前文和 run.json 的 retirement_validation。关键证据：

- 原生业务/权限 ORM 34 项通过：`.runtime/test-baseline/1796064691080029836/receipt.json`。
- 工作台来源及审批 ORM 16 项通过：`.runtime/test-baseline/1796064905673330094/receipt.json`；与上一组有重叠，不计为 50 项独立测试。
- 158 项装配、23 项运行契约、5 项守卫、17 项 BOQ service、203 项付款状态机通过；前端严格类型、5 项原生客户端、结算金额浏览器单元、构建通过；314 项选测和 14 项探针测试通过。原始日志在 `.runtime/native-create-default-authority/retirement-*`。
- `ci.delivery.freeze.prepare` 通过，日志 `retirement-freeze-final.log`；之后有交接元数据改动，不能称最终冻结候选。
- 最后增量回执：`.runtime/frontend-dev-validation/executions/20261130T190134Z-358246-919893773/receipt.json`。前 14 个目标通过，包括业务角色 ORM、关联多态契约和关联动作集成；第 15 个 `verify.daily.permission_truth.capability.orm` 因交接中断，剩余目标未执行。不要把这一轮记为通过，也不要将未执行误报为无既有定向证据。
- 中断 attempt：`.runtime/test-baseline/1796065580288248183`，只有原始日志，无成功回执；不计通过。已停止对应独立测试 carrier 并确认不再运行。编排进程退出；数据库/Redis 服务和可复用模板保留，没有清理其他工作树。

仍失败的守卫：P1 字段完整性与既有声明不一致；平台公司访问守卫拒绝未改动的 usage-counter 访问；目录推导示例缺 12 个其他意图；重新导出的目录比退役后旧快照多 13 个既有意图。后两项分别见 retirement-catalog.log、retirement-catalog-final.log。未直接接受无关基线变化或弱化守卫。初次增量缺路径映射已修复，最终轮已进入实际执行。

### 接手后的唯一下一步

先运行 `make agent.pitfalls.read`、`make agent.run.resume`，读取当前 run 和上述中断回执。核对当前工作树差异与 scope，按声明输入复用证据；处理已知守卫差异后，使用既有 `make ci.local.iteration` 续跑受影响目标。不得因交接重建环境、默认全量 Quick 或全模块 ORM；模块基线由精确候选远端 CI 承担。ORM 执行期间不要改源码或交接元数据，否则会失效源指纹。

提交/更新 PR 尚未执行。后续只有完成范围及证据核对后再冻结干净提交、通过受管 Make 发布，并读取新 HEAD 对当前 Base 的检查。当前只能报告实现与定向验证结果，不能报告完整收口、主线合并、部署或产品验收。

## Field acceptance boundary cleanup (2026-12-01 continuation)

The existing payment field-completeness JSON had become a second source of
runtime presentation facts. It duplicated field labels, editability, surface
profiles, list columns and form-section expectations. Its guard and unit test
required those copies, and the browser acceptance probe and an ORM test also
consumed the same matrix. This created circular evidence rather than an
independent fact-layer proof.

The file, guard, guard test, Make invocation and all active consumers were
deleted. Field completeness is now evaluated directly from ORM `_fields` and
`sc_ui_usage`, native views and published product contracts, normalized
Contract V2, and browser `data-field-name` readback against the current
Contract V2 layout.

The static project-scope guard remains. Deleted paths retain a selector rule so
an accidental reintroduction is detectable. `verify.guard.registry`,
`verify.generated_reports.guard`, frontend syntax checks and the full
`make ci.local.iteration` passed.

Current full incremental receipt:
`.runtime/frontend-dev-validation/executions/20261130T211630Z-1195352-516897542/receipt.json`
(102 required targets resolved: 38 executed and 64 validly reused; 963 tests
executed in the final pass plus the referenced reusable receipts). This is
local evidence only; exact-head remote CI remains required.

## Active authority-reference cleanup (2026-12-01 continuation)

A residual active ledger statement still said the task detail consumed the
retired P1 field-completeness matrix. Historical iteration records remain
historical evidence, but the active reference-detail ledger and its companion
contract-gap document must describe the current authority chain.

Both active documents now state the same chain: ORM `_fields` / `sc_ui_usage`,
the live native action/view tree, normalized Contract V2, and actual
`data-field-name` readback. The deleted matrix and its guard paths remain only
as retirement-selector inputs, so an accidental reintroduction still triggers
the owning guards.

Affected validation passed:

- `make verify.frontend.page_pattern_reference_parity.unit`: 16 parity tests
  and 13 ledger-guard tests, with 67 entries and 0 unowned gaps.
- `make verify.frontend.contract_basis.unit`: 15 tests, 43 bindings, 9
  exemptions, 3 registered logic sites and 0 open defects.

This follow-up is document/evidence-only; product code, contract semantics and
runtime behavior are unchanged.

## Public-history synthetic fixture registration (2026-12-01 continuation)

Exact-head `public_guard` correctly rejected the added T2 shared-supplier payment
permission fixture under `BANK_ACCOUNT_PATTERN`. The value is synthetic test data:
the same test creates `T2 Shared Supplier` and `T2 Shared Bank` for two-company
permission isolation. `merge_policy_gate` and `wait_for_fact_checks` failed only
because they consume that public-guard result.

The existing exact-object registry now binds rule `PD003`, the repository-relative
test path, the full immutable blob SHA, classification `BANK_ACCOUNT_PATTERN`, and
the synthetic fixture reason. No directory, wildcard, branch or product-code
exception was added. `verify.repository.clean_history.unit` passed 18 unit tests
and 42 guard tests. The clean exact-candidate history scan remains required after
the registration is committed.

The subsequent naive full-history publish preflight also encountered the pre-split
`verification_mapping_matrix.json` history retained on the unmerged local-only
branch `codex/recover-change-impact-verification-20261116`. A candidate registry
entry for that object was rejected by RH021 because the object is not present in
the candidate ancestry. The entry was therefore removed rather than weakening the
candidate guard. The local recovery branch was left untouched; it remains a
separate local-retirement decision and is not part of this product candidate.
