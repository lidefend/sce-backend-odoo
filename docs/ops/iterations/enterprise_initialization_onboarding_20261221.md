# Enterprise initialization onboarding

- Goal: `ENTERPRISE-INITIALIZATION-ONBOARDING-20261221`
- Baseline: `1f2b6c2ee56142129901e9f9afb47db083b0a83f`
- Branch: `feature/enterprise-initialization-steps-20261221`
- Product layer: P1 enterprise initialization
- Status: completed

## Product boundary

Enterprise initialization tells an enterprise administrator whether the company
can start using the system, which issues block that start, and which existing
native entry handles the next action. Daily product configuration remains the
complete configuration surface organized by professional domain.

The backend owns the onboarding order, business-scope position, readiness status,
blocking semantics, plain-language copy and remediation target. The frontend only
renders and opens those declared facts. Existing models, native actions,
permissions and tests remain the shared configuration authority.

## Acceptance

- The catalog evaluates all existing domains in onboarding order without adding a
  second diagnosis domain or step engine.
- Business scope is shown immediately after enterprise identity.
- Missing authorization targets enterprise role assignment.
- Issues distinguish blocking work from optional completion.
- Domain expansion shows current facts, unresolved issues and the next native action.
- The initialization contract does not duplicate the complete daily-maintenance
  action list.
- The Start using system action follows backend readiness.

## Verification

See `.agent/runs/ENTERPRISE-INITIALIZATION-ONBOARDING-20261221/run.json` for the
raw checkout and evidence identities.

- Product fact closure: passed, 1 required ORM case.
- Frontend contract lifecycle and component consumption: passed.
- Strict typecheck, affected-source lint and frontend build: passed.
- Governed initialization consumer unit checks: passed, 25 cases.
- Agent ledger and documentation links: passed.

Assertions bind effective contract relationships and action identities. Product
copy is supplied by the fact layer and may change without changing test
expectations. Local evidence does not claim remote integration or deployment.

## Independent review remediation

PR #1314 review identified enterprise-level readiness gaps. The remediation keeps
the same architecture and completes the shared fact chain:

- `R1-01`: business-scope selection opens the existing center selector; saving
  the unchanged default selection persists the enterprise's explicit center
  choices and confirms the scope without a completion marker.
- `R1-02`: enterprise readiness evaluates active enterprise role assignments and
  those assigned users' effective business entry authority. It no longer treats
  the current configuration administrator's menus as enterprise readiness.
- `R1-03`: blocking is opt-in by declared fact policy. Every blocking fact carries
  a reason; projects, material catalog, payment terms and historical project
  member scope no longer block enterprise startup by default.
- `R1-04`: generic runtime feedback is available before and after contract load.
  Manual refresh keeps page identity, while company changes discard stale state.
- `R1-05`: browser consumers use embedded domain status/issues/action identities
  and no longer wait for retired domain reads or maintenance action lists.
- `R1-06`: one catalog call reuses the native handling catalog projection and
  company delivery scope inside that request only.

The same sole product fact closure verifies these behaviors; no additional ORM
selector or full-module regression is introduced.

## Second independent review remediation

- `R2-01`: employee, internal account and active published role assignments are
  correlated to the same user before the user can contribute to enterprise
  business readiness.
- `R2-02`: a qualified employee's published route authority is checked with the
  same menu/action pair decision used by the runtime route authority.
- `R2-03`: browser consumers require explicit confirmation even when every
  recommended center is already enabled, use the actual `li[data-center-key]`
  selector, and never infer confirmation from enabled status alone.
- `R2-04`: after saving, consumers reread the business-scope catalog and D-12
  diagnosis; pass is recorded only after both readbacks agree.
- `R2-05`: the sole product fact closure now installs through
  `smart_construction_scene`, records all critical initialization assertions in
  its alignment evidence, performs a real savepoint-backed default-selection
  write/readback, and counts actual business-scope production rather than cache
  wrapper hits.
- `R2-06`: while rechecking, the page displays the contract rechecking label and
  disables Start using system until the new readiness result returns.

## Third independent review remediation

- `R3-01`: D-12 calls the existing `authorized_scene_candidates()` mechanism.
  Only the actual resolved menu/action pair can authorize a scene entry; a
  missing Action is excluded even when the published surface contains its menu
  container or another Action. Another valid entry for the same scene can still
  satisfy the check.
- `R3-02`: enterprise reconstruction, local-dev consumption and bootstrap
  inventory scripts enter the business-scope page from the D-12 action. They use
  the registered initialization and business-scope routes, and no script
  references the retired `/s/enterprise.setup` address.

## Final R4 remediation

- `R4-01`: D-12 reads the qualified employee's exact `published_pairs()` and uses
  that pair set while evaluating renderability. An unauthorized renderable entry
  can no longer repair an authorized but non-renderable entry for the same
  scene. Another entry is accepted only when both its menu/action pair and its
  renderability satisfy the same scene.

## Completion

- Batch: completed.
- Mainline: PR #1314 squash-merged exact candidate
  `54496349d54987f7115752475257bf0cb4f7cef5` against base
  `c9725348db04375e9a2c18dabf64b556b3ae31e4` as
  `586ee65c51c66879323bebfcb10d4a6475f2895c` at
  `2026-12-21T06:48:42Z`.
- Required checks on the accepted candidate: `public_guard`,
  `frontend_release_gate`, `professional_quality_gate` and
  `merge_policy_gate` all passed.
- Mainline tree equality: the merged `main` tree and accepted candidate tree
  are both `79375893e4ad443b19fd43216dc4981f9ffb8e2b`.
- Deployment: not run.
- User acceptance: not run; deployment and real-user acceptance require
  separate authorization.
