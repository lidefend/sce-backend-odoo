# Production Compose digest-reference admission

Release 2.0 manifests preserve human-readable image tags in `image` and
`frontend_image`, while immutable digest-addressed runtime references are
recorded in `registry_refs` and `frontend_registry_refs`.

The production Compose admission contract must bind the digest-addressed
Compose references to those registry reference arrays. Human-readable release
tags remain descriptive metadata and cannot replace or relax digest identity.
