# Production runtime image ID clarification

The formal 2.0 backend and frontend images are published by registry manifest
digest. On the production host, Docker resolves those digests to platform
config IDs, recorded by the candidate as archive config digests.

The promotion tool now uses those verified config IDs for the Docker runtime
checks and promotion evidence, while preserving the registry digests as the
immutable Compose image references.
