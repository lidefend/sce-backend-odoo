# Production Compose frontend digest forwarding

Manifest v4 production database management validates both the product and
frontend registry digests through `EXPECTED_FRONTEND_IMAGE_DIGEST`.

The outer Compose preflight already receives that value, but the Odoo service
only forwarded `EXPECTED_IMAGE_DIGEST`. Passing both expected digests into the
Odoo container keeps management and runtime entrypoints aligned with the
verified Compose and manifest identities.

Production databases with signed customer addons installed must also keep the
customer overlay mounted for product-module upgrades. Otherwise Odoo cannot
load already-installed customer modules while rebuilding its registry. The
module-management target therefore includes the existing customer overlay
whenever `SC_CUSTOMER_ADDONS_ROOT` is configured.
