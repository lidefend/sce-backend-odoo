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
