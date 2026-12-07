# Menu Native Permission Convergence V1

## Status

Owner-approved architecture for PR #1154. Product code must not implement a
parallel runtime permission service.

## Authority

The only runtime permission facts are:

- `res.users.groups_id`
- `ir.ui.menu.groups_id` and Odoo `ir.ui.menu._visible_menu_ids()`
- `ir.actions.*.groups_id`
- `check_access_rights()` and `check_access_rule()`
- `ir.model.access` and `ir.rule`
- `ir.ui.view.groups_id`

Enterprise roles and capability groups remain product configuration. They grant
nothing unless they resolve to native Odoo groups.

## Entry Classes

| Entry | Authorization fact |
| --- | --- |
| Action menu | Native action groups; mirrored to native menu groups for rendering |
| Actionless Scene entry | Scene target native action; its groups are projected to the menu's native groups |
| Container menu | Odoo native menu hierarchy only; no business grant |

An Actionless Scene does not own a second authorization field. The Scene target
must resolve to a native action. An unresolved target is a mechanism gap and
must fail closed.

An action-backed menu must resolve to the exact requested native action. A menu
and action that are independently valid but not bound to each other are an
identity mismatch and must be denied. A container with children is never an
executable action target.

## Menu Visibility

Odoo `_visible_menu_ids()` is the authority for action-backed and container
menus. A single request-scoped projection may add authorized actionless Scene
carriers using the exact native menu-group intersection Odoo applies to menu
nodes. It may add an ancestor only while that ancestor is authorized and no
invisible action parent is bypassed. It must never promote a disconnected node
to a root. Consumers must not reimplement ancestor checks or infer visibility
from model names, action names, role names, or page paths.

Scene target groups are never projected onto a menu with children. Primary
containers declare the union of their child capability groups; each child Scene
or Action retains its own narrower native authority.

Menu visibility and action execution are separate checks. A visible menu does
not imply that the action or target model is authorized.

## Consumer Rule

Capability matrix, portal dashboard, scene catalog, app shell, route authority,
and Contract V2 consume the same native entry projection. Contract V2 carries
the final decision; the frontend does not calculate permissions.

## Acceptance Matrix

For each user, verify Odoo native menu visibility, Scene delivery, action
permission, model ACL, and equality across consumers.

| User | Project dashboard | Project ledger | Task center | Finance center |
| --- | --- | --- | --- | --- |
| Project read | visible | visible | task capability | hidden |
| Project operator | visible | visible | task capability | hidden |
| Finance operator | hidden | project capability | task capability | visible |
| Business configuration admin | explicit grant | explicit grant | explicit grant | explicit grant |

## Negative Cases

- Missing Scene target action blocks the Scene.
- Missing action groups do not become public.
- A pure container grants no business capability.
- A valid action cannot authorize a different native menu action.
- A denied ancestor is not replaced by promoting its child.
- A denied parent follows Odoo's native result; no service may broaden or
  re-evaluate the ancestor chain.
- A consumer returning a different menu set for the same user is a failure.
