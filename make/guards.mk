# ======================================================
# ==================== Guards ==========================
# ======================================================
.PHONY: check-compose-project check.compose.project check-compose-env check-external-addons check-odoo-conf diag.project gate.compose.config env.print.db env.print.compose_files env.matrix.check verify.environment.topology.guard verify.frontend.acceptance.environment.guard verify.daily_dev.customer_addons.runtime verify.daily_dev.runtime_repo.clean verify.daily_dev.acceptance.env.guard verify.daily_dev.product_menu_release_gate.guard verify.product_menu_release_gate.contract.unit

IS_PROD := 0
ifneq (,$(filter prod,$(ENV)))
IS_PROD := 1
endif
ifneq (,$(filter .env.prod,$(notdir $(ENV_FILE))))
IS_PROD := 1
endif

.PHONY: guard.prod.forbid guard.prod.readonly guard.prod.danger guard.daily_candidate.preserve
guard.prod.forbid:
	@if [ "$(IS_PROD)" = "1" ]; then \
	  echo "❌ forbidden in prod (ENV=prod/ENV_FILE=.env.prod)"; \
	  exit 2; \
	fi

guard.prod.readonly:
	@if [ "$${PROD_READONLY_VERIFY:-}" != "1" ]; then \
	  echo "❌ prod readonly guard: set PROD_READONLY_VERIFY=1 to run this read-only production verifier"; \
	  exit 2; \
	fi

guard.prod.danger:
	@if [ "$(IS_PROD)" = "1" ] && [ "$${PROD_DANGER:-}" != "1" ]; then \
	  echo "❌ prod danger guard: set PROD_DANGER=1 to proceed"; \
	  exit 2; \
	fi

# The historical "dev" stack now carries persistent candidate user data.
# Destructive database/demo helpers must use a separate project or database.
DAILY_CANDIDATE_TARGET_DB ?= $(or $(DB_NAME),$(DB),$(BD))
guard.daily_candidate.preserve:
	@if { [ "$(COMPOSE_PROJECT_NAME)" = "sc-backend-odoo-dev" ] && [ "$(DAILY_CANDIDATE_TARGET_DB)" = "sc_demo" ]; } || { [ "$(COMPOSE_PROJECT_NAME)" = "sc-local-sample" ] && [ "$(DAILY_CANDIDATE_TARGET_DB)" = "sc_dev_sample" ]; }; then \
	  echo "❌ daily candidate data is persistent: destructive reset/demo operation refused"; \
	  echo "   Use an isolated personal/acceptance compose project and database."; \
	  exit 2; \
	fi

# ------------------ Codex Guards ------------------
.PHONY: guard.codex.fast.noheavy guard.codex.fast.upgrade

guard.codex.fast.noheavy:
	@if [ "$(CODEX_MODE)" = "fast" ]; then \
	  echo "❌ [codex] mode=fast: heavy targets are forbidden (demo.reset/gate.full/dev.rebuild/gate.demo/gate.baseline)"; \
	  exit 2; \
	fi

guard.codex.fast.upgrade:
	@if [ "$(CODEX_MODE)" = "fast" ] && [ "$(CODEX_NEED_UPGRADE)" != "1" ]; then \
	  echo "❌ [codex] mode=fast: module upgrade is blocked by default."; \
	  echo "   Set CODEX_NEED_UPGRADE=1 and CODEX_MODULES=... only when changes touch views/security/data/schema."; \
	  exit 2; \
	fi

.PHONY: verify.backend.authority_closure.unit
verify.backend.authority_closure.unit: guard.prod.forbid
	@python3 -m py_compile scripts/verify/backend_authority_closure_guard.py scripts/verify/test_backend_authority_closure_guard.py
	@python3 -m unittest scripts.verify.test_backend_authority_closure_guard
	@python3 scripts/verify/backend_authority_closure_guard.py

.PHONY: verify.permission_check.availability.unit
verify.permission_check.availability.unit: guard.prod.forbid
	@python3 -m py_compile addons/smart_core/handlers/permission_check.py addons/smart_core/tests/test_permission_check_debug_boundary.py
	@python3 addons/smart_core/tests/test_permission_check_debug_boundary.py

.PHONY: verify.payment.authorization_boundary.orm
verify.payment.authorization_boundary.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=payment_domain_permission_isolation

.PHONY: verify.native_action.view_set.orm
verify.native_action.view_set.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_core TEST_TAGS=native_action_view_set

.PHONY: verify.native_action.search_view.orm
verify.native_action.search_view.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_core TEST_TAGS=native_action_search_view

.PHONY: verify.native_action.contract.orm
verify.native_action.contract.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_core TEST_TAGS=native_action_contract

.PHONY: verify.native_occurrence.contract.orm
verify.native_occurrence.contract.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_core TEST_TAGS=native_occurrence_contract

.PHONY: verify.capability.identity_boundary.unit
verify.capability.identity_boundary.unit: guard.prod.forbid
	@python3 -m py_compile scripts/verify/test_capability_identity_boundary.py \
	  addons/smart_core/delivery/product_center_policy.py \
	  addons/smart_core/delivery/product_policy_normalization.py \
	  addons/smart_core/delivery/capability_service.py \
	  addons/smart_core/delivery/product_policy_catalog_sync_service.py \
	  addons/smart_construction_core/core_extension_capability_rows.py \
	  addons/smart_construction_core/models/support/product_policy_sync.py \
	  addons/smart_construction_core/services/product_capability_admission.py \
	  addons/smart_construction_core/services/capability_registry.py \
	  addons/smart_construction_core/services/product_menu_source.py
	@python3 -m unittest scripts.verify.test_capability_identity_boundary

.PHONY: verify.product_center.policy.unit
verify.product_center.policy.unit: guard.prod.forbid
	@python3 -m py_compile \
	  addons/smart_core/delivery/product_center_policy.py \
	  addons/smart_core/delivery/product_policy_normalization.py \
	  addons/smart_construction_core/services/product_center_policy.py \
	  addons/smart_construction_core/services/product_menu_source.py \
	  scripts/verify/test_product_center_policy.py
	@python3 -m unittest \
	  scripts.verify.test_product_center_policy \
	  scripts.verify.test_capability_identity_boundary

.PHONY: verify.product_center.policy.orm
verify.product_center.policy.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_core \
	  TEST_TAGS=/smart_construction_core:TestProductPolicyFactAuthority.test_center_draft_publish_and_rollback_share_one_policy_authority,/smart_construction_core:TestProductPolicyFactAuthority.test_published_center_fields_override_live_scenario_names_and_order,/smart_construction_core:TestLockedMenuPolicyInitialization.test_center_identity_migration_maps_legacy_names_and_is_idempotent

.PHONY: verify.capability.identity_boundary.orm
verify.capability.identity_boundary.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:TestCapabilityRegistryService,/smart_construction_core:TestProductPolicyFactAuthority,/smart_construction_core:TestLockedMenuPolicyInitialization.test_policy_migration_adds_my_work_without_overwriting_existing_rows,/smart_construction_core:TestLockedMenuPolicyInitialization.test_policy_reconciliation_without_active_snapshot_has_one_target_row

.PHONY: verify.scene.publication_authority.orm
verify.scene.publication_authority.orm: guard.prod.forbid verify.admin_close_01.backend.unit verify.admin_close_01.runtime.orm verify.admin_close_01.scene.module_baseline
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=scene_publish_usage_backend

.PHONY: verify.smart_construction_core.migration_compatibility.orm
verify.smart_construction_core.migration_compatibility.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:TestScenarioDirectInitialization

.PHONY: verify.page.finalize.authority.orm
verify.page.finalize.authority.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:TestCoreExtensionV2Finalize.test_partner_field_hiding_is_a_published_page_declaration

.PHONY: verify.page.project_finalize.authority.orm
verify.page.project_finalize.authority.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:TestCoreExtensionV2Finalize.test_project_form_finalize_does_not_redefine_page_structure

.PHONY: verify.approval.contract_closure.orm
verify.approval.contract_closure.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=approval_contract_closure

.PHONY: verify.tender_award_fact.orm
verify.tender_award_fact.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=tender_award_fact

.PHONY: verify.p0_contract_producer.p0c.orm
verify.p0_contract_producer.p0c.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=p0_contract_producer_p0c

.PHONY: verify.p0_c_fix01.action_id.orm
verify.p0_c_fix01.action_id.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=p0_contract_producer_p0c

.PHONY: verify.smart_core.intent_smoke.orm
verify.smart_core.intent_smoke.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_core \
	  $(MAKE) --no-print-directory local.test.test MODULE=smart_core TEST_TAGS='/smart_core:TestIntentSmoke'

check.compose.project:
	@if [ -z "$${COMPOSE_PROJECT_NAME:-}" ]; then \
	  echo "[FATAL] COMPOSE_PROJECT_NAME is required. Set it or create .env"; \
	  exit 2; \
	fi
	@set -e; \
	for c in sc-db sc-redis sc-odoo sc-nginx; do \
	  if docker inspect $$c >/dev/null 2>&1; then \
	    p="$$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' $$c 2>/dev/null || true)"; \
	    if [ -n "$$p" ] && [ "$$p" != "$(COMPOSE_PROJECT_NAME)" ]; then \
	      echo "❌ compose project mismatch: container $$c belongs to '$$p', Makefile wants '$(COMPOSE_PROJECT_NAME)'"; \
	      echo "   Fix: set COMPOSE_PROJECT_NAME=$$p (recommended) or remove conflicting containers."; \
	      exit 2; \
	    fi; \
	  fi; \
	done

check-compose-project: check.compose.project

check-compose-env:
	@mkdir -p artifacts
	@bash scripts/common/check_env.sh

env.print.db:
	@echo "$(DB_NAME)"

env.print.compose_files:
	@echo "$(strip $(COMPOSE_FILES))"

env.matrix.check:
	@set -e; \
	for env_name in dev test prod; do \
	  env_file=".env.$$env_name"; \
	  if [ ! -f "$$env_file" ]; then \
	    echo "❌ [env.matrix.check] missing $$env_file"; \
	    exit 2; \
	  fi; \
	  echo "[env.matrix.check] check $$env_file"; \
	  $(MAKE) --no-print-directory check-compose-env ENV="$$env_name" ENV_FILE="$$env_file"; \
	done; \
	explicit_db_out="$$(ENV=dev ENV_FILE=.env.dev $(MAKE) --no-print-directory -s DB_NAME=sc_matrix_probe env.print.db)"; \
	if [ "$$explicit_db_out" != "sc_matrix_probe" ]; then \
	  echo "❌ [env.matrix.check] DB_NAME precedence broken: expected sc_matrix_probe got '$$explicit_db_out'"; \
	  exit 2; \
	fi; \
	alias_db_out="$$(ENV=dev ENV_FILE=.env.dev $(MAKE) --no-print-directory -s DB=sc_matrix_alias env.print.db)"; \
	if [ "$$alias_db_out" != "sc_matrix_alias" ]; then \
	  echo "❌ [env.matrix.check] DB alias broken: expected sc_matrix_alias got '$$alias_db_out'"; \
	  exit 2; \
	fi; \
	legacy_db_out="$$(ENV=dev ENV_FILE=.env.dev $(MAKE) --no-print-directory -s BD=sc_matrix_legacy env.print.db)"; \
	if [ "$$legacy_db_out" != "sc_matrix_legacy" ]; then \
	  echo "❌ [env.matrix.check] BD alias broken: expected sc_matrix_legacy got '$$legacy_db_out'"; \
	  exit 2; \
	fi; \
	python3 scripts/verify/environment_topology_guard.py; \
	echo "✅ [env.matrix.check] PASS"

verify.environment.topology.guard:
	@python3 -m py_compile scripts/verify/environment_topology_guard.py scripts/verify/daily_dev_customer_addons_runtime_guard.py scripts/ops/daily_candidate_bundle_sync.py scripts/ops/test_daily_candidate_bundle_sync.py scripts/verify/nginx_proxy_db_authority_guard.py scripts/verify/test_nginx_proxy_db_authority_guard.py
	@python3 -m unittest scripts.verify.test_daily_dev_customer_addons_runtime_guard
	@python3 scripts/ops/test_daily_candidate_bundle_sync.py
	@python3 scripts/verify/environment_topology_guard.py
	@python3 scripts/verify/test_nginx_proxy_db_authority_guard.py
	@python3 scripts/verify/nginx_proxy_db_authority_guard.py

verify.frontend.acceptance.environment.guard:
	@node scripts/verify/frontend_acceptance_environment_test.mjs
	@node scripts/verify/frontend_form_editability_discovery_test.mjs
	@python3 -m unittest scripts.verify.test_dev_acceptance_release_identity
	@python3 scripts/verify/frontend_acceptance_environment_source_guard.py

DAILY_CUSTOMER_MODULES ?=

verify.daily_dev.customer_addons.runtime:
	@python3 -m py_compile scripts/verify/daily_dev_customer_addons_runtime_guard.py
	@$(if $(DAILY_CUSTOMER_MODULES),DAILY_CUSTOMER_MODULES="$(DAILY_CUSTOMER_MODULES)" ,) $(RUN_ENV) python3 scripts/verify/daily_dev_customer_addons_runtime_guard.py

verify.daily_dev.runtime_repo.clean:
	@DAILY_DEV_DEPLOYMENT_MODE="$(or $(DAILY_DEV_DEPLOYMENT_MODE),main)" \
	 DAILY_DEV_RUNTIME_BRANCH="$(or $(DAILY_DEV_RUNTIME_BRANCH),main)" \
	 DAILY_DEV_CANDIDATE_SOURCE_BRANCH="$(DAILY_DEV_CANDIDATE_SOURCE_BRANCH)" \
	 DAILY_DEV_CANDIDATE_EXPECTED_SHA="$(DAILY_DEV_CANDIDATE_EXPECTED_SHA)" \
	 bash scripts/ops/daily_dev_runtime_repo_guard.sh
	@$(MAKE) --no-print-directory verify.daily_dev.customer_addons.runtime

# Role-scoped acceptance count mechanism: the accepted navigation count is only
# determinate once a concrete role is locked, so this check owns the resolver and
# its own entry point instead of riding on the broad daily env guard (narrow
# binding keeps input-based reuse narrow).
.PHONY: verify.acceptance_action_count.unit
verify.acceptance_action_count.unit: guard.prod.forbid
	@python3 -m py_compile scripts/verify/acceptance_action_count.py scripts/verify/test_acceptance_action_count.py
	@python3 scripts/verify/test_acceptance_action_count.py

# The product view structure contract guard fails closed before it inspects the
# tracked baseline, and the guard and the runtime exporter share
# scripts/contract/product_view_structure_common.py. Its unit test is therefore
# the owning-layer entry for the declared scene entry shape (route A: a scene
# entry carries a target_scene_key, not a res_model). This binds that test to a
# registered target instead of riding on the governed runtime export lane.
.PHONY: verify.product_view_structure.contract.unit
verify.product_view_structure.contract.unit: guard.prod.forbid
	@PYTHONPATH="$(ROOT_DIR)" python3 -m unittest scripts.verify.test_product_view_structure_contract

verify.daily_dev.acceptance.env.guard:
	@node scripts/verify/frontend_acceptance_environment_test.mjs
	@node scripts/verify/frontend_form_editability_discovery_test.mjs
	@python3 -m py_compile scripts/verify/daily_dev_acceptance_env_guard.py scripts/verify/acceptance_action_count.py
	@python3 scripts/verify/test_acceptance_action_count.py
	@SC_ACCEPTANCE_PROFILE=daily SC_ACCEPTANCE_EXPECTED_SHA="$$(git rev-parse HEAD)" ENV="$(ENV)" ENV_FILE="$(ENV_FILE)" DB_NAME="$(DB_NAME)" ACCEPTANCE_BASE_URL="$(ACCEPTANCE_BASE_URL)" ACCEPTANCE_LOGIN="$(ACCEPTANCE_LOGIN)" ACCEPTANCE_PASSWORD="$(ACCEPTANCE_PASSWORD)" ACCEPTANCE_NAV_MIN_ACTIONS="$(ACCEPTANCE_NAV_MIN_ACTIONS)" ACCEPTANCE_NAV_MAX_ACTIONS="$(ACCEPTANCE_NAV_MAX_ACTIONS)" ACCEPTANCE_NAV_FORBIDDEN_LABELS="$(ACCEPTANCE_NAV_FORBIDDEN_LABELS)" ACCEPTANCE_NAV_REQUIRED_PATHS="$(ACCEPTANCE_NAV_REQUIRED_PATHS)" ACCEPTANCE_NAV_REQUIRED_ACTIONS="$(ACCEPTANCE_NAV_REQUIRED_ACTIONS)" ACCEPTANCE_NAV_PRINCIPAL_ROLE="$(ACCEPTANCE_NAV_PRINCIPAL_ROLE)" ACCEPTANCE_PROBE_OUTPUT="$(ACCEPTANCE_PROBE_OUTPUT)" FRONTEND_DIST_DIR="$(FRONTEND_DIST_DIR)" VITE_API_BASE_URL="$(VITE_API_BASE_URL)" VITE_API_PROXY_TARGET="$(VITE_API_PROXY_TARGET)" VITE_ODOO_DB="$(VITE_ODOO_DB)" VITE_ODOO_DB_LOCKED="$(VITE_ODOO_DB_LOCKED)" VITE_APP_ENV="$(VITE_APP_ENV)" VITE_BUILD_MODE="$(VITE_BUILD_MODE)" VITE_BUILD_OUT_DIR="$(VITE_BUILD_OUT_DIR)" VITE_DELIVERY_MODE="$(VITE_DELIVERY_MODE)" VITE_FEATURE_FLAGS="$(VITE_FEATURE_FLAGS)" VITE_LITE_CONTRACT_PILOT="$(VITE_LITE_CONTRACT_PILOT)" VITE_LITE_CONTRACT_ROLLOUT="$(VITE_LITE_CONTRACT_ROLLOUT)" VITE_PLATFORM_ADMIN_DB="$(VITE_PLATFORM_ADMIN_DB)" VITE_TENANT="$(VITE_TENANT)" python3 scripts/verify/daily_dev_acceptance_env_guard.py

# Daily runtime drift guard for the published product navigation.
#
# The locked menu contract (repo baseline) owns three runtime artifacts that can
# drift independently: the product policy, the active edition-release snapshot
# (the gate that actually decides whether an entry may be opened), and the gated
# navigation served to the principal. Reuse the production release-gate guard and
# declare the daily lane's published product scope explicitly. The declaration is
# fail-closed (an unknown product key aborts the run) and defaults to the full
# published scope, so a lane can never silently narrow its way past drift.
DAILY_PRODUCT_MENU_PRODUCT_KEYS ?= $(PRODUCT_MENU_CATALOG_PRODUCT_KEYS)
DAILY_PRODUCT_MENU_FULL_PRODUCT_LOGIN ?= $(or $(PRODUCT_MENU_CATALOG_FULL_PRODUCT_LOGIN),$(ACCEPTANCE_LOGIN))
DAILY_DEV_PRODUCT_MENU_DUTY ?= $(DAILY_PRODUCT_NAVIGATION_DUTY)

verify.product_menu_release_gate.contract.unit:
	@python3 -m py_compile scripts/verify/production_menu_release_gate_guard.py scripts/verify/test_product_menu_release_gate_contract.py
	@python3 scripts/verify/test_product_menu_release_gate_contract.py

.PHONY: verify.daily.published_face.target.unit
verify.daily.published_face.target.unit: guard.prod.forbid
	@python3 -m py_compile \
		addons/smart_core/delivery/edition_release_snapshot_service.py \
		addons/smart_core/tests/test_release_preflight_target_validation.py
	@python3 addons/smart_core/tests/test_release_preflight_target_validation.py

verify.daily_dev.product_menu_release_gate.guard: guard.prod.forbid verify.product_menu_release_gate.contract.unit verify.daily.published_face.target.unit
	@test -n "$(DAILY_DEV_PRODUCT_MENU_DUTY)" || { echo "[DENY] DAILY_DEV_PRODUCT_MENU_DUTY must name the bound daily duty" >&2; exit 2; }
	@test -n "$(DAILY_PRODUCT_MENU_PRODUCT_KEYS)" || { echo "[DENY] DAILY_PRODUCT_MENU_PRODUCT_KEYS must use the bound duty's declared product scope" >&2; exit 2; }
	@test -n "$(DAILY_PRODUCT_MENU_FULL_PRODUCT_LOGIN)" || { echo "[DENY] DAILY_PRODUCT_MENU_FULL_PRODUCT_LOGIN must name the daily full-product principal (set PRODUCT_MENU_CATALOG_FULL_PRODUCT_LOGIN or ACCEPTANCE_LOGIN)" >&2; exit 2; }
	@python3 -m py_compile scripts/ops/daily_runtime_duty_odoo_shell.py scripts/ops/test_daily_runtime_duty_odoo_shell.py
	@python3 -m unittest scripts.ops.test_daily_runtime_duty_odoo_shell
	@python3 scripts/ops/daily_runtime_duty_odoo_shell.py \
		--duty "$(DAILY_DEV_PRODUCT_MENU_DUTY)" \
		--database "$(DB_NAME)" \
		--env SC_ENVIRONMENT=dev \
		--env PRODUCT_MENU_CATALOG_FULL_PRODUCT_LOGIN="$(DAILY_PRODUCT_MENU_FULL_PRODUCT_LOGIN)" \
		--env PRODUCT_MENU_CATALOG_PRODUCT_KEYS="$(DAILY_PRODUCT_MENU_PRODUCT_KEYS)" \
		< scripts/verify/production_menu_release_gate_guard.py

gate.compose.config: check-compose-env
	@echo "[gate.compose.config] checking container_name..."
	@$(COMPOSE_BASE) config | grep -nE '^\\s*container_name:' && \
	  (echo "❌ container_name is forbidden (causes cross-project collisions)"; exit 2) || \
	  echo "✅ ok"

check-external-addons:
	@if [ ! -d "$(ADDONS_EXTERNAL_HOST)" ]; then \
		echo "❌ external addons missing: $(ADDONS_EXTERNAL_HOST)"; \
		echo "   Fix: git submodule update --init --recursive"; \
		exit 2; \
	fi
	@if [ -z "$$(find "$(ADDONS_EXTERNAL_HOST)" -maxdepth 2 -name '__manifest__.py' 2>/dev/null | head -n 1)" ]; then \
		echo "❌ external addons exists but contains no addons: $(ADDONS_EXTERNAL_HOST)"; \
		exit 2; \
	fi

check-odoo-conf:
	@test "$(ODOO_CONF)" = "/var/lib/odoo/odoo.conf" || \
	  (echo "❌ ODOO_CONF must be /var/lib/odoo/odoo.conf" && exit 1)

# ===== R7: guard registry lifecycle (registry / retirement) =====
.PHONY: verify.guard.registry guard.registry.export guard.registry.seed guard.retire
verify.guard.registry: guard.prod.forbid verify.guard.registry.unit
	@python3 scripts/verify/guard_registry_audit.py

.PHONY: verify.guard.registry.unit
verify.guard.registry.unit: guard.prod.forbid
	@python3 -m unittest scripts/verify/test_guard_registry_audit.py

guard.registry.export: guard.prod.forbid
	@python3 scripts/verify/guard_registry_audit.py --export

guard.registry.seed: guard.prod.forbid
	@python3 scripts/verify/guard_registry_audit.py --seed
	@$(MAKE) --no-print-directory verify.guard.registry

guard.retire: guard.prod.forbid
	@test -n "$(SCRIPT)" || { echo "usage: make guard.retire SCRIPT=<filename> REASON='...'"; exit 2; }
	@python3 scripts/verify/guard_registry_audit.py --retire "$(SCRIPT)" --reason "$(REASON)"

# ===== Verification-system lane coverage audit (P4, read-only instrument) =====
# Measures which guards each execution lane really enforces, and where the local
# exact-head lane and the remote required gates diverge. This is the instrument
# behind the 2026-10-11 systemic audit and the freeze that follows it.
#
# Read-only measurement stays a spectator entry: it must never be a member of
# the surface it reports on. `verify.verification.lane_coverage` is the
# enforcement aggregate (debt ratchet + focused self-test) and IS wired into
# verify.contract.architecture.suite, which both ci.local.quick.run and
# ci.professional.backend.shard-verify consume. A newly-dead make target or
# guard script, an unregistered or stale disposition, or any metric that grew
# past the frozen baseline therefore fails a required gate until someone wires,
# retires, or registers it.
.PHONY: audit.verification.lane_coverage audit.verification.lane_coverage.check audit.verification.lane_coverage.test verify.verification.lane_coverage
audit.verification.lane_coverage: guard.prod.forbid
	@python3 scripts/audit/verification_lane_coverage.py --summary

audit.verification.lane_coverage.check: guard.prod.forbid
	@python3 scripts/audit/verification_lane_coverage.py --check

audit.verification.lane_coverage.test: guard.prod.forbid
	@python3 -m unittest scripts.audit.test_verification_lane_coverage

verify.verification.lane_coverage: guard.prod.forbid audit.verification.lane_coverage.check audit.verification.lane_coverage.test

# ===== R9: declared test coverage registry (Odoo tag / scripts/ci unit script) =====
# Binds every declared @tagged group and every scripts/ci/test_*.py unit script
# to a governed selection entry, or records an owned disposition. The 2026-10-09
# nightly proved an un-gated declared group can be "verified" once by hand and
# then never re-run; this registry makes that debt machine-checkable.
.PHONY: verify.test.coverage.registry test.coverage.registry.export test.coverage.registry.seed
verify.test.coverage.registry: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_test_coverage_registry_audit
	@python3 scripts/verify/test_coverage_registry_audit.py

test.coverage.registry.export: guard.prod.forbid
	@python3 scripts/verify/test_coverage_registry_audit.py --export

test.coverage.registry.seed: guard.prod.forbid
	@python3 scripts/verify/test_coverage_registry_audit.py --seed
	@$(MAKE) --no-print-directory verify.test.coverage.registry

.PHONY: verify.test.determinism
verify.test.determinism: guard.prod.forbid
	@python3 scripts/verify/determinism_probe.py --runs 3 -- python3 scripts/ci/generate_test_inventory.py --check
	@python3 scripts/verify/determinism_probe.py --runs 3 -- python3 -m unittest scripts.verify.test_determinism_probe scripts.verify.test_guard_registry_audit

.PHONY: verify.scene.declaration.ownership.unit
verify.scene.declaration.ownership.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_scene_declaration_ownership_guard
	@python3 scripts/verify/scene_declaration_ownership_guard.py

.PHONY: verify.test.isolation
verify.test.isolation: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_isolation_probe
	@python3 -m scripts.verify.isolation_probe scripts.verify.test_determinism_probe scripts.verify.test_guard_registry_audit scripts.verify.test_test_coverage_registry_audit

# ------- G1 acceptance baseline (custom-frontend-integration) -------
.PHONY: verify.g1.acceptance.baseline
verify.g1.acceptance.baseline: guard.prod.forbid
	@python3 scripts/verify/g1_acceptance_baseline_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_g1_acceptance_baseline_guard.py

# ------- Acceptance evolution binding (code change -> acceptance impact) -------
.PHONY: ci.delivery.plan ci.delivery.plan.merge verify.validation.delivery.unit
ci.delivery.plan: guard.prod.forbid
	@python3 scripts/ops/validation_delivery_plan.py
ci.delivery.plan.merge: guard.prod.forbid
	@python3 scripts/ops/validation_delivery_plan.py --stage merge

verify.validation.delivery.unit: guard.prod.forbid
	@PYTHONPATH=scripts/verify python3 -m unittest scripts.verify.test_validation_delivery_plan scripts.verify.test_agent_run_context scripts.verify.test_local_development_lifecycle.FloorplanEvidenceRecordingTest scripts.verify.test_branch_governance_consistency_guard.ControlledMergeExpectedHeadTests

# Every changed path must be classified by config/acceptance/evolution_binding.v1.json.
# Runtime-facing changes also require exact-head acceptance evidence before a
# governed merge; that half is enforced by acceptance.evolution.verify.
ACCEPTANCE_EVOLUTION_PLAN ?= .runtime/acceptance-evolution/plan.json
ACCEPTANCE_EVOLUTION_EVIDENCE ?= .runtime/acceptance-evolution/evidence.v1.json
ACCEPTANCE_EVOLUTION_SUITES ?=
ACCEPTANCE_EVOLUTION_CARRY_FORWARD ?=

.PHONY: verify.acceptance.evolution.binding acceptance.evolution.plan acceptance.evolution.record acceptance.evolution.verify
verify.acceptance.evolution.binding: guard.prod.forbid acceptance.evolution.plan verify.acceptance.evolution.binding.unit

.PHONY: verify.acceptance.evolution.binding.unit
verify.acceptance.evolution.binding.unit: guard.prod.forbid
	@python3 -m py_compile scripts/verify/acceptance_evolution_binding_guard.py scripts/verify/test_acceptance_evolution_binding_guard.py scripts/verify/test_acceptance_evolution_integration.py scripts/ops/acceptance_evolution_record.py scripts/ops/acceptance_evolution_integration.py
	@python3 -m unittest scripts.verify.test_acceptance_evolution_binding_guard scripts.verify.test_acceptance_evolution_integration

acceptance.evolution.plan: guard.prod.forbid
	@python3 scripts/verify/acceptance_evolution_binding_guard.py --output "$(ACCEPTANCE_EVOLUTION_PLAN)"

ACCEPTANCE_EVOLUTION_STAGE ?= all
acceptance.evolution.record: guard.prod.forbid
	@python3 scripts/ops/acceptance_evolution_record.py --stage "$(ACCEPTANCE_EVOLUTION_STAGE)" \
		$(if $(filter 1,$(ACCEPTANCE_EVOLUTION_CARRY_FORWARD)),--carry-forward) \
		--output "$(ACCEPTANCE_EVOLUTION_EVIDENCE)" \
		$(foreach suite,$(ACCEPTANCE_EVOLUTION_SUITES),--suite '$(suite)')

acceptance.evolution.verify: guard.prod.forbid acceptance.evolution.record
	@if [ -f "$(ACCEPTANCE_EVOLUTION_EVIDENCE)" ]; then \
		python3 scripts/verify/acceptance_evolution_binding_guard.py \
			--require-evidence --manifest "$(ACCEPTANCE_EVOLUTION_EVIDENCE)" \
			--output "$(ACCEPTANCE_EVOLUTION_PLAN)"; \
	else \
		python3 scripts/verify/acceptance_evolution_binding_guard.py \
			--require-evidence --output "$(ACCEPTANCE_EVOLUTION_PLAN)"; \
	fi

# ------- G3.3-B dual-role five-viewport BOQ acceptance evidence -------
# Verifies that the v1-schema evidence package emitted by
# scripts/verify/boq_dual_role_five_viewport_browser_acceptance.mjs is structurally
# sound, reproducible, and covers the 2 × 5 × 2 = 20 cell matrix with
# cross_env_reuse_forbidden honored. The browser capture itself is performed
# by the harness (requires dev nginx + Odoo + 1k/10k fixtures) — the guard
# is a no-op until `artifacts/boq-dual-role-five-viewport/evidence.json`
# exists from a real capture run.
.PHONY: verify.boq.dual_role.five_viewport.evidence
verify.boq.dual_role.five_viewport.evidence: guard.prod.forbid
	@python3 scripts/verify/boq_dual_role_five_viewport_evidence_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_boq_dual_role_five_viewport_evidence_guard.py

.PHONY: verify.test.baseline verify.test.baseline.unit verify.test.baseline.ready
verify.test.baseline.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_test_baseline_contract

verify.test.baseline: verify.test.baseline.unit
	@python3 -m scripts.verify.test_baseline_contract

verify.test.baseline.ready: guard.prod.forbid
	@python3 -m scripts.verify.test_baseline_contract --verify

# Offline capability/observation tools: execute tests, never their runtime CLIs.
.PHONY: verify.capability.module_tooling.unit verify.construction.diary.list_contract.unit
verify.capability.module_tooling.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_capability_asset_evidence_verification \
	  scripts.verify.test_capability_asset_gap_classification \
	  scripts.verify.test_capability_asset_reconciliation \
	  scripts.verify.test_capability_composite_and_decision \
	  scripts.verify.test_capability_contract_mapper \
	  scripts.verify.test_capability_impact_propagation \
	  scripts.verify.test_capability_provider_reconciliation \
	  scripts.verify.test_capability_unresolved_execution_chain \
	  scripts.verify.test_module_capability_index \
	  scripts.verify.test_module_change_impact_report \
	  scripts.verify.test_module_change_observation \
	  scripts.verify.test_module_snapshot_diff \
	  scripts.verify.test_module_upgrade_observation

verify.construction.diary.list_contract.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_construction_diary_list_contract

.PHONY: verify.odoo_native_capability_explorer.unit
verify.odoo_native_capability_explorer.unit: guard.prod.forbid
	@python3 -m py_compile \
	  scripts/verify/odoo_native_capability_explorer_probe.py \
	  scripts/verify/test_odoo_native_capability_explorer_probe.py
	@python3 -m unittest scripts.verify.test_odoo_native_capability_explorer_probe

.PHONY: verify.native_scene.inventory.unit
verify.native_scene.inventory.unit: guard.prod.forbid
	@python3 -m py_compile scripts/audit/native_scene_inventory.py scripts/audit/test_native_scene_inventory.py
	@python3 -m unittest scripts.audit.test_native_scene_inventory
	@python3 scripts/audit/native_scene_inventory.py --check

.PHONY: verify.native_action.view_set.unit
verify.native_action.view_set.unit: guard.prod.forbid
	@python3 -m py_compile \
	  addons/smart_core/core/native_action_view_set.py \
	  addons/smart_core/handlers/ui_contract_preview.py \
	  scripts/verify/test_native_action_view_set.py
	@python3 -m unittest scripts.verify.test_native_action_view_set

.PHONY: verify.native_action.search_view.unit
verify.native_action.search_view.unit: guard.prod.forbid
	@python3 -m py_compile \
	  addons/smart_core/core/native_action_search_view.py \
	  addons/smart_core/app_config_engine/models/app_search_config.py \
	  addons/smart_core/app_config_engine/models/app_view_config.py \
	  scripts/verify/test_native_action_search_view.py
	@python3 -m unittest scripts.verify.test_native_action_search_view

.PHONY: verify.native_action.contract.unit
verify.native_action.contract.unit: guard.prod.forbid
	@python3 -m py_compile \
	  addons/smart_core/core/native_action_contract.py \
	  addons/smart_core/core/unified_page_contract_v2_assembler.py \
	  scripts/verify/test_native_action_contract.py
	@python3 -m unittest scripts.verify.test_native_action_contract

.PHONY: verify.native_action.family.orm
verify.native_action.family.orm: guard.prod.forbid verify.native_action.view_set.unit verify.native_action.search_view.unit verify.native_action.contract.unit
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_core TEST_TAGS=native_action_view_set,native_action_search_view,native_action_contract

.PHONY: verify.native_occurrence.contract.unit
verify.native_occurrence.contract.unit: guard.prod.forbid
	@python3 -m py_compile \
	  addons/smart_core/core/native_view_occurrence.py \
	  addons/smart_core/core/unified_page_contract_v2_assembler.py \
	  scripts/verify/test_native_occurrence_contract.py
	@python3 -m unittest scripts.verify.test_native_occurrence_contract

.PHONY: verify.native_widget.provenance.unit
verify.native_widget.provenance.unit: guard.prod.forbid
	@python3 -m py_compile \
	  addons/smart_core/core/native_widget_profile.py \
	  addons/smart_core/core/contract_runtime/semantic_resolver.py \
	  addons/smart_core/core/unified_page_contract_v2_assembler.py \
	  addons/smart_core/app_config_engine/services/view_Parser/base.py \
	  "addons/smart_core/app_config_engine/services/view_Parser/parsers Tree Form.py" \
	  scripts/verify/test_native_widget_provenance.py
	@python3 -m unittest scripts.verify.test_native_widget_provenance

.PHONY: verify.platform.capability_explorer.unit
verify.platform.capability_explorer.unit: guard.prod.forbid
	@python3 -m py_compile \
	  addons/smart_core/delivery/platform_catalog_action_contract.py \
	  addons/smart_core/delivery/platform_capability_explorer.py \
	  addons/smart_core/delivery/platform_capability_scenarios.py \
	  addons/smart_core/delivery/runtime_capability_catalog.py \
	  addons/smart_core/handlers/platform_capability_explorer.py \
	  addons/smart_core/tests/test_platform_capability_explorer.py \
	  addons/smart_core/tests/test_platform_capability_scenarios.py \
	  addons/smart_core/tests/test_runtime_capability_catalog.py \
	  addons/smart_construction_core/services/platform_capability_explorer_contributions.py \
	  addons/smart_construction_core/services/product_menu_source.py \
	  addons/smart_construction_core/tests/test_platform_capability_explorer_contributions.py \
	  scripts/verify/platform_capability_explorer_runtime_probe.py \
	  scripts/verify/test_platform_capability_explorer_runtime_probe.py
	@python3 addons/smart_core/tests/test_platform_capability_explorer.py
	@python3 addons/smart_core/tests/test_platform_capability_scenarios.py
	@python3 addons/smart_core/tests/test_runtime_capability_catalog.py
	@python3 addons/smart_construction_core/tests/test_platform_capability_explorer_contributions.py
	@python3 -m unittest scripts.verify.test_platform_capability_explorer_runtime_probe

.PHONY: verify.admin_close_01.backend.unit
verify.admin_close_01.backend.unit: guard.prod.forbid verify.platform.capability_explorer.unit
	@python3 -m py_compile \
	  addons/smart_core/delivery/platform_management_action_contract.py \
	  addons/smart_core/delivery/release_operator_contract_registry.py \
	  addons/smart_core/delivery/release_operator_read_model_service.py \
	  addons/smart_core/delivery/release_operator_surface_service.py \
	  addons/smart_core/tests/test_release_operator_surface_copy_backend.py \
	  addons/smart_construction_scene/handlers/scenario_activation.py \
	  addons/smart_construction_scene/tests/test_tenant_scene_activation.py
	@python3 addons/smart_construction_core/tests/test_enterprise_setup_native_contracts.py
	@python3 addons/smart_core/tests/test_release_operator_surface_copy_backend.py
	@python3 addons/smart_construction_scene/tests/test_tenant_scene_activation.py

.PHONY: verify.p0.user_navigation_preview.unit verify.p0.user_navigation_preview.orm
verify.p0.user_navigation_preview.unit: guard.prod.forbid
	@python3 -m py_compile \
	  addons/smart_core/delivery/release_runtime_user_probe_service.py \
	  addons/smart_core/delivery/platform_management_action_contract.py \
	  addons/smart_core/delivery/release_operator_read_model_service.py \
	  addons/smart_core/handlers/release_operator.py \
	  addons/smart_core/tests/test_release_operator_surface_copy_backend.py \
	  addons/smart_core/tests/test_release_runtime_user_preview.py
	@python3 addons/smart_core/tests/test_release_operator_surface_copy_backend.py

verify.p0.user_navigation_preview.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_core TEST_TAGS=/smart_core:TestReleaseRuntimeUserPreview

.PHONY: verify.admin_close_01.runtime.orm
verify.admin_close_01.runtime.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_scene TEST_TAGS=/smart_construction_scene:TestAdminClose01PlatformToEnterprise

.PHONY: verify.admin_close_01.scene.module_baseline
verify.admin_close_01.scene.module_baseline: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_scene TEST_TAGS=/smart_construction_scene

# Native workspace fact migration (PR #800): preserve source -> projections,
# not the retired critical-route override map.
.PHONY: verify.construction.policy_maps.unit
verify.construction.policy_maps.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_construction_core_extension_policy_maps_split_guard
	@python3 scripts/verify/construction_core_extension_policy_maps_split_guard.py
	@python3 scripts/verify/construction_core_extension_policy_accessors_split_guard.py

.PHONY: verify.identity.architecture.audit.unit
verify.identity.architecture.audit.unit: guard.prod.forbid
	@python3 -m py_compile scripts/verify/identity_architecture_audit_guard.py scripts/verify/test_identity_architecture_audit_guard.py
	@python3 -m unittest scripts.verify.test_identity_architecture_audit_guard
	@python3 scripts/verify/identity_architecture_audit_guard.py

.PHONY: verify.ui_contract_v2.responsibility.guard
verify.ui_contract_v2.responsibility.guard: guard.prod.forbid
	@python3 scripts/verify/ui_contract_v2_responsibility_map_guard.py

.PHONY: verify.audit.p1_core_scene_ownership
verify.audit.p1_core_scene_ownership: guard.prod.forbid
	@python3 -m py_compile scripts/audit/p1_core_scene_ownership_audit.py
	@rm -rf /tmp/p1-core-scene-ownership-audit-check
	@python3 scripts/audit/p1_core_scene_ownership_audit.py \
	  --write --output /tmp/p1-core-scene-ownership-audit-check \
	  > /tmp/p1-core-scene-ownership-audit-check.json
	@python3 -c "import json; p=json.load(open('/tmp/p1-core-scene-ownership-audit-check.json')); n=p['counts']; assert n['files'] and n['models'] and n['data_rows'] and n['dependencies'] and n['permission_groups'] and n['findings']; assert p['finding_counts'].get('CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY'); assert p['finding_counts'].get('CORE_DEFINES_SCENE_PRODUCT_MODEL'); assert p['finding_counts'].get('SHARED_PRODUCT_NATIVE_PERMISSION_GROUP')"
	@python3 -c "import json; p=json.load(open('/tmp/p1-core-scene-ownership-audit-check.json')); print('[p1_core_scene_ownership] PASS', json.dumps(p['counts'], sort_keys=True), json.dumps(p['finding_counts'], sort_keys=True))"
