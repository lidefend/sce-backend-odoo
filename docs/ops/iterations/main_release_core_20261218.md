# MAIN-RELEASE-CORE 主线发布资格验证收敛

## 目标

主线发布资格继续证明 exact main、公共安全、自有核心契约和前端可交付性，
但不再执行与首板核心无关的历史过程矩阵。

## 范围

- P4：主线发布条件、专业/前端事件模式、操作员全量发布调度与证据校验。
- 基线：`8ba263c31ad27e79d7a005eda9573e46cec50875`（PR #1287 合并后的 main）。

## 边界

- 不修改 P0–P3 产品行为、角色、ACL 或业务语义。
- 不部署、不写真实租户数据。
- 保留显式 PR candidate/诊断路径，只收敛主线发布资格链。

## 实现结果

- 主线 `schedule/workflow_dispatch` 进入独立 `mainline_release` 模式。
- 专业链保留 owned-logic 和唯一产品事实闭环 ORM，跳过硬编码离线基线、候选 ORM profile
  与 Release L3 业务完成度过程矩阵。
- 前端链保留 owned-logic 与生产构建，跳过性能控制/探针、完整历史 `pnpm test:release`
  和 managed ORM。
- `release.main_full` 收敛为公共安全、专业核心、前端核心、发布条件四个工作流。
- `merge_policy_gate` 退出主线发布条件，继续承担 PR 合并策略。
- 发布证据继续验证 exact main/tree、运行与尝试身份、必需步骤成功、owned-logic 计划身份
  和最终发布条件，不再要求完整前端历史报告或 Release L3 过程产物。

## 当前验证

- `verify.ci.scheduled_gates`: PASS
- `verify.ci.workflow.contract`: PASS
- `verify.frontend.dev.incremental.unit`: PASS（389 项）
- `verify.frontend.delivery_hardening.guard`: PASS
- 精确 HEAD 的 PR 必需检查及合并后的主线发布资格：待远端执行。

## A01–A06 运行证据整改

- 唯一产品事实 ORM 的准备、生成镜像、执行、取证和清理全部归入
  `owned_logic_checks`，不再跨 Job 传递不可共享的本地运行环境。
- 计划生产器、主线证据校验器和测试夹具统一使用同一离线目标选择函数；
  Backend 8、Frontend 6、Tooling 3 的规划与校验口径一致。
- 产品事实证据绑定精确 head、唯一执行方法、一次执行、数据库、日志摘要、
  两项义务以及 `CONFIG_FACT_ALIGNMENT.result=matched`；缺失、重复、错库、
  错版本、错误方法或错误结果均拒绝。

## B01–B09 调度与验证收敛

- 普通产品变化只进入 `verify.product.fact_closure.orm`。配置 XML 与原生字段
  变化把各自精准 scope 交给同一测试方法，不再启动独立 Odoo selector。
- 普通 PR 不再调用 `backend_impact_suite(product)`，也不运行历史三套全量聚合
  `backend_iteration_lanes`；Demo/Acceptance 仅保留单套件显式诊断，产品 suite
  已从该入口移除。
- 配置专用 PR 的最终裁决改读实际执行产品闭包的 `owned_logic_checks`；新增工具
  检查会先与 owned-logic 工具基线做集合差分，同一目标只执行一次。
- 后端计划中的已选测试与未选测试严格互斥，不再把已选行同时写入两侧。
- 删除未收集的历史过程闭包、只服务它的辅助方法以及历史三套全量聚合器。
- Make、workflow、选择器、路径所有权和运行文档统一为当前首版契约。

## 本轮本地验证

- `verify.ci.workflow.contract`：PASS，覆盖 A/B 调度、发布证据、路径所有权和工作流契约。
- `verify.ci.scheduled_gates`：PASS，发布条件与精确 main 身份语义保持一致。
- `verify.github_actions.security`：PASS。
- `verify.frontend.dev.incremental.unit`：PASS（384 项）。
- `verify.frontend.delivery_hardening.guard`：PASS。
- `verify.product.fact_closure.orm`：PASS，1 项唯一安装态测试，
  `ORM_RESULT_GUARD=PASS`。
- 配置 XML scope 与原生字段 scope 各经同一唯一测试方法执行 1 项安装态诊断，
  均 `ORM_RESULT_GUARD=PASS`。
- `ci.local.iteration`：PASS；59 个变更路径只选择唯一产品事实 ORM，没有旧全量派发。
- 生成测试清单、复杂度报告、覆盖快照与 `ci.generated_reports.guard`：PASS。
- 本地 test profile 曾因 Docker 默认地址池耗尽被阻断；清理未使用网络后恢复，
  未删除卷或其他用户数据。
- 最新候选远端必需检查及最终合并：待提交推送后执行。
