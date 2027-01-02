# Main baseline Git identity

The exact-main baseline registration mechanism is only complete when a clean
checkout at the full remote `main` commit can register and read back its
template assets.

The first governed run on `de8fe5837caee0641d99c795e711ef914bd098ed` built the
`smart_construction_core` synthetic template successfully, then failed while
registering it. The registration code reused the 64-character SHA-256 asset
identity rule for the 40-character Git commit identity.

The fix keeps Git commit identities and content-addressed asset identities as
separate validation domains. It preserves the existing exact-main, clean
worktree, immutable asset and single-registration constraints.
