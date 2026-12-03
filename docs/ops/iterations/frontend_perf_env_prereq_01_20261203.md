# Frontend Performance Environment Prerequisite 01 / 2026-12-03

## 根因

PR #1107 的精确 HEAD `c464c25aa5d43b6d37d0b913d3320eb498753ffa`
在 full 前端车道中先执行 performance gate。性能探针随后调用
`acceptance.frontend.fixture`，但此时独立 Odoo 环境的配置、数据库和 carrier
尚未准备：

```text
The config file '/var/lib/odoo/odoo.conf'
selected with -c/--config doesn't exist or is not readable
```

fixture 失败后性能步骤没有产生样本，release audit 因
`PERFORMANCE_REPORT_MISSING` 失败。`wait_for_fact_checks` 与
`merge_policy_gate` 属于同一失败链。性能尚未进入有效采样，不能解释为性能回归。

## 修复范围

P4 workflow orchestration only：

- 在 performance 前建立独立 Odoo 镜像；
- 调用既有 `db.frontend.acceptance.ensure` 生成配置、数据库、registry 并启动 HTTP carrier；
- 生成、掩码并导出独立 fixture 密码；
- 环境准备失败时，performance 与 functional release 不启动；
- performance 失败和最多一次重试的既有规则保持不变；
- 准备步骤执行后，其报告也进入当前 run 证据上传条件。

## 回归验证

本次要证明：

1. workflow 顺序为 environment preparation → performance → functional release。
2. preparation 使用登记入口 `db.frontend.acceptance.ensure`。
3. cold-start image build 位于 db ensure 前。
4. fixture password 在 performance 前写入 `GITHUB_ENV` 并掩码。
5. preparation 失败不会通过 `always()` 强制启动 performance。
6. wrapper 对确定性失败停止重试的行为保持不变。

## 本地验证

- `verify.ci.workflow.contract`：560 项标准运行器测试通过。
- `verify.frontend.release_tools.unit`：164 项标准运行器测试通过。
- `ci.local.iteration`：7 个受影响目标通过，覆盖 workflow、release tools、
  scheduled gates、standard preview 和治理守卫。
- clean HEAD `98f2135e459f0681fc7d49a24a0668f9cd746887` 再次通过
  `ci.local.iteration`，有效回执为
  `.runtime/frontend-dev-validation/executions/20261203T063007Z-2181634-678124451/receipt.json`。
- workflow 顺序实测为 preparation=13、performance=14、release=15。
- performance 和 release 步骤均未使用 `always()` 或 `continue-on-error`，
  因此 preparation 失败时不会启动 fixture 或采样。

## 主线集成

PR #1113 已合并。源 HEAD
`4fc09eba4873ac6be25bca5bd000c1310698795c`，squash 合并提交
`22b3d4cfe173edc51fe4fde80c204d03eca0342c`。当前批次完成主线集成；
后续 full lane 的样本结论仍必须在各自 PR 的精确 HEAD 上取得。
