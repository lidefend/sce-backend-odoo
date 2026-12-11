# P0-E2 Relation navigation origin

Base `9c96f7f8688a96a35e2438eee981e590c2c216df`. P0 runtime relation proof and authorization.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | L0 identity, L1/L2 affected API, schema and assembly, L3 sole installed facts proof | Required |
| remote_integration | Four required checks at exact PR HEAD and current main base | Required |
| scheduled_release | Mainline publication qualification | Excluded for PR |
| L4 | Browser matrix, fixtures and release snapshots | Excluded for backend protocol iteration |
| L5 | Independent owner review and protected PR | Required |

Product ORM selector `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`. Evidence obligations `database_installation` and `installed_facts_to_generated_contract`.

## Backend wire contract

A persisted form occurrence can publish `layoutContract.containerTree[…].fieldInfo.relation_origin`. The object carries the parent model and record ID, field name, native occurrence key, source, source context and target. The source discriminates published menu, published menu-free Action and declared Scene. A native delegate Scene shell retains its published menu or Action identity. A menu-free identity uses `menu_id: 0`.

Pass the object unchanged to `route.authority.validate` as `params.relation_origin` with the target tuple, linked record ID, read access mode, readonly render profile and record path. Pass the same object through `execute_button` in `meta.relation_origin` when the child has a delivered action. The server derives source context from current authorized parent facts, reloads the parent and checks the live relation, the exact field occurrence and the child contract. The frontend convergence line owns wiring this object through the actual interaction.

The first isolated product run collected one test and found that the installed project form published no proof for the expected customer occurrence. The original logs were retained and the finding linked to PIT-063.

## Validation evidence

- Publication and route authority ran 55 checks. Button authority ran 47. Assembly and lifecycle ran 74. All passed.
- The first test actor had no published customer open entry. An isolated actor uses the installed operations role and a project in its company and operation scope. The installed project ledger now proves the customer field, exact native occurrence, native Action/Menu target and successful route validation from the generated origin.
- `make ci.local.iteration` passed with the sole ORM selector. Its isolated attempt ran one test with zero failures, matched installed facts with the generated contract, and emitted both mandatory evidence obligations. Local result at `.runtime/test-baseline/1796985656711649876/receipt.json`.
- The frontend uses the new object through its own convergence task. Exact frontend pairing and deployment were outside this iteration.
