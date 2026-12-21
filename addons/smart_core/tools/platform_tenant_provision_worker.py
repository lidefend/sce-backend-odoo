"""Odoo shell entrypoint for one background tenant database provisioning job."""

import os

from odoo.addons.smart_core.models.platform_tenant_management import (
    process_platform_database_provision_job,
)


job_id = int(os.environ["SC_PLATFORM_PROVISION_JOB_ID"])
process_platform_database_provision_job(env, job_id, commit=True)
