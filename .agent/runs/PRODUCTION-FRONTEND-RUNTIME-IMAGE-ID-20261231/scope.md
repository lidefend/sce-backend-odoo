# Production frontend runtime image identity

Production 2.0 publishes the frontend as a registry image digest. On the target
host, Docker resolves the linux/amd64 image to the config digest recorded as
`frontend_archive_config_digest`; that ID is not required to equal the registry
manifest digest.

This P4 fix keeps the registry digest as the Compose image reference and uses
the verified archive config digest for the injected Docker runtime image-ID
check and evidence report. No runtime replacement occurs during validation.
