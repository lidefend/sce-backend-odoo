## Summary

<!-- One sentence explaining what this PR changes. -->

## Issue 关联

<!--
普通工程问题在本 PR 合并即可结案时，填写 Closes #编号。
需要人工验收的产品问题使用普通引用 Refs #编号，填写下面的复验信息。避免使用自动关闭关键字或 Development 侧栏关联，合并后由业务验收人确认并关闭 Issue。
-->

### 待人工验收（涉及产品问题时填写）

- 验收环境、版本及角色
- 复验步骤与预期业务结果
- 验收人或待确认事项

## Scope

- Included:
- Excluded:

## Impacted Areas

- [ ] Backend/Odoo models
- [ ] Frontend
- [ ] API/Intent contract
- [ ] Data migration
- [ ] Security/permissions
- [ ] DevOps/CI
- [ ] Documentation

## Test Evidence

- [ ] `make ci`
- [ ] `make test.unit`
- [ ] `make test.odoo.integration`
- [ ] `make test.contract`
- [ ] `make test.e2e`
- [ ] Other evidence:

## Data Migration Impact

<!-- State "none" or describe migration, backfill, rollback, and validation evidence. -->

## Security and Permission Impact

<!-- State "none" or describe role, record-rule, Intent API, upload/import, and audit-log impact. -->

## Rollback Plan

<!-- Exact steps or reason rollback is not applicable. -->

## Delivery Evidence

<!-- Links to reports, screenshots, logs, CI runs, deployment evidence, or recovery evidence. -->

## Checklist

- [ ] Scope is tied to an Issue unless this is a documentation-only or CI-only correction.
- [ ] Engineering acceptance criteria are met. Pending product acceptance is recorded above when applicable.
- [ ] Tests are repeatable locally or in CI.
- [ ] No direct production mutation is included.
- [ ] New risk is recorded in `docs/engineering_convergence/engineering_risk_ledger.md` when applicable.
