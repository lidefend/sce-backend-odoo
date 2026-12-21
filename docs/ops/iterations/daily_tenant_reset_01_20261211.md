# Daily Tenant Reset 01

日期：2026-12-11

## 目标

为所有已声明的 customer development duty 提供同一套受管重置能力：

1. 验证签名 bootstrap、目标 duty、tenant key 和完整部署 SHA；
2. 通过只读 plan 取得精确 declaration/entry digest；
3. 默认捕获并验证恢复点；
4. 只删除并重建选中的 customer `*_dev` 数据库；
5. 先安装平台内核，按签名清单调用正式建库的客户公司准备步骤，再为该客户公司安装 duty 声明的其余模块；
6. 重新执行签名 first-business bootstrap；
7. 回读第一业务公司、管理员、tenant registration 和产品默认角色。

该入口不按租户写死。每个 customer dev duty 使用自己的签名清单。底层重置也校验签名、租户、数据库和开通凭据，只有客户公司准备和行业安装均回读成功才返回通过。练习组织、人员角色和样例项目通过正式前端办理，作为独立的租户输入。

批量模式会从当前 managed duty declaration 发现全部 `data_purpose=customer` 的
development duty。每个租户在 carrier root 下以自己的 tenant key 命名目录，并分别提供：

- `manifest.json`；
- `signature`；
- `public.pem`；
- `runtime-entry.generated.json`（reset 模式）。

任何目录、签名、tenant key 或 runtime entry 缺失都会在第一次数据库变更前阻断；
全部租户预检通过后按 duty 顺序执行，每个租户写独立证据，首个失败即停止。

## 安全边界

- 只接受 `data_purpose=customer`、数据库名以 `_dev` 结尾、`environment_id` 含 `-dev` 且已初始化的 duty。
- 受保护历史 carrier 永远拒绝。
- 非 demo reset 不运行 demo seed，不创建示例业务数据。
- 默认必须存在 verified recovery point。
- 无恢复点重置必须同时提供 reset token、without-recovery token 和明确 reason。
- 签名 manifest 在数据库删除前完成校验，manifest tenant key 必须与 duty 完全一致。
- platform-control、production 和未声明 duty 不允许使用本入口。

## 入口

```bash
CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_BOOTSTRAP=CREATE_FIRST_BUSINESS_ADMIN_IN_CUSTOMER_DEV_TENANT \
CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_RESET=RESET_CUSTOMER_TENANT_TO_SIGNED_BOOTSTRAP \
make daily.runtime.tenant.customer_reset \
  DAILY_RUNTIME_TENANT_BOOTSTRAP_DUTY=<declared-customer-dev-duty> \
  DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST=<signed-manifest> \
  DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE=<signature> \
  DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY=<public-key> \
  DAILY_RUNTIME_EXPECTED_SHA=<served-full-sha>
```

全部已声明 customer dev duty 使用同一受管入口：

```bash
CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_BOOTSTRAP=CREATE_FIRST_BUSINESS_ADMIN_IN_CUSTOMER_DEV_TENANT \
CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_RESET=RESET_CUSTOMER_TENANT_TO_SIGNED_BOOTSTRAP \
make daily.runtime.tenant.customer_reset \
  DAILY_RUNTIME_TENANT_BOOTSTRAP_ALL=1 \
  DAILY_RUNTIME_TENANT_BOOTSTRAP_CARRIER_ROOT=<secure-carrier-root> \
  DAILY_RUNTIME_EXPECTED_SHA=<served-full-sha>
```

单租户调用仍保留为同一实现的 reviewed-subset 模式，不另建租户专用脚本。

无恢复点模式另需：

```bash
CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_RESET_WITHOUT_RECOVERY=RESET_SYNTHETIC_CUSTOMER_TENANT_WITHOUT_RECOVERY_POINT \
DAILY_RUNTIME_TENANT_RESET_SKIP_RECOVERY=1 \
DAILY_RUNTIME_TENANT_RESET_REASON='<owner-authorized reason>'
```

## 验证

- `verify.daily.runtime.database.duty`
- `verify.daily.runtime.tenant.customer_bootstrap.unit`
- `ci.local.iteration`: PASS，24 个受影响目标；receipt
  `.runtime/frontend-dev-validation/executions/20261211T013710Z-2257150-790099821/receipt.json`
- exact-head required PR CI

验证面登记：新增入口 `daily.runtime.tenant.customer_reset` 以
`tenant_runbook` 身份登记为人工 tenant 生命周期入口；本批通过受审的
`--write-baseline` 只把该精确 identity 加入冻结集合，零引用计数由 640 调整为 639，
没有扩大未注册或 stale surface。

## 未执行

- PR 合并前不重置任何真实 tenant。
- PR 合并后才执行 Practice reset 和从管理员首次登录开始的完整用户启用验收。
- 全部租户批量入口已实现，但本轮只执行练习数据重建；其他租户 `_dev` 可能属于真实业务数据，
  在缺少各自独立签名 carrier 和明确重建授权时不得由批量工具顺带删除。

## 首次真实重置发现与修复

PR #1207 合并后的首次 Practice reset 已完成数据库删除/重建、基础初始化和声明模块安装，
但签名 bootstrap 在 `TCB_TENANT_KEY_MISMATCH` 停止：空库没有
`sc.tenant.bound_tenant_key`，原逻辑只允许读取已绑定值。

修复边界：

- reset 完成后必须先调用现有受管 `daily.runtime.tenant.namespace.projection`；
- projection 负责重建 platform namespace、path alias、environment role 和
  `sc.tenant.bound_tenant_key`；
- 只有 projection 回读 PASS 后才执行签名业务 bootstrap；
- business bootstrap 仍只读取已绑定的 tenant key，不自行发明或覆盖事实；
- namespace 或 tenant key 不一致时继续 fail-closed。

该失败发生在业务公司、管理员或任何业务数据创建之前。修复集成后必须从头重跑同一 reset。

修复验证：`make ci.local.iteration` PASS，执行 2 个受影响目标；receipt
`.runtime/frontend-dev-validation/executions/20261211T020325Z-2499567-156653927/receipt.json`。

全租户入口验证：

- `verify.daily.runtime.tenant.customer_bootstrap.unit`: 21 tests passed；
- `ci.local.iteration`: PASS，2 个最终受影响目标实际执行、16 个未变目标复用既有通过证据，
  receipt `.runtime/frontend-dev-validation/executions/20261211T032003Z-3250184-156484803/receipt.json`；
- 现网只读 discovery/preflight: 发现全部两个已声明 customer duty，在另一个租户缺少
  签名载体时于任何数据库写入前阻断，evidence
  `.runtime/daily-tenant-reset/all-customer-preflight.json`。

## 回滚

回退本 P4 候选。若已经执行 reset，通过该 duty 的 verified recovery point 恢复，或再次使用同一签名 bootstrap 重建。

## Namespace target correction

The first live reset after deploying `c59dbc4c` completed its database rebuild
phase but stopped before namespace projection because the tool called
`daily.runtime.tenant.namespace.projection`; the governed target is
`daily.runtime.namespace.projection`. The corrected candidate binds the exact
existing target and must replay reset -> projection -> signed bootstrap.
