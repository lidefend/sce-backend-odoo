# Mainline scheduled CI long-chain repair, batch 6 (2026-12-02)

## Exact identity

- Repository: `sce-backend-odoo`
- Baseline main: `30462ebc5942b6bb462a5def54a321203166bfc7`
- Parent scheduled repair PR: #1099
- Failed exact-main operator full audit:
  - `frontend_release_gate.yml`: `46792688759`
  - failing job: `frontend_release_gate` / `143158837239`

## Responsibility declaration

- Formal Product Layer: P0 + P4
- Layer Target: temporal authority across relation-subview delivery carriers
- Standard vs User-Specific: platform mechanism

## Observed failure

The settlement-order form opens `sc.settlement.order` record 1 through action 862
and stops with:

```text
ContractGapError
field.date_request.temporal
P0:smart_core:temporal_kind_and_timezone_authority_projection
```

The saved 8.6 MiB failure contract shows the source of the inconsistency:

- `relation_entry` / `subview.tree.columns[date_request]` has temporal;
- `subview.tree.columns_schema[date_request]` does not;
- `subview.fields.date_request` does not;
- `relation_entry.search_dialog.columns[date_request]` does not.

The frontend correctly rejects the incomplete contract. The defect is in the P0
relation-subview projection, where only one of several delivered carriers was
enriched.

Evidence:

- frontend release artifact from the failed exact-main run (retained locally;
  the technical artifact identifier is omitted because RH018 classifies its
  digit shape as a phone pattern)
- SHA256 `f187bb69b24eecbca51d2189b2481023710bfc38f010504ee232a8c34099b527`
- retained copy:
  `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-06-20261202/frontend-release-46792688759-artifact.zip`

## Repair

The relation parser will enrich relation field metadata with canonical temporal
authority before producing tree schemas and field maps, and the relation
search-dialog builder will preserve that declaration on its columns. The focused
test will traverse every `date_request` occurrence in the final contract rather
than sampling one tree-column carrier.

The assembled cache advances to `v172` with source digest
`37ef5915c1f37990808f318c424c0d653c3ee1e7c4ede479fe41b665aff2b31f`.
The P0 source-hash baseline for `ui_contract_v2.py` is re-pinned to
`57f92d008dc8325722a92d947a5eeeada8c2d333926daccd1b2a7e03c91c97a5`.

The product repair is model-agnostic: parser metadata and relation search-dialog
columns derive temporal authority from field type for every date/datetime field.
Only the regression assertion names the concrete settlement-order occurrence
that exposed the carrier gap.

## Local verification

| Entrypoint | Result | Evidence |
| --- | --- | --- |
| focused settlement relation-subview ORM method | PASS, 1 test | `.runtime/test-baseline/1796178977744614307/receipt.json` |
| `verify.changed_tests.orm` | PASS, 18 tests | `.runtime/test-baseline/1796179058031419063/receipt.json` |
| `verify.contract.subviews.guard` | PASS | direct terminal run |
| `verify.unified_page_contract.v2.assembler` | PASS at cache `v172` | direct terminal run |
| earlier `ci.local.iteration` after the P0 repair | PASS, 23 executed targets, 533 tests | `.runtime/frontend-dev-validation/executions/20261202T024056Z-2939886-527855205/receipt.json` |
| acceptance profile unit | PASS, 44 tests | direct terminal run |
| `verify.g1.acceptance.baseline` | PASS, 15 tests plus fingerprint guard | direct terminal run |
| `verify.acceptance.runtime.tooling.unit` | PASS, 132 tests | direct terminal run |
| final combined `ci.local.iteration` | PASS, 30 executed targets, 964 tests | `.runtime/frontend-dev-validation/executions/20261202T030817Z-3154480-7728228/receipt.json` |
| local browser release audit | excluded locally per owner direction | exact-head PR CI and exact-main six-workflow audit own browser release qualification |

## Acceptance environment recovery

The retained persistent acceptance database could not load the current registry:
`sc_capability.operations` was absent while the current model declared it. This
was an environment baseline defect, not another product-contract failure. The
governed `acceptance.runtime.baseline_rebuild` entry completed a verified cold
backup before recreating the exact three volumes:

`/home/lidefend/workspace/sce-offrepo/artifacts/frontend-acceptance/recovery/20261202T030042Z-88407ab752d1`

The fresh source install then passed all required modules, XMLIDs and product
base keys. Two registered host ports were found to collide with unrelated
worktree environments: local acceptance `19083` with the clean-tenant
rehearsal, and disposable acceptance `18092` with local platform control. The
P4 profile now assigns exclusive `19084/19094` carrier ports and `18094` for
the disposable backend; focused profile tests pin those identities.

For daily iteration, temporary acceptance data is rebuilt from source rather
than treated as durable business data. Local contract and decoder evidence is
required for this P0 repair. Full browser execution remains the release gate
and is intentionally left to the exact-head PR and exact-main workflows rather
than repeated locally.

## Current state

- Batch: `verification_pending` pending exact-head PR checks.
- Mainline for batch 5: integrated at
  `30462ebc5942b6bb462a5def54a321203166bfc7`.
- Scheduled release: failed by this P0 contract projection defect; no release
  qualification is claimed.
- Deployment/user acceptance: not applicable.

## Batch 7: canonical field-node continuation

Batch 6 merged as main
`88c641031033f2559ae717a2ddcf634831987a73`. The exact-main full audit
then showed the main settlement tree carriers were repaired, but the
standalone `payment.request` form still omitted temporal authority from the
canonical `type: "field"` node for `date_request`; the same value existed only
under `fieldInfo`.

The P0 native field-node projection now also copies the canonical temporal
declaration onto the node itself. Regression coverage includes both a direct
`_native_field_node` unit assertion and the settlement native-lowcode ORM
class. PIT-067 records the distinction between fieldInfo evidence and the
consumed field node.

The assembled-contract cache advances to `v173`. The new local receipt and
exact-head PR browser gate remain required; exact-main release qualification is
still pending.

Local verification for the continuation:

- `_native_field_node` P0 unit: PASS within the 25-test module
- settlement native-lowcode ORM class: PASS, 13 tests
- real polymorphic contract integration/decode: PASS, 2 decoder tests
- final `ci.local.iteration`: PASS, 34 executed targets, 913 tests
- `verify.contract.schema.declaration.sync`: PASS at schema SHA
  `5ca415d45a96...`
- Odoo evidence marker extraction now tolerates logger text appended directly
  after the base64 payload; its P4 unit covers the recovered boundary.

## Batch 8: relation-column consumption and PR lane closure

After batch 7 merged, exact-main still failed. The captured contract proved all
five relation/model responses already carried temporal authority on every
`date_request` carrier. The remaining defect was temporal loss during the
frontend's asynchronous relation-column construction:
`one2manyColumnsFromSubview` read temporal only from the late relation
descriptor, ignoring the current occurrence's declared temporal until that
descriptor arrived.

The column builder now consumes the occurrence/business-column declaration
first and uses descriptor temporal only as the next declared fallback. It does
not derive temporal from field type. The collection-view regression exercises
the pre-descriptor frame.

PR #1102 also exposed a validation-routing gap: its authoritative frontend
release command was skipped because contract consumers were routed to a focused
diagnostic lane. Contract producer/decoder and form/relation consumption paths
now set `frontend_contract_release_required=true`; the release range includes
the complete `app_config_engine/**` production path, native view/tree parser,
contract lifecycle, Contract V2 core/handler/utils/model families, canonical
frontend decoder, and form/relation consumers. PRs run the authoritative
release command for those paths. Focused diagnostics remain supplemental.

PIT-068 and PIT-069 record the PR routing and asynchronous-consumption failures.

Local verification after the final routing expansion:

- collection-view semantics: PASS, 60 tests
- risk classifier/workflow contract: PASS, 88 tests
- component-driver inventory regeneration: PASS, 18 tests
- final `ci.local.iteration`: PASS, all 19 required targets, with 13
  re-executed and 6 valid upstream targets reused; 350 covered test
  observations, of which 160 were newly executed and 190 were reused
- `ci.delivery.freeze.prepare`: PASS

The first final-iteration attempt failed closed with
`baseline_evidence_defect`: the component-driver inventory digest still
described the pre-validation `one2manyUtils.ts` bytes. The governed refresh
entry regenerated the inventory, its 18 tests passed, and the iteration reused
only the six upstream results whose declared inputs were unchanged. No product
assertion, gate, or test was removed or weakened.

## PR #1103 authoritative browser observation

The first PR #1103 run proved the new routing works: the authoritative frontend
release command actually executed instead of being skipped. It then failed in
the delivery-hardening company-switch performance phase after 18 minutes:

```text
locator('.workspace-scope-panel' ... 公司空间).waitFor(hidden)
Timeout 45000ms exceeded
```

The run artifact shows the expected company-switch `system.init` response was
observed with HTTP 200 and the indicator moved to `FE Company B`, but the
frontend entered its initialization error state and kept the company panel open.
Later `merge_policy_gate` failures are consequential because they wait for the
frontend gate; they are not independent defects.

The browser tool now records a bounded company-switch failure diagnostic: URL,
status-panel error text, trigger labels, request intent/company/operation
identity, and response status/error fields. It excludes response product data.
This is diagnostic hardening only and does not weaken the wait or the gate.

Local focused reproduction also exposed a P4 prerequisite-ordering defect:
delivery-hardening recipes read runtime IDs or release snapshots before starting
the acceptance backend. On a clean remote runner an earlier setup step happened
to leave the backend online; in an isolated worktree the hidden dependency
failed. The affected browser, performance-probe and release-browser recipes now
use this order:

```text
fixture -> cleanup trap -> backend.acceptance.up -> snapshot/runtime IDs
-> frontend.acceptance.up -> browser
```

The release-snapshot wrapper also now preserves and prints a failed nested
command's output before propagating its status. Previously `set -e` inside a
command substitution could exit the recipe without the underlying diagnostic.
PIT-070 records both failures.

## Sole-executor takeover

Candidate: `58f42cc2539a42243a3528ab9f4ff109f86b3a61` plus the six inherited dirty paths. All inherited changes are preserved and reviewed as this task's continuation. Formal Product Layer: P4; Layer Target/Module: browser verification and `make/runtime_ops.mk`; platform validation mechanism, not customer policy. These tools own observation and prerequisite ordering; no product semantics belong here. Blast radius: delivery-hardening diagnostics and acceptance startup only; P0-P3 behavior, other worktrees and deployment are excluded from this delta.

The inherited diagnostic called `.catch()` on Playwright's synchronous `postDataJSON()`. It now catches synchronous parsing errors through a promise boundary. A real Node execution of the extracted company-switch helper tests both valid and malformed request JSON, preserving the original timeout and state-panel diagnostic without response product data.

| Gate | Responsibility | State / rationale |
| --- | --- | --- |
| L0 exact base/head and dirty scope | current branch, PR 1103 | required; current remote head equals local HEAD, base `0c90222aac5a712377545022d6d248eeff11e70f` |
| L1/L2 tool regression | release_tools.unit, delivery_hardening.guard, ci.local.iteration | required; first two passed, iteration pending |
| Owning module ORM | remote integration for existing product delta | no new P0/P1 change in takeover; no local full module rerun |
| Contract/schema and frontend source build | existing candidate evidence plus remote CI | no new contract/frontend application source change in takeover |
| Runtime browser failure | governed disposable failure probe | required; diagnosis pending |
| Remote integration | exact-head PR required checks | failed frontend, consequential merge gate; public/professional passed on original HEAD |
| Scheduled release | release.main_full on exact merged main | required; pending integration |

Original logs: `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-06-20261202/takeover-release-tools-v2.log` and `takeover-hardening-guard.log`. Direct `verify.frontend.delivery_hardening.release.performance_probe` failed at the Compose identity guard before runtime writes (`takeover-performance-probe.log`, environment/entrypoint defect, PIT-017/PIT-018). Use the existing disposable wrapper that supplies registered identity; do not manually assemble environment variables. The disposable profile contains synthetic acceptance data only and owns its exact project/volumes, with its existing cleanup and retention receipt.

Takeover local validation completed: `make ci.local.iteration` passed all 23 executed targets, test count 562; receipt `.runtime/frontend-dev-validation/executions/20261202T065002Z-463705-893317888/receipt.json`, raw log `takeover-iteration-pty.log`. The first pipe-backed session was terminated by SIGTERM with no final receipt; a detached attempt also did not survive. A terminal-backed execution completed successfully. Neither interrupted attempt is counted as PASS. This commit is a local diagnostic candidate only; no publication or release qualification is claimed.

## Company-switch root cause and P0 repair scope

The disposable probe at `e5dd8aac679dafbf367aa6f65d45e4107ca87e1e` failed with the same company-switch timeout. Its trace (`artifacts/frontend-delivery-hardening/traces/failure.zip`) contains `system.init missing required navigation route authority`. Request B and record context both use company 3, but returned route authority still binds company 2; A's corresponding values are consistently 2. The authenticated environment retains the token's default company ordering while record context separately consumes requested company_id.

Formal Product Layer: P0; Layer Target/Module: `smart_core` system.init request environment before delivery resolution. Standard vs User-Specific: platform company-scope mechanism. Why Here: startup must produce all qualification, navigation and record-context facts under one authorized selected company. Why Not Elsewhere: neither frontend nor fixture may rewrite or waive authority identity. Blast Radius: system.init startup projection only; existing request company parser and token/native company scope remain authoritative. No global router rewrite, authorization expansion, industry semantics or persistent data writes.

Required checks: L0 identity; L1 entry-publication/static guards; L2 real startup A/B/A projection and denied-company tests through local.test; L4 disposable browser reproduction; exact-head PR checks and owning smart_core module baseline deferred_remote; exact-main six-workflow release qualification after integration. Frontend source changes excluded because its identity refusal is correct. Test module existing families remain covered by the remote acceptance suite.

P0 targeted validation: entry-publication unit checks passed; local.test ran the two real startup regression methods with 0 failed/0 errors. Receipt/log directory `.runtime/test-baseline/1796195272942695870/`; the worktree-specific clone reused the validated fixture template. The A/B/A test consumes actual SystemInitHandler output, while the denial test keeps native user access to B but restricts the authenticated company list to A.

The initial two-method ORM run had successful assertions but its wrapper correctly failed because PIT-071 metadata changed during execution (`source_unchanged=false`); it is not accepted as a passing gate. The subsequent fixed-source class run passed 15 tests with `source_unchanged=true` and cleanup absent, receipt `.runtime/test-baseline/1796195375630889638/receipt.json`. Full affected `ci.local.iteration` then passed 30 executed targets, 769 test observations, receipt `.runtime/frontend-dev-validation/executions/20261202T070913Z-616986-158762692/receipt.json`. It also executed the existing platform multi-company/authentication ORM set. Remote owning-module baselines: verify.smart_core.close_02.module_baseline.


## Retained settlement detail performance

The clean dc73020e0 disposable browser completed all five company-switch samples
(median 1888ms, p95 1937ms), confirming the startup identity repair. It then failed
the unchanged settlement-detail budget: median 2780ms versus 1200ms, p95 3089ms
versus 2500ms. Relation reads took approximately 90ms each; CPU profiling of the
retained navigation at 8c6a3a500 showed approximately 1.7 seconds in repeated
field-descriptor/form-map projection. Original reports and trace are retained in
`.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-06-20261202/company-performance-dc73020e0/`;
the CPU profile and report are under `settlement-cpu-8c6a3a500/`.

Formal Product Layer: P4 frontend execution/presentation; Module:
useRecordRelationshipFields. Cache the existing declared field projection with
Vue computed dependencies rather than regenerating the entire contract for each
cell lookup. Contract replacement and nested descriptor edits invalidate it;
no company/role permission or field semantics are inferred or changed. The
existing relation lifecycle runtime tests now check repeated-read reuse and both
invalidation cases. Focused target passed. Required: affected local iteration,
normal clean browser with unchanged performance budgets, current-head PR gates,
and exact-main full release. Backend ORM evidence remains governed by its
unchanged inputs; no new backend behavior in this cache delta.

The opt-in Chromium CPU diagnostic is restricted to registered detail names in
the disposable failure-probe mode. The wrapper deliberately strips ambient env;
the first attempted diagnostic therefore produced no profile and is not counted
as profiling evidence. Its explicit bounded forwarding has 7 passing isolation
and lifecycle tests. Diagnostic runs are not used as final release evidence.

Cache candidate affected validation passed: 22 executed targets, 10 reused targets, 520 test observations. Receipt `.runtime/frontend-dev-validation/executions/20261202T073827Z-878852-713873048/receipt.json`. The intermediate component inventory digest failure was repaired through its registered refresh target; subsequent normal check passed. Browser and remote release qualification remain pending.


Normal performance at 281553b1b passed every absolute budget: settlement median
809ms/p95 935ms (previously 2780/3089), company switch 1845/1891ms. J09 error
recovery subsequently passed. J10 stopped at a Playwright strict-mode ambiguity:
non-exact accessible name 我的工作 matched both the mobile shortcut and a longer
dashboard quick-link name. P4 verification repair uses exact accessible name;
keyboard focus/Enter and subsequent product assertions remain intact. Performance
report and failure trace archived in `performance-pass-281553b1b/` under this run.
This is not yet a complete browser PASS or main release qualification.


## V2 record navigation identity

At 30e68cbbc performance passed again (settlement median 766ms) and the mobile
keyboard opened the correct payment record. J10 then timed out on its record
identity: the shell title was the generic 付款申请详情. Trace proves mainData.name
exists, but pageIdentityAdapters only consumes the retired views.form.profile.

Formal Product Layer: P0 contract production/schema plus P4 declared identity
consumption. The authenticated UI handler declares the model-native _rec_name
only when that field already exists in the authorized hydrated snapshot. V2
projects it as dataMeta.recordIdentity; schema/decoder validate the declaration
and the page identity adapter consumes it without guessing name/code fields.
No extra record read, expanded field visibility or user-specific rule. Existing
current-draft precedence and denied/missing-record suppression remain intact.
Assembled contract cache bumped from v173 to v174 and input digest refreshed.

Required: actual fixture-user UI handler regression; assembler/schema and strict
V2 decoder tests; page identity runtime tests; affected local iteration; clean
browser and current-head remote/full-main gates. Full owning smart_core baseline
remains deferred_remote. Raw failure retained under identity-failure-30e68cbbc.

Actual fixture-user UI handler regression passed with one ORM test, source unchanged and disposable cleanup verified, receipt `.runtime/test-baseline/1796198531924755889/receipt.json`. The preceding attempt failed because the native-form marker dropped the new identity; its runtime carrier and canonical projection are now covered by this end-to-end handler assertion. Assembler/schema, strict decoder and page identity tests passed.

Owner requested a durable configuration/model-design standard for record titles. Added section 2.7 to the existing backend model field declaration standard and linked the existing form configuration runbook. It distinguishes id, native _rec_name title field, identity_fields structure role and entry title, with model example, activation requirements and actual runtime acceptance; no low-code title override is claimed.

Record-title candidate affected iteration passed: 54 targets executed, 1519 test observations, receipt `.runtime/frontend-dev-validation/executions/20261202T082139Z-1263138-761065728/receipt.json`. The 16-test actual fixture class passed on the final handler implementation (record fact object as native metadata authority). Schema lifecycle declarations/examples, the four changed design source digests and the render-authority matrix were explicitly synchronized and validated. Full main qualification is still pending.


Clean candidate `11c54b337e00ea9a0f2cbd4a50f179d5d501eda8` passed the normal disposable delivery-hardening browser: J09/J10/J11, 68 responsive pages, zero blocking accessibility findings and all seven performance budgets. Settlement detail median/P95 813/925ms; company switch 1829/2002ms. Wrapper exit 0 and source_unchanged=true. Probe-only retains its registered disposable resources for reuse; this is not the full frontend release audit or main release qualification. Reports and wrapper receipt archived in `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-06-20261202/browser-pass-11c54b337/`; raw log `takeover-identity-browser.log`. Next: generated-evidence preparation, current-head PR integration and independent review, then exact-main full release.


## Exact-main qualification after PR 1103

PR 1103 merged as `58c69ef83baa84522adfb602efb6280d5cf5c06c`. Six exact-main workflows dispatched with manifest `.runtime/main-full-release/58c69ef83baa84522adfb602efb6280d5cf5c06c.json`.
Public guard 46848651969, professional quality 46848678701 and auxiliary backend 46848729421 passed.
Frontend release 46848696720 failed the unchanged company-switch absolute budget: median 2167ms versus 2000ms; all other six scenarios passed. Startup navigation consumed 1087–1432ms in switch samples. Main qualification is FAILED, not complete. Raw log and downloaded evidence are retained under this run's `main-frontend-failure.log` and `main-frontend-evidence/`.
One local verify observer previously exited on GitHub unexpected EOF; resumed observing the same dispatched runs without dispatching replacements. The terminal failure is actual performance evidence, not that observer interruption.
Follow-up branch `fix/main-scheduled-ci-long-chain-09-20261202` uses this same run, based on exact main. Investigate duplicate native startup navigation construction; preserve native ACL/company/record scope, never widen budgets or skip the scenario. Observed failure: performance budget. Root cause remains unclassified pending identical-code PR/main runner comparison; owner explicitly noted CI machine performance as a possible cause. No product code has been changed.


## 同路径复验与运行器观测（2026-12-02）

同树 `ba832190d5642cd23ba22557d3d4a461a2085340` 的 PR 1103 与主线已核实均进入完整 `pnpm test:release`，锁定依赖缓存、生产构建、全新 fixture 流程、预热和五次采样相同。不能用本地更快替代 CI 资格，也不能先归因机器后忽略执行路径。

一次有界主线复验 `46853881967` 仍失败：登录中位数 3052ms > 3000ms；公司切换 1996ms <= 2000ms，其余场景均通过。原主线首次登录 2922ms 通过、公司切换 2167ms 失败。两次失败项不同，多个独立步骤均明显慢于同树 PR；仍未证明具体硬件或负载根因，不进行第三次盲重跑，不改变阈值或样本。三次 CI Worker/区域不同，镜像版本一致；CPU 型号/配额/负载历史证据缺失。对比 `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-06-20261202/three-run-performance-comparison.json`；原始复验日志和下载证据均保留。

本轮修改仅属 **P4 标准交付观测工具**：在原有启动/公司切换采样工具中，计时窗口之外记录 CPU 型号/频率/累计 CPU 时间、cgroup v2 根层配额（不等同有效进程配额）、负载、空闲内存、uptime。缺失事实为 null；不保存参数、响应业务数据、环境变量或进程命令。诊断数据不参与阈值/相对基线运算，亦不据此调整门槛。非租户定制；不修改 P0–P3 产品逻辑。

发现采样工具此前没有增量选测映射（`PIT-055`，验证工具覆盖缺口），已绑定现有 `verify.frontend.release_tools.unit`，同时验证该映射不选整条前端发布车道、无关文档不选此检查。三层责任保持：本地工具单元及增量验证；新 HEAD 远端集成；合并后的精确 main 六工作流发布资格。当前主线仍失败，未收口。

定向检查：`make verify.frontend.release_tools.unit verify.frontend.dev.incremental.unit` 退出 0。首次选测测试命中 producer 必须存在实际 Make 检查命令的约束（`PIT-055`）；现有 release_tools 目标已增加采样模块语法检查，行为测试仍由导入该模块的原预算测试执行。日志 `runner-diagnostics-unit-v2.log`；首次失败 `runner-diagnostics-selection.log` 保留。

增量入口初次失败于 lane coverage：将采样 helper 登记为独立 Make 可执行验证面会扩大冻结脚本集合（`PIT-055`）。已撤回该独立入口，使用现有依赖 Rule 将 helper 变化映射到导入它的 release-tools 行为测试；保留现有覆盖基线及门禁，不增加豁免。原始失败 `runner-diagnostics-iteration.log` 保留，后续以 v2 增量回执为准。

续用同一 run 的增量 v2 检查发现旧 08 分支绑定与新 09 run.branch 冲突（`PIT-055`，验证元数据缺陷）。已移除已合并旧分支的活动绑定，保留历史文档及证据；当前活动绑定唯一指向 09。原始失败 `runner-diagnostics-iteration-v2.log`。

最终本地增量 v3 退出 0：5 个目标、372 项测试通过；回执 `.runtime/frontend-dev-validation/executions/20261202T101433Z-2126231-199594423/receipt.json`。该证据只覆盖 P4 诊断及依赖选测工具，实际 CI 运行器诊断仍待新候选远端执行。

### 诊断候选 5358497 远端失败回读

完整前端 run 46859868380 的前置 performance probe 日志为 PASS；随后 approval-dialog-1440 在 action_submit 契约 allowed/enabled=true 时遇到 DOM disabled=true，返回按钮亦禁用。页面 header 以 busy/loading 禁用按钮，验证此前没有等待 actionability。P4 修复在契约校验后、DOM 断言前执行 45 秒有界 trial click，不提交动作、不放宽权限断言；永久禁用仍失败。

另发现 SKIP_PERF 在浏览器矩阵之后才加载已有性能报告，早期功能失败会写空 FAIL 覆盖原报告（PIT-055）。将同 SHA/schema/PASS 校验移到矩阵之前，保留性能与功能结果独立。远端产物中的性能样本已被原流程覆盖，不能据此给出 CPU 因果结论。原始证据 runner-diagnostics-candidate-failure.log 与 runner-diagnostics-candidate-evidence/。整体候选失败，主线未收口；修复后需要新精确候选远端验证。

修复后 `make ci.local.iteration` 退出 0，8 个受影响目标通过，测试计数 564；回执 `.runtime/frontend-dev-validation/executions/20261202T104251Z-2326367-178148497/receipt.json`。新增 actionability 与提前读取隔离性能证据的行为回归均通过。仅本地精准验证，不替代新候选远端完整前端。

### main fafe3f10：按钮启用过渡对比度修复

PR1104 已受保护合并，精确 main 六车道已启动；公共/专业/辅助/合并检查通过。前端 46871748937 性能 PASS，唯一功能阻断是 payment-form 保存草稿 color-contrast=3.97（要求 4.5）。本地观察器曾因 TLS handshake timeout 退出，随后只恢复原 manifest verify，未重复 dispatch。

P0 标准共享 UI 样式、P4 回归测试：TDesign button 使用 transition:all，项目禁用 opacity=0.55；按钮恢复 enabled 后仍逐帧从低透明度过渡到 1，导致可交互文字短暂低对比度。登记的 native_form_action_presentation.browser 在 1440/390 实际 ScButton 上均复现 enabledOpaque=false，无控制台错误（PIT-017）。公共桥接样式明确仅过渡背景、边框、文字色和阴影，透明度随启用状态即时恢复；不改业务权限、禁用语义或无障碍阈值。原始日志 button-opacity-before.log，修复复验 button-opacity-after.log。本地职责为该实际组件回归与受影响增量，远端为新精确 PR HEAD，主线资格必须在合并后新 main 完整验证。

修复后真实组件浏览器检查及 primitive_adapter 检查退出 0；两种宽度 enabledOpacity 全帧为 1，原有禁用/事件/布局检查仍通过。`ci.local.iteration` 4 个目标通过、测试计数 79，回执 `20261202T120402Z-2886409-278195759/receipt.json`。主线失败证据未改写；新候选仍需远端及新 main 发布资格验证。
