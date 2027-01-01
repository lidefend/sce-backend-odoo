# Approval Rendering Ownership

- Formal Product Layer: P0 platform shared product surface.
- Layer Target: shared My Work approval rendering ownership.
- Module: `frontend/apps/web`.
- Standard vs User-Specific: platform-generic shared product presentation.
- Why Here: `ApprovalView.vue` is the shared approval workspace and already consumes governed page, state, button, input and select components without raw controls.
- Why Not Elsewhere: no industry/customer business semantics, backend contract, permission or workflow fact changes are involved.
- Blast Radius: rendering-detail classification and the generated component professionalization, official design alignment and visual projection inventories.
- Exclusions: page behavior/layout changes, backend contracts, permissions, data and runtime deployment.

Latest main `68d8869c0ff2420c6bc57dd2eddaad9301e51919` reports the same failure: `ApprovalView.vue` is the sole unassigned gap source and the only internal vendor selector gap. The source has no raw controls; the missing item is its formal P0 ownership binding.

## Verification

- `make verify.frontend.rendering_detail_state.unit`: PASS, 82 tests; rendering inventory reports 201 surfaces and 0 gaps; official design alignment reports `internalVendorSelectorGapCount=0`.
- `make ci.local.iteration`: the ownership target and all preceding affected targets passed. The broader lane then failed in the unrelated clean-install `TestP0ContractDescriptorConformanceEvidence`: two project-initiation/page tests use the base admin environment and receive `SCENE_NATIVE_TARGET_NOT_AUTHORIZED` for published scenes. This candidate changes no addon, security, contract or configuration input consumed by that test, so it is recorded as a separate mainline baseline/test-fixture defect and is not modified here.
