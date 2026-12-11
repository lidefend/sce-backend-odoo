# Daily Tenant Reset 01

日期：2026-12-11

## 目标

为所有已声明的 customer development duty 提供同一套受管重置能力：

1. 验证签名 bootstrap、目标 duty、tenant key 和完整部署 SHA；
2. 通过只读 plan 取得精确 declaration/entry digest；
3. 默认捕获并验证恢复点；
4. 只删除并重建选中的 customer `*_dev` 数据库；
5. 安装该 duty 声明的模块；
6. 重新执行签名 first-business bootstrap；
7. 回读第一业务公司、管理员、tenant registration 和产品默认角色。

该入口不按租户写死。Practice 只是本轮首个调用者；其他 customer dev duty 使用相同入口和各自签名 manifest。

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

## 回滚

回退本 P4 候选。若已经执行 reset，通过该 duty 的 verified recovery point 恢复，或再次使用同一签名 bootstrap 重建。
