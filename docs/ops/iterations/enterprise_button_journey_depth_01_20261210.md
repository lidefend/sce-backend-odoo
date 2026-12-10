# Enterprise Button Journey Depth 01

## Finding

The rc.98 real-user journey opened `企业信息`, loaded its target Contract V2,
listed the company, opened the company form and passed all target assertions.
The journey then failed because the verifier called browser back once.

The actual navigation depth was:

1. enterprise initialization entry;
2. target list;
3. target record form.

One back step returned to the target list, not the initialization entry.

## Ownership

This is a P4 verifier defect. The deployed product path is correct and must not
be changed to satisfy the script.

## Required Fix

- Track whether a record detail was opened.
- Walk back until the initialization entry path is reached.
- Bound the return attempts and fail if the entry is not restored.
- Keep clicking every advertised initialization button.

## Prior Product Evidence

- Deployment:
  `.runtime/final-acceptance/daily-deployed/release/main/35be867ac066da4b52a3f95fcad5c056d9257d5d/release.json`
- Partial successful journey:
  `.runtime/user-operation-validation/enterprise-initialization-main-35be867a-20261210/report.json`

## Verification Result

The repaired verifier passed against deployed rc.98:

- 15 / 15 advertised initialization buttons opened their target pages;
- all 15 were enabled;
- form-capable actions were also opened at record detail;
- tree-only `企业业务场景` completed as `detail=not_available`;
- no business write intent was attempted.

Evidence:

`.runtime/user-operation-validation/enterprise-initialization-main-35be867a-depthfix4-20261210/report.json`
