# Product acceptance probe route correction

## Identity

- Formal Product Layer: P4
- Layer Target: local clean finance browser acceptance probes
- Module: `scripts/dev`
- Baseline: `7f879c3a5546d10b7b5f3a463775dbd89485702a`
- Branch: `fix/product-acceptance-probes-20261222`

## Problem

`PRODUCT-ACCEPTANCE-01` recorded `TOOL-01`. Two existing browser probes still
target retired product shapes:

- the finance data-permission probe requires enterprise initialization to be a
  Scene route even though the published contract currently releases it as an
  admin surface;
- the payment approval configuration probe constructs an undeclared
  `/admin/business-config` target and is correctly denied, while the published
  “流程审批配置” action opens the native approval-policy form.

## Correction

Both probes will consume the target returned by the authenticated published
navigation. The data-permission probe will enter through the published
“数据权限” menu instead of requiring a retired remediation button on the
enterprise-initialization surface, then follow the current native
“分配或调整企业角色” action and verify that it retains the selected user.
The approval probe will open the published approval-policy menu, select the
payment approval rule through its native list and persist the supported
approval settings through the native form.

No product route, contract, model, view, action, ACL or seed fact is changed.

## Verification

- `node --check` passes for both browser probes.
- The data-permission probe opened the published “数据权限” entry, found the
  finance user through the native list, opened the native form, followed
  “分配或调整企业角色”, and retained the selected user in the role-assignment
  domain. It completed with no failed HTTP responses or browser errors
  (`.runtime/product-acceptance-probes-20261222/data-permission/receipt.json`).
- The approval probe opened the published approval-policy menu and native form,
  changed “付款及收款申请” from disabled to enabled, persisted exactly one
  `api.data` write, and reloaded the form. Readback confirmed enabled
  approval, single-level approval, the finance reviewer as default scope,
  an active rule and one effective approval step with no browser errors
  (`.runtime/product-acceptance-probes-20261222/approval-configuration/receipt.json`).
- Both browser receipts record the currently served disposable
  `sc_clean` product source `ecd2c440e98a662e6de83ef321bd2bc5e91d4236`;
  the probe changes themselves are based on main `7f879c3a5`.
- `make ci.local.iteration`: PASS, including `verify.agent.ledger.unit`,
  `verify.frontend.playwright_vendor_coupling.guard` and
  `verify.local.development_lifecycle.unit`.
