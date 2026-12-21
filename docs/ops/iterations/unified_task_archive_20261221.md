# Unified historical PR cleanup and task archive

## Identity

- Formal Product Layer: P4
- Layer Target: historical PR disposition and `.agent` run/goal lifecycle
- Branch: `codex/unified-task-archive-20261221`
- Baseline: `main@0e3a4f5c16f87dfee3b41788ed4725262aec0c0b`

This governance-only batch does not change product source, contracts, permissions,
runtime state, database contents or deployment.

## Historical PR disposition

| PR | Disposition | Evidence |
| --- | --- | --- |
| #1172 | Closed, branch preserved | First-batch contract-governance audit; later contract and governance work superseded implementation. |
| #1204 | Closed, branch preserved | Auto-scene capability-graph experiment is paused and is not entering the product architecture. |
| #1257 | Closed, branch preserved | Role-home and project-dashboard entry work was absorbed by PR #1284; installation-state acceptance and the mainline decision are recorded in `scene_first_release_integration_20261217.md`. |
| #1272 | Absorbed here, do not merge separately | Its active-run、goal and run lifecycle changes are reproduced in this unified record; the topic document remains historical and the original PR can close as replaced. |
| #1278 | Closed, branch preserved | Historical performance diagnostic probe; later performance measurement and release mechanisms superseded it. |
| #1274 | Keep open for business-difference follow-up | Settlement view permissions match main; main also contains newer onchange projection and page-error recovery behavior. The payment work-card path still differs: main derives a native delegate scene key without filtering against the principal's unique authorized published read route, and My Work still silently accepts a missing record identity. The branch retains the relevant authorization and guard tests. Do not merge the stale branch directly. |
| #1209 | Keep open for permission-boundary follow-up | Current main separates platform-control and tenant-configuration identity and prevents platform groups from implying tenant business access. However platform system and operations still share the platform assignment, and the native system-group technical recovery path is not bound to a per-operation approval fact. PR #1209 only declares the four duties and does not supply production grant/approval sources; keep it as research and introduce no new mechanism in this batch. |

The four approved closures preserve their branches and comments explaining the
disposition. No historical branch was merged.

## Completed task archive

All six bindings were removed from `.agent/active-runs.json`; the linked goal and
run records now close their `next_exact_step` and record the following evidence.

| Task | Integration evidence |
| --- | --- |
| `INIT-DATA-04C-02A-APPROVAL-DEFAULTS-20261215` | PR #1270, head `ce5b6d274164b2865c625a4fe370691c97e8a32b`, merge `ce5b04d0f8710d8865409f34e8c63483bb8110af`; both trees `589a11e5344efbe0765d98647b037d83401b7cbd`. |
| `NATIVE-ACTION-AUTHORITY-01` | PR #1315, head `f6af04cc901ec3179e4b1b8ef21e9a1936dbf930`, merge `0a95c3ec53ec42b0462f0b433f918dd74b8ff571`; both trees `21d2a29e4a4aa0e29879a67ccde8715bf16a65eb`. |
| `WORKFLOW-NATIVE-PROJECTION-01` | PR #1317, head `01ab3722a6fec5295dd647829299a63a96f2528d`, merge `0a656f9fcc6f94ffbd61f18bbb36473cc3ebfdb4`; both trees `340cb7dfe30ca1dabc8c327d769f67a66e0842a2`. |
| `WORKFLOW-NATIVE-02` | PR #1318, head `55ea8c899b0ede6c8e5067e6e299d26fedd26ddb`, merge `c9725348db04375e9a2c18dabf64b556b3ae31e4`; both trees `f48152f0c09f7500840406b691c19eeea5d6bb05`. |
| `WORKFLOW-NATIVE-03` | PR #1319, head `f65da4d0b5a0e5685239fe3b8f611bb23a3a4e24`, merge `4a8f26162f6bc6f112ab3c493942685d339b7220`; both trees `990f3e914e05153c84a82260e11965bfb46e45f5`. |
| `WORKFLOW-NATIVE-04` | Absorbed into PR #1319. Source-head `dd4ed3ab9206b77597a27494097a970711285df5` product files match the equivalent commits `88e7d79c156fb7e230a6d0801325a1b28bf03251`, `fe1bc696426385e894ef5a75f6069d33f6751d77`, and `9034c58eae7cd135b3f3f27918a4f7c4b0a584e0`, which are ancestors of the #1319 candidate. |

Every direct merge commit above is contained in the baseline `main`. There was
no deployment or product-user acceptance work in these metadata tasks.
