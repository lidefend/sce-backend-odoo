# Native Atomic Capability and Contract Coverage v1

Status: architecture audit

## 1. Question

Odoo atomic capabilities are not limited to window actions. A single maturity
rule based only on `ir.actions.act_window` would incorrectly classify buttons,
reports, client actions, URLs, wizards, automatic actions, projections,
collaboration, search and attachments.

This audit compares canonical Odoo facts with the current backend contract
producer and frontend consumer before defining any universal atomic-capability
gate.

## 2. Repository inventory

Static declaration scan over `smart_core`, `smart_construction_core` and
`smart_construction_scene`:

| Native declaration | Count |
| --- | ---: |
| `ir.actions.act_window` XML records | 582 |
| `ir.actions.server` XML records | 151 |
| `ir.actions.act_window.view` XML records | 18 |
| `ir.actions.client` XML records | 2 |
| Native view `object` buttons | 652 |
| Native view `action` buttons | 34 |

Python methods also return window, client, URL and report actions at runtime, so
static XML counts are a lower bound. Cron and automation records are operational
execution facts and are not direct user-facing atomic capabilities.

## 3. Capability families

| Family | Canonical facts | Minimum atomic maturity | Current contractization | Decision |
| --- | --- | --- | --- | --- |
| Navigation container | `ir.ui.menu` tree, groups, product release | menu exists, parent chain, groups, published route authority | Canonical navigation owns tree and route authority | Keep as navigation capability, not handling action |
| Window query/list/form | module, model, fields, Action, views, menu, groups, ACL, rules, renderers | model/view/action/menu/ACL/rule/method facts plus renderer readiness | Contract V2 `nativeActionContract`, layout/status/action contracts | Fully model-backed; strongest mature family |
| Object button | effective form/tree button, model method, group, ACL/rule, button state | method callable, button occurrence identity, write/read authority, business-state verdict, fresh execution recheck | Contract V2 action rule plus `execute_button` and `NativeOperationProxy` | Mature with exact occurrence identity |
| Window-action button | native button target, target action/menu, ACL/rule | target action exists, model/view set resolvable, target route authorized | Action result normalization and action contract target | Mature for supported `act_window` targets |
| Server action / server button | `ir.actions.server`, groups, model, execution state | action exists, model applies, groups/ACL pass, execution semantics declared | Buttons execute through server branch; top-level read path does not execute unmapped server actions | Conditional; mapping or explicit executable contract required |
| Client action | tag, client action identity, client capability | action exists, tag supported by a declared client renderer, groups pass | Legacy client compatibility contract; special reload/notification result handling | Partial; requires explicit client renderer capability registry |
| URL action | URL, target, groups | action exists, target URL declared, groups pass, navigation policy permits | URL assembler and generic action-result URL handling exist | Partial contract family; needs first-class V2 action identity |
| Report action | report identity/name/type, model, groups, output policy | report exists, groups/ACL pass, renderer/download capability declared, output permissions pass | Dedicated report assembler exists; Contract V2 native action identity is window-only | Partial; needs first-class V2 report target and consumer evidence |
| Form wizard / transient dialog | window action, transient model, form view, model methods | same as model-backed form plus dialog ownership/cleanup | Supported when represented as a native window/form contract | Mature subclass of window-form |
| Search/filter/group/saved filter | search view, `ir.filters`, query domain/context | search view resolvable, allowed fields/operators, saved-filter scope | Search contract and `ir.filters` ownership exist | Separate collection capability; never inferred from menu list |
| Import/export/batch operation | surface policy, ACL/rule, file policy, idempotency | operation declared, fields allowed, row/record limits, permission and rollback facts | `surfacePolicies`, batch/import intents and file policy | Separate collection command capability |
| Chatter / activity / attachment | `mail.message`, `mail.activity`, `ir.attachment`, relation and access rules | model mixin present, relation authorization, upload/download policy | Dedicated collaboration contracts and APIs | Separate collaboration capability family |
| Projection / SQL / dashboard | source model, projection identity, refresh owner, company/carrier scope | source and projection registered, refresh and scope declared, read ACL/rule safe | Projection registry and page contracts | Read capability; no executable action maturity |
| Cron / automation | `ir.cron`, automation rules, server actions, scheduler state | target model/action exists, scheduler identity, failure/retry/audit, tenant scope | Operational scheduler infrastructure | Operational capability, not user atomic capability |

## 4. Native versus contract coverage

| Layer | Current strength | Current gap |
| --- | --- | --- |
| Window action / model / views | Strong | None at the baseline family level |
| Native object/action/server buttons | Strong execution boundary | Standard action roles still need declaration per product surface |
| Client action | Compatibility rendering exists | No first-class Contract V2 identity/capability for arbitrary tags |
| URL/report action | Specialized assemblers exist | No shared atomic-action envelope or complete frontend route evidence |
| Wizards | Reuses window/form contract | Need explicit dialog lifecycle evidence per product family |
| Search/import/export | Dedicated contracts/policies | Must stay separate from menu/action maturity |
| Collaboration/attachments | Dedicated contracts/APIs | Must stay separate from record action maturity |
| Automation/cron | Operational controls | Must not be published as user handling actions |

## 5. Required model

The correct abstraction is one common **capability envelope**, with
family-specific native-fact validators:

```text
capability identity
  + native capability family
  + authority subject
  + native facts
  + permission/scope facts
  + execution contract
  + presentation contract
  + readback/result contract
  + maturity verdict
```

A single universal action-type check is invalid. A single JSON rule file is also
invalid as the maintained source.

## 6. Decision

1. Keep model-backed window/form atomic maturity as the first fully enforced
   family.
2. Add object-action occurrence maturity next because it is the dominant native
   execution family.
3. Treat server actions as conditional until an executable mapping or explicit
   server-action contract exists.
4. Design first-class Contract V2 carriers for client, URL and report actions
   before claiming those capabilities mature.
5. Keep search/import/export, collaboration, projections and automation in
   separate capability families with their own validators.
6. User Handling Capability may compose only capabilities with a family-specific
   `MATURE` verdict; it never fills missing native facts or unsupported consumer
   semantics.

## 7. Source evidence

- `addons/smart_core/app_config_engine/services/dispatchers/action_dispatcher.py`
- `addons/smart_core/app_config_engine/services/assemblers/client_url_report.py`
- `addons/smart_core/core/native_action_contract.py`
- `addons/smart_core/core/native_action_permission.py`
- `addons/smart_core/delivery/platform_capability_explorer.py`
- `addons/smart_core/handlers/execute_button.py`
- `addons/smart_core/core/navigation_entry_target.py`
- `addons/smart_construction_core/models/support/scene_orchestration.py`

## 8. Current Representative Evidence (2026-12-01)

The product-handling matrix now has two complementary checks:

1. all 142 formal product entries are checked for menu, action, model, declared
   view mode, resolved view/source identity and Contract V2 target alignment;
2. eight representative entries are checked for actual page control facts:

```text
views=16 (form=7, tree=7, kanban=2)
search contracts=7
buttons=73 (object=43, action=30)
parent relation occurrences=72
subview relation occurrences=38
embedded native widgets=1 (web_ribbon)
persistence purposes={save: 2, save_draft: 1}
native action-rule evaluations=137
non-native action-rule evaluations=5597
native form denials=1 create / 1 write / 1 unlink
issues=0
```

This establishes the mechanism for the model-backed view family and its common
controls. It does not establish complete coverage by dividing these samples by
the static repository-wide counts. In particular, the following remain
explicitly outside the current product-matrix pass:

- server actions and server-derived user actions;
- first-class client, URL and report action targets in Contract V2;
- positive import/export command samples;
- activity and attachment execution rather than contract presence;
- every one of the statically declared buttons and runtime-returned actions.

Embedded widgets are carried as `layoutContract` node objects, never as fields.
A `web_ribbon` native occurrence is proven in the real product matrix. The
payload-bearing widget bridge is proven by focused unit tests for
`insight_summary.v1` and `action_list.v1`, including provider absence and
fail-closed status. A real product-record payload journey remains a follow-up
before claiming full embedded-widget product acceptance.

The contract action set is checked in both directions. Native action rows need a
native occurrence identity. Contract-derived row navigation is labelled as
contract-derived rather than native. Executable non-native actions need a stable
identity, source trace and a semantics declaration from the single vocabulary.
Platform `form.save` must be `save`, or `save_draft` whenever the same form
publishes `submit`.

Page-level state is an effective verdict, not another independent declaration:

```text
effective page operation
  = model ACL
  ∩ record rule
  ∩ native View capability
  ∩ action-context restriction
  ∩ requested/effective render profile
```

For example, `<form edit="false">` becomes
`views.form.capabilities.can_write=false`, then narrows
`statusContract.globalStatus.effectiveRecordCapabilities.write` and, for an edit
request, `effectiveRenderProfile=readonly`. The security boundary remains ACL,
record rules, field permissions and the executor; the view capability controls
the product interaction surface and must not be treated as a substitute for
server authorization.
