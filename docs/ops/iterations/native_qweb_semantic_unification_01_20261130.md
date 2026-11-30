# Native and QWeb semantic unification audit

## Identity

- Baseline: `f778e54308b968dd0239fbce8e696439ed40340a`
- Branch: `audit/native-qweb-semantic-unification-20261130`
- Formal Product Layer: P0 platform kernel product
- Layer Target: `app.view.parser` and native view semantic boundaries
- Module: `smart_core`

## Scope

This is a documentation-only audit. It does not add a QWeb page contract,
renderer, permission path, database field or migration.

## Findings

The QWeb parser from `ac025922` is already present in current main. For the
relevant parser and orchestration files, the working tree has no content
difference from that source commit.

The existing authorities are:

```text
app.view.parser
  -> native parse snapshot
  -> business view orchestration
  -> Contract V2
  -> frontend renderer
```

QWeb is not a business view type. It produces a structural snapshot with
`executable=false` and `execution_context_required=true`. It therefore must not
be added to the executable view-type registry merely because a parser block
exists.

## Authority matrix

| Fact | Owner | Current behavior |
| --- | --- | --- |
| QWeb template structure | `app.view.parser` | template names, nodes, expressions, fields, includes and buttons |
| Execution authority | action/record/ACL/rule execution layers | not supplied by QWeb structure |
| Business structure | `ui.business.config.contract` | remains the sole orchestration owner |
| Page runtime | Contract V2 | remains the sole business page protocol |
| Rendering | frontend renderer registry | QWeb structure has no automatic renderer |

## Decision

- Keep QWeb outside `SUPPORTED_VIEW_TYPES`, `VIEW_TYPE_OUTPUT_SURFACES` and the
  native business renderer registry until a scene explicitly declares its
  action, record context and permission semantics.
- Keep `ui.business.config.contract` as the sole owner of business view
  orchestration.
- Keep Contract V2 as the sole page runtime contract.
- Do not add a second QWeb contract or a QWeb-specific frontend runtime.

## Follow-up sequence

1. P0: introduce one explicit native parse snapshot envelope shared by ordinary
   views and QWeb, with stable identity, source authority and non-executable
   markers.
2. P0: add a fail-closed guard proving a QWeb snapshot cannot become an
   executable business view without an explicit orchestration declaration.
3. P1: only when a concrete product scenario requires QWeb, define that
   scenario in the product/business-config layer and consume the shared
   snapshot. No generic QWeb-to-page inference is allowed.
