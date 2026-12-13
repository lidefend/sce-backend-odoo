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
	@python3 scripts/audit/init_data_fact_inventory.py static

verify.init_data.standard.orm: guard.prod.forbid
	@python3 scripts/audit/init_data_fact_inventory.py standard

verify.init_data.demo.orm: guard.prod.forbid
	@python3 scripts/audit/init_data_fact_inventory.py demo

verify.init_data.role_authority_matrix.audit: guard.prod.forbid
	@python3 -m py_compile scripts/audit/build_role_authority_matrix.py
	@python3 scripts/audit/build_role_authority_matrix.py --check
