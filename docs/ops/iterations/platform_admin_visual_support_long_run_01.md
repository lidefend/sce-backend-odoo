# PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01

## Frozen scope

- Baseline: `1aa7df528186d82749675a38674921c41ac5f8e8`
- Branch: `feature/platform-admin-visual-support-long-run-01`
- Formal product layer: P0 platform kernel, with P1 objects consumed through
  existing authority and P4 used only for governed verification/runtime evidence.
- Current phase: `PAVS-00`, read-only inventory.

The product result is a platform administrator who can complete permitted daily
platform duties through the custom frontend without a developer, using
authoritative data and readback. Platform support is limited to explicitly
authorized read-only diagnostics. Enterprise configuration administration remains
a separate domain and must not require or imply entry into the platform-control
instance.

## Long-task plan

### PAVS-00 - Baseline and capability-to-entry inventory

For each of the seven duties, map:

`platform_duty -> capability -> route/action XMLID -> model -> view -> ACL -> frontend consumer -> runtime result`

Classify every chain as `implemented`, `unverified`, or `real_gap`. This phase is
read-only and may not modify product code, database, permissions, deployment or
credentials.

### PAVS-01 - Real platform-control acceptance

Bind the real platform-control instance and prove:

- platform identity and `system.init` duty projection;
- all seven positive entry paths;
- allowed native and professional management operations;
- read after write;
- tenant/plain-user denial;
- support diagnostics only where an explicit authorization contract exists.

### PAVS-02 - Reproduce, then repair

Only gaps confirmed by PAVS-00 or PAVS-01 are repaired. Existing Odoo CRUD,
professional Vue pages and the single platform authorization authority are reused.

### PAVS-03 - Four-layer integration

Prove one real object across:

1. P0 declaration and platform identity;
2. Odoo XMLID, action, model, view and ACL;
3. Vue consumption and readback;
4. runtime database, namespace, routing and deployment identity.

### PAVS-04 - Unified product acceptance

Run one consolidated platform-administrator journey and publish a seven-duty
acceptance report. Batch acceptance, mainline integration, deployment and user
acceptance remain separate statuses.

## Boundaries

- No generic platform-layer switch/configurator.
- No P4 environment configuration in ordinary platform business UI.
- No second permission system or ACL redesign.
- No artificial writes for read-only duties.
- No support-account implementation without an explicit P0 identity contract.
- No enterprise frontend list/form work in this task.

## Current status

The long-task goal/run is registered and ready for controller execution. No
platform or business product code has been changed yet.
