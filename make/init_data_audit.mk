# INIT-DATA-01 is an explicit audit lane. These targets are intentionally not
# prerequisites of Quick, scheduled CI or any regular product gate.

.PHONY: verify.init_data.fact_inventory.unit \
	verify.init_data.fact_inventory.static \
	verify.init_data.standard.orm \
	verify.init_data.demo.orm \
	verify.init_data.role_authority_matrix.audit

verify.init_data.fact_inventory.unit: guard.prod.forbid
	@python3 -m py_compile scripts/audit/init_data_fact_inventory.py scripts/audit/test_init_data_fact_inventory.py
	@python3 -m unittest scripts.audit.test_init_data_fact_inventory

verify.init_data.fact_inventory.static: guard.prod.forbid verify.init_data.fact_inventory.unit
	@python3 scripts/audit/init_data_fact_inventory.py check-static

verify.init_data.standard.orm: guard.prod.forbid
	@python3 scripts/audit/init_data_fact_inventory.py standard

verify.init_data.demo.orm: guard.prod.forbid
	@python3 scripts/audit/init_data_fact_inventory.py demo

verify.init_data.role_authority_matrix.audit: guard.prod.forbid
	@python3 -m py_compile scripts/audit/build_role_authority_matrix.py
	@python3 scripts/audit/build_role_authority_matrix.py --check

# INIT-DATA-04C-01 is a read-only approval audit lane. It is intentionally not
# part of Quick, scheduled CI or any regular product gate.
.PHONY: verify.init_data.approval_audit.unit \
	verify.init_data.approval_audit.static \
	verify.init_data.approval_audit.runtime

verify.init_data.approval_audit.unit: guard.prod.forbid
	@python3 -m py_compile scripts/audit/approval_authority_audit.py scripts/audit/test_approval_authority_audit.py scripts/verify/user_role_approval_matrix_guard.py
	@python3 -m unittest -v scripts.audit.test_approval_authority_audit

verify.init_data.approval_audit.static: guard.prod.forbid verify.init_data.approval_audit.unit
	@python3 scripts/audit/approval_authority_audit.py verify

verify.init_data.approval_audit.runtime: guard.prod.forbid
	@python3 scripts/audit/approval_authority_audit.py capture-runtime
