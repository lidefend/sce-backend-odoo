# CI 性能门禁稳定性治理（2026-12-03）

## 批次身份与边界

- 基线：`main@d79310444f1c6a5cbc4c42bea1b42067600db8a1`
- 分支：`refactor/ci-perf-stability-01-20261203`
- 正式产品层：P4 性能采样、判定、发布审计与 CI 编排
- 标准归属：平台交付标准，不包含行业、客户或页面业务语义
- 排除：毫秒预算调整、产品代码优化、完整浏览器矩阵扩张、部署、持久数据迁移

## 工作树与环境准备

- 工作树：`/home/lidefend/workspace/sce-backend-odoo-enterprise-center-lifecycle-20261130-ci-perf-stability-20261203`
- 分支：`refactor/ci-perf-stability-01-20261203`
- 基线：`d79310444f1c6a5cbc4c42bea1b42067600db8a1`
- `make workspace.worktree.create` 在实际创建后自动执行
  `agent.pitfalls.read` 与 `fe.install.cached`；预演模式只显示创建计划，不写环境。
- 本工作树已通过 `fe.install.cached` 复用 lockfile 依赖，未手工安装系统包或拼装服务。

## 问题事实

PR #1107 在 `b5a32858dfe554faf6aa2d7ca9b21abee13fe7ad` 上首次运行失败：

- `login_to_interactive` 中位 3004 ms，预算 3000 ms，超出 4 ms。
- `company_switch` 中位 2215 ms，预算 2000 ms，超出 215 ms。
- 所有场景 p95/max 通过，`form_open` 中位 1272 ms 低于 1600 ms 预算。

同一 HEAD 的重跑通过，但公司切换中位仍为 1728 ms；两次相同代码的批量中位数差异
表明现有五点中位数近阈值结果不足以单独支持 `PASS/FAIL`。重跑结果只作为诊断样本，
不撤销首次失败，也不证明代码没有变慢。

## 设计

- 保持现有绝对毫秒预算和操作计时起点不变。
- 每个场景保留原始样本和第一次批量；中位数仅超过预算且中位数不确定区间跨过预算时，
  产出 `INCONCLUSIVE`，允许最多一次仅性能的受控复测。
- 明确 p95/max 超限或中位数不确定区间完全高于预算时产出 `FAIL`，不重试。
- 复测不得挑选更好结果；最终判定基于两批全部有效样本，并显式记录批次、环境和协议身份。
- `INCONCLUSIVE` 在 release audit 与最终聚合门禁中保持非成功状态。
- 登录保留登录提交、`system.init` 和 UI 就绪分段；公司切换保留 A/B 方向样本。
- 同环境对照要求相同测量会话、runner 能力、数据库、浏览器、协议和预算身份；不同环境
  不得直接合并。首批不调整预算，后续以实际校准结果收紧判定。

## 执行顺序

1. 实现纯判定器和非零正负用例。
2. 将浏览器采样分段、方向、环境和协议身份写入报告。
3. 增加性能专用 gate 和最多一次复测；复测只执行性能入口。
4. release audit 区分超预算与测量未决；最终门禁保持 fail-closed。
5. 增加 workflow/Make/选测守卫并运行定向验证。

## 本地收敛结果（2026-12-03）

- 最终修正后的 `make ci.local.iteration` 通过，共执行 19 个非复用目标、429 项测试，
  原始回执为
  `.runtime/frontend-dev-validation/executions/20261203T031530Z-812670-490132773/receipt.json`。
- 性能判定器 9 项通过，性能包装器 3 项通过；release tools、路径归属、工作流契约、
  交付硬化守卫和时间线选测均以非零终态通过。
- `ci.local.quick.run` 保持唯一 canonical 声明，并直接覆盖
  `verify.frontend.performance.decision.unit` 与
  `verify.frontend.performance.gate.unit`；本地 quick 预检通过 55 个目标。
- 生命周期测试中的 Vue 组件改为真实挂载/卸载，消除无活动实例的
  `onActivated/onDeactivated` 告警；脚本 lint 与 strict typecheck 均通过且无新增告警。
- `fact_layer_authority_guard.py` 的弃用 AST 属性已替换为当前 API，并补入真实消费目标的选测规则；
  独立修改该守卫会选中 `verify.nav01.native_authority.unit`，不再出现 unmapped path。
- 本地证据按执行阶段分别绑定 dirty 开发态和 clean runtime HEAD；二者不互相冒充。

本轮没有调整毫秒预算，没有执行完整浏览器矩阵，也没有使用 PR #1107 的重跑成功覆盖
首次性能失败。同环境 base/HEAD 比较和远端精确 HEAD 门禁继续待执行。

## clean HEAD 运行时诊断与修正

首个 clean candidate `8a30030eba4f95e95ebe36aa6734edb013997a79` 的受管性能门禁
执行了两批有效浏览器采样。七个场景在两批中的中位数和尾部分位均满足当前预算，
但判定器把宿主未暴露 `cgroup_root_cpu_max` 视为环境身份缺失，因此两批均返回
`INCONCLUSIVE: MEASUREMENT_ENVIRONMENT_UNVERIFIED`，没有形成 PASS。

- 原始采样、两批独立报告和聚合报告均保留在
  `artifacts/frontend-delivery-hardening/attempts/local:1796267091:736629/`。
- 两批的浏览器、平台、数据库、URL、CPU 型号和所有 before/after runner facts 一致；
  仅 CPU cgroup quota 在所有事实中一致为 `null`。
- 判定器现把一致的“未暴露 quota”建模为稳定环境事实
  `unavailable_or_not_exposed`，继续拒绝混合或矛盾 runner facts；使用既有两批原始报告
  重新判定得到 PASS，九个判定器测试通过。
- 受管入口另暴露了自动准备顺序：`backend.acceptance.up` 要求 `dist-release` 已存在，
  而性能探针原先在其后才构建前端。recipe 已调整为
  `fixture → release build → backend up → release snapshot`，并增加静态顺序断言。
最终 clean candidate `993ad2f58bd6de57cb6498b369195d292ace9e73` 的受管性能门禁
已通过：

- 单次 attempt，未触发复测；环境身份已验证，fingerprint 为
  `e1a4641818cb0b88fbfcf92d310cf36104b70029f3fb6ec6a8aab5a64fc688fd`。
- `login_to_interactive` 中位 2416 ms / p95 2557 ms。
- `my_work` 中位 633 ms / p95 955 ms。
- `payment_detail` 中位 356 ms / p95 383 ms。
- `settlement_detail` 中位 897 ms / p95 958 ms。
- `execution_detail` 中位 259 ms / p95 266 ms。
- `form_open` 中位 1064 ms / p95 1122 ms。
- `company_switch` 中位 1668 ms / p95 1836 ms。
- 原始运行时报告为 `artifacts/frontend-delivery-hardening/performance.json`，
  SHA256 为 `eec1946e80bd4d25439060b5b91e2151b6713be662822e3b40b9e905ed68b3ec`。

随后只追加本文档和 run 结果，不修改任何运行时输入；远端精确 HEAD 仍必须重新执行四项
必需门禁，文档提交不继承父提交的远端绿灯。

## 独立评审后的定点修复

独立评审在 `79c657bafe97bc4f2601003df8917d3a3958cd60` 上确认了三个问题：

- P1：探针命令失败或第二批缺场景时，聚合仍可能借用其他批次样本并重新判为 PASS。
- P2：performance 步骤失败且后续步骤 skipped 时，上传条件没有包含 performance，
  失败证据不会上传。
- P2：同环境 control 为空或样本不足时，非有限回归比例可能被当作未退化而 PASS。

修复后每次 attempt 的执行链和执行决策分开保存：

- Make 退出时写 `attempt-execution.json`，记录 probe 与 cleanup 退出码。
- 包装器只调用真实 Node 判定器盖执行终态和 command 退出码，不再用假 Node 预设聚合结果。
- 只有执行完整、所有必需场景样本合法、环境已验证且仅中位边界不确定的 attempt，
  才允许一次性能复测。
- 任一 attempt 执行失败、清理失败、报告 FAIL 或场景不完整，都不能被另一批样本覆盖。
- control 与 candidate 必须覆盖相同场景，双方样本数达到最低要求，中位数、回归比例和
  阈值均有限；空或不足样本返回 INCONCLUSIVE。
- performance 失败、release 与 diagnostic 均 skipped 时仍上传 performance、attempt
  报告和执行侧车；最终 gate-result 继续进入现有 release audit 上传路径。

定向验证：

- `verify.frontend.performance.decision.unit`：14 项通过。
- `verify.frontend.performance.gate.unit`：6 项通过，使用真实 Node 判定器，仅替换外部
  测量过程。
- `verify.frontend.release_tools.unit`：通过。
- workflow contract：37 项通过。

上述代码和测试变化使此前 `993ad2f58…` 上的 runtime PASS 对新候选失效；必须在修复后的
新 clean HEAD 上重新执行性能门禁后才能登记本批最终运行时证据。

新 clean candidate `752fd5962859fdd7c667f5ab773192054699715f` 已完成最终 runtime 验证：

- 单次 attempt，零复测；`attempt-execution.json` 记录 probe=0、cleanup=0，
  wrapper 记录 command=0，判定器执行状态为 `completed`。
- `login_to_interactive` 中位 2164 ms / p95 2286 ms。
- `my_work` 中位 565 ms / p95 603 ms。
- `payment_detail` 中位 278 ms / p95 302 ms。
- `settlement_detail` 中位 717 ms / p95 748 ms。
- `execution_detail` 中位 234 ms / p95 245 ms。
- `form_open` 中位 938 ms / p95 1074 ms。
- `company_switch` 中位 1649 ms / p95 1859 ms。
- 环境 fingerprint 仍为
  `e1a4641818cb0b88fbfcf92d310cf36104b70029f3fb6ec6a8aab5a64fc688fd`。
- 最终报告 SHA256 为
  `2ad5efc5d3af30361e4939d9f7a40bad53b171331d0d80936450ffc944156fb4`。

随后只追加本记录和 run 结果，不修改运行时输入；PR 的精确新 HEAD 仍需重新执行四项
必需远端门禁。

第二轮独立评审又发现一处审计与聚合规则分歧：两批完整测量合并后已达标，但审计仍要求
最后一批单独 PASS。该条件已移除，审计现允许末批是完整执行的 PASS，或证据合法且原因严格为
`MEASUREMENT_UNCERTAIN` 的 INCONCLUSIVE；最终成败仍只由两批全部样本的聚合结果、
场景完整性、执行证据和绝对预算共同决定。

新增跨层回归使用真实 Node 聚合器与真实 Python 审计器：

- 第一批仅登录场景处于中位边界，第二批仅公司切换场景处于中位边界。
- 两批都覆盖全部七个场景、每场景五个有效样本，执行与清理完整。
- 合并登录中位 2942 ms/p95 3205 ms，公司切换中位 1901 ms/p95 2244 ms，
  七场景全部满足预算。
- Node 聚合输出 PASS，随后 `validate_performance()` 同样通过。

对应验证为 release audit 35 项通过、`verify.frontend.release_tools.unit` 通过。上述审计变化
不进入已登记的 runtime 输入；已有的单批 clean runtime PASS 保留其原始覆盖范围，不用于宣称
双批运行证据。此前远端 `frontend_release_gate` 的 effective lane 为 `standard`，性能步骤
未执行，因此后续回报必须明确区分标准前端检查与真实性能门禁。

## 主线集成收口

PR #1108 已在源 HEAD
`e04ec24a15828e1b3d2017a7446174c964f398a5` 上通过四项必需检查，并 squash 合并为
`560a10aa2f33b14a4651abcd1a8983facf43364f`。

- Base：`d79310444f1c6a5cbc4c42bea1b42067600db8a1`
- `public_guard`：成功
- `merge_policy_gate`：成功
- `professional_quality_gate`：成功
- `frontend_release_gate`：成功；本次 effective lane 为 `standard`，未执行性能步骤
- 候选树与合并后 main 树相同：
  `21fd1f895bba150c9e585040355c1a992a9e2685`
- 本地 main 已通过 `make main.sync` 快进到合并提交。

批次验收和主线集成完成。版本发布、部署和用户验收未执行。后续“结构资产与当次运行态分流”
作为独立批次评估，不在本记录中继续扩大范围。

## 回退

回退本批 P4 decision、采样诊断、性能 gate、Make/workflow 接线和文档即可。没有
schema、权限、持久数据、部署或客户数据变更。
