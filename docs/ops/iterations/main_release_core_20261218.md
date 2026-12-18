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
