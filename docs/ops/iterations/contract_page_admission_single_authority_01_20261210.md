# Contract Page Admission Single Authority

## Finding

Deployed rc.96 binds `12b5938c0c58e5a4dab18d9618ea18bf4fed1111` and emits
Contract V2 with the correct Action identity and Scene target for every
enterprise-initialization button. The first `企业信息` click still opened the
access-denied tab and sent no `ui.contract.v2` request for
`entry.smart_construction_core.action_sc_enterprise_company`.

The router rejected the page before contract consumption because
`isAuthorizedSceneNavigation` required the target Scene to exist in the
`system.init` route-authority navigation. Nested native Action Scenes
intentionally have no menu entry, so the Contract V2 authorization was being
overridden by a second frontend navigation authority.

## Ownership

- Backend Contract V2 owns page visibility, action availability and denial.
- The router owns target transport into ContractPageRoute.
- ContractPageRoute requests the target contract and renders its result.
- Frontend route authority does not authorize product page Scenes.

## Required Proof

1. A page Scene absent from navigation route authority still reaches
   ContractPageRoute.
2. Backend denial remains fail-closed through Contract V2.
3. Enterprise-initialization native Action buttons open their declared targets
   on the exact deployed main.
4. Odoo native menu, ACL, Record Rule or ORM mechanisms are not revalidated.

## Draft Is A User Choice

`保存草稿` is the explicit option for leaving before the form is complete. Its
backend persistence allows the same user to resume the incomplete input from
another device. It is not a prerequisite for submission.

The frontend execution plan consumes `actionSemantics.executor`:

- `record.save` is a persistence/draft action;
- `contract.action` is a direct business action, including submission.

Legacy business keys such as `save_draft` or `submit_intake` do not decide
execution. Submission may persist current input as part of its own action
transaction, but it must not require the user to invoke a separate draft action.

## Evidence

- Failed journey:
  `.runtime/user-operation-validation/enterprise-initialization-main-12b5938c-20261210/report.json`
- Failure screenshot:
  `.runtime/user-operation-validation/enterprise-initialization-main-12b5938c-20261210/failure.png`
- Deployment:
  `.runtime/final-acceptance/daily-deployed/release/main/12b5938c0c58e5a4dab18d9618ea18bf4fed1111/release.json`
