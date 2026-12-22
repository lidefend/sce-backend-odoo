# 验证交付机制与使用规范

本规范遵循 AGENTS.md 的阶段边界。交付工具归属 P4；不承载产品语义，不授权环境写入。

三层职责不得互相替代：

- `local_targeted` 绑定当前开发 HEAD 与 dirty 范围，只证明受影响静态、契约和定向非零测试；本地全模块、完整浏览器和 Quick 不是内循环默认门禁，也不能证明 PR 集成或发布资格。
- `remote_integration` 绑定精确 PR HEAD 与当前目标 base。普通 PR 按风险选择受影响范围；任何产品事实、模型、契约生产或消费变更只执行唯一产品事实闭包 `verify.product.fact_closure.orm`，配置 XML 与原生字段变更把精准范围交给同一测试方法完成对账，不再扩展第二套 ORM selector；该层通过后才可满足 PR 合并门禁，不能替代定时发布资格。
- `explicit_candidate` 只允许正式 `release/*` 候选节点通过 PR `ci:candidate` 或 release 分支的 owner dispatch 触发，执行 full candidate 检查；普通 `feature/*`、`fix/*`、`refactor/*`、`audit/*`、`codex/*` 产品迭代不得申请该路径。候选 dispatch 入口和风险分类器对非 `release/*` 请求 fail-closed。该路径是候选资格，不是主线发版观察，也不能替代普通 PR 的精确 HEAD 检查。
- `scheduled_release` 在 `main` 上由自然 `schedule` 或显式 `make release.main_full EXPECTED_MAIN=<sha>` 触发：精确 main head/tree，运行 `public_guard`、`professional_quality_gate`、`frontend_release_gate` 和 `release_candidate_gate`。`professional_quality_gate` 执行 backend/tooling owned-logic 计划与唯一产品事实闭环 ORM；`frontend_release_gate` 执行 frontend owned-logic 计划与生产构建。`merge_policy_gate` 只负责 PR 合并策略，不进入主线发布条件；完整离线基线、候选 ORM profile、Release L3 业务完成度矩阵和完整历史前端矩阵仅保留在正式 release 分支的显式 PR candidate 路径。普通产品事实迭代即使已获得唯一产品事实闭合，也不得通过这些 selector 扩展原生权限或业务机制验证。Demo 与 Acceptance 不进入普通 PR 或主线发布流程，只在 owner 明确需要时通过同一 `backend_test_suite` 入口单独选择执行，不能作为候选或发布证据。自然定时记录为 `scheduled_mainline`，手工发版审计记录为 `operator_full_audit`。汇编发布条件前必须重新读取 `refs/heads/main`，验证通过的 HEAD 已不是当前 main 时以 `STALE_MAIN` 失败。两者都只能授予 `candidate_build_eligible`，始终 `deployment_ready=false`；不能替代 PR 合并检查或部署授权。

## 一份任务索引，三个既有证据职责

- `.agent/runs/<id>/run.json`：本批范围、定向检查、依赖关系、原始日志位置及下一步。`agent_run_context.py` 管理开发回执；不是交付通过凭证。
- `evidence_scope.py`：声明单元的 affected/reusable/blocked 唯一判定引擎。每项结果绑定实际输入与环境身份；浏览器或其他执行器只提供实际执行结果。
- `acceptance_evolution_binding_guard.py`：变更到正式验收套件的映射、证据格式、时效、输入指纹和完整性。正式证据仍通过 `acceptance.evolution.record` 登记。

`validation_delivery_plan.py` 只汇总以上权威，不另建缓存或证据台账，不执行测试或登录，不读取密码。计划写入 `.runtime/validation-delivery/plan.json`；该文件不是通过证据。

## 日常入口与顺序

1. `make agent.run.resume`：解析当前分支，检查任务范围。
2. `make ci.local.iteration`：L1，并自动输出交付影响计划。也可独立执行 `make ci.delivery.plan`；它包含已提交、暂存、未暂存、未跟踪路径及重命名两端。
3. 查看计划：全部缺失/失效的运行证据会一起列出，附登记的执行入口；在调用运行检查前，核对其受管环境、凭据注入、授权与恢复前提。计划不会声称这些外部前提已经验证。
4. 按风险执行非零 L2；需要时再进入受管 L3/L4。通过的未变输入直接复用；已知失败先修复责任输入或更新权威环境回读，不能无变化重试。
5. `make ci.delivery.freeze.prepare` 在生成报告前再次输出影响计划。dirty 阶段不要求伪造冻结证据；缺失的正式证据是明确待办，不能称为收口完成。
6. 清洁候选、审查、正式验收登记、Quick 与远端检查按所选车道执行。普通 Gitee 发布仍遵循 AGENTS 最新分工；本批未改变其授权与必需 CI。

验证工具自身也按影响面运行。`audit.verification.lane_coverage.check` 仅在 Make、workflow、guard registry、verification lane 或规划器输入变化时执行；已通过的完整 lane-coverage 回执可覆盖其内部子检查，但必须绑定同一 run 和同一源身份。规划器与 run-context 分别由自己的非零测试负责；本地 `make/ci.mk` 改动运行 lane policy 和 planner 测试，完整 workflow contract 仍由精确 HEAD 远端 CI 负责。

远端前端 gate 区分 runtime 与 tooling：tooling-only 改动保留 owner tool checks，但跳过完整 lint/typecheck/test/build；实际 `frontend/**` runtime 仍走 standard/full。`make/ci.mk` 只有经精确 Git tree 证明改动仅限三个 `ci.local.*iteration` 目标块或 `verify.ci.scheduled_gates` recipe 时，才允许跳过远端前端 runtime。后端 `focused` 计划仅在全部后端变更都是直接 `tests/test*.py` 变更时启用精确选择，并收窄到测试文件的直接归属模块，未变化依赖消费者不重跑：ORM 使用 changed-test selectors，pure-Python 只执行精确 changed files；production、helper、删除测试和 mixed 变更继续使用完整受影响模块。

## 开发检查依赖

run 中的每项检查可以声明 `depends_on: ["another_check_id"]`。引用必须存在且无环。

`make agent.run.begin AGENT_CHECK=<id>` 拒绝未通过/失效的前置项；记录时重新检查前置输入。
上游输入变化会使下游失效，即使下游本身文件没有变化。互不依赖的检查可继续执行，不要求整个批次重跑。

未变失败不能重新 begin；修改原因字符串不构成恢复。已通过且可复用的检查默认拒绝重复开始。
确有所有者要求或新验证目的时，可通过环境 `AGENT_REVERIFY_REASON=<具体原因>` 重新验证已通过项，原因会进入回执；此选项不能放行失败项。

这些限制约束受管 begin/record 入口，不声称能阻止直接手工执行任意测试命令。检查依赖必须完整登记；未声明的依赖不能由工具推断。

## 中断与增量

允许保存本次真正执行的部分结果，保留成功项与失败项。引擎重新计算并记录 `authoritative_affected` 和 `not_executed`，未执行项仍待办。
环境变更后，每项单独核对身份；更新台账头部不能把未执行旧项变成新环境通过。
旧台账首次追加时保留旧项原环境身份。全量收口仍要求无未覆盖项，部分落账不等于完整通过。

## GitHub 合并门禁

`make pr.merge PR=<n> EXPECTED_HEAD=<full_sha>` 的顺序为：

1. 读取真实开放、同仓、目标 main 的 PR source/base，核对本地精确 HEAD 与 clean 状态。
2. 直接以实际 source/base 计算全部影响套件，并验证其中 merge 阶段必需证据。`BASE_SHA`、`HEAD_SHA` 或调用者选择的基线不能缩减合并范围。缺本地目标提交时拒绝，先通过现有允许的同步入口恢复。
3. 前提通过后，才复用有效 Quick 或执行原有 Quick 后备路径。Make recipe 保证 `-j` 也不能并发越过前提。
4. Quick 后重新读取 source/base 并验证证据，漂移或证据改变即拒绝；随后沿用受保护 PR 合并及 head 绑定。

产品变更的 ORM 证据只有
`make verify.product.fact_closure.orm` 一个入口。配置 XML 与原生字段变更把
各自 scope 传给该入口，在同一安装态事务内完成来源、数据库事实和生成契约
对账；不再为二者启动独立 Odoo selector，也不再由 PR 合并预检派发 product、
demo、acceptance 三套全量工作流。Demo 与 Acceptance 只保留单套件的显式诊断。

目标 main 前进后，先把最新 main 合入 PR 分支，并把当前 run 基线更新到该 main 的完整 SHA，再重跑受影响本地集合。旧基线的 PR 检查不能承接为新基线的集成证据。

合并入口不再暗中记录证据；新证据先显式执行 `acceptance.evolution.record`。所有原始记录、哈希、套件适配器和时效检查保持。
此流程仍不是 source/base 原子锁：GitHub head 绑定和目标保护继续生效，最后回读与平台实际合并之间仍存在目标变化窗口，不能宣称原子自动合并。

## 验证体系自身的回归

定向检查分组登记，避免组合目标与子目标重复执行：

- `verify.validation.delivery.unit`：开发回执/DAG、PR 身份与顺序、部分失败适配；已接入 `verify.contract.architecture.suite`。
- `verify.frontend.business_entry.evidence_scope.unit`：增量引擎、实际调用适配器和 Node 身份测试，独立记录、独立复用。
- `verify.acceptance.evolution.binding`：精确变更分类、输入指纹、证据适配器与复用边界。
- `verify.frontend.dev.incremental.unit`：推荐器消费相同的 DAG 状态，前置阻断项不进入执行建议。

不要仅凭汇总目标名称声明覆盖某个子目标；必须包含该目标的完整配方，包括 Node 等非 Python 检查。

## 精确选择与失效范围

`offline-delivery-governance` 仅列五个确切治理文件，归入静态治理；运行脚本、真实验收探针及混合修改继续选择运行验收。
指纹和 dirty 预检使用同一 `suite_owns_path`：全局证据权威与显式依赖优先，普通路径遵循首次匹配。后续宽泛规则不得重新吸收已归属的治理文件。
这不豁免证据权威变更：registry、guard、Make/CI 等全局输入仍会使已有正式证据失效；本次没有把旧算法指纹改写为新算法通过。


最终报告分别列批次、主线、部署、用户验收状态。计划成功、测试通过、代码干净均不单独代表主线集成或产品交付完成。

## 独立验收清单核验

已有正式证据完成 `make acceptance.evolution.record` 登记后，可用
`make acceptance.evolution.verify` 单独检查当前验收清单，定位格式、哈希、时效与缺项问题。
这是保留的验收诊断入口；调用者必须确认其评估基线，不能以它替代读取真实 PR 身份的合并预检。

## 合并与部署的运行时证据边界

套件在 `evolution_binding.v1.json` 声明 `stages`。PR 入口固定评估 merge，调用者不能
通过 stage 或环境变量改成更宽松的阶段。默认诊断仍评估全部套件。
`daily_runtime_entry` 与 `path_namespace_identity` 验证已部署服务器版本、双实例和会话
隔离，属于 deployment；合并报告将其列为 `deferred_evidence/not_run`，不计作通过。
部署前必须以 `validation_delivery_plan.py --stage deployment --require-ready` 核对
该阶段全部证据；本工具不授权或执行部署。列表结构与关系往返仍约束 merge 和 deployment。
隔离验收入口变更同时选择列表运行验证，通过受管环境与 served identity 校验本地入口；
远端服务器证明不能替代本地验收身份，通用发布审计不能冒充关系往返或列表负向断言。
