# Daily runtime published-face carriers

- Formal Product Layer: P4
- Layer Target: daily runtime release orchestration
- Scope: derive published-face convergence steps from the existing generated
  runtime entry declaration and invoke the existing convergence entry for every
  non-platform serving duty.
- Exclusions: product code, product facts, permissions, database writes,
  deployment, and post-deployment tenant acceptance.

Repair-stage validation uses the formal route declaration and isolated local
tests. A real tenant account is not a repair-stage test fixture.

## Convergence boundary

- Serving duties come from the existing generated runtime entry.
- Edition and product-key authority stays with the existing
  `daily_runtime_duty_edition_release.resolve_release_duty()` and
  `assert_declared_product_key()` functions.
- Published-face convergence stays with the existing
  `daily.runtime.published_face.converge` entry.

No model, configuration key, registry, adapter, public parser interface, or
parallel publication path is added. If a later change requires new logic rather
than correcting these existing consumers, it is a separate topic that must be
argued and executed independently.

## Independent review R1 corrections

- The remote convergence script now resolves empty caller product scope from
  the bound duty instead of rejecting it before resolution.
- Snapshot publishing no longer requires `DB_NAME=sc_demo`; the existing duty
  edition release entry owns duty resolution and rejects an ambient database
  that belongs to another duty.
- The Odoo shell/restart helper now resolves duty identity through the shared
  declaration loader, including managed customer instances.
- Refresh and release-gate validation inherit the same resolved duty, database,
  and declared product scope. Missing scope or a wrong database fails closed.

The isolated tests execute the remote script body with a synthetic customer
duty and execute the real Make snapshot, refresh, and guard rules with stubbed
external commands. No real tenant account is used.

## Independent review R2-01 correction

- Removed duplicate Make variables that could narrow refresh independently
  from the duty declaration and guard.
- Bound the resolved duty and product scope on the remote make command line so
  inherited environment values cannot override the legitimate target.
- Required receipt evidence to contain the declared product scope, one refresh
  per declared product, and matching refresh/guard snapshot IDs.
- Removed the server-wide two-edition default from the direct published-face
  entry; empty input resolves from the bound duty declaration.

## Independent review R2-02/R2-03 correction

- Governance exemption is now evaluated per commit. Only the diff introduced by
  a qualified independent `governance:` commit is exempt; later fix commits and
  uncommitted worktree edits are checked again on the same paths.
- Empty modules gaining a function, parameter rename plus addition, and
  single-parameter arrows without parentheses are blocked.
- Non-runtime paths are filtered before reading, so binary acceptance evidence
  under `docs/` is allowed without UTF-8 decoding.

## Main deployment duty completeness

- The main/candidate release plan now derives source-revision readback steps
  from every duty declared by the generated runtime entry, not from a
  `demo + platform_control` literal.
- `demo`, `platform_control`, and every declared customer tenant therefore
  execute their applicable refresh, upgrade, source revision, and build
  verification steps. Product-face convergence remains limited to product
  duties because platform control carries no published edition.

## Independent review R3-01 correction

- The remediation history walk now includes merge commits instead of excluding
  them with `--no-merges`.
- A merge commit is compared as structured runtime facts rather than by
  intersecting human-readable violation records. File presence, Python and
  JavaScript definitions, callable arity, constants, classes, Make targets,
  XML records, configuration keys and shell functions are compared against the
  union of every parent's facts.
- New mainline logic inherited from one parent is not reclassified as
  remediation logic. A structure introduced only by conflict resolution is
  blocked even when its parent-relative descriptions differ, including new
  functions in a mainline-added file, delete/modify conflicts and expanded
  signatures.
- A merge commit cannot receive the independent `governance:` exemption; that
  exemption remains limited to a non-merge governance-only commit.
- Multiple violations are sorted by their structured identity, avoiding a
  `TypeError` when more than one merge-resolution addition is present.
- Regression coverage creates real Git merge conflicts and covers normal
  resolution, inherited mainline logic, one and two added functions,
  parameter rename plus addition, a mainline-added file, a delete/modify
  conflict and expansion of a mainline function signature.
