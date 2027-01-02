# ======================================================
# ==================== Dev =============================
# ======================================================
.PHONY: local.dev.rebuild_realistic local.dev.verify_realistic
.PHONY: up down restart logs ps odoo-shell prod.restart.safe prod.restart.full deploy.prod.sim.oneclick frontend.dev frontend.stop frontend.restart frontend.logs acceptance.runtime.preflight acceptance.runtime.infrastructure.restore frontend.acceptance.up frontend.acceptance.down frontend.acceptance.health backend.acceptance.up backend.acceptance.down backend.acceptance.health backend.acceptance.logs frontend.collection.acceptance.up frontend.collection.acceptance.down backend.collection.acceptance.up backend.collection.acceptance.down verify.dev.acceptance.release release.dev.acceptance.publish release.daily_dev_acceptance.publish release.daily_product_navigation.snapshot release.daily_product_navigation.refresh release.daily_product_navigation.converge local.dev.demo_credentials.prepare local.dev.ready local.dev.up local.dev.down local.dev.restart local.dev.frontend local.dev.frontend.watch local.dev.candidate.frontend.up local.dev.candidate.frontend.down local.dev.candidate.frontend.health local.dev.candidate.frontend.visual-smoke local.dev.logs local.dev.ps local.dev.test local.dev.upgrade local.dev.verify_authority local.dev.sync_demo local.dev.demo_users.sync local.dev.reset_payment_request_fixture local.dev.demo.settlement_snapshot.repair local.dev.snapshot local.dev.contract_snapshot local.dev.project_create_contract_action_scope local.dev.project_profile_write_fixture local.dev.project_profile_write_browser local.dev.personnel_authorization_fixture local.dev.personnel_authorization_browser local.dev.tender_award_fixture local.dev.tender_award_browser verify.local.dev.tender_award.unit verify.local.dev.tender_award.journey local.dev.rebuild_demo local.dev.verify_demo local.dev.health verify.local.dev.frontend.quick.unit verify.local.dev.frontend.quick.gate verify.local.dev.payment_request.native_parity.readonly verify.local.dev.payment_request.floorplan.readonly verify.local.dev.payment_request.floorplan.submit verify.local.dev.payment_request.full_chain verify.local.dev.payment_request.settlement_component.journey verify.local.dev.payment_request.attachment_m2m.journey local.sample.require_env local.sample.ready local.sample.prepare local.sample.up local.sample.down local.sample.logs local.sample.snapshot local.sample.restore local.sample.discard local.sample.health local.clean.require_env local.clean.prepare local.clean.up local.clean.down local.clean.restart local.clean.logs local.clean.frontend local.test.prepare local.test.up local.test.down local.test.test local.env.status verify.local.development_lifecycle.unit verify.local.dev.project_create_contract_action_scope verify.local.dev.form_structure_surface_capability.orm verify.local.dev.canonical_navigation_projection.orm verify.local.dev.platform_database_governance.orm local.dev.data_space.enroll_identities verify.local.dev.data_space_identity_enrollment.orm verify.local.dev.data_space_uncached_membership.orm
up: check-compose-project check-compose-env
	@$(RUN_ENV) bash scripts/dev/up.sh
down: check-compose-project check-compose-env
	@$(RUN_ENV) bash scripts/dev/down.sh
restart: guard.prod.danger check-compose-project check-compose-env
	@$(RUN_ENV) bash scripts/dev/restart.sh
logs: check-compose-project check-compose-env
	@$(RUN_ENV) bash scripts/dev/logs.sh
ps: check-compose-project check-compose-env
	@$(RUN_ENV) bash scripts/dev/ps.sh
odoo-shell: check-compose-project check-compose-env
	@$(RUN_ENV) bash scripts/dev/shell.sh

# Local development uses three deliberately separate lifecycle units:
# - sc_dev_demo: persistent feature demo synchronized with current product code.
# - sc_dev_sample: disposable compatibility sample restored from daily development.
# - sc_clean: disposable clean-install rehearsal without demo data.
LOCAL_DEV_ENV_FILE ?= /home/lidefend/workspace/sce-backend-odoo/.env.dev
LOCAL_SAMPLE_ENV_FILE ?= /home/lidefend/workspace/sce-backend-odoo/.env.local.sample
LOCAL_CLEAN_ENV_FILE ?= /home/lidefend/workspace/sce-backend-odoo/.env.local.clean

# The registered isolated contract-lifecycle profile documented in
# docs/architecture/backend_contract_lifecycle_authority_v1.md: project
# sc-contract-lifecycle-v1, database sc_contract_lifecycle, dbfilter
# ^sc_contract_lifecycle$. It exists so the backend contract lifecycle and its
# SLO telemetry can be exercised against the source mount of the worktree that
# runs it. Its env file stays worktree-local.
LOCAL_CONTRACT_LIFECYCLE_ENV_FILE ?= $(ROOT_DIR)/.env.local.contract-lifecycle
LOCAL_CONTRACT_LIFECYCLE_MODULES ?= smart_core
# Same rationale as SC_ACCEPTANCE_FIXTURE_PASSWORD: the profile is an isolated
# synthetic database, so a fixed, intentionally simple value keeps repeated
# verification reproducible. Override explicitly when a distinct value is
# required.
LOCAL_CONTRACT_LIFECYCLE_PASSWORD ?= scdevpass
LOCAL_CONTRACT_LIFECYCLE_NGINX_PORT ?= 18090
LOCAL_CONTRACT_LIFECYCLE_ODOO_PORT ?= 8079
# Deploy-time revision injection for the supply-chain attestation: the profile
# declares which revision it serves, so the probe can bind the running
# deployment SHA instead of the placeholder "unknown". Defaults to this
# worktree's HEAD.
CONTRACT_LIFECYCLE_SOURCE_REVISION ?= $(shell git -C $(ROOT_DIR) rev-parse HEAD 2>/dev/null)
export LOCAL_CONTRACT_LIFECYCLE_PASSWORD

# The registered isolated contract-snapshot profile (documented in
# docs/architecture/backend_contract_lifecycle_authority_v1.md): project
# sc-contract-snapshot-v1, database sc_contract_snapshot, dbfilter
# ^sc_contract_snapshot$. It exists so the contract snapshot lane
# (docs/contract/cases.yml -> docs/contract/snapshots/**) can be regenerated
# against THIS worktree's source mount while reusing the registered demo
# dataset (sc-local-dev / sc_dev_demo) as its seed. Its env file stays
# worktree-local.
LOCAL_CONTRACT_SNAPSHOT_ENV_FILE ?= $(ROOT_DIR)/.env.local.contract-snapshot
LOCAL_CONTRACT_SNAPSHOT_MODULES ?= smart_core
LOCAL_CONTRACT_SNAPSHOT_PASSWORD ?= scdevpass
LOCAL_CONTRACT_SNAPSHOT_NGINX_PORT ?= 18091
LOCAL_CONTRACT_SNAPSHOT_ODOO_PORT ?= 8080
export LOCAL_CONTRACT_SNAPSHOT_PASSWORD

LOCAL_CLEAN_MODULES ?= sc_norm_engine
LOCAL_PLATFORM_ENV_FILE ?= $(dir $(LOCAL_DEV_ENV_FILE)).env.local.platform
LOCAL_PLATFORM_RELEASE_ARTIFACT ?= artifacts/local-platform-release/construction-standard.json
LOCAL_PLATFORM_ACTION ?= health
LOCAL_TEST_ENV_FILE ?= /home/lidefend/workspace/sce-backend-odoo/.env.local.test
# Reuse the template selected for this test profile, then clone a fresh sc_test
# from it. Templates are keyed by module so independent prepared profiles do
# not evict one another. Set 0 explicitly for a template-free diagnostic.
LOCAL_TEST_REUSE_DATABASE ?= 1
# Reuse a compatible template and upgrade only installed modules whose runtime
# sources changed. Set 0 for strict fresh-install preparation.
LOCAL_TEST_TEMPLATE_UPGRADE ?= 1
LOCAL_ENV_ISOLATE = env \
	-u DB_NAME -u DB -u BD -u DB_USER -u DB_PASSWORD \
	-u DB_DATA -u REDIS_DATA -u ODOO_DATA -u ODOO_DB -u ODOO_DBFILTER \
	-u ODOO_PORT -u LIST_DB -u COMPOSE_PROJECT_NAME -u PROJECT -u ODOO_CONF \
	-u VITE_ODOO_DB -u VITE_APP_ENV -u FRONTEND_DIST_DIR \
	-u SC_ENVIRONMENT -u SC_ALLOW_DEMO_DATA -u ISOLATED_DEMO_TENANT

.PHONY: verify.local.dev.layout_authority.unit
verify.local.dev.layout_authority.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_local_development_lifecycle.LayoutAuthorityReadonlyProbeTest

verify.local.development_lifecycle.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_local_development_lifecycle scripts.verify.test_local_test_runner scripts.verify.test_local_dev_product_release_prepare scripts.verify.test_local_platform_control

.PHONY: verify.local.dev.payment_settlement_journey.unit
verify.local.dev.payment_settlement_journey.unit: guard.prod.forbid
	@node --check scripts/verify/local_dev_payment_settlement_component_journey.mjs
	@python3 -m unittest scripts.verify.test_local_development_lifecycle.LocalDevelopmentLifecycleTest.test_payment_settlement_component_reset_keeps_canonical_env_authority

local.dev.demo_credentials.prepare: guard.prod.forbid
	@ROOT_DIR="$(ROOT_DIR)" TARGET_ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  bash scripts/dev/local_dev_demo_credentials_prepare.sh

local.dev.ready: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_dev_readiness.sh

local.dev.up: guard.prod.forbid local.dev.ready
	@frontend_build_sha="$${FRONTEND_BUILD_SHA256:-$$(cat "$(ROOT_DIR)/frontend/apps/web/dist-dev/.build-sha256" 2>/dev/null || true)}"; \
	  if [ -n "$$frontend_build_sha" ] && ! printf '%s' "$$frontend_build_sha" | grep -Eq '^[0-9a-f]{64}$$'; then \
	    echo "local.dev.up: invalid frontend build fingerprint" >&2; exit 2; \
	  fi; \
	  $(LOCAL_ENV_ISOLATE) FRONTEND_BUILD_SHA256="$$frontend_build_sha" $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" up

local.dev.down: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" down

local.dev.restart: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" restart

local.dev.frontend: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/frontend_static_build.sh

local.dev.frontend.watch: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  FRONTEND_PROFILE=local-dev \
	  FRONTEND_DEV_PIDFILE="$(FRONTEND_DEV_PID)" \
	  FRONTEND_DEV_LOGFILE="$(FRONTEND_DEV_LOG)" \
	  bash scripts/dev/frontend_dev_reset.sh

# Candidate browser carrier: serves only the current allowed topic worktree on
# 127.0.0.1:5176 and proxies API requests to the existing local.dev service.
# It never remounts the primary-worktree Nginx static volume.
.PHONY: verify.local.dev.static_proxy_target.unit
verify.local.dev.static_proxy_target.unit: guard.prod.forbid
	@node scripts/verify/static_proxy_target_test.mjs
	@node --check scripts/verify/local_dev_candidate_visual_smoke.mjs
	@python3 -m unittest scripts.verify.test_local_dev_candidate_frontend

local.dev.candidate.frontend.up: guard.prod.forbid verify.local.dev.static_proxy_target.unit
	@python3 scripts/dev/local_dev_candidate_frontend.py up

local.dev.candidate.frontend.down: guard.prod.forbid
	@python3 scripts/dev/local_dev_candidate_frontend.py down

local.dev.candidate.frontend.health: guard.prod.forbid
	@python3 scripts/dev/local_dev_candidate_frontend.py health

local.dev.candidate.frontend.visual-smoke: guard.prod.forbid
	@python3 scripts/dev/local_dev_candidate_frontend.py visual-smoke

verify.local.dev.frontend.quick.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_local_dev_frontend_quick

verify.local.dev.frontend.quick.gate: guard.prod.forbid verify.local.dev.frontend.quick.unit
	@python3 scripts/dev/local_dev_frontend_quick.py

local.dev.logs: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_environment_doctor.sh persistent

local.dev.ps: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ps

local.dev.test: guard.prod.forbid local.dev.ready local.dev.demo_credentials.prepare
	@test -n "$(MODULE)" || (echo "MODULE is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  SC_ENVIRONMENT=demo SC_ALLOW_DEMO_DATA=1 MODULE="$(MODULE)" TEST_TAGS="$(TEST_TAGS)" test.safe

.PHONY: verify.native_view.frontend_closure.orm
verify.native_view.frontend_closure.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_core TEST_TAGS=native_view_frontend_closure

.PHONY: verify.scene.company_route_scope_cache.orm
verify.scene.company_route_scope_cache.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_scene TEST_TAGS=company_route_scope_cache

.PHONY: verify.company_project_refund.feedback.orm verify.company_project_refund.feedback.http verify.company_project_refund.feedback.http.evidence verify.company_project_refund.feedback.restore
verify.company_project_refund.feedback.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.dev.test \
	  MODULE=smart_construction_core TEST_TAGS=company_project_refund_feedback_orm

verify.company_project_refund.feedback.http: guard.prod.forbid
	@$(MAKE) --no-print-directory local.dev.test \
	  MODULE=smart_construction_core TEST_TAGS=company_project_refund_feedback_http

verify.company_project_refund.feedback.http.evidence: guard.prod.forbid
	@PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify/company_project_refund_feedback_http.py

verify.company_project_refund.feedback.restore: guard.prod.forbid
	@$(MAKE) --no-print-directory local.dev.test \
	  MODULE=smart_construction_core TEST_TAGS=company_project_refund_feedback_restore

.PHONY: local.dev.form_lowcode.browser
local.dev.form_lowcode.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/local_dev_form_lowcode_browser.sh

.PHONY: local.dev.write_lease.status local.dev.write_lease.require local.dev.upgrade local.dev.upgrade.run local.dev.sync_demo local.dev.sync_demo.run local.dev.rebuild_demo local.dev.rebuild_demo.run local.dev.entry_identity.ensure local.dev.entry_identity.ensure.run local.dev.entry_identity.verify
local.dev.write_lease.status: guard.prod.forbid
	@ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_write_lease.sh --status

local.dev.write_lease.require: guard.prod.forbid
	@ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_write_lease.sh --require

local.dev.entry_identity.ensure: guard.prod.forbid
	@ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_write_lease.sh "entry_identity" -- \
	  $(MAKE) --no-print-directory local.dev.entry_identity.ensure.run

local.dev.entry_identity.ensure.run: guard.prod.forbid local.dev.ready local.dev.write_lease.require
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" DB_NAME=sc_dev_demo \
	  ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_entry_identity.sh ensure

local.dev.entry_identity.verify: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" DB_NAME=sc_dev_demo \
	  ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_entry_identity.sh verify

local.dev.upgrade: guard.prod.forbid
	@test -n "$(MODULE)" || (echo "MODULE is required" >&2; exit 2)
	@ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_write_lease.sh "upgrade:$(MODULE)" -- \
	  $(MAKE) --no-print-directory local.dev.upgrade.run MODULE="$(MODULE)"

local.dev.upgrade.run: guard.prod.forbid local.dev.ready local.dev.demo_credentials.prepare local.dev.write_lease.require
	@test -n "$(MODULE)" || (echo "MODULE is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  SC_ENVIRONMENT=demo SC_ALLOW_DEMO_DATA=1 MODULE="$(MODULE)" mod.upgrade
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory local.dev.entry_identity.ensure.run
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory local.dev.verify_authority

local.dev.verify_authority: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_ENVIRONMENT=demo SC_ALLOW_DEMO_DATA=1 \
	  bash scripts/dev/local_dev_demo_authority_verify.sh

local.dev.sync_demo: guard.prod.forbid
	@ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_write_lease.sh "sync_demo" -- \
	  $(MAKE) --no-print-directory local.dev.sync_demo.run

local.dev.sync_demo.run: guard.prod.forbid local.dev.ready local.dev.demo_credentials.prepare local.dev.write_lease.require
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" demo.load.full
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" up
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory local.dev.entry_identity.ensure.run
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory local.dev.verify_demo

.PHONY: local.dev.demo.load local.dev.demo.seed
local.dev.demo.load: guard.prod.forbid local.dev.ready local.dev.demo_credentials.prepare
	@test -n "$(SCENARIO)" || (echo "SCENARIO is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  SCENARIO="$(SCENARIO)" demo.load

local.dev.demo.seed: guard.prod.forbid local.dev.ready local.dev.demo_credentials.prepare
	@test -n "$(STEPS)" || (echo "STEPS is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_ENVIRONMENT=demo SC_ALLOW_DEMO_DATA=1 STEPS="$(STEPS)" \
	  bash scripts/demo/run_seed.sh

local.dev.reset_payment_request_fixture: guard.prod.forbid local.dev.ready local.dev.demo_credentials.prepare
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  SC_ENVIRONMENT=demo SC_ALLOW_DEMO_DATA=1 STEPS=payment_request_floorplan_demo PAYMENT_REQUEST_FIXTURE_SCOPE="$(if $(LOCAL_DEV_PAYMENT_FIXTURE_SCOPE),$(LOCAL_DEV_PAYMENT_FIXTURE_SCOPE),submit)" \
	  bash scripts/demo/run_seed.sh

# Governed repair for the demo invoice-snapshot drift that the demo seed can
# only report. The seed records the sample snapshot while settlements are
# drafts; a later project-stage promotion leaves an approved settlement holding
# the snapshot of the earlier stage, and approved settlement facts are
# immutable. This entry fills invoice_amount only where it is still NULL, for
# the projects the seed owns, and refuses real business values.
# DEMO_SETTLEMENT_SNAPSHOT_ACTION=report (default) | apply (needs CONFIRM=1).
local.dev.demo.settlement_snapshot.repair: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  SC_ENVIRONMENT=demo SC_ALLOW_DEMO_DATA=1 \
	  DEMO_SETTLEMENT_SNAPSHOT_ACTION="$${DEMO_SETTLEMENT_SNAPSHOT_ACTION:-report}" \
	  DEMO_SETTLEMENT_SNAPSHOT_CONFIRM="$${DEMO_SETTLEMENT_SNAPSHOT_CONFIRM:-}" \
	  bash scripts/ops/odoo_shell_exec.sh \
	  < scripts/ops/repair_demo_settlement_invoice_snapshot.py

# Re-applies only the demo user step so the canonical sc-local-dev demo
# credential (scripts/dev/local_dev_demo_credentials_prepare.sh) matches the
# accounts in sc_dev_demo, without re-running the full demo load.
local.dev.demo_users.sync: guard.prod.forbid local.dev.ready local.dev.demo_credentials.prepare
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  SC_ENVIRONMENT=demo SC_ALLOW_DEMO_DATA=1 STEPS=demo_users \
	  bash scripts/demo/run_seed.sh

local.dev.snapshot: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_dev_snapshot.sh persistent

PRODUCT_RELEASE_SCOPE ?= with-platform
.PHONY: local.dev.product_release.prepare local.dev.product_release.prepare.run local.dev.product_release.prepare.shell
local.dev.product_release.prepare: guard.prod.forbid
	@test -n "$(PRODUCT_RELEASE_SOURCE_REVISION)" || (echo "PRODUCT_RELEASE_SOURCE_REVISION is required" >&2; exit 2)
	@test "$${CONFIRM_LOCAL_DEV_PRODUCT_RELEASE:-}" = "I_ACKNOWLEDGE_LOCAL_DEV_PRODUCT_RELEASE" || { echo "CONFIRM_LOCAL_DEV_PRODUCT_RELEASE=I_ACKNOWLEDGE_LOCAL_DEV_PRODUCT_RELEASE is required" >&2; exit 2; }
	@ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_write_lease.sh "product_release:$(PRODUCT_RELEASE_SOURCE_REVISION)" -- \
	  $(MAKE) --no-print-directory local.dev.product_release.prepare.run PRODUCT_RELEASE_SOURCE_REVISION="$(PRODUCT_RELEASE_SOURCE_REVISION)"

local.dev.product_release.prepare.run: guard.prod.forbid local.dev.ready local.dev.write_lease.require
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  ROOT_DIR="$(ROOT_DIR)" DB_NAME=sc_dev_demo SC_ENVIRONMENT=dev \
	  PRODUCT_RELEASE_SOURCE_REVISION="$(PRODUCT_RELEASE_SOURCE_REVISION)" \
	  local.dev.product_release.prepare.shell

local.dev.product_release.prepare.shell: guard.prod.forbid local.dev.ready local.dev.write_lease.require
	@case "$(PRODUCT_RELEASE_SCOPE)" in local|with-platform) ;; *) echo "PRODUCT_RELEASE_SCOPE must be local or with-platform" >&2; exit 2 ;; esac
	@test "$(PRODUCT_RELEASE_SOURCE_REVISION)" = "$$(git rev-parse HEAD)" || { echo "PRODUCT_RELEASE_SOURCE_REVISION must match HEAD" >&2; exit 2; }
	@python3 -m py_compile scripts/dev/local_dev_product_release_prepare.py $(if $(filter with-platform,$(PRODUCT_RELEASE_SCOPE)),scripts/dev/local_platform_release_apply.py)
	@install -d -m 1777 "$(dir $(LOCAL_PLATFORM_RELEASE_ARTIFACT))"
	@$(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  DB_NAME=sc_dev_demo SC_ENVIRONMENT=dev \
	  PRODUCT_RELEASE_SOURCE_REVISION="$(PRODUCT_RELEASE_SOURCE_REVISION)" \
	  PRODUCT_RELEASE_ARTIFACT="/mnt/artifacts/local-platform-release/construction-standard.json" \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/dev/local_dev_product_release_prepare.py
ifeq ($(PRODUCT_RELEASE_SCOPE),with-platform)
	@PRODUCT_RELEASE_ARTIFACT="/mnt/artifacts/local-platform-release/construction-standard.json" \
	  PLATFORM_SHELL_SCRIPT="/mnt/scripts/dev/local_platform_release_apply.py" \
	  $(MAKE) --no-print-directory \
	  ENV=dev ENV_FILE="$(LOCAL_PLATFORM_ENV_FILE)" \
	  local.platform LOCAL_PLATFORM_ACTION=shell
else
	@echo "[local.dev.product_release] scope=local platform_import=not_requested"
endif

local.dev.contract_snapshot: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  CONTRACT_START_CASE="$(CONTRACT_START_CASE)" CONTRACT_CASE_ONLY="$(CONTRACT_CASE_ONLY)" \
	  contract.export_all

# Bounded affected-surface contract gate over the registered local.dev profile
# (database sc_dev_demo, source = THIS worktree). Iteration/diagnostic entry: it
# regenerates and compares ONLY the declared case names in LOCAL_DEV_GATE_CASES,
# each of which must exist in docs/contract/cases.yml (a missing name fails
# closed). It never writes the tracked reference directory and is NOT a
# substitute for the full delivery gate (gate.contract). Set
# LOCAL_DEV_GATE_REF_DIR to compare against an alternate reference directory.
LOCAL_DEV_GATE_CASES ?=
LOCAL_DEV_GATE_REF_DIR ?= docs/contract/snapshots
.PHONY: local.dev.gate_contract.bounded local.dev.gate_contract.bounded.run
local.dev.gate_contract.bounded: guard.prod.forbid local.dev.ready
	@test -n "$(LOCAL_DEV_GATE_CASES)" || (echo "LOCAL_DEV_GATE_CASES is required (comma-separated declared case names)" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  LOCAL_DEV_GATE_CASES="$(LOCAL_DEV_GATE_CASES)" \
	  LOCAL_DEV_GATE_REF_DIR="$(LOCAL_DEV_GATE_REF_DIR)" \
	  local.dev.gate_contract.bounded.run

local.dev.gate_contract.bounded.run:
	@DB="$(DB_NAME)" CASES_FILE="docs/contract/cases.yml" CASE_FILTER="$(LOCAL_DEV_GATE_CASES)" \
	  REF_DIR="$(LOCAL_DEV_GATE_REF_DIR)" TMP_DIR="tmp/contract_gate_scope_run" \
	  CONTRACT_CONFIG="$(CONTRACT_CONFIG)" ODOO_CONF="$(ODOO_CONF)" \
	  scripts/contract/gate_contract.sh

local.dev.project_create_contract_action_scope: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/local_dev_project_create_contract_action_scope.sh

# Registered verify alias for the run index: the declaration-driven record scope
# journey (declared sections/fields, declared follower capability against the
# live list authority and the declared relation collection) on the governed
# local.dev runtime. It reuses the local.dev target and adds no new environment.
.PHONY: verify.local.dev.project_create_contract_action_scope
verify.local.dev.project_create_contract_action_scope: guard.prod.forbid local.dev.project_create_contract_action_scope

# Registered verify alias for the run index: the real-ORM lock on the declared
# form-surface capability probe, pinned to the fixed test tag so a run that
# collects zero tests cannot pass.
.PHONY: verify.local.dev.form_structure_surface_capability.orm
verify.local.dev.form_structure_surface_capability.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_core TEST_TAGS="/smart_core:TestFormStructureSurfaceCapabilityOrm" local.dev.test

# Registered verify alias for the run index: the pure lock on
# MenuService.project_canonical_navigation, pinned to its fixed test tag so a run
# that collects zero tests cannot pass.
.PHONY: verify.local.dev.canonical_navigation_projection.orm
verify.local.dev.canonical_navigation_projection.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_core TEST_TAGS="/smart_core:TestCanonicalNavigationProjection" local.dev.test

# Registered verify alias for the run index: the real-ORM lock on the user view
# preference surface -- an illegal or mismatched identity is refused before any
# read or write, the stored/effective projections never instantiate the page
# assembler, and the server never applies a stored order to the declared list
# contract (the frontend consumer is the single application site). Pinned to its
# fixed test tag so a run that collects zero tests cannot pass.
.PHONY: verify.local.dev.user_view_preference.runtime.orm
verify.local.dev.user_view_preference.runtime.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_core TEST_TAGS="/smart_core:TestUserViewPreferenceRuntime" local.dev.test

.PHONY: verify.frontend.acceptance.db_preparation.unit
verify.frontend.acceptance.db_preparation.unit: guard.prod.forbid
	@bash -n scripts/db/create.sh scripts/test/frontend_acceptance_db_ensure.sh
	@python3 -m unittest scripts.verify.test_frontend_release_local_entry

local.dev.project_profile_write_fixture: guard.prod.forbid local.dev.ready
	@test -n "$(P4_PROJECT_PROFILE_MODE)" || (echo "P4_PROJECT_PROFILE_MODE is required" >&2; exit 2)
	@test -n "$(P4_PROJECT_PROFILE_BATCH)" || (echo "P4_PROJECT_PROFILE_BATCH is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_ENVIRONMENT=dev SC_ALLOW_DEMO_DATA=0 \
	  P4_PROJECT_PROFILE_MODE="$(P4_PROJECT_PROFILE_MODE)" \
	  P4_PROJECT_PROFILE_BATCH="$(P4_PROJECT_PROFILE_BATCH)" \
	  P4_PROJECT_PROFILE_CONFIRM="$(P4_PROJECT_PROFILE_CONFIRM)" \
	  CANDIDATE_GIT_HEAD="$(shell git -C $(ROOT_DIR) rev-parse HEAD)" \
	  bash scripts/verify/local_dev_project_profile_write_fixture.sh

local.dev.project_profile_write_browser: guard.prod.forbid local.dev.ready
	@test -n "$(PRODUCT_CANDIDATE_SHA)" || (echo "PRODUCT_CANDIDATE_SHA is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_ENVIRONMENT=dev SC_ALLOW_DEMO_DATA=0 \
	  PRODUCT_CANDIDATE_SHA="$(PRODUCT_CANDIDATE_SHA)" \
	  P4_TOOL_CANDIDATE_SHA="$(shell git -C $(ROOT_DIR) rev-parse HEAD)" \
	  FRONTEND_URL="$(FRONTEND_URL)" \
	  bash scripts/verify/local_dev_project_profile_write_browser.sh

.PHONY: verify.local.dev.project_profile_write.unit
verify.local.dev.project_profile_write.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_local_dev_project_profile_write_fixture
	@python3 -m unittest scripts.verify.test_frontend_probe_toolchain_guard
	@python3 scripts/verify/frontend_probe_toolchain_guard.py
	@node scripts/verify/local_dev_project_profile_write_contract.test.mjs

local.dev.personnel_authorization_fixture: guard.prod.forbid local.dev.ready
	@test -n "$(P4_PERSONNEL_AUTH_MODE)" || (echo "P4_PERSONNEL_AUTH_MODE is required" >&2; exit 2)
	@test -n "$(P4_PERSONNEL_AUTH_BATCH)" || (echo "P4_PERSONNEL_AUTH_BATCH is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_ENVIRONMENT=dev SC_ALLOW_DEMO_DATA=0 \
	  P4_PERSONNEL_AUTH_MODE="$(P4_PERSONNEL_AUTH_MODE)" \
	  P4_PERSONNEL_AUTH_BATCH="$(P4_PERSONNEL_AUTH_BATCH)" \
	  P4_PERSONNEL_AUTH_CONFIRM="$(P4_PERSONNEL_AUTH_CONFIRM)" \
	  CANDIDATE_GIT_HEAD="$(shell git -C $(ROOT_DIR) rev-parse HEAD)" \
	  bash scripts/verify/local_dev_personnel_authorization_fixture.sh

local.dev.personnel_authorization_browser: guard.prod.forbid local.dev.ready
	@test -n "$(PRODUCT_CANDIDATE_SHA)" || (echo "PRODUCT_CANDIDATE_SHA is required" >&2; exit 2)
	@test -n "$(P4_PERSONNEL_AUTH_BATCH)" || (echo "P4_PERSONNEL_AUTH_BATCH is required" >&2; exit 2)
	@test -n "$(PERSON_ID)" || (echo "PERSON_ID is required" >&2; exit 2)
	@test -n "$(PROJECT_ID)" || (echo "PROJECT_ID is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_ENVIRONMENT=dev SC_ALLOW_DEMO_DATA=0 \
	  PRODUCT_CANDIDATE_SHA="$(PRODUCT_CANDIDATE_SHA)" \
	  P4_TOOL_CANDIDATE_SHA="$(shell git -C $(ROOT_DIR) rev-parse HEAD)" \
	  P4_PERSONNEL_AUTH_BATCH="$(P4_PERSONNEL_AUTH_BATCH)" \
	  PERSON_ID="$(PERSON_ID)" PROJECT_ID="$(PROJECT_ID)" \
	  FRONTEND_URL="$(FRONTEND_URL)" \
	  bash scripts/verify/local_dev_personnel_authorization_browser.sh

verify.local.dev.tender_award.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_local_dev_tender_award_fixture

local.dev.tender_award_fixture: guard.prod.forbid local.dev.ready
	@test -n "$(P4_TENDER_AWARD_MODE)" || (echo "P4_TENDER_AWARD_MODE is required" >&2; exit 2)
	@test -n "$(P4_TENDER_AWARD_BATCH)" || (echo "P4_TENDER_AWARD_BATCH is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_ENVIRONMENT=dev SC_ALLOW_DEMO_DATA=0 \
	  P4_TENDER_AWARD_MODE="$(P4_TENDER_AWARD_MODE)" \
	  P4_TENDER_AWARD_BATCH="$(P4_TENDER_AWARD_BATCH)" \
	  P4_TENDER_AWARD_CONFIRM="$(P4_TENDER_AWARD_CONFIRM)" \
	  CANDIDATE_GIT_HEAD="$(shell git -C $(ROOT_DIR) rev-parse HEAD)" \
	  bash scripts/verify/local_dev_tender_award_fixture.sh

local.dev.tender_award_browser: guard.prod.forbid local.dev.ready
	@test -n "$(PRODUCT_CANDIDATE_SHA)" || (echo "PRODUCT_CANDIDATE_SHA is required" >&2; exit 2)
	@test -n "$(P4_TOOL_CANDIDATE_SHA)" || (echo "P4_TOOL_CANDIDATE_SHA is required" >&2; exit 2)
	@test -n "$(P4_TENDER_AWARD_BATCH)" || (echo "P4_TENDER_AWARD_BATCH is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_ENVIRONMENT=dev SC_ALLOW_DEMO_DATA=0 \
	  PRODUCT_CANDIDATE_SHA="$(PRODUCT_CANDIDATE_SHA)" \
	  P4_TOOL_CANDIDATE_SHA="$(P4_TOOL_CANDIDATE_SHA)" \
	  P4_TENDER_AWARD_BATCH="$(P4_TENDER_AWARD_BATCH)" \
	  FRONTEND_URL="$(FRONTEND_URL)" ARTIFACT_DIR="$(ARTIFACT_DIR)" \
	  bash scripts/verify/local_dev_tender_award_browser.sh

verify.local.dev.tender_award.journey: guard.prod.forbid local.dev.ready
	@test -n "$(PRODUCT_CANDIDATE_SHA)" || (echo "PRODUCT_CANDIDATE_SHA is required" >&2; exit 2)
	@test -n "$(P4_TENDER_AWARD_BATCH)" || (echo "P4_TENDER_AWARD_BATCH is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  PRODUCT_CANDIDATE_SHA="$(PRODUCT_CANDIDATE_SHA)" \
	  P4_TOOL_CANDIDATE_SHA="$(shell git -C $(ROOT_DIR) rev-parse HEAD)" \
	  P4_TENDER_AWARD_BATCH="$(P4_TENDER_AWARD_BATCH)" \
	  FRONTEND_URL="$(FRONTEND_URL)" ARTIFACT_DIR="$(ARTIFACT_DIR)" \
	  bash scripts/verify/local_dev_tender_award_journey.sh

local.dev.rebuild_demo: guard.prod.forbid
	@ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_write_lease.sh "rebuild_demo" -- \
	  $(MAKE) --no-print-directory local.dev.rebuild_demo.run

local.dev.rebuild_demo.run: guard.prod.forbid local.dev.demo_credentials.prepare local.dev.write_lease.require
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  CONFIRM_LOCAL_DEV_DEMO_REBUILD="$${CONFIRM_LOCAL_DEV_DEMO_REBUILD:-}" \
	  bash scripts/dev/local_dev_demo_rebuild.sh
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory local.dev.entry_identity.ensure.run
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory local.dev.verify_demo

local.dev.rebuild_realistic: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  CONFIRM_LOCAL_DEV_REALISTIC_REBUILD="$${CONFIRM_LOCAL_DEV_REALISTIC_REBUILD:-}" \
	  bash scripts/dev/local_dev_realistic_rebuild.sh

local.dev.verify_realistic: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_dev_realistic_authority_verify.sh

.PHONY: local.dev.scenario_seed.readback
local.dev.scenario_seed.readback: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory \
	  ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" DB_NAME=sc_dev_demo \
	  odoo.shell.exec < scripts/verify/scenario_seed_runtime_readback.py

local.dev.verify_demo: guard.prod.forbid local.dev.ready local.dev.scenario_seed.readback
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" verify.demo

local.sample.require_env: guard.prod.forbid
	@test -f "$(LOCAL_SAMPLE_ENV_FILE)" || { echo "sample env is not prepared: $(LOCAL_SAMPLE_ENV_FILE)" >&2; exit 2; }

local.sample.ready: local.sample.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_SAMPLE_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_sample_readiness.sh

local.sample.prepare: guard.prod.forbid
	@ROOT_DIR="$(ROOT_DIR)" SOURCE_ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  TARGET_ENV_FILE="$(LOCAL_SAMPLE_ENV_FILE)" bash scripts/dev/local_sample_env_prepare.sh

local.sample.up: guard.prod.forbid local.sample.ready
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_SAMPLE_ENV_FILE)" up

local.sample.down: guard.prod.forbid local.sample.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_SAMPLE_ENV_FILE)" down

local.sample.logs: guard.prod.forbid local.sample.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_SAMPLE_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_environment_doctor.sh sample

local.sample.snapshot: guard.prod.forbid local.sample.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_SAMPLE_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_dev_snapshot.sh sample

LOCAL_DEV_SAMPLE_BACKUP_DIR ?=
local.sample.restore: guard.prod.forbid local.sample.prepare
	@test -n "$(LOCAL_DEV_SAMPLE_BACKUP_DIR)" || (echo "LOCAL_DEV_SAMPLE_BACKUP_DIR is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_SAMPLE_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  LOCAL_DEV_SAMPLE_BACKUP_DIR="$(LOCAL_DEV_SAMPLE_BACKUP_DIR)" \
	  CONFIRM_LOCAL_DEV_SAMPLE_RESTORE="$${CONFIRM_LOCAL_DEV_SAMPLE_RESTORE:-}" \
	  bash scripts/dev/local_dev_sample_restore.sh

local.sample.discard: guard.prod.forbid local.sample.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_SAMPLE_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  CONFIRM_LOCAL_DEV_SAMPLE_DISCARD="$${CONFIRM_LOCAL_DEV_SAMPLE_DISCARD:-}" \
	  bash scripts/dev/local_sample_discard.sh

local.sample.health: guard.prod.forbid local.sample.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_SAMPLE_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_environment_health.sh sample

local.dev.health: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_environment_health.sh persistent

verify.local.dev.payment_request.native_parity.readonly: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/local_dev_payment_request_native_parity_readonly.sh

verify.local.dev.payment_request.floorplan.readonly: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" SOURCE_SHA="$(SOURCE_SHA)" LOCAL_DEV_FLOORPLAN_SCOPE="$(LOCAL_DEV_FLOORPLAN_SCOPE)" \
	  bash scripts/verify/local_dev_payment_request_floorplan_readonly.sh

.PHONY: verify.frontend.professionalization.payment_domain.browser
verify.frontend.professionalization.payment_domain.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_payment_domain_browser.sh

.PHONY: verify.frontend.professionalization.settlement_domain.browser
verify.frontend.professionalization.settlement_domain.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_settlement_domain_browser.sh

.PHONY: verify.frontend.professionalization.cost_domain.browser
verify.frontend.professionalization.cost_domain.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_cost_domain_browser.sh

.PHONY: verify.frontend.professionalization.material_domain.browser
verify.frontend.professionalization.material_domain.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_material_domain_browser.sh

.PHONY: verify.local.dev.material_acceptance_1495
verify.local.dev.material_acceptance_1495: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  EXPECTED_HEAD="$(or $(EXPECTED_HEAD),$(shell git rev-parse HEAD))" \
	  bash scripts/dev/local_dev_material_acceptance_1495.sh

.PHONY: verify.frontend.professionalization.quality_safety_domain.browser
verify.frontend.professionalization.quality_safety_domain.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_quality_safety_domain_browser.sh

.PHONY: verify.frontend.professionalization.collaboration_domain.browser
verify.frontend.professionalization.collaboration_domain.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_collaboration_domain_browser.sh

.PHONY: verify.local.dev.collaboration_realtime.user_journey
verify.local.dev.collaboration_realtime.user_journey: guard.prod.forbid local.dev.ready
	@node --check scripts/verify/local_dev_collaboration_realtime_user_journey.mjs
	@python3 -m py_compile scripts/verify/local_dev_collaboration_realtime_ids.py scripts/verify/local_dev_collaboration_realtime_fixture.py
	@bash -n scripts/verify/local_dev_collaboration_realtime_user_journey.sh
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  CANDIDATE_GIT_HEAD="$(shell git rev-parse HEAD)" \
	  bash scripts/verify/local_dev_collaboration_realtime_user_journey.sh

.PHONY: verify.collaboration_realtime.user_acceptance.unit
verify.collaboration_realtime.user_acceptance.unit: guard.prod.forbid
	@python3 -m unittest scripts/verify/test_local_dev_collaboration_realtime_user_journey.py
	@node --check scripts/verify/local_dev_collaboration_realtime_user_journey.mjs
	@python3 -c 'import ast, pathlib; [ast.parse(pathlib.Path(path).read_text(encoding="utf-8")) for path in ("scripts/verify/local_dev_collaboration_realtime_ids.py", "scripts/verify/local_dev_collaboration_realtime_fixture.py")]'
	@bash -n scripts/verify/local_dev_collaboration_realtime_user_journey.sh

.PHONY: verify.frontend.professionalization.base_configuration_domain.browser
verify.frontend.professionalization.base_configuration_domain.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_base_configuration_domain_browser.sh

.PHONY: verify.frontend.professionalization.administration_domain.browser
verify.frontend.professionalization.administration_domain.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_administration_domain_browser.sh

.PHONY: verify.frontend.professionalization.workbench_center.browser
verify.frontend.professionalization.workbench_center.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_workbench_center_browser.sh

.PHONY: verify.frontend.professionalization.finance_center.browser
verify.frontend.professionalization.finance_center.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_finance_center_browser.sh

.PHONY: verify.frontend.professionalization.tax_center.browser
verify.frontend.professionalization.tax_center.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_tax_center_browser.sh

.PHONY: verify.frontend.professionalization.accounting_center.browser
verify.frontend.professionalization.accounting_center.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_accounting_center_browser.sh

.PHONY: verify.frontend.professionalization.reporting_center.browser
verify.frontend.professionalization.reporting_center.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_reporting_center_browser.sh

.PHONY: verify.frontend.professionalization.systemwide_public_metric.browser
verify.frontend.professionalization.systemwide_public_metric.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/frontend_systemwide_public_metric_browser.sh

.PHONY: verify.frontend.professionalization.systemwide_public_metric.acceptance
verify.frontend.professionalization.systemwide_public_metric.acceptance: guard.prod.forbid verify.frontend.professionalization.systemwide_coverage.runtime verify.frontend.professionalization.systemwide_public_metric.browser
	@python3 scripts/verify/frontend_systemwide_public_metric_report.py \
	  --coverage artifacts/frontend-professionalization/frontend_systemwide_coverage_audit_runtime_v1.json \
	  --browser artifacts/playwright/systemwide-public-metric-acceptance/summary.json \
	  --json-output docs/frontend_productization/systemwide-public-metric-acceptance-v1.json \
	  --markdown-output docs/frontend_productization/systemwide-public-metric-acceptance-v1.md

verify.local.dev.payment_request.floorplan.submit: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  PAYMENT_REQUEST_JOURNEY_SCOPE=payment bash scripts/verify/local_dev_payment_request_floorplan_submit.sh

verify.local.dev.payment_request.full_chain: guard.prod.forbid local.dev.ready
	@test -n "$(SOURCE_SHA)" || { echo "SOURCE_SHA is required" >&2; exit 2; }
	@test -n "$(CANDIDATE_FINGERPRINT)" || { echo "CANDIDATE_FINGERPRINT is required" >&2; exit 2; }
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SOURCE_SHA="$(SOURCE_SHA)" CANDIDATE_FINGERPRINT="$(CANDIDATE_FINGERPRINT)" \
	  bash scripts/verify/local_dev_payment_request_full_chain.sh

.PHONY: verify.local.dev.payment_request.relation_lifecycle
verify.local.dev.payment_request.relation_lifecycle: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  PAYMENT_REQUEST_JOURNEY_SCOPE=relation bash scripts/verify/local_dev_payment_request_floorplan_submit.sh

verify.local.dev.payment_request.settlement_component.journey: guard.prod.forbid local.dev.ready local.dev.candidate.frontend.health
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/local_dev_payment_settlement_component_journey.sh

verify.local.dev.payment_request.attachment_m2m.journey: guard.prod.forbid local.dev.ready local.dev.candidate.frontend.health
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/local_dev_payment_attachment_m2m_journey.sh

local.clean.require_env: guard.prod.forbid
	@test -f "$(LOCAL_CLEAN_ENV_FILE)" || { echo "clean env is not prepared: $(LOCAL_CLEAN_ENV_FILE)" >&2; exit 2; }

.PHONY: local.contract-lifecycle.require_env local.contract-lifecycle.prepare \
	local.contract-lifecycle.rebuild local.contract-lifecycle.up \
	local.contract-lifecycle.down local.contract-lifecycle.ps \
	local.contract-lifecycle.odoo-shell local.contract-lifecycle.odoo-shell.run \
	local.contract-lifecycle.upgrade local.contract-lifecycle.discard

local.contract-lifecycle.require_env: guard.prod.forbid
	@test -f "$(LOCAL_CONTRACT_LIFECYCLE_ENV_FILE)" || { echo "contract-lifecycle env is not prepared: $(LOCAL_CONTRACT_LIFECYCLE_ENV_FILE)" >&2; exit 2; }

local.contract-lifecycle.prepare: guard.prod.forbid
	@ROOT_DIR="$(ROOT_DIR)" SOURCE_ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  TARGET_ENV_FILE="$(LOCAL_CONTRACT_LIFECYCLE_ENV_FILE)" \
	  CONTRACT_LIFECYCLE_SOURCE_REVISION="$(CONTRACT_LIFECYCLE_SOURCE_REVISION)" \
	  LOCAL_CONTRACT_LIFECYCLE_PASSWORD="$(LOCAL_CONTRACT_LIFECYCLE_PASSWORD)" \
	  LOCAL_CONTRACT_LIFECYCLE_NGINX_PORT="$(LOCAL_CONTRACT_LIFECYCLE_NGINX_PORT)" \
	  LOCAL_CONTRACT_LIFECYCLE_ODOO_PORT="$(LOCAL_CONTRACT_LIFECYCLE_ODOO_PORT)" \
	  LOCAL_CONTRACT_LIFECYCLE_PREPARE_FOR_REBUILD="$${LOCAL_CONTRACT_LIFECYCLE_PREPARE_FOR_REBUILD:-0}" \
	  CONFIRM_LOCAL_CONTRACT_LIFECYCLE_REBUILD="$${CONFIRM_LOCAL_CONTRACT_LIFECYCLE_REBUILD:-}" \
	  bash scripts/dev/local_contract_lifecycle_env_prepare.sh

local.contract-lifecycle.rebuild: guard.prod.forbid local.contract-lifecycle.prepare
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CONTRACT_LIFECYCLE_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  LOCAL_CONTRACT_LIFECYCLE_MODULES="$(LOCAL_CONTRACT_LIFECYCLE_MODULES)" \
	  CONFIRM_LOCAL_CONTRACT_LIFECYCLE_REBUILD="$${CONFIRM_LOCAL_CONTRACT_LIFECYCLE_REBUILD:-}" \
	  bash scripts/dev/local_contract_lifecycle_rebuild.sh

local.contract-lifecycle.up: guard.prod.forbid local.contract-lifecycle.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_LIFECYCLE_ENV_FILE)" up

local.contract-lifecycle.down: guard.prod.forbid local.contract-lifecycle.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_LIFECYCLE_ENV_FILE)" down

local.contract-lifecycle.ps: guard.prod.forbid local.contract-lifecycle.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_LIFECYCLE_ENV_FILE)" ps

local.contract-lifecycle.odoo-shell: guard.prod.forbid local.contract-lifecycle.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_LIFECYCLE_ENV_FILE)" \
	  local.contract-lifecycle.odoo-shell.run

# Loads the profile env through Make so RUN_ENV forwards the correct
# COMPOSE_PROJECT_NAME/COMPOSE_FILES/database identity to the shared shell
# entrypoint. Invoked only through the guarded outer target.
local.contract-lifecycle.odoo-shell.run:
	@$(RUN_ENV) DB_NAME="$(DB_NAME)" bash scripts/ops/odoo_shell_exec.sh

local.contract-lifecycle.upgrade: guard.prod.forbid local.contract-lifecycle.require_env
	@test -n "$(MODULE)" || (echo "MODULE is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_LIFECYCLE_ENV_FILE)" \
	  MODULE="$(MODULE)" CODEX_NEED_UPGRADE=1 CODEX_MODULES="$(MODULE)" mod.upgrade

local.contract-lifecycle.discard: guard.prod.forbid local.contract-lifecycle.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CONTRACT_LIFECYCLE_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  CONFIRM_LOCAL_CONTRACT_LIFECYCLE_DISCARD="$${CONFIRM_LOCAL_CONTRACT_LIFECYCLE_DISCARD:-}" \
	  bash scripts/dev/local_contract_lifecycle_discard.sh

.PHONY: local.contract-snapshot.require_env local.contract-snapshot.prepare \
	local.contract-snapshot.seed local.contract-snapshot.rebuild \
	local.contract-snapshot.up local.contract-snapshot.down local.contract-snapshot.ps \
	local.contract-snapshot.logs local.contract-snapshot.odoo-shell \
	local.contract-snapshot.odoo-shell.run local.contract-snapshot.preference_record.probe \
	local.contract-snapshot.upgrade \
	local.contract-snapshot.discard local.contract-snapshot.contract_export \
	local.contract-snapshot.gate_contract local.contract-snapshot.gate_contract.run \
	local.contract-snapshot.matrix_audit local.contract-snapshot.matrix_audit.run

local.contract-snapshot.require_env: guard.prod.forbid
	@test -f "$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" || { echo "contract-snapshot env is not prepared: $(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" >&2; exit 2; }

local.contract-snapshot.prepare: guard.prod.forbid
	@ROOT_DIR="$(ROOT_DIR)" SOURCE_ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  TARGET_ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" \
	  LOCAL_CONTRACT_SNAPSHOT_PASSWORD="$(LOCAL_CONTRACT_SNAPSHOT_PASSWORD)" \
	  LOCAL_CONTRACT_SNAPSHOT_NGINX_PORT="$(LOCAL_CONTRACT_SNAPSHOT_NGINX_PORT)" \
	  LOCAL_CONTRACT_SNAPSHOT_ODOO_PORT="$(LOCAL_CONTRACT_SNAPSHOT_ODOO_PORT)" \
	  LOCAL_CONTRACT_SNAPSHOT_PREPARE_FOR_REBUILD="$${LOCAL_CONTRACT_SNAPSHOT_PREPARE_FOR_REBUILD:-0}" \
	  CONFIRM_LOCAL_CONTRACT_SNAPSHOT_REBUILD="$${CONFIRM_LOCAL_CONTRACT_SNAPSHOT_REBUILD:-}" \
	  bash scripts/dev/local_contract_snapshot_env_prepare.sh

local.contract-snapshot.seed: guard.prod.forbid local.contract-snapshot.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  CONFIRM_LOCAL_CONTRACT_SNAPSHOT_SEED="$${CONFIRM_LOCAL_CONTRACT_SNAPSHOT_SEED:-}" \
	  bash scripts/dev/local_contract_snapshot_seed.sh

local.contract-snapshot.rebuild: guard.prod.forbid local.contract-snapshot.prepare
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  LOCAL_CONTRACT_SNAPSHOT_MODULES="$(LOCAL_CONTRACT_SNAPSHOT_MODULES)" \
	  CONFIRM_LOCAL_CONTRACT_SNAPSHOT_REBUILD="$${CONFIRM_LOCAL_CONTRACT_SNAPSHOT_REBUILD:-}" \
	  bash scripts/dev/local_contract_snapshot_rebuild.sh

local.contract-snapshot.up: guard.prod.forbid local.contract-snapshot.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" up

local.contract-snapshot.down: guard.prod.forbid local.contract-snapshot.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" down

local.contract-snapshot.ps: guard.prod.forbid local.contract-snapshot.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" ps

local.contract-snapshot.logs: guard.prod.forbid local.contract-snapshot.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" logs

local.contract-snapshot.odoo-shell: guard.prod.forbid local.contract-snapshot.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" \
	  local.contract-snapshot.odoo-shell.run

# Loads the profile env through Make so RUN_ENV forwards the correct
# COMPOSE_PROJECT_NAME/COMPOSE_FILES/database identity to the shared shell
# entrypoint. Invoked only through the guarded outer target.
local.contract-snapshot.odoo-shell.run:
	@$(RUN_ENV) DB_NAME="$(DB_NAME)" bash scripts/ops/odoo_shell_exec.sh

# Read-only inventory of the historical preference sentinel row in the
# registered contract-snapshot database (sc_contract_snapshot). The tracked
# snapshot's environment-assigned ``id`` is described but never used as a
# deletion handle; resolution is always by (user_id, scope_key). Commit is
# refused and the carrier rolls back. See
# scripts/verify/local_contract_snapshot_preference_record_probe.py.
local.contract-snapshot.preference_record.probe: guard.prod.forbid local.contract-snapshot.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" \
	  local.contract-snapshot.odoo-shell < scripts/verify/local_contract_snapshot_preference_record_probe.py

local.contract-snapshot.upgrade: guard.prod.forbid local.contract-snapshot.require_env
	@test -n "$(MODULE)" || (echo "MODULE is required" >&2; exit 2)
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" \
	  MODULE="$(MODULE)" CODEX_NEED_UPGRADE=1 CODEX_MODULES="$(MODULE)" mod.upgrade

# Regenerate the contract snapshot lane against this worktree's source mount.
# Writes docs/contract/snapshots/<case>.json for every case in cases.yml; use
# CONTRACT_CASE_ONLY=<case> or CONTRACT_START_CASE=<case> to bound the run.
local.contract-snapshot.contract_export: guard.prod.forbid local.contract-snapshot.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" \
	  CONTRACT_OUTDIR="$(CONTRACT_OUTDIR)" \
	  CONTRACT_START_CASE="$(CONTRACT_START_CASE)" CONTRACT_CASE_ONLY="$(CONTRACT_CASE_ONLY)" \
	  contract.export_all

# Compare regenerated snapshots against the tracked references. Defaults to the
# full cases file; set LOCAL_CONTRACT_SNAPSHOT_CASES_FILE to a subset to bound
# the run while iterating. Set LOCAL_CONTRACT_SNAPSHOT_GATE_ARGS=--bootstrap to
# copy genuinely new baselines into the reference directory.
#
# A full matrix run is single-shot per freshly seeded profile: matrix cases
# perform writes, and my_work_complete_batch_pm declares a fixed request_id that
# leaves a durable idempotency record. Run local.contract-snapshot.rebuild (or
# discard + prepare + seed + upgrade) before a full gate run; the seed purges the
# transient run-state a dump can carry in, and refuses to run against a live
# profile.
LOCAL_CONTRACT_SNAPSHOT_CASES_FILE ?= docs/contract/cases.yml
REF_DIR ?= docs/contract/snapshots
LOCAL_CONTRACT_SNAPSHOT_AUDIT_OUTDIR ?= tmp/contract_snapshot_audit

local.contract-snapshot.gate_contract.run:
	@DB="$(DB_NAME)" CASES_FILE="$(LOCAL_CONTRACT_SNAPSHOT_CASES_FILE)" REF_DIR="$(REF_DIR)" \
	  CONTRACT_CONFIG="$(CONTRACT_CONFIG)" ODOO_CONF="$(ODOO_CONF)" \
	  scripts/contract/gate_contract.sh $(LOCAL_CONTRACT_SNAPSHOT_GATE_ARGS)

local.contract-snapshot.gate_contract: guard.prod.forbid local.contract-snapshot.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" \
	  LOCAL_CONTRACT_SNAPSHOT_CASES_FILE="$(LOCAL_CONTRACT_SNAPSHOT_CASES_FILE)" \
	  REF_DIR="$(REF_DIR)" LOCAL_CONTRACT_SNAPSHOT_GATE_ARGS="$(LOCAL_CONTRACT_SNAPSHOT_GATE_ARGS)" \
	  local.contract-snapshot.gate_contract.run

local.contract-snapshot.matrix_audit.run:
	@DB_NAME="$(DB_NAME)" CASES_FILE="$(LOCAL_CONTRACT_SNAPSHOT_CASES_FILE)" \
	  OUTDIR="$(LOCAL_CONTRACT_SNAPSHOT_AUDIT_OUTDIR)" \
	  CONTRACT_CONFIG="$(CONTRACT_CONFIG)" ODOO_CONF="$(ODOO_CONF)" \
	  bash scripts/dev/local_contract_snapshot_matrix_audit.sh

# Diagnostic only: list every case that fails to export, instead of stopping at
# the first one. The gate (local.contract-snapshot.gate_contract) stays fail-fast
# and is unchanged; this target is not evidence of a pass.
local.contract-snapshot.matrix_audit: guard.prod.forbid local.contract-snapshot.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" \
	  LOCAL_CONTRACT_SNAPSHOT_CASES_FILE="$(LOCAL_CONTRACT_SNAPSHOT_CASES_FILE)" \
	  LOCAL_CONTRACT_SNAPSHOT_AUDIT_OUTDIR="$(LOCAL_CONTRACT_SNAPSHOT_AUDIT_OUTDIR)" \
	  local.contract-snapshot.matrix_audit.run

local.contract-snapshot.discard: guard.prod.forbid local.contract-snapshot.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CONTRACT_SNAPSHOT_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  CONFIRM_LOCAL_CONTRACT_SNAPSHOT_DISCARD="$${CONFIRM_LOCAL_CONTRACT_SNAPSHOT_DISCARD:-}" \
	  bash scripts/dev/local_contract_snapshot_discard.sh

local.clean.prepare: guard.prod.forbid
	@ROOT_DIR="$(ROOT_DIR)" SOURCE_ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  TARGET_ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" bash scripts/dev/local_clean_env_prepare.sh

local.clean.up: guard.prod.forbid local.clean.prepare local.clean.frontend.prepare_output
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" up

local.clean.down: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" down

local.clean.restart: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" restart

local.clean.logs: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" READ_RUNTIME_LOG=1 \
	  bash scripts/dev/local_environment_doctor.sh clean

local.clean.frontend: guard.prod.forbid local.clean.prepare local.clean.frontend.prepare_output
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/frontend_static_build.sh

local.clean.install: guard.prod.forbid local.clean.up
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" \
	  MODULE="$(LOCAL_CLEAN_MODULES)" WITHOUT_DEMO=--without-demo=all mod.install
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory local.clean.frontend
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" restart

LOCAL_CLEAN_BACKEND_ONLY ?= 0
.PHONY: local.clean.upgrade
local.clean.upgrade: guard.prod.forbid local.clean.prepare $(if $(filter 1,$(LOCAL_CLEAN_BACKEND_ONLY)),,local.clean.up)
	@test -n "$(strip $(MODULE))" || { echo "MODULE is required for local.clean.upgrade" >&2; exit 2; }
	@if [ "$(LOCAL_CLEAN_BACKEND_ONLY)" = "1" ]; then \
	  $(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" up; \
	fi
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" \
	  CODEX_MODE=fast CODEX_NEED_UPGRADE=1 MODULE="$(MODULE)" mod.upgrade
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" restart

.PHONY: local.test.prepare local.test.up local.test.down local.test.test verify.local.test.template.bundle.orm verify.local.test.template.fixture.orm verify.changed.odoo.tests.unit verify.changed_tests.orm verify.release.business_completion.unit verify.release.business_completion.orm
local.test.prepare local.test.up local.test.down: guard.prod.forbid
	@python3 scripts/dev/local_test_runner.py $(patsubst local.test.%,%,$@) --env-file "$(LOCAL_TEST_ENV_FILE)"

local.test.test: guard.prod.forbid
	@python3 scripts/dev/local_test_runner.py test --env-file "$(LOCAL_TEST_ENV_FILE)" --module "$(MODULE)" --tags "$(TEST_TAGS)" --order "$(or $(LOCAL_TEST_ORDER),forward)" $(if $(filter 1,$(LOCAL_TEST_REUSE_DATABASE)),--reuse-database,) $(if $(filter 1,$(LOCAL_TEST_TEMPLATE_UPGRADE)),--template-upgrade,)

verify.release.business_completion.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ci/release_business_completion.py scripts/ci/test_release_business_completion.py
	@python3 scripts/ci/release_business_completion.py --check-config
	@python3 -m unittest scripts.ci.test_release_business_completion

verify.release.business_completion.orm: guard.prod.forbid
	@python3 scripts/ci/release_business_completion.py \
	  --output "$(or $(RELEASE_BUSINESS_COMPLETION_OUTPUT),.runtime/release-business-completion)"

.PHONY: verify.navigation.projection.orm
verify.navigation.projection.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_acceptance_fixture $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_core \
	  TEST_TAGS=/smart_construction_core:TestScenarioDirectInitialization,/smart_construction_core:TestProductPolicyFactAuthority
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_acceptance_fixture $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_acceptance_fixture \
	  TEST_TAGS=/smart_construction_acceptance_fixture:TestFixtureCompanyWorkProjection.test_batched_native_scene_references_match_env_ref_and_do_not_cache_deletions,/smart_construction_acceptance_fixture:TestFixtureCompanyWorkProjection.test_native_nav_enrichment_batches_xmlids_and_preserves_metadata

.PHONY: verify.payment.work_projection.orm
verify.payment.work_projection.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_acceptance_fixture $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_core \
	  TEST_TAGS=/smart_construction_core:TestPaymentRequestWorkItemService,/smart_construction_core:TestPaymentRequestAvailableActionsBackend

.PHONY: verify.material.stock_outbound.orm
verify.material.stock_outbound.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_core $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_core LOCAL_TEST_REUSE_DATABASE=1 \
	  TEST_TAGS=/smart_construction_core:TestCostFactModelV2.test_native_project_material_warehouse_issue_return_and_cost,/smart_construction_core:TestCostFactModelV2.test_project_material_return_creates_negative_operational_fact,/smart_construction_core:TestCostFactConcurrencyV2.test_concurrent_project_returns_conserve_original_issue_quantity,/smart_construction_core:TestPurchaseItemHandoff.test_mixed_receipt_authority,/smart_construction_core:TestCostFactModelV2.test_protected_material_inventory_count_uses_native_facts,/smart_construction_core:TestCostFactConcurrencyV2.test_protected_storage_orders_real_native_receipt_and_material_issue,/smart_construction_core:TestCostFactConcurrencyV2.test_material_storage_activation_drains_native_ordinary_snapshot

.PHONY: verify.local.dev.material_stock_1496
verify.local.dev.material_stock_1496: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  EXPECTED_HEAD="$(or $(EXPECTED_HEAD),$(shell git rev-parse HEAD))" \
	  bash scripts/dev/local_dev_material_stock_1496.sh

.PHONY: verify.local.dev.material_stock_1496.flow verify.local.dev.material_stock_1496.flow.run
verify.local.dev.material_stock_1496.flow: guard.prod.forbid
	@test "$(CONFIRM_MATERIAL_STOCK_1496_FLOW)" = "RUN_AUTHORIZED_SC_DEV_DEMO_1496" || \
	  (echo "CONFIRM_MATERIAL_STOCK_1496_FLOW=RUN_AUTHORIZED_SC_DEV_DEMO_1496 is required" >&2; exit 2)
	@ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_write_lease.sh "material_stock_1496_flow" -- \
	  $(MAKE) --no-print-directory verify.local.dev.material_stock_1496.flow.run \
	  CONFIRM_MATERIAL_STOCK_1496_FLOW="$(CONFIRM_MATERIAL_STOCK_1496_FLOW)"

verify.local.dev.material_stock_1496.flow.run: guard.prod.forbid local.dev.ready local.dev.write_lease.require
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  DB_NAME=sc_dev_demo COMPOSE_PROJECT_NAME=sc-local-dev PROJECT=sc-local-dev \
	  CONFIRM_MATERIAL_STOCK_1496_FLOW="$(CONFIRM_MATERIAL_STOCK_1496_FLOW)" \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/dev/local_dev_material_stock_1496_flow.py

.PHONY: verify.local.dev.material_stock_1496.readback
verify.local.dev.material_stock_1496.readback: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  DB_NAME=sc_dev_demo COMPOSE_PROJECT_NAME=sc-local-dev PROJECT=sc-local-dev \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/dev/local_dev_material_stock_1496_readback.py

verify.changed.odoo.tests.unit: guard.prod.forbid
	@python3 -m py_compile scripts/dev/changed_odoo_tests.py scripts/dev/local_test_inputs.py scripts/dev/run_changed_odoo_tests.py scripts/ci/prepare_local_test_profile.py scripts/verify/test_local_test_runner.py scripts/dev/product_test_template_archive.py scripts/verify/test_product_test_template_archive.py scripts/verify/test_changed_odoo_tests.py scripts/verify/test_local_test_inputs.py scripts/verify/test_run_changed_odoo_tests.py
	@python3 -m unittest scripts.verify.test_local_test_runner scripts.verify.test_product_test_template_archive scripts.verify.test_changed_odoo_tests scripts.verify.test_local_test_inputs scripts.verify.test_run_changed_odoo_tests

verify.changed_tests.orm: guard.prod.forbid
	@python3 scripts/dev/run_changed_odoo_tests.py

.PHONY: verify.approval.default_ownership.upgrade.orm
verify.approval.default_ownership.upgrade.orm: guard.prod.forbid
	@LOCAL_TEST_UPGRADE_SCENARIO=approval_default_ownership \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_core \
	  TEST_TAGS=/smart_construction_core:TestApprovalStepUpgrade \
	  LOCAL_TEST_REUSE_DATABASE=0

.PHONY: verify.business_foundation_ownership.orm
verify.business_foundation_ownership.orm: guard.prod.forbid
	@LOCAL_TEST_UPGRADE_SCENARIO=business_foundation_ownership \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_core \
	  TEST_TAGS=/smart_construction_core:TestBusinessFoundationOwnership,/smart_construction_core:TestProductNumberingRule,/smart_construction_core:TestDictionaryScopeDelivery \
	  LOCAL_TEST_REUSE_DATABASE=0

verify.local.test.template.bundle.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_bundle \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_core \
	  TEST_TAGS=/smart_construction_core:TestScenarioDirectInitialization

verify.local.test.template.fixture.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_acceptance_fixture \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_acceptance_fixture \
	  TEST_TAGS=/smart_construction_acceptance_fixture:TestFixtureScenarioIdentity

.PHONY: local.clean.contract_projection_cache.probe
local.clean.contract_projection_cache.probe: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" \
	  python3 scripts/verify/contract_projection_cache_runtime_probe.py \
	  --phase "$${CACHE_PROBE_PHASE:-initial}" \
	  --output "$${CACHE_PROBE_OUTPUT:-artifacts/backend/contract_projection_cache_runtime_probe.json}"

local.clean.rebuild: export LOCAL_CLEAN_PREPARE_FOR_REBUILD=1
local.clean.rebuild: guard.prod.forbid local.clean.prepare
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  CONFIRM_LOCAL_CLEAN_REBUILD="$${CONFIRM_LOCAL_CLEAN_REBUILD:-}" \
	  LOCAL_CLEAN_MODULES="$(LOCAL_CLEAN_MODULES)" bash scripts/dev/local_clean_rebuild.sh

local.clean.health: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  LOCAL_CLEAN_HEALTH_MODULES="$(LOCAL_CLEAN_HEALTH_MODULES)" \
	  bash scripts/dev/local_environment_health.sh clean

.PHONY: local.platform
local.platform: guard.prod.forbid
	@test -n "$(LOCAL_PLATFORM_ACTION)" || { echo "LOCAL_PLATFORM_ACTION is required" >&2; exit 2; }
	@python3 -m py_compile scripts/dev/local_platform_control.py
	@case "$(LOCAL_PLATFORM_ACTION)" in \
	  up|install|upgrade|rebuild) \
	    python3 scripts/dev/local_platform_control.py prepare \
	      --source-env "$(LOCAL_DEV_ENV_FILE)" --target-env "$(LOCAL_PLATFORM_ENV_FILE)"; \
	    $(MAKE) --no-print-directory local.platform.frontend ;; \
	esac
	@python3 scripts/dev/local_platform_control.py "$(LOCAL_PLATFORM_ACTION)" \
	  --source-env "$(LOCAL_DEV_ENV_FILE)" --target-env "$(LOCAL_PLATFORM_ENV_FILE)"

.PHONY: local.platform.frontend
local.platform.frontend: guard.prod.forbid
	@test -f "$(LOCAL_PLATFORM_ENV_FILE)" || { \
	  echo "local.platform.frontend: run LOCAL_PLATFORM_ACTION=prepare first" >&2; exit 2; \
	}
	@ENV=dev ENV_FILE="$(LOCAL_PLATFORM_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  FRONTEND_DIST_DIR="$(ROOT_DIR)/frontend/apps/web/dist-platform" \
	  bash scripts/dev/frontend_static_build.sh
	@python3 scripts/dev/local_platform_control.py sync-build \
	  --source-env "$(LOCAL_DEV_ENV_FILE)" --target-env "$(LOCAL_PLATFORM_ENV_FILE)"

.PHONY: local.clean.finance_fixture.ensure
local.clean.finance_fixture.ensure: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  CONFIRM_LOCAL_CLEAN_FINANCE_FIXTURE="$${CONFIRM_LOCAL_CLEAN_FINANCE_FIXTURE:-}" \
	  SC_ACCEPTANCE_FINANCE_FIXTURE_RECEIPT="$${SC_ACCEPTANCE_FINANCE_FIXTURE_RECEIPT:-}" \
	  bash scripts/dev/local_clean_finance_fixture.sh

.PHONY: local.clean.finance_e2e
local.clean.finance_e2e: guard.prod.forbid local.clean.require_env
	@EXPECTED_HEAD="$${EXPECTED_HEAD:-$${SC_SOURCE_REVISION:-}}" \
	  ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  CONFIRM_LOCAL_CLEAN_FINANCE_E2E="$${CONFIRM_LOCAL_CLEAN_FINANCE_E2E:-}" \
	  SC_ACCEPTANCE_FIXTURE_PASSWORD="$${SC_ACCEPTANCE_FIXTURE_PASSWORD:-}" \
	  bash scripts/dev/local_clean_finance_e2e.sh

.PHONY: verify.local.clean.project_create_1489
verify.local.clean.project_create_1489: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_SOURCE_REVISION="$(SC_SOURCE_REVISION)" \
	  FRONTEND_BUILD_SHA256="$(FRONTEND_BUILD_SHA256)" \
	  CONFIRM_LOCAL_CLEAN_PROJECT_CREATE_1489="$(CONFIRM_LOCAL_CLEAN_PROJECT_CREATE_1489)" \
	  SC_ACCEPTANCE_OUTPUT_DIR="$(SC_ACCEPTANCE_OUTPUT_DIR)" \
	  PROJECT_CREATE_1489_PASSWORD="$(SC_ACCEPTANCE_FIXTURE_PASSWORD)" \
	  PROVISION_LOCAL_CLEAN_PROJECT_MANAGER_1489="$(PROVISION_LOCAL_CLEAN_PROJECT_MANAGER_1489)" \
	  bash scripts/dev/local_clean_project_create_1489.sh

.PHONY: verify.local.clean.project_progress_1498
verify.local.clean.project_progress_1498: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_SOURCE_REVISION="$(SC_SOURCE_REVISION)" \
	  CONFIRM_LOCAL_CLEAN_PROJECT_PROGRESS_1498="$(CONFIRM_LOCAL_CLEAN_PROJECT_PROGRESS_1498)" \
	  SC_ACCEPTANCE_OUTPUT_DIR="$(SC_ACCEPTANCE_OUTPUT_DIR)" \
	  SC_ACCEPTANCE_FIXTURE_PASSWORD="$(SC_ACCEPTANCE_FIXTURE_PASSWORD)" \
	  bash scripts/dev/local_clean_project_progress_1498.sh

.PHONY: local.clean.entry_identity.ensure local.clean.entry_identity.verify
local.clean.entry_identity.ensure: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_clean_entry_identity.sh ensure

local.clean.entry_identity.verify: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_clean_entry_identity.sh verify

.PHONY: local.clean.dependency_fixture.ensure local.clean.dependency_fixture.verify local.clean.dependency_fixture.revoke local.clean.dependency_fixture.revoke_deactivate
local.clean.dependency_fixture.ensure: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_clean_dependency_fixture.sh ensure

local.clean.dependency_fixture.verify: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_clean_dependency_fixture.sh verify

local.clean.dependency_fixture.revoke: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_clean_dependency_fixture.sh revoke

local.clean.dependency_fixture.revoke_deactivate: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/dev/local_clean_dependency_fixture.sh revoke_deactivate

# Required feature environment plus explicitly optional lanes; strict all-profile status remains below.
.PHONY: local.env.readiness verify.local.env.readiness.unit
verify.local.env.readiness.unit: guard.prod.forbid
	@python3 -m unittest scripts/verify/test_local_environment_readiness.py

local.env.readiness: guard.prod.forbid
	@python3 scripts/dev/local_environment_readiness.py --root "$(ROOT_DIR)" \
	  --dev-env "$(LOCAL_DEV_ENV_FILE)" --sample-env "$(LOCAL_SAMPLE_ENV_FILE)" \
	  --clean-env "$(LOCAL_CLEAN_ENV_FILE)"

local.env.status: guard.prod.forbid local.platform
	@status=0; \
	if [ -f "$(LOCAL_DEV_ENV_FILE)" ]; then \
	  $(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	    bash scripts/dev/local_environment_health.sh persistent || status=1; \
	else \
	  echo "[local.env.status] feature demo environment is not prepared"; status=1; \
	fi; \
	if [ -f "$(LOCAL_SAMPLE_ENV_FILE)" ]; then \
	  $(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_SAMPLE_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	    bash scripts/dev/local_environment_health.sh sample || status=1; \
	else \
	  echo "[local.env.status] technical sample environment is not prepared"; status=1; \
	fi; \
	if [ -f "$(LOCAL_CLEAN_ENV_FILE)" ]; then \
	  $(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	    bash scripts/dev/local_environment_health.sh clean || status=1; \
	else \
	  echo "[local.env.status] clean environment is not prepared"; status=1; \
	fi; \
	exit $$status

FRONTEND_DEV_LOG ?= /tmp/sc-frontend-dev.log
FRONTEND_DEV_PID ?= /tmp/sc-frontend-dev.pid
FRONTEND_DEV_PORT ?= 5174

frontend.dev: guard.prod.forbid
	@FRONTEND_PROFILE=$${FRONTEND_PROFILE:-daily} \
	  FRONTEND_DEV_PIDFILE="$(FRONTEND_DEV_PID)" \
	  FRONTEND_DEV_LOGFILE="$(FRONTEND_DEV_LOG)" \
	  bash scripts/dev/frontend_dev_reset.sh

frontend.stop: guard.prod.forbid
	@echo "[frontend.stop] stopping frontend dev server"
	@if [ -f "$(FRONTEND_DEV_PID)" ]; then \
		pid="$$(cat "$(FRONTEND_DEV_PID)" 2>/dev/null || true)"; \
		if [ -n "$$pid" ] && kill -0 "$$pid" 2>/dev/null; then \
			kill -- "-$$pid" 2>/dev/null || kill "$$pid" 2>/dev/null || true; \
			echo "[frontend.stop] killed process-group=$$pid"; \
		fi; \
	fi
	@pids=""; \
	if command -v lsof >/dev/null 2>&1; then \
		pids="$$(lsof -tiTCP:$(FRONTEND_DEV_PORT) -sTCP:LISTEN 2>/dev/null || true)"; \
	elif command -v ss >/dev/null 2>&1; then \
		pids="$$(ss -ltnp 2>/dev/null | awk -v target=":$(FRONTEND_DEV_PORT)" '$$4 ~ target"$$" {print $$NF}' | sed -n 's/.*pid=\([0-9]\+\).*/\1/p' | sort -u)"; \
	fi; \
	if [ -n "$$pids" ]; then \
		for pid in $$pids; do kill "$$pid" 2>/dev/null || true; echo "[frontend.stop] killed listener pid=$$pid port=$(FRONTEND_DEV_PORT)"; done; \
	else \
		echo "[frontend.stop] no listener on :$(FRONTEND_DEV_PORT)"; \
	fi
	@rm -f "$(FRONTEND_DEV_PID)"

frontend.restart: guard.prod.forbid
	@FRONTEND_PROFILE=$${FRONTEND_PROFILE:-daily} \
	  FRONTEND_DEV_PIDFILE="$(FRONTEND_DEV_PID)" \
	  FRONTEND_DEV_LOGFILE="$(FRONTEND_DEV_LOG)" \
	  bash scripts/dev/frontend_dev_reset.sh
	@echo "[frontend.restart] done"

frontend.logs:
	@echo "[frontend.logs] $(FRONTEND_DEV_LOG)"
	@tail -n 120 "$(FRONTEND_DEV_LOG)" || true

FRONTEND_ACCEPTANCE_PORT ?= 5175
FRONTEND_ACCEPTANCE_BASE_URL ?= http://127.0.0.1:$(FRONTEND_ACCEPTANCE_PORT)
FRONTEND_ACCEPTANCE_DB ?= sc_frontend_acceptance
BACKEND_ACCEPTANCE_NAME ?= sc-backend-odoo-acceptance
BACKEND_ACCEPTANCE_PORT ?= 18082
BACKEND_ACCEPTANCE_DB ?= sc_frontend_acceptance
BACKEND_ACCEPTANCE_BASE_URL ?= http://127.0.0.1:$(BACKEND_ACCEPTANCE_PORT)
SC_ACCEPTANCE_RUNTIME_PROFILE ?= local
# Development/acceptance fixture login password.
# The local acceptance tenant is an isolated synthetic database, so a fixed,
# intentionally simple value keeps repeated verification reproducible instead
# of rotating a secret on every run. Override explicitly when a distinct value
# is required: `make <target> SC_ACCEPTANCE_FIXTURE_PASSWORD=<value>`.
SC_ACCEPTANCE_FIXTURE_PASSWORD_ORIGIN := $(origin SC_ACCEPTANCE_FIXTURE_PASSWORD)
SC_ACCEPTANCE_FIXTURE_PASSWORD ?= scdevpass
export SC_ACCEPTANCE_FIXTURE_PASSWORD SC_ACCEPTANCE_FIXTURE_PASSWORD_ORIGIN

acceptance.runtime.preflight: guard.prod.forbid
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh preflight

.PHONY: acceptance.runtime.login_probe
acceptance.runtime.login_probe: guard.prod.forbid
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh login-probe

.PHONY: acceptance.runtime.login_probe.internal
acceptance.runtime.login_probe.internal: guard.prod.forbid
	@test "$${SC_FRONTEND_ACCEPTANCE_RUNTIME_ENTRY:-}" = operation_entry_v1
	@python3 scripts/verify/frontend_acceptance_login_probe.py

acceptance.runtime.infrastructure.restore: guard.prod.forbid
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh infrastructure-restore

.PHONY: acceptance.runtime.baseline_recovery.audit acceptance.runtime.baseline_rebuild acceptance.runtime.carrier.discard acceptance.runtime.carrier.provision verify.acceptance.runtime.baseline_rebuild.unit verify.acceptance.runtime.tooling.unit verify.candidate.profile.unit
verify.acceptance.runtime.baseline_rebuild.unit: guard.prod.forbid verify.candidate.profile.unit verify.acceptance.artifact.unit verify.acceptance.runtime.tooling.unit

verify.acceptance.runtime.tooling.unit: guard.prod.forbid
	@bash -n scripts/dev/frontend_acceptance_baseline_rebuild.sh scripts/dev/frontend_acceptance_runtime.sh scripts/dev/frontend_acceptance_operation_entry.sh scripts/dev/frontend_acceptance_carrier_common.sh scripts/dev/frontend_acceptance_carrier_discard.sh scripts/dev/frontend_acceptance_carrier_provision.sh
	@python3 -m unittest scripts.verify.test_frontend_acceptance_baseline_rebuild scripts.verify.test_frontend_acceptance_runtime_profile scripts.verify.test_frontend_release_ci_identity scripts.verify.test_frontend_acceptance_carrier_discard scripts.verify.test_frontend_acceptance_carrier_common scripts.verify.test_frontend_acceptance_runtime_standard_profile scripts.verify.test_frontend_acceptance_candidate_guards
	@python3 scripts/verify/frontend_acceptance_environment_source_guard.py

.PHONY: verify.candidate.profile.unit
verify.candidate.profile.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/candidate_acceptance_profile.py scripts/dev/candidate_runtime_identity.py scripts/verify/test_candidate_acceptance_profile.py scripts/verify/test_candidate_runtime_identity.py scripts/verify/test_frontend_acceptance_candidate_guards.py scripts/verify/test_frontend_acceptance_runtime_profile.py
	@python3 -m unittest scripts.verify.test_candidate_acceptance_profile scripts.verify.test_candidate_runtime_identity scripts.verify.test_frontend_acceptance_candidate_guards scripts.verify.test_frontend_acceptance_runtime_profile

# P4 environment entries for the managed local acceptance carrier
# (project sc-fe-r2-p1-01). discard removes only the three declared volumes;
# provision rebuilds the declared empty infrastructure and delegates the
# database/install/upgrade steps to the existing governed provisioning script.
# Both require the exact declared identity and an explicit confirmation phrase,
# and are the governed substitute for a hand-assembled `docker compose down`.
acceptance.runtime.carrier.discard: guard.prod.forbid
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" CONFIRM_ACCEPTANCE_CARRIER_DISCARD="$${CONFIRM_ACCEPTANCE_CARRIER_DISCARD:-}" bash scripts/dev/frontend_acceptance_operation_entry.sh carrier-discard

acceptance.runtime.carrier.provision: guard.prod.forbid
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" CONFIRM_ACCEPTANCE_CARRIER_PROVISION="$${CONFIRM_ACCEPTANCE_CARRIER_PROVISION:-}" bash scripts/dev/frontend_acceptance_operation_entry.sh carrier-provision

acceptance.runtime.baseline_recovery.audit: guard.prod.forbid
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh baseline-recovery-audit

acceptance.runtime.baseline_rebuild: guard.prod.forbid
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" EXPECTED_HEAD="$(EXPECTED_HEAD)" EXPECTED_DATABASES="$(EXPECTED_DATABASES)" APPLY="$(APPLY)" CONFIRM_ACCEPTANCE_BASELINE_REBUILD="$${CONFIRM_ACCEPTANCE_BASELINE_REBUILD:-}" bash scripts/dev/frontend_acceptance_operation_entry.sh baseline-rebuild

acceptance.runtime.baseline_restore: guard.prod.forbid
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" SC_ACCEPTANCE_RESTORE_BUNDLE="$(SC_ACCEPTANCE_RESTORE_BUNDLE)" bash scripts/dev/frontend_acceptance_operation_entry.sh baseline-restore

frontend.acceptance.up: guard.prod.forbid
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh frontend-up

frontend.acceptance.down: guard.prod.forbid
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh frontend-down

frontend.acceptance.health:
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh frontend-health

backend.acceptance.up: guard.prod.forbid acceptance.artifact.verify
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh backend-up
.PHONY: backend.acceptance.replace-stale
backend.acceptance.replace-stale: guard.prod.forbid
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh backend-replace-stale
backend.acceptance.down:
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh backend-down
backend.acceptance.health:
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh backend-health
backend.acceptance.logs:
	@SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh backend-logs

backend.collection.acceptance.up: backend.acceptance.up
backend.collection.acceptance.down: backend.acceptance.down
frontend.collection.acceptance.up: frontend.acceptance.up
frontend.collection.acceptance.down: frontend.acceptance.down

ACCEPTANCE_BASE_URL ?= http://127.0.0.1:$(NGINX_PORT)
ACCEPTANCE_PROBE_OUTPUT ?= artifacts/backend/dev_acceptance_release_probe.json
# The daily/dev profile probes a different declared runtime than the acceptance
# instance. Keep its probe output separate so a daily run can never overwrite the
# instance receipt the acceptance lanes consume.
DAILY_ACCEPTANCE_PROBE_OUTPUT ?= artifacts/backend/daily_dev_acceptance_probe.json
ACCEPTANCE_LOGIN ?=
ACCEPTANCE_PASSWORD ?=
ACCEPTANCE_NAV_MIN_ACTIONS ?=
ACCEPTANCE_NAV_MAX_ACTIONS ?=
ACCEPTANCE_NAV_FORBIDDEN_LABELS ?=
ACCEPTANCE_NAV_REQUIRED_PATHS ?=
ACCEPTANCE_NAV_REQUIRED_ACTIONS ?=
ACCEPTANCE_CONTRACT_DECLARATION ?= config/acceptance/backend_contract_instance_v1.json
ACCEPTANCE_RECORD_RESOLUTION ?= artifacts/backend/acceptance_record_identity.json
ACCEPTANCE_CONTRACT_RESOLVER ?= scripts/verify/frontend_delivery_hardening_runtime_ids.py
ACCEPTANCE_CONTRACT_RESOLVER_KEY ?= FRONTEND_DELIVERY_HARDENING_TARGETS_JSON
# Daily development runtime carries the governed acceptance fixture (owner
# authorized 2026-10-04) so the readonly probe can produce an exact-instance
# backend contract receipt from the runtime it measures. This is a separate
# declared scope; the isolated sc_frontend_acceptance guard is unchanged.
DAILY_DEV_ACCEPTANCE_DB ?= $(shell python3 -c 'import json; entry=json.load(open("config/ops/daily_runtime_entry.v1.json")); duties=json.load(open("config/ops/daily_runtime_database_duties.v1.json"))["duties"]; serving=entry["public_entry"]["serving_duty"]; print(next(row["database"] for row in duties if row["duty"] == serving))')
DAILY_ACCEPTANCE_CONTRACT_DECLARATION ?= config/acceptance/backend_contract_instance_daily_v1.json
ACCEPTANCE_CONTRACT_PASSWORD ?= $(SC_ACCEPTANCE_FIXTURE_PASSWORD)
ACCEPTANCE_PROBE_CONTRACT_ONLY ?= 0
DAILY_ACCEPTANCE_REQUIRE_CONTRACT ?= 1
DAILY_ACCEPTANCE_FIXTURE_CONFIRM ?= ENSURE_DAILY_DEV_ACCEPTANCE_FIXTURE
DAILY_ACCEPTANCE_EXPECTED_SHA ?= $(or $(ACCEPTANCE_TARGET_SHA),$(shell git rev-parse HEAD))
DAILY_ACCEPTANCE_BUSINESS_DUTY ?= $(shell python3 -c 'import json; print(json.load(open("config/ops/daily_runtime_entry.v1.json"))["public_entry"]["serving_duty"])')
DAILY_ACCEPTANCE_MIGRATION_ARTIFACT_ROOT ?= /mnt/artifacts/backend
# The accepted navigation action count is only determinate once a concrete role
# is locked.  The daily lane declares its principal role and resolves the count
# for that role from the versioned contract surface (never pinned here), so a
# contracted surface iteration is a data change while a delivered/contract or
# role-identity disagreement still fails the probe.
DAILY_ACCEPTANCE_NAV_MIN_ACTIONS ?= $(shell python3 scripts/verify/acceptance_action_count.py)
DAILY_ACCEPTANCE_NAV_MAX_ACTIONS ?= $(shell python3 scripts/verify/acceptance_action_count.py)
DAILY_ACCEPTANCE_NAV_PRINCIPAL_ROLE ?= $(shell python3 scripts/verify/acceptance_action_count.py --role)
DAILY_ACCEPTANCE_NAV_FORBIDDEN_LABELS ?= $(shell python3 -c 'import json; print(",".join(json.load(open("config/frontend/acceptance_environments_v1.json", encoding="utf-8"))["profiles"]["daily"]["navigation_policy"]["forbidden_labels"]))')
DAILY_ACCEPTANCE_NAV_REQUIRED_PATHS ?= $(shell python3 -c 'import json; print(",".join(json.load(open("config/frontend/acceptance_environments_v1.json", encoding="utf-8"))["profiles"]["daily"]["navigation_policy"]["required_paths"]))')
DAILY_ACCEPTANCE_ROLE_SCOPED_NAVIGATION ?= 0
DAILY_PRODUCT_NAVIGATION_PRODUCT_KEY ?= construction.standard

verify.dev.acceptance.release: guard.prod.forbid check-compose-project check-compose-env
	@$(RUN_ENV) SC_ACCEPTANCE_EXPECTED_SHA="$$(git rev-parse HEAD)" DB_NAME=$(DB_NAME) ACCEPTANCE_BACKUP_DIR="$(ACCEPTANCE_BACKUP_DIR)" ACCEPTANCE_BASE_URL="$(ACCEPTANCE_BASE_URL)" ACCEPTANCE_LOGIN="$(ACCEPTANCE_LOGIN)" ACCEPTANCE_PASSWORD="$(ACCEPTANCE_PASSWORD)" ACCEPTANCE_NAV_MIN_ACTIONS="$(ACCEPTANCE_NAV_MIN_ACTIONS)" ACCEPTANCE_NAV_MAX_ACTIONS="$(ACCEPTANCE_NAV_MAX_ACTIONS)" ACCEPTANCE_NAV_FORBIDDEN_LABELS="$(ACCEPTANCE_NAV_FORBIDDEN_LABELS)" ACCEPTANCE_NAV_REQUIRED_PATHS="$(ACCEPTANCE_NAV_REQUIRED_PATHS)" ACCEPTANCE_NAV_REQUIRED_ACTIONS="$(ACCEPTANCE_NAV_REQUIRED_ACTIONS)" ACCEPTANCE_PROBE_OUTPUT="$(ACCEPTANCE_PROBE_OUTPUT)" python3 scripts/ops/dev_acceptance_release_probe.py
	@if [ "$(ACCEPTANCE_PROBE_CONTRACT_ONLY)" != "1" ]; then ACCEPTANCE_PROBE_OUTPUT="$(ACCEPTANCE_PROBE_OUTPUT)" python3 scripts/verify/dev_acceptance_release_probe_schema_guard.py; fi

.PHONY: verify.daily_dev.acceptance.readonly.probe
verify.daily_dev.acceptance.readonly.probe: ACCEPTANCE_PROBE_OUTPUT := $(DAILY_ACCEPTANCE_PROBE_OUTPUT)
verify.daily_dev.acceptance.readonly.probe: guard.prod.forbid
	@test -n "$(ACCEPTANCE_TARGET_SHA)" || (echo "explicit ACCEPTANCE_TARGET_SHA is required"; exit 2)
	@SC_ACCEPTANCE_PROFILE=daily SC_ACCEPTANCE_FRONTEND_URL="$(ACCEPTANCE_BASE_URL)" SC_ACCEPTANCE_DATABASE="$(DB_NAME)" node scripts/verify/frontend_acceptance_environment_cli.mjs --tool daily-release-probe --operation readonly --expected-sha "$(ACCEPTANCE_TARGET_SHA)" --login "$(ACCEPTANCE_LOGIN)" --api-url "$(ACCEPTANCE_BASE_URL)"
	@test -n "$$ACCEPTANCE_LOGIN" -a -n "$$ACCEPTANCE_PASSWORD" || (echo "daily readonly credentials must be supplied through environment"; exit 2)
	@SC_ACCEPTANCE_EXPECTED_SHA="$(ACCEPTANCE_TARGET_SHA)" DB_NAME="$(DB_NAME)" ACCEPTANCE_BASE_URL="$(ACCEPTANCE_BASE_URL)" ACCEPTANCE_NAV_MIN_ACTIONS="$(DAILY_ACCEPTANCE_NAV_MIN_ACTIONS)" ACCEPTANCE_NAV_MAX_ACTIONS="$(DAILY_ACCEPTANCE_NAV_MAX_ACTIONS)" ACCEPTANCE_NAV_FORBIDDEN_LABELS="$(DAILY_ACCEPTANCE_NAV_FORBIDDEN_LABELS)" ACCEPTANCE_NAV_REQUIRED_PATHS="$(DAILY_ACCEPTANCE_NAV_REQUIRED_PATHS)" ACCEPTANCE_NAV_REQUIRED_ACTIONS="" ACCEPTANCE_NAV_PRINCIPAL_ROLE="$(DAILY_ACCEPTANCE_NAV_PRINCIPAL_ROLE)" ACCEPTANCE_ROLE_SCOPED_NAVIGATION="$(DAILY_ACCEPTANCE_ROLE_SCOPED_NAVIGATION)" ACCEPTANCE_CONTRACT_DECLARATION="$(DAILY_ACCEPTANCE_CONTRACT_DECLARATION)" ACCEPTANCE_RECORD_RESOLUTION="$(ACCEPTANCE_RECORD_RESOLUTION)" ACCEPTANCE_CONTRACT_PASSWORD="$(ACCEPTANCE_CONTRACT_PASSWORD)" ACCEPTANCE_REQUIRE_CONTRACT="$(DAILY_ACCEPTANCE_REQUIRE_CONTRACT)" ACCEPTANCE_PROBE_OUTPUT="$(ACCEPTANCE_PROBE_OUTPUT)" python3 scripts/ops/dev_acceptance_release_probe.py
	@ACCEPTANCE_PROBE_OUTPUT="$(ACCEPTANCE_PROBE_OUTPUT)" python3 scripts/verify/dev_acceptance_release_probe_schema_guard.py

# --- daily development acceptance fixture lane -------------------------------
# Root-cause locks for the daily fixture lane. The P0 platform fix keeps the
# superuser has_group pass-through out of Odoo's public/portal audience markers;
# the fixture fix freezes its own payment execution without weakening the model
# guard. Both run against the registered local.dev profile and the real modules.
.PHONY: verify.smart_core.res_users_audience_group.orm verify.smart_core.principal_group_request_scope.orm verify.smart_core.relation_entry_publication.orm verify.acceptance_fixture.execution_freeze.orm verify.contract.project_ledger_entry_carrier.orm
verify.smart_core.res_users_audience_group.orm: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_core TEST_TAGS=res_users_audience_group test.safe

# Real-cursor request-scope lock for principal group XMLID memoization. This
# on-demand lane uses the disposable local.test/sc_test profile and never
# reuses a persistent development or acceptance database.
verify.smart_core.principal_group_request_scope.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_core TEST_TAGS=principal_group_request_scope_orm

# Root-cause lock for the P0 relation-open projection: a declared relation open
# entry must be a published (menu_id, action_id) pair from the same authority as
# navigation.route_authority, never a natively visible but unpublished menu.
verify.smart_core.relation_entry_publication.orm: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_core TEST_TAGS=relation_entry_override test.safe

# The module this lane pins is listed in forbidden_implicit_modules: it is only
# ever installed on the managed acceptance carrier. Selecting the tag on
# local.dev matched nothing and still exited zero, so the registered lane now
# runs where the module actually exists and its tests actually execute.
verify.acceptance_fixture.execution_freeze.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory acceptance.frontend.fixture_orm

# Carrier lock for the single project-center record entry: 项目台账 is the one
# permission/contract-driven project record surface, and the retired 项目信息编辑
# entry's complete composition must be provably carried into it (every field and
# button of the retired form, plus the 提交立项 button advertising exactly the
# groups the model method enforces). This binds declaration to behaviour at the
# owning layer instead of relying on selector strings.
verify.contract.project_ledger_entry_carrier.orm: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_construction_core TEST_TAGS=core_extension_v2_finalize test.safe

# Governed report/apply entry for the unified ledger field-overlay repair. The
# ledger is the single project-center record entry, so its runtime contract must
# render the composition its authoritative native form declares; a stale legacy
# ui.form.field.policy overlay from the retired 项目信息编辑 era suppressed
# project_code. This entry reports/repairs an already-deployed database
# through the registered compose project and DB_NAME binding.
.PHONY: verify.project.ledger.field_overlay.repair.unit project.ledger.field_overlay.repair
verify.project.ledger.field_overlay.repair.unit: guard.prod.forbid
	@python3 -m py_compile \
	  scripts/ops/repair_project_ledger_field_overlay.py \
	  addons/smart_construction_core/services/project_ledger_field_overlay_repair.py
project.ledger.field_overlay.repair: guard.prod.forbid check-compose-project check-compose-env verify.project.ledger.field_overlay.repair.unit
	@PROJECT_LEDGER_OVERLAY_ACTION="$${PROJECT_LEDGER_OVERLAY_ACTION:-report}" \
	  $(MAKE) --no-print-directory odoo.shell.exec < scripts/ops/repair_project_ledger_field_overlay.py

# The fixture carrier and its deterministic records are provisioned in the daily
# runtime database through the governed entries below. Both write entries require
# an explicit confirmation and bind DB_NAME=sc_demo; the contract resolution
# artifact is bound to the served runtime SHA and never to a local HEAD guess.
.PHONY: verify.daily_dev.acceptance_fixture.unit daily.dev.acceptance_fixture.ensure daily.dev.acceptance_contract.resolve
verify.daily_dev.acceptance_fixture.unit: guard.prod.forbid
	@bash -n scripts/dev/daily_dev_acceptance_fixture.sh
	@python3 -m py_compile \
	  addons/smart_construction_acceptance_fixture/tools/frontend_productization_fixture.py \
	  scripts/ops/dev_acceptance_release_probe.py \
	  scripts/verify/test_daily_acceptance_fixture_lane.py
	@python3 -m unittest scripts.verify.test_daily_acceptance_fixture_lane

daily.dev.acceptance_fixture.ensure: guard.prod.forbid
	@test "$(DB_NAME)" = "$(DAILY_DEV_ACCEPTANCE_DB)" || { echo "[DENY] daily dev acceptance fixture requires DB_NAME=$(DAILY_DEV_ACCEPTANCE_DB) (got $(DB_NAME))"; exit 3; }
	@test "$${CONFIRM_DAILY_DEV_ACCEPTANCE_FIXTURE:-}" = "$(DAILY_ACCEPTANCE_FIXTURE_CONFIRM)" || { echo "daily dev acceptance fixture confirmation is required"; exit 2; }
	@$(MAKE) --no-print-directory mod.install MODULE=smart_construction_acceptance_fixture
	@$(RUN_ENV) DB_NAME="$(DAILY_DEV_ACCEPTANCE_DB)" SC_ACCEPTANCE_FIXTURE_PASSWORD="$${SC_ACCEPTANCE_FIXTURE_PASSWORD:-}" bash scripts/dev/daily_dev_acceptance_fixture.sh

daily.dev.acceptance_contract.resolve: guard.prod.forbid
	@test -n "$(ACCEPTANCE_TARGET_SHA)" || (echo "explicit ACCEPTANCE_TARGET_SHA is required"; exit 2)
	@test -f "$(DAILY_ACCEPTANCE_CONTRACT_DECLARATION)" || (echo "[DENY] daily contract declaration missing: $(DAILY_ACCEPTANCE_CONTRACT_DECLARATION)"; exit 3)
	@set -eu; \
	served="$$(python3 -c 'import json,sys,urllib.request; print(json.load(urllib.request.urlopen(sys.argv[1], timeout=20)).get("git_sha",""))' "$(ACCEPTANCE_BASE_URL)/api/runtime-version")"; \
	test "$$served" = "$(ACCEPTANCE_TARGET_SHA)" || { echo "[DENY] daily served_sha=$$served != ACCEPTANCE_TARGET_SHA=$(ACCEPTANCE_TARGET_SHA)"; exit 4; }; \
	target_output="$$( $(RUN_ENV) DB_NAME="$(DAILY_DEV_ACCEPTANCE_DB)" SC_ENVIRONMENT=dev SC_ALLOW_DEMO_DATA=1 SC_ACCEPTANCE_FIXTURE_SCOPE=daily_dev bash scripts/ops/odoo_shell_exec.sh < $(ACCEPTANCE_CONTRACT_RESOLVER) 2>&1 )" || { printf '%s\n' "$$target_output"; exit 1; }; \
	payload="$$(printf '%s\n' "$$target_output" | sed -n 's/^$(ACCEPTANCE_CONTRACT_RESOLVER_KEY)=//p' | tail -n 1)"; \
	test -n "$$payload" || { printf '%s\n' "$$target_output"; echo "daily record identity payload missing"; exit 2; }; \
	mkdir -p "$$(dirname "$(ACCEPTANCE_RECORD_RESOLUTION)")"; \
	RESOLVED="$$payload" RESOLVED_SHA="$(ACCEPTANCE_TARGET_SHA)" PRODUCER="$(ACCEPTANCE_CONTRACT_RESOLVER)" python3 -c 'import json,os; payload=json.loads(os.environ["RESOLVED"]); envelope={"schema":"acceptance.record_identity_resolution.v1","producer":os.environ["PRODUCER"],"expected_sha":os.environ["RESOLVED_SHA"],"targets":payload}; open("$(ACCEPTANCE_RECORD_RESOLUTION)","w",encoding="utf-8").write(json.dumps(envelope,ensure_ascii=False,indent=2,sort_keys=True)+"\n")'; \
	echo "[daily.dev.acceptance_contract.resolve] wrote $(ACCEPTANCE_RECORD_RESOLUTION) sha=$$served"

.PHONY: verify.dev.acceptance.release.schema.guard
verify.dev.acceptance.release.schema.guard: guard.prod.forbid
	@python3 -m py_compile scripts/verify/dev_acceptance_release_probe_schema_guard.py
	@ACCEPTANCE_PROBE_OUTPUT="$(ACCEPTANCE_PROBE_OUTPUT)" python3 scripts/verify/dev_acceptance_release_probe_schema_guard.py

.PHONY: verify.dev.acceptance.record_identity.resolve verify.dev.acceptance.contract
verify.dev.acceptance.record_identity.resolve: guard.prod.forbid check-compose-project check-compose-env
	@set -eu; \
	resolved_sha="$(if $(ACCEPTANCE_TARGET_SHA),$(ACCEPTANCE_TARGET_SHA),$$(git rev-parse HEAD))"; \
	target_output="$$( SC_FRONTEND_RELEASE_CI_ENTRY=1 SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" bash scripts/dev/frontend_acceptance_operation_entry.sh delivery-hardening-runtime-ids 2>&1 )" || { printf '%s\n' "$$target_output"; exit 1; }; \
	payload="$$(printf '%s\n' "$$target_output" | sed -n 's/^$(ACCEPTANCE_CONTRACT_RESOLVER_KEY)=//p' | tail -n 1)"; \
	test -n "$$payload" || { printf '%s\n' "$$target_output"; echo "record identity resolution payload missing"; exit 2; }; \
	mkdir -p "$$(dirname "$(ACCEPTANCE_RECORD_RESOLUTION)")"; \
	RESOLVED="$$payload" RESOLVED_SHA="$$resolved_sha" PRODUCER="$(ACCEPTANCE_CONTRACT_RESOLVER)" python3 -c 'import json,os; payload=json.loads(os.environ["RESOLVED"]); targets=payload; envelope={"schema":"acceptance.record_identity_resolution.v1","producer":os.environ["PRODUCER"],"expected_sha":os.environ["RESOLVED_SHA"],"targets":targets}; open("$(ACCEPTANCE_RECORD_RESOLUTION)","w",encoding="utf-8").write(json.dumps(envelope,ensure_ascii=False,indent=2,sort_keys=True)+"\n")'; \
	echo "[verify.dev.acceptance.record_identity.resolve] wrote $(ACCEPTANCE_RECORD_RESOLUTION) sha=$$resolved_sha"

verify.dev.acceptance.contract: guard.prod.forbid
	@test -f "$(ACCEPTANCE_RECORD_RESOLUTION)" || (echo "governed record identity resolution required: make verify.dev.acceptance.record_identity.resolve (or retain the existing artifact)"; exit 2)
	@SC_ACCEPTANCE_EXPECTED_SHA="$(if $(ACCEPTANCE_TARGET_SHA),$(ACCEPTANCE_TARGET_SHA),$$(git rev-parse HEAD))" DB_NAME=$(FRONTEND_ACCEPTANCE_DB) ACCEPTANCE_BASE_URL="$(ACCEPTANCE_BASE_URL)" ACCEPTANCE_LOGIN="$(ACCEPTANCE_LOGIN)" ACCEPTANCE_PASSWORD="$(ACCEPTANCE_PASSWORD)" ACCEPTANCE_CONTRACT_DECLARATION="$(ACCEPTANCE_CONTRACT_DECLARATION)" ACCEPTANCE_RECORD_RESOLUTION="$(ACCEPTANCE_RECORD_RESOLUTION)" ACCEPTANCE_REQUIRE_CONTRACT=1 ACCEPTANCE_PROBE_OUTPUT="$(ACCEPTANCE_PROBE_OUTPUT)" python3 scripts/ops/dev_acceptance_release_probe.py $(if $(filter 1,$(ACCEPTANCE_PROBE_CONTRACT_ONLY)),--contract-only,)
	@if [ "$(ACCEPTANCE_PROBE_CONTRACT_ONLY)" != "1" ]; then ACCEPTANCE_PROBE_OUTPUT="$(ACCEPTANCE_PROBE_OUTPUT)" python3 scripts/verify/dev_acceptance_release_probe_schema_guard.py; fi

release.dev.acceptance.publish: guard.prod.forbid check-compose-project check-compose-env verify.frontend.build verify.user_confirmed.formal_surface.locked verify.dev.acceptance.release
	@echo "[release.dev.acceptance.publish] PASS base_url=$(ACCEPTANCE_BASE_URL) db=$(DB_NAME) artifact=$(ACCEPTANCE_PROBE_OUTPUT)"

.PHONY: verify.daily_dev.acceptance.formal_surface verify.daily_dev.acceptance.release
# The daily host serves two duties in separate compose projects.  These entries
# keep the local single-stack release target intact for its own profile, while
# binding the daily checks to the declared serving duty and the shared entry
# declaration.  No local frontend build or local compose service is involved.
.PHONY: verify.daily_dev.acceptance.formal_surface.unit
verify.daily_dev.acceptance.formal_surface.unit: guard.prod.forbid
	@python3 -m py_compile \
	  scripts/verify/formal_action_runtime_drift_audit.py \
	  scripts/verify/test_formal_action_runtime_drift_audit.py \
	  scripts/verify/user_formal_field_module_boundary_audit.py
	@python3 scripts/verify/test_formal_action_runtime_drift_audit.py

verify.daily_dev.acceptance.formal_surface: guard.prod.forbid verify.daily.runtime.entry verify.formal_product_field_purity verify.formal_surface.transition_field_audit verify.formal_entry_metadata.source_contract verify.daily_dev.acceptance.formal_surface.unit
	@python3 -m py_compile \
	  scripts/ops/daily_runtime_duty_odoo_shell.py \
	  scripts/verify/user_formal_field_module_boundary_audit.py
	@python3 scripts/ops/daily_runtime_duty_odoo_shell.py \
	  --duty "$(DAILY_ACCEPTANCE_BUSINESS_DUTY)" \
	  --env MIGRATION_ARTIFACT_ROOT="$(DAILY_ACCEPTANCE_MIGRATION_ARTIFACT_ROOT)" \
	  < scripts/verify/user_formal_field_module_boundary_audit.py

verify.daily_dev.acceptance.release: guard.prod.forbid
	@SC_ACCEPTANCE_EXPECTED_SHA="$(DAILY_ACCEPTANCE_EXPECTED_SHA)" \
	  DB_NAME="$(DAILY_DEV_ACCEPTANCE_DB)" \
	  ACCEPTANCE_BACKUP_DIR="$(ACCEPTANCE_BACKUP_DIR)" \
	  ACCEPTANCE_BASE_URL="$(ACCEPTANCE_BASE_URL)" \
	  ACCEPTANCE_LOGIN="$(ACCEPTANCE_LOGIN)" \
	  ACCEPTANCE_PASSWORD="$(ACCEPTANCE_PASSWORD)" \
	  ACCEPTANCE_NAV_MIN_ACTIONS="$(ACCEPTANCE_NAV_MIN_ACTIONS)" \
	  ACCEPTANCE_NAV_MAX_ACTIONS="$(ACCEPTANCE_NAV_MAX_ACTIONS)" \
	  ACCEPTANCE_NAV_FORBIDDEN_LABELS="$(ACCEPTANCE_NAV_FORBIDDEN_LABELS)" \
	  ACCEPTANCE_NAV_REQUIRED_PATHS="$(ACCEPTANCE_NAV_REQUIRED_PATHS)" \
	  ACCEPTANCE_NAV_REQUIRED_ACTIONS="$(ACCEPTANCE_NAV_REQUIRED_ACTIONS)" \
	  ACCEPTANCE_PROBE_OUTPUT="$(ACCEPTANCE_PROBE_OUTPUT)" \
	  python3 scripts/ops/dev_acceptance_release_probe.py
	@if [ "$(ACCEPTANCE_PROBE_CONTRACT_ONLY)" != "1" ]; then \
	  ACCEPTANCE_PROBE_OUTPUT="$(ACCEPTANCE_PROBE_OUTPUT)" \
	  python3 scripts/verify/dev_acceptance_release_probe_schema_guard.py; \
	fi

release.daily_dev.acceptance.publish: ACCEPTANCE_NAV_MIN_ACTIONS := $(DAILY_ACCEPTANCE_NAV_MIN_ACTIONS)
release.daily_dev.acceptance.publish: ACCEPTANCE_NAV_MAX_ACTIONS := $(DAILY_ACCEPTANCE_NAV_MAX_ACTIONS)
release.daily_dev.acceptance.publish: ACCEPTANCE_NAV_PRINCIPAL_ROLE := $(DAILY_ACCEPTANCE_NAV_PRINCIPAL_ROLE)
release.daily_dev.acceptance.publish: ACCEPTANCE_NAV_FORBIDDEN_LABELS := $(DAILY_ACCEPTANCE_NAV_FORBIDDEN_LABELS)
release.daily_dev.acceptance.publish: ACCEPTANCE_NAV_REQUIRED_PATHS := $(DAILY_ACCEPTANCE_NAV_REQUIRED_PATHS)
release.daily_dev.acceptance.publish: DAILY_RUNTIME_EXPECTED_SHA := $(DAILY_ACCEPTANCE_EXPECTED_SHA)
release.daily_dev.acceptance.publish: guard.prod.forbid verify.daily_dev.acceptance.env.guard env.matrix.check verify.daily_dev.runtime_repo.clean verify.daily_dev.product_menu_release_gate.guard daily.runtime.entry.verify verify.daily_dev.acceptance.formal_surface verify.daily_dev.acceptance.release
	@echo "[release.daily_dev.acceptance.publish] PASS base_url=$(ACCEPTANCE_BASE_URL) db=$(DB_NAME) head=$$(git rev-parse --short HEAD)"

DAILY_PRODUCT_NAVIGATION_DUTY ?=

release.daily_product_navigation.snapshot: guard.prod.forbid
	@test "$(ENV)" = "dev" || { echo "daily product navigation snapshot requires ENV=dev" >&2; exit 2; }
	@test -n "$(DAILY_PRODUCT_NAVIGATION_DUTY)" || { echo "daily product navigation snapshot requires a duty" >&2; exit 2; }
	@test -n "$(DAILY_PRODUCT_NAVIGATION_PRODUCT_KEY)" || { echo "daily product navigation snapshot requires a declared product key" >&2; exit 2; }
	@test "$${CONFIRM_DAILY_PRODUCT_NAVIGATION_SNAPSHOT:-}" = "RELEASE_EXACT_DAILY_PRODUCT_NAVIGATION" || { echo "daily product navigation snapshot confirmation is required" >&2; exit 2; }
	@CONFIRM_DAILY_DUTY_EDITION_RELEASE=RELEASE_DECLARED_EDITION_INTO_DAILY_DUTY \
	  python3 scripts/ops/daily_runtime_duty_edition_release.py publish \
	    --duty "$(DAILY_PRODUCT_NAVIGATION_DUTY)" \
	    --product-key "$(DAILY_PRODUCT_NAVIGATION_PRODUCT_KEY)" \
	    --emit-refresh-json

# Refresh every published product snapshot from the locked contract. One command
# owns the whole published face so a baseline change and its runtime snapshot can
# never be separated into two manual steps again.
release.daily_product_navigation.refresh: guard.prod.forbid
	@test "$${CONFIRM_DAILY_PRODUCT_NAVIGATION_SNAPSHOT:-}" = "RELEASE_EXACT_DAILY_PRODUCT_NAVIGATION" || { echo "daily product navigation refresh requires CONFIRM_DAILY_PRODUCT_NAVIGATION_SNAPSHOT=RELEASE_EXACT_DAILY_PRODUCT_NAVIGATION" >&2; exit 2; }
	@test -n "$(strip $(PRODUCT_MENU_CATALOG_PRODUCT_KEYS))" || { echo "daily product navigation refresh requires the duty's declared product scope" >&2; exit 2; }
	@set -e; for key in $$(printf '%s' "$(PRODUCT_MENU_CATALOG_PRODUCT_KEYS)" | tr ',' ' '); do \
	  $(MAKE) --no-print-directory release.daily_product_navigation.snapshot DAILY_PRODUCT_NAVIGATION_PRODUCT_KEY="$$key"; \
	done

# Converge then prove in one governed run: refresh the snapshots from the locked
# contract, reload the served runtime (the worker caches the published route
# authority), then run the daily release-gate guard over the full product scope.
release.daily_product_navigation.converge: guard.prod.forbid
	@$(MAKE) --no-print-directory release.daily_product_navigation.refresh
	@python3 scripts/ops/daily_runtime_duty_odoo_shell.py --duty "$(DAILY_PRODUCT_NAVIGATION_DUTY)" --database "$(DB_NAME)" --restart
	@$(MAKE) --no-print-directory verify.daily_dev.product_menu_release_gate.guard

prod.restart.safe: guard.prod.danger check-compose-project check-compose-env
	@$(RUN_ENV) bash scripts/dev/restart.sh

prod.restart.full: guard.prod.danger check-compose-project check-compose-env
	@$(RUN_ENV) bash scripts/dev/down.sh
	@$(RUN_ENV) bash scripts/dev/up.sh

deploy.prod.sim.oneclick: guard.prod.forbid check-compose-project check-compose-env gate.compose.config
	@$(RUN_ENV) COMPOSE_FILES="-f $(COMPOSE_FILE_BASE) -f docker-compose.prod-sim.yml" bash scripts/deploy/prod_sim_oneclick.sh

.PHONY: dev.rebuild
dev.rebuild: guard.codex.fast.noheavy guard.prod.forbid check-compose-project check-compose-env gate.compose.config
	@$(RUN_ENV) bash scripts/dev/down.sh || true
	@$(RUN_ENV) bash scripts/dev/up.sh
	@$(MAKE) db.reset
	@$(MAKE) demo.reset DB=$(DB_NAME)
	@echo "[dev.rebuild] done"

.PHONY: odoo.recreate odoo.logs odoo.exec
odoo.recreate: check-compose-project check-compose-env
	@echo "[odoo.recreate] service=$(ODOO_SERVICE)"
	@$(RUN_ENV) $(COMPOSE_BASE) up -d --force-recreate $(ODOO_SERVICE)
odoo.logs: check-compose-project check-compose-env
	@$(RUN_ENV) $(COMPOSE_BASE) logs --tail=200 $(ODOO_SERVICE)
odoo.exec: check-compose-project check-compose-env
	@$(RUN_ENV) $(COMPOSE_BASE) exec -T $(ODOO_SERVICE) bash

.PHONY: local.clean.view_structure_baseline local.clean.view_structure_gate local.clean.view_carrier_export local.clean.view_carrier_gate local.clean.view_normalized_map_gate local.clean.view_capability_ledger_gate
local.clean.view_structure_baseline: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" contract.view_structure.baseline

local.clean.view_structure_gate: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" gate.contract.view_structure

local.clean.view_carrier_export: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" contract.view_carrier.export

local.clean.view_carrier_gate: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" gate.contract.view_carrier

local.clean.view_normalized_map_gate: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" gate.contract.native_view_normalized_map

local.clean.view_capability_ledger_gate: guard.prod.forbid local.clean.require_env
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" gate.contract.view_capability_ledger

# ======================================================

.PHONY: local.dev.menu_facts.snapshot
local.dev.menu_facts.snapshot: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/verify/local_dev_menu_fact_snapshot.py

.PHONY: local.dev.scenario_tick.run demo.scenario_tick.run
local.dev.scenario_tick.run: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  demo.scenario_tick.run

demo.scenario_tick.run: guard.prod.forbid check-compose-env
	@$(RUN_ENV) bash scripts/ops/odoo_shell_exec.sh < scripts/verify/local_dev_scenario_tick_run.py

.PHONY: local.dev.experience_reset.plan demo.experience_reset.plan
local.dev.experience_reset.plan: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  demo.experience_reset.plan

demo.experience_reset.plan: guard.prod.forbid check-compose-env
	@$(RUN_ENV) bash scripts/ops/odoo_shell_exec.sh < scripts/verify/local_dev_experience_reset_plan.py

.PHONY: local.dev.native_projection.audit
local.dev.native_projection.audit: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/verify/local_dev_native_projection_audit.py

.PHONY: local.clean.frontend.prepare_output
local.clean.frontend.prepare_output: guard.prod.forbid local.clean.prepare
	@$(LOCAL_ENV_ISOLATE) ROOT_DIR="$(ROOT_DIR)" ENV_FILE="$(LOCAL_CLEAN_ENV_FILE)" \
	  bash scripts/dev/local_clean_frontend_output_prepare.sh

.PHONY: local.dev.data_scope.inventory
local.dev.data_scope.inventory: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/verify/local_dev_data_scope_inventory.py

# Local-dev-only governed onboarding (owner ruling 2026-10-14, Option 1):
# the demo environment's main company IS the first onboarded business company,
# so onboarding retires its bootstrap carrier marker and writes ONE registration
# row. No business row changes company. Without the confirmation it is read-only.
.PHONY: local.dev.data_space.onboard
local.dev.data_space.onboard: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  SC_CONFIRM_DATA_SPACE_ONBOARDING="$${SC_CONFIRM_DATA_SPACE_ONBOARDING:-}" \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/ops/onboard_local_dev_demo_data_space.py

# Onboarding owns the operator identity realm, but an Odoo module upgrade
# reloads the demo user data while post_init_hook does not run again. This is
# the governed, idempotent reconcile entry for that case; read-only by default.
.PHONY: local.dev.data_space.enroll_identities
local.dev.data_space.enroll_identities: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  SC_CONFIRM_DATA_SPACE_IDENTITY_ENROLLMENT="$${SC_CONFIRM_DATA_SPACE_IDENTITY_ENROLLMENT:-}" \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/ops/enroll_local_dev_demo_data_space_identities.py

.PHONY: local.dev.demo.data_space.onboarding.plan
local.dev.demo.data_space.onboarding.plan: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/verify/local_dev_demo_data_space_onboarding_plan.py

.PHONY: local.dev.payroll.data_scope.readiness
local.dev.payroll.data_scope.readiness: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/verify/local_dev_payroll_data_scope_readiness.py

.PHONY: local.dev.data_scope.ceiling.readiness
local.dev.data_scope.ceiling.readiness: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/verify/local_dev_data_scope_ceiling_readiness.py

# Read-only ownership readiness: fail when an existing business owner is not
# onboarded. Explicit diagnostic, not a retired development migration hook.
.PHONY: local.dev.business_data.ownership.readiness
local.dev.business_data.ownership.readiness: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  SC_EXPECTED_DB="$${SC_EXPECTED_DB:-sc_dev_demo}" \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/verify/business_data_ownership_readiness.py

# Registered verify alias for the run index: the real-principal lock on the
# installed data-purpose ceiling behind every declared ``source_bounded`` model,
# pinned to the fixed test tag so a run that collects zero tests cannot pass.
.PHONY: verify.local.dev.source_bounded_data_space_rules.orm
verify.local.dev.source_bounded_data_space_rules.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_construction_core TEST_TAGS="source_bounded_data_space_rules" local.dev.test

# Registered verify alias for the run index: business-data
# ownership gate, on real companies and the real registration authority, pinned
# to the fixed test tag so a run that collects zero tests cannot pass.
.PHONY: verify.local.dev.business_data_ownership.orm
verify.local.dev.business_data_ownership.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_construction_core TEST_TAGS="data_space_business_data_ownership" local.dev.test

# Registered verify alias for the run index: the environment data-space
# onboarding boundary (both onboarding shapes, the carrier refusal and the
# customer-role refusal) on the real registration authority, pinned to the fixed
# test tag so a run that collects zero tests cannot pass.
.PHONY: verify.local.dev.data_space_boundary.orm
verify.local.dev.data_space_boundary.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_core TEST_TAGS="data_space_boundary" local.dev.test

# Registered verify alias for the run index: the per-principal delivery lock on
# sc.dictionary startup scope (global/company/role), pinned to the fixed test tag
# so a run that collects zero tests cannot pass.
.PHONY: verify.local.dev.dictionary_scope_delivery.orm
verify.local.dev.dictionary_scope_delivery.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_core TEST_TAGS="dictionary_scope_delivery" local.dev.test

# Registered verify alias for the run index: the real-principal lock on platform
# database governance (lifecycle entries, independent maintenance approval, and
# the never-a-business-data-grant boundary), pinned to the fixed test tag so a
# run that collects zero tests cannot pass.
.PHONY: verify.local.dev.platform_database_governance.orm
verify.local.dev.platform_database_governance.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_core TEST_TAGS="platform_database_governance,selection_reflection_metadata" local.dev.test

# Onboarding must produce a readable data space: the operator identity realm is
# enrolled with the registration, never assembled per user in demo data.
.PHONY: verify.local.dev.data_space_identity_enrollment.orm
verify.local.dev.data_space_identity_enrollment.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_core TEST_TAGS="data_space_identity_enrollment" local.dev.test

# The data-space ceiling must read membership facts, not `has_group`: that
# helper is `tools.ormcache`d, so an out-of-band writer (odoo shell, cron, ops
# script) that never signals cache invalidation leaves a long-lived worker
# denying an authorized operator and serving a revoked one. The deployed daily
# runtime returned 403 for an enrolled operator exactly this way. Pinned to the
# fixed test tag so a run that collects zero tests cannot pass.
.PHONY: verify.local.dev.data_space_uncached_membership.orm
verify.local.dev.data_space_uncached_membership.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_core TEST_TAGS="data_space_uncached_membership" local.dev.test

# Exact current-fact regressions for the native ir.rule domain cache. The
# broader implementation classes carry unrelated baseline failures; these
# selectors execute the two method witnesses in disposable local.test clones
# without upgrading a persistent development database.
.PHONY: verify.data_space.rule_domain_cache.orm
verify.data_space.rule_domain_cache.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_core $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_core \
	  TEST_TAGS=/smart_core:TestDataSpaceUncachedMembership.test_native_rule_domain_cache_tracks_out_of_band_grant

.PHONY: verify.project.rule_domain_cache.orm
verify.project.rule_domain_cache.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_core $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_core \
	  TEST_TAGS=/smart_construction_core:TestSourceBoundedDataSpaceRules.test_project_rule_domain_cache_tracks_out_of_band_identity_grant

# Owner-authorized independent control/target rehearsal. Never uses local.dev DBs.
.PHONY: platform.database.rehearsal.prepare platform.database.rehearsal.preflight platform.database.rehearsal.exercise platform.database.rehearsal.continue platform.database.rehearsal.export platform.database.rehearsal.readback platform.database.rehearsal.recover platform.database.rehearsal.cleanup
platform.database.rehearsal.prepare platform.database.rehearsal.preflight platform.database.rehearsal.exercise platform.database.rehearsal.continue platform.database.rehearsal.export platform.database.rehearsal.readback platform.database.rehearsal.recover platform.database.rehearsal.cleanup: guard.prod.forbid
	@python3 scripts/ops/platform_database_rehearsal.py $(lastword $(subst ., ,$@)) $(if $(filter 1,$(PLATFORM_DATABASE_REHEARSAL_OPENING_QUEUE)),--opening-queue,)

.PHONY: verify.platform.namespace.register.unit verify.platform.namespace.enrollment.evidence.unit verify.platform.namespace.enrollment.evidence
verify.platform.namespace.register.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/platform_namespace_register.py scripts/ops/test_platform_namespace_register.py
	@python3 -m unittest scripts.ops.test_platform_namespace_register

verify.platform.namespace.enrollment.evidence.unit: guard.prod.forbid
	@python3 -m py_compile scripts/verify/platform_namespace_enrollment_evidence.py scripts/verify/test_platform_namespace_enrollment_evidence.py
	@python3 -m unittest scripts.verify.test_platform_namespace_enrollment_evidence

verify.platform.namespace.enrollment.evidence: guard.prod.forbid verify.platform.namespace.enrollment.evidence.unit
	@python3 scripts/verify/platform_namespace_enrollment_evidence.py

.PHONY: verify.local.dev.demo_action_roles.orm
verify.local.dev.demo_action_roles.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_construction_demo TEST_TAGS="demo_action_roles" local.dev.test

.PHONY: verify.local.dev.demo_loaded_chains.orm
verify.local.dev.demo_loaded_chains.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_construction_demo TEST_TAGS="demo_loaded_chains" local.dev.test

.PHONY: verify.local.dev.demo_usage_foundation_master_data.orm
verify.local.dev.demo_usage_foundation_master_data.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_construction_demo TEST_TAGS="demo_usage_foundation_master_data" local.dev.test

.PHONY: verify.local.dev.demo_usage_foundation_approval.orm
verify.local.dev.demo_usage_foundation_approval.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_construction_demo TEST_TAGS="demo_usage_foundation_approval" local.dev.test

.PHONY: verify.local.dev.baseline_readiness.orm
verify.local.dev.baseline_readiness.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_construction_demo TEST_TAGS="demo_baseline_readiness" local.dev.test

.PHONY: verify.local.dev.golden_chain.orm
verify.local.dev.golden_chain.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_construction_demo TEST_TAGS="demo_golden_chain" local.dev.test

.PHONY: verify.local.dev.api_scenario.orm
verify.local.dev.api_scenario.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_construction_demo TEST_TAGS="demo_api_scenario" local.dev.test

.PHONY: verify.local.dev.scenario_tick.orm
verify.local.dev.scenario_tick.orm: guard.prod.forbid
	@$(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  MODULE=smart_construction_demo TEST_TAGS="demo_scenario_tick" local.dev.test

# Unit guard for the bounded runtime-performance observation carrier. It runs the
# probe against a fake environment: no database, no runtime write, no browser.
.PHONY: verify.local.dev.runtime.performance.unit
verify.local.dev.runtime.performance.unit: guard.prod.forbid
	@python3 -m py_compile scripts/verify/local_dev_runtime_performance.py scripts/verify/test_local_dev_runtime_performance.py
	@python3 -m py_compile scripts/verify/local_dev_runtime_permission_probe.py scripts/verify/test_local_dev_runtime_permission_probe.py
	@python3 scripts/verify/test_local_dev_runtime_performance.py
	@python3 -m unittest scripts.verify.test_local_dev_runtime_permission_probe

.PHONY: local.dev.runtime.performance.observe
local.dev.runtime.performance.observe: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ODOO_SHELL_RUN_ISOLATED=1 \
	  PRODUCT_PERFORMANCE_MODE="$(if $(PRODUCT_PERFORMANCE_MODE),$(PRODUCT_PERFORMANCE_MODE),observe)" \
	  PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID="$(PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID)" \
	  PRODUCT_PERFORMANCE_V2_SHA256="$$(sha256sum addons/smart_core/handlers/ui_contract_v2.py | awk '{print $$1}')" \
	  PRODUCT_PERFORMANCE_UI_SHA256="$$(sha256sum addons/smart_core/handlers/ui_contract.py | awk '{print $$1}')" \
	  PRODUCT_PERFORMANCE_ASSEMBLER_SHA256="$$(sha256sum addons/smart_core/app_config_engine/services/assemblers/page_assembler.py | awk '{print $$1}')" \
	  PRODUCT_PERFORMANCE_DISPATCHER_SHA256="$$(sha256sum addons/smart_core/app_config_engine/services/dispatchers/action_dispatcher.py | awk '{print $$1}')" \
	  PRODUCT_PERFORMANCE_PREFERENCE_SHA256="$$(sha256sum addons/smart_core/handlers/user_view_preference.py | awk '{print $$1}')" \
	  PRODUCT_PERFORMANCE_REQUEST_CASE="$(if $(PRODUCT_PERFORMANCE_REQUEST_CASE),$(PRODUCT_PERFORMANCE_REQUEST_CASE),web_startup)" \
	  PRODUCT_PERFORMANCE_STAGE_PROBE_RELATIONS="$(PRODUCT_PERFORMANCE_STAGE_PROBE_RELATIONS)" \
	  PRODUCT_PERFORMANCE_SCENE_SHA256="$$(sha256sum addons/smart_core/governance/scene_normalizer.py | awk '{print $$1}')" \
	  PRODUCT_PERFORMANCE_MENU_SHA256="$$(sha256sum addons/smart_core/delivery/menu_service.py | awk '{print $$1}')" \
	  PRODUCT_PERFORMANCE_HANDLER_SHA256="$$(sha256sum addons/smart_core/handlers/system_init.py | awk '{print $$1}')" \
	  PRODUCT_PERFORMANCE_MENU_CONFIG_SHA256="$$(sha256sum addons/smart_core/app_config_engine/models/app_nav_config.py | awk '{print $$1}')" \
	  $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  odoo.shell.exec < scripts/verify/local_dev_runtime_performance.py

.PHONY: local.dev.runtime.performance.browser
local.dev.runtime.performance.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  PRODUCT_PERFORMANCE_BROWSER_SCOPE="$(if $(PRODUCT_PERFORMANCE_BROWSER_SCOPE),$(PRODUCT_PERFORMANCE_BROWSER_SCOPE),login)" \
	  bash scripts/verify/local_dev_runtime_performance_browser.sh

.PHONY: local.dev.runtime.startup_fact_reuse.probe
local.dev.runtime.startup_fact_reuse.probe: guard.prod.forbid local.dev.ready
	@python3 -m py_compile scripts/verify/local_dev_runtime_startup_fact_reuse_probe.py
	@$(LOCAL_ENV_ISOLATE) ODOO_SHELL_RUN_ISOLATED=1 \
	  PRODUCT_PERFORMANCE_STARTUP_FACT_REUSE_MODE="$(if $(STARTUP_FACT_REUSE_MODE),$(STARTUP_FACT_REUSE_MODE),candidate)" \
	  PRODUCT_PERFORMANCE_STARTUP_FACT_REUSE_PROFILE="$(if $(STARTUP_FACT_REUSE_PROFILE),$(STARTUP_FACT_REUSE_PROFILE),counter)" \
	  PRODUCT_PERFORMANCE_STARTUP_FACT_REUSE_SAMPLES="$(if $(STARTUP_FACT_REUSE_SAMPLES),$(STARTUP_FACT_REUSE_SAMPLES),4)" \
	  $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  odoo.shell.exec < scripts/verify/local_dev_runtime_startup_fact_reuse_probe.py

.PHONY: verify.system.init.scene_ready.runtime_replay
verify.system.init.scene_ready.runtime_replay: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_extract_system_init_scene_ready_replay
	@mkdir -p .runtime/system-init-scene-ready-replay
	@set -o pipefail; \
	  LOCAL_TEST_TEMPLATE_MODULE=smart_construction_acceptance_fixture \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_acceptance_fixture \
	  TEST_TAGS=/smart_construction_acceptance_fixture:TestSystemInitSceneReadyResponseCapture \
	  2>&1 | tee .runtime/system-init-scene-ready-replay/capture.log
	@receipt="$$(sed -n 's/^\[local.test\] receipt=//p' \
	    .runtime/system-init-scene-ready-replay/capture.log | tail -n 1)"; \
	  test -n "$$receipt"; \
	  test -f "$$receipt"; \
	  python3 scripts/verify/extract_system_init_scene_ready_replay.py \
	    --expected-head "$$(git rev-parse HEAD)" \
	    --receipt "$$receipt" \
	    --output .runtime/system-init-scene-ready-replay/responses.json
	@frontend/apps/web/node_modules/.bin/esbuild frontend/apps/web/scripts/system_init_scene_ready_response_replay.ts --bundle --platform=node --format=esm --define:import.meta.env={} --alias:vue=$(ROOT_DIR)/frontend/apps/web/node_modules/vue/dist/vue.runtime.esm-bundler.js --outfile=/tmp/system-init-scene-ready-response-replay.mjs >/dev/null
	@SYSTEM_INIT_REPLAY_INPUT=$(ROOT_DIR)/.runtime/system-init-scene-ready-replay/responses.json \
	  SYSTEM_INIT_REPLAY_SUMMARY=$(ROOT_DIR)/.runtime/system-init-scene-ready-replay/summary.json \
	  node /tmp/system-init-scene-ready-response-replay.mjs

# Read-only proof that declared admin-surface actions reach the published route
# authority with ``entry_target`` instead of a model-name inference. See
# scripts/verify/local_dev_runtime_entry_target_probe.py.
.PHONY: local.dev.runtime.entry_target.probe
local.dev.runtime.entry_target.probe: guard.prod.forbid local.dev.ready
	@python3 -m py_compile scripts/verify/local_dev_runtime_entry_target_probe.py
	@python3 scripts/verify/test_local_dev_runtime_entry_target_probe.py
	@$(LOCAL_ENV_ISOLATE) ODOO_SHELL_RUN_ISOLATED=1 \
	  $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  odoo.shell.exec < scripts/verify/local_dev_runtime_entry_target_probe.py

# Read-only cache-identity probe for the R2 relation-demand boundary: where the
# R2 methods run relative to the persisted runtime-source write, and whether the
# persisted source token covers the affected code identity. Rollback-only writes,
# commit refused; see scripts/verify/local_dev_runtime_cache_identity_probe.py.
.PHONY: local.dev.runtime.cache_identity.probe
local.dev.runtime.cache_identity.probe: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ODOO_SHELL_RUN_ISOLATED=1 \
	  PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID="$(PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID)" \
	  $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  odoo.shell.exec < scripts/verify/local_dev_runtime_cache_identity_probe.py

# Read-only preference-record inventory for R5: which ``sc.user.view.preference``
# rows exist on the governed runtime, who owns each one, and what the tracked
# snapshot's ``id`` claim resolves to today -- always by (user, scope_key), never
# by the snapshot id. Commit is refused; no product code, schema, fixture or ACL
# change; no row is written or deleted; see
# scripts/verify/local_dev_runtime_preference_record_probe.py.
.PHONY: local.dev.runtime.preference_record.probe
local.dev.runtime.preference_record.probe: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ODOO_SHELL_RUN_ISOLATED=1 \
	  $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  odoo.shell.exec < scripts/verify/local_dev_runtime_preference_record_probe.py

# Read-only permission-gate attribution probe for R4: splits the controller
# ``permission`` segment into its real sub-phases and separates the process-first
# initialization cost from the per-request cost, on the registered demo finance
# principal and the observed action. Commit is refused; no product code, schema,
# fixture or ACL change; see scripts/verify/local_dev_runtime_permission_probe.py.
.PHONY: local.dev.runtime.permission.probe
local.dev.runtime.permission.probe: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ODOO_SHELL_RUN_ISOLATED=1 \
	  PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID="$(PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID)" \
	  PRODUCT_PERFORMANCE_PERMISSION_CARRIER="$(PRODUCT_PERFORMANCE_PERMISSION_CARRIER)" \
	  $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  odoo.shell.exec < scripts/verify/local_dev_runtime_permission_probe.py

# Read-only bounded contract-request observation for R5: one fixed identity and
# one fixed ui.contract.v2 request repeated for a real distribution, with an
# explicit hot/variant/cold split, the router dispatch_* segments, SQL counts
# a copy.deepcopy profile, an inner attribution of authority_and_cache_lookup
# and a paired garbage-collection control group for one-off pauses. Commit is
# refused; no product code, schema, fixture or ACL change; see
# scripts/verify/local_dev_runtime_contract_request_probe.py.
.PHONY: local.dev.runtime.contract_request.probe
local.dev.runtime.contract_request.probe: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ODOO_SHELL_RUN_ISOLATED=1 \
	  PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID="$(PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID)" \
	  $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  odoo.shell.exec < scripts/verify/local_dev_runtime_contract_request_probe.py

# Read-only per-request allocation attribution: on one fixed identity and one
# fixed ui.contract.v2 request it separates the real generation-0/1/2
# distribution (gc enabled) from a nesting-aware net-container attribution over
# a curated set of existing callables (gc disabled), so the residual hot-request
# allocation volume is located instead of inferred. Commit is refused; no
# product code, schema, fixture or ACL change; see
# scripts/verify/local_dev_runtime_allocation_attribution_probe.py.
.PHONY: local.dev.runtime.allocation_attribution.probe
local.dev.runtime.allocation_attribution.probe: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ODOO_SHELL_RUN_ISOLATED=1 \
	  PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID="$(PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID)" \
	  $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  odoo.shell.exec < scripts/verify/local_dev_runtime_allocation_attribution_probe.py

# Read-only role-dimension contract observation: the same fixed ui.contract.v2
# request under several declared demo principals, so the contract identity and
# the visible relation surface are shown to vary by role, per-role first/cold/
# hot costs are separated from the process-first cost, and a role without the
# capability is refused explicitly instead of via an empty contract. Commit is
# refused; no product code, schema, fixture or ACL change; see
# scripts/verify/local_dev_runtime_contract_role_matrix_probe.py.
.PHONY: local.dev.runtime.contract_role_matrix.probe
local.dev.runtime.contract_role_matrix.probe: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ODOO_SHELL_RUN_ISOLATED=1 \
	  PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID="$(PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID)" \
	  $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  odoo.shell.exec < scripts/verify/local_dev_runtime_contract_role_matrix_probe.py

# Uninstrumented record-form repeat probe: no SQL, deepcopy or GC wrappers, so
# the measured dispatch is the product path rather than the attribution probe's
# own graph walk. Same registered principal and record for first/hot repeats.
# Commit is refused; no product code, schema, fixture or ACL change; see
# scripts/verify/local_dev_runtime_record_form_probe.py.
.PHONY: local.dev.runtime.record_form.probe
local.dev.runtime.record_form.probe: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ODOO_SHELL_RUN_ISOLATED=1 \
	  PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID="$(PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID)" \
	  $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  odoo.shell.exec < scripts/verify/local_dev_runtime_record_form_probe.py

# Runtime proof that the assembled-cache key/token move when the principal loses
# a group or a policy definition changes. Writes happen inside savepoints and are
# rolled back; commit is refused. See
# scripts/verify/local_dev_runtime_projection_cache_identity_probe.py.
.PHONY: local.dev.runtime.projection_cache_identity.probe
local.dev.runtime.projection_cache_identity.probe: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ODOO_SHELL_RUN_ISOLATED=1 \
	  $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  odoo.shell.exec < scripts/verify/local_dev_runtime_projection_cache_identity_probe.py

# P4 system performance baseline. One bounded capture on the registered
# sc-local-dev / sc_dev_demo profile; reuses the existing governed probes and
# normalizes their payloads once into artifacts/backend/system_performance_baseline.json
# and docs/ops/audit/system_performance_baseline.md. It starts no environment and
# never writes product code; missing identity is reported as an explicit gap.
# PRODUCT_PERFORMANCE_BASELINE_SOURCES selects the bounded capture set, for example
# "sla,observe" (default) or "sla,observe,contract_profile,contract_request,permission,cache_identity".
.PHONY: local.dev.runtime.performance.baseline
local.dev.runtime.performance.baseline: guard.prod.forbid local.dev.ready
	@if [ "$(DB_NAME)" != "sc_dev_demo" ] || [ "$(COMPOSE_PROJECT_NAME)" != "sc-local-dev" ]; then \
	  echo "❌ baseline capture requires the registered sc-local-dev/sc_dev_demo profile"; \
	  exit 2; \
	fi
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  MAKE="$(MAKE)" PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID="$(PRODUCT_PERFORMANCE_PREFERENCE_ACTION_ID)" \
	  PRODUCT_PERFORMANCE_BASELINE_SOURCES="$(if $(PRODUCT_PERFORMANCE_BASELINE_SOURCES),$(PRODUCT_PERFORMANCE_BASELINE_SOURCES),sla,observe)" \
	  PRODUCT_PERFORMANCE_BASELINE_STRICT="$(PRODUCT_PERFORMANCE_BASELINE_STRICT)" \
	  PRODUCT_PERFORMANCE_BASELINE_REUSE_UNCHANGED="$(PRODUCT_PERFORMANCE_BASELINE_REUSE_UNCHANGED)" \
	  bash scripts/verify/local_dev_performance_baseline.sh

# Non-zero unit tests for the baseline normalizer: positive cases must reach a
# complete baseline; negative cases must register a gap or fail closed.
.PHONY: verify.system.performance.baseline.unit
verify.system.performance.baseline.unit: guard.prod.forbid
	@python3 -m py_compile scripts/verify/system_performance_baseline.py scripts/verify/test_system_performance_baseline.py scripts/verify/local_dev_runtime_contract_role_matrix_probe.py scripts/verify/local_dev_runtime_record_form_probe.py scripts/verify/test_local_dev_runtime_record_form_probe.py scripts/verify/local_dev_runtime_projection_cache_identity_probe.py scripts/ops/local_dev_performance_identity.py addons/smart_core/core/system_init_request_context.py addons/smart_core/tests/test_system_init_request_context.py
	@python3 -m unittest scripts.verify.test_system_performance_baseline scripts.verify.test_local_dev_runtime_record_form_probe
	@python3 addons/smart_core/tests/test_system_init_request_context.py

# Candidate view metadata is changed only inside a rollback-only shell transaction.
.PHONY: local.dev.user_permission.rehearsal
local.dev.user_permission.rehearsal: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  ODOO_SHELL_RUN_ISOLATED=1 SC_ACCEPTANCE_USER_PERMISSION_REHEARSE=1 \
	  SC_ACCEPTANCE_USER_PERMISSION_SOURCE_SHA256="$$(sha256sum addons/smart_construction_core/views/support/runtime_user_management_views.xml | cut -d ' ' -f 1)" \
	  bash -c 'source "$$ROOT_DIR/scripts/common/env.sh"; exec bash "$$ROOT_DIR/scripts/ops/odoo_shell_exec.sh"' < scripts/verify/user_permission_view_contract_boundary_guard.py

.PHONY: verify.local.dev.system_parameter.browser
verify.local.dev.system_parameter.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/local_dev_system_parameter_browser.sh

.PHONY: verify.local.dev.system_parameter.mutation
verify.local.dev.system_parameter.mutation: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_PARAMETER_SCENARIO="$(or $(SC_PARAMETER_SCENARIO),payment_terms)" bash scripts/verify/local_dev_system_parameter_browser.sh --mutation

.PHONY: verify.local.dev.system_parameter.denial
verify.local.dev.system_parameter.denial: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/local_dev_system_parameter_browser.sh --denial

.PHONY: verify.local.dev.readiness.browser verify.local.dev.readiness.readback
verify.local.dev.readiness.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  READINESS_CASE_KEYS="$(READINESS_CASE_KEYS)" bash scripts/verify/local_dev_readiness_browser.sh

verify.local.dev.readiness.readback: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/local_dev_readiness_browser.sh --readback

.PHONY: verify.local.dev.enterprise_configuration.consumer.unit verify.local.dev.enterprise_configuration.consumer verify.local.dev.enterprise_configuration.consumer.run
verify.local.dev.enterprise_configuration.consumer.unit: guard.prod.forbid
	@node --test --test-reporter=tap scripts/verify/local_dev_enterprise_configuration_consumer.test.mjs
	@bash -n scripts/verify/local_dev_enterprise_configuration_consumer.sh
	@node --check scripts/verify/local_dev_enterprise_configuration_consumer.mjs

verify.local.dev.enterprise_configuration.consumer: guard.prod.forbid local.dev.ready verify.local.dev.enterprise_configuration.consumer.unit
	@if [ "$(ENTERPRISE_READ_ONLY)" = "1" ]; then \
	  $(MAKE) verify.local.dev.enterprise_initialization.readonly; \
	else \
	  ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_write_lease.sh "enterprise_configuration_consumer" -- \
	    $(MAKE) --no-print-directory verify.local.dev.enterprise_configuration.consumer.run C02_SCENARIO_ONLY="$(C02_SCENARIO_ONLY)"; \
	fi

verify.local.dev.enterprise_configuration.consumer.run: guard.prod.forbid local.dev.ready verify.local.dev.enterprise_configuration.consumer.unit local.dev.write_lease.require
	@RUNTIME_CANDIDATE_SHA="$${C02_RUNTIME_CANDIDATE_SHA:-$$(git -C $(ROOT_DIR) rev-parse HEAD)}"; \
	  CANDIDATE_GIT_HEAD="$$RUNTIME_CANDIDATE_SHA" \
	  CONFIRM_LOCAL_DEV_CANDIDATE_FRONTEND=SERVE_FROZEN_LOCAL_DEV_CANDIDATE \
	  $(MAKE) --no-print-directory local.dev.candidate.frontend.health
	@RUNTIME_CANDIDATE_SHA="$${C02_RUNTIME_CANDIDATE_SHA:-$$(git -C $(ROOT_DIR) rev-parse HEAD)}"; \
	  $(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_ENVIRONMENT=dev CANDIDATE_GIT_HEAD="$$RUNTIME_CANDIDATE_SHA" \
	  TEST_TOOL_GIT_HEAD="$$(git -C $(ROOT_DIR) rev-parse HEAD)" \
	  CONFIG_ADMIN_LOGIN="$${SC_CONFIG_ADMIN_LOGIN:?SC_CONFIG_ADMIN_LOGIN is required}" \
	  CONFIG_ADMIN_USER_ID="$${SC_CONFIG_ADMIN_USER_ID:?SC_CONFIG_ADMIN_USER_ID is required}" \
	  CONFIG_COMPANY_ID="$${SC_CONFIG_COMPANY_ID:?SC_CONFIG_COMPANY_ID is required}" \
	  SCENARIO_ONLY="$(C02_SCENARIO_ONLY)" \
	  bash scripts/verify/local_dev_enterprise_configuration_consumer.sh

.PHONY: verify.local.dev.capability.browser verify.local.dev.capability.readback
verify.local.dev.capability.browser: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  CAPABILITY_CASE_KEYS="$(CAPABILITY_CASE_KEYS)" CAPABILITY_NAVIGATION_KEYS="$(CAPABILITY_NAVIGATION_KEYS)" bash scripts/verify/local_dev_capability_browser.sh

verify.local.dev.capability.readback: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/local_dev_capability_browser.sh --readback

.PHONY: verify.native_advisory_draft.orm
verify.native_advisory_draft.orm:
	@$(MAKE) --no-print-directory local.dev.test MODULE=smart_construction_core TEST_TAGS=native_advisory_draft

.PHONY: verify.feedback_evaluation.rt.http.orm verify.feedback_evaluation.rt.restore verify.feedback_evaluation.rt.http
verify.feedback_evaluation.rt.http.orm:
	@$(MAKE) --no-print-directory local.dev.test MODULE=smart_construction_core TEST_TAGS=feedback_evaluation_rt_http

verify.feedback_evaluation.rt.restore:
	@$(MAKE) --no-print-directory local.dev.test MODULE=smart_construction_core TEST_TAGS=feedback_evaluation_rt_restore

verify.feedback_evaluation.rt.http:
	@PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify/feedback_evaluation_rt_http.py

.PHONY: acceptance.feedback.runtime.bundle acceptance.deployment.postverify.bundle
# Explicit runtime/deployment responsibilities; never prerequisites of Quick.
acceptance.feedback.runtime.bundle: guard.prod.forbid
	@$(MAKE) --no-print-directory verify.company_project_refund.feedback.config_preview
	@$(MAKE) --no-print-directory verify.company_project_refund.feedback.http.evidence
	@$(MAKE) --no-print-directory verify.feedback_evaluation.rt.http
	@$(MAKE) --no-print-directory verify.frontend.company_project_refund.feedback.rt.browser
	@$(MAKE) --no-print-directory verify.frontend.feedback_evaluation.rt.browser

acceptance.deployment.postverify.bundle: guard.prod.forbid
	@$(MAKE) --no-print-directory verify.daily.runtime.entry.identity.readonly

.PHONY: local.test.baseline
local.test.baseline: guard.prod.forbid
	@python3 -m scripts.verify.test_baseline_contract --orm --output .runtime/test-baseline/orm

.PHONY: verify.local.dev.workspace.feedback
verify.local.dev.workspace.feedback: guard.prod.forbid local.dev.ready local.dev.entry_identity.verify local.dev.candidate.frontend.health
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  bash scripts/verify/local_dev_workspace_feedback.sh

.PHONY: verify.local.dev.workspace.feedback.orm
verify.local.dev.workspace.feedback.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.dev.test MODULE=smart_construction_core \
	  TEST_TAGS=workspace_processing_feedback,company_project_refund_feedback_orm

.PHONY: verify.local.dev.cost.feedback verify.local.dev.cost.feedback.orm
verify.local.dev.cost.feedback: guard.prod.forbid local.dev.ready local.dev.entry_identity.verify local.dev.candidate.frontend.health
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_FEEDBACK_SCOPE=cost bash scripts/verify/local_dev_workspace_feedback.sh

verify.local.dev.cost.feedback.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.dev.test MODULE=smart_construction_core \
	  TEST_TAGS=cost_processing_feedback,workspace_processing_feedback,company_project_refund_feedback_orm

.PHONY: verify.local.dev.conditioned.feedback.orm
verify.local.dev.conditioned.feedback.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_core \
	  $(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core \
	  TEST_TAGS=conditioned_processing_feedback,cost_processing_feedback,workspace_processing_feedback,company_project_refund_feedback_orm

.PHONY: verify.local.dev.conditioned.feedback
verify.local.dev.conditioned.feedback: guard.prod.forbid local.dev.ready local.dev.entry_identity.verify local.dev.candidate.frontend.health
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_FEEDBACK_SCOPE=conditioned bash scripts/verify/local_dev_workspace_feedback.sh

.PHONY: verify.local.dev.usability
verify.local.dev.usability: guard.prod.forbid local.dev.ready local.dev.entry_identity.verify local.dev.candidate.frontend.health
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_FEEDBACK_SCOPE=usability SC_FEEDBACK_ACTOR="$(or $(SC_FEEDBACK_ACTOR),demo_full)" bash scripts/verify/local_dev_workspace_feedback.sh

.PHONY: verify.local.dev.create_authority
verify.local.dev.create_authority: guard.prod.forbid local.dev.ready local.dev.entry_identity.verify local.dev.candidate.frontend.health
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_FEEDBACK_SCOPE=create-authority bash scripts/verify/local_dev_workspace_feedback.sh

.PHONY: verify.local.dev.certificate
verify.local.dev.certificate: guard.prod.forbid local.dev.ready local.dev.entry_identity.verify local.dev.candidate.frontend.health
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_FEEDBACK_SCOPE=certificate SC_CERTIFICATE_MENUS="$(or $(SC_CERTIFICATE_MENUS),356,708)" bash scripts/verify/local_dev_workspace_feedback.sh

.PHONY: verify.local.dev.analysis
verify.local.dev.analysis: guard.prod.forbid local.dev.ready local.dev.entry_identity.verify local.dev.candidate.frontend.health
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_FEEDBACK_SCOPE=analysis SC_ANALYSIS_VIEWS="$(or $(SC_ANALYSIS_VIEWS),pivot,graph)" bash scripts/verify/local_dev_workspace_feedback.sh

.PHONY: verify.local.dev.payroll
verify.local.dev.payroll: guard.prod.forbid local.dev.ready local.dev.entry_identity.verify local.dev.candidate.frontend.health
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_FEEDBACK_SCOPE=payroll bash scripts/verify/local_dev_workspace_feedback.sh

.PHONY: verify.local.dev.native_child.draft verify.local.dev.native_child.syntax
verify.local.dev.native_child.syntax: guard.prod.forbid
	@node --check scripts/verify/local_dev_workspace_feedback.mjs
	@bash -n scripts/verify/local_dev_workspace_feedback.sh

verify.local.dev.native_child.draft: guard.prod.forbid verify.local.dev.native_child.syntax local.dev.ready local.dev.entry_identity.verify local.dev.candidate.frontend.health
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_FEEDBACK_SCOPE=native-child bash scripts/verify/local_dev_workspace_feedback.sh

.PHONY: verify.local.dev.journal.draft
verify.local.dev.journal.draft: guard.prod.forbid local.dev.ready local.dev.entry_identity.verify local.dev.candidate.frontend.health
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_FEEDBACK_SCOPE=journal-draft bash scripts/verify/local_dev_workspace_feedback.sh

.PHONY: verify.local.dev.journal.save verify.local.dev.journal.save.run verify.local.dev.journal.save.policy
verify.local.dev.journal.save.policy: guard.prod.forbid
	@node --test scripts/verify/test_local_dev_journal_save_policy.mjs
	@python3 scripts/verify/test_local_dev_journal_recovery.py
	@bash -n scripts/verify/local_dev_workspace_feedback.sh
	@node --check scripts/verify/local_dev_workspace_feedback.mjs
verify.local.dev.journal.save: guard.prod.forbid verify.local.dev.journal.save.policy
	@ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_write_lease.sh "journal-draft-save" -- $(MAKE) --no-print-directory verify.local.dev.journal.save.run
verify.local.dev.journal.save.run: guard.prod.forbid local.dev.ready local.dev.entry_identity.verify local.dev.candidate.frontend.health local.dev.write_lease.require
	@test "$(CONFIRM_LOCAL_DEV_JOURNAL_SAVE)" = "CREATE_READBACK_CLEANUP_ONE_DRAFT"
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_LOCAL_DEV_WRITE_LEASE_TOKEN="$(SC_LOCAL_DEV_WRITE_LEASE_TOKEN)" CONFIRM_LOCAL_DEV_JOURNAL_SAVE="$(CONFIRM_LOCAL_DEV_JOURNAL_SAVE)" \
	  SC_FEEDBACK_ACTOR="$(or $(SC_FEEDBACK_ACTOR),demo_full)" SC_FEEDBACK_EXPECTED_UID="$(or $(SC_FEEDBACK_EXPECTED_UID),40)" SC_FEEDBACK_SCOPE=journal-save bash scripts/verify/local_dev_workspace_feedback.sh

.PHONY: local.dev.journal.recovery local.dev.journal.recovery.run
local.dev.journal.recovery: guard.prod.forbid
	@ROOT_DIR="$(ROOT_DIR)" bash scripts/dev/local_dev_write_lease.sh "journal-owned-recovery" -- $(LOCAL_ENV_ISOLATE) $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" local.dev.journal.recovery.run
local.dev.journal.recovery.run: guard.prod.forbid local.dev.ready local.dev.entry_identity.verify local.dev.write_lease.require
	@case "$(SC_CONFIRM_JOURNAL_RECOVERY)" in READBACK_CLEANUP_OWNED_DRAFT_13|PREFLIGHT_CLEANUP_ONE_OWNED_DRAFT) ;; *) exit 1 ;; esac
	@$(LOCAL_ENV_ISOLATE) $(RUN_ENV) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  SC_RUNTIME_JOURNAL_ACTOR="$(SC_FEEDBACK_ACTOR)" SC_RUNTIME_JOURNAL_ACTOR_UID="$(SC_FEEDBACK_EXPECTED_UID)" \
	  SC_CONFIRM_JOURNAL_RECOVERY="$(SC_CONFIRM_JOURNAL_RECOVERY)" SC_RUNTIME_JOURNAL_RECOVERY="$(SC_RUNTIME_JOURNAL_RECOVERY)" \
	  bash scripts/ops/odoo_shell_exec.sh < scripts/verify/local_dev_journal_recovery.py

.PHONY: verify.local.dev.journal.role
verify.local.dev.journal.role: guard.prod.forbid local.dev.ready local.dev.entry_identity.verify local.dev.candidate.frontend.health
	@test "$(SC_FEEDBACK_ACTOR)" = demo_role_finance -o "$(SC_FEEDBACK_ACTOR)" = demo_role_project_read -o "$(SC_FEEDBACK_ACTOR)" = sc_demo_accounting_manager -o "$(SC_FEEDBACK_ACTOR)" = sc_demo_accounting_read -o "$(SC_FEEDBACK_ACTOR)" = sc_demo_accounting_user
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_FEEDBACK_VIEWPORT="$(SC_FEEDBACK_VIEWPORT)" SC_FEEDBACK_SCOPE=journal-role SC_FEEDBACK_ACTOR="$(SC_FEEDBACK_ACTOR)" SC_FEEDBACK_EXPECTED_UID="$(SC_FEEDBACK_EXPECTED_UID)" bash scripts/verify/local_dev_workspace_feedback.sh

# Fixed demo accounting identity observation: no permission or credential writes.
.PHONY: local.dev.journal.role.identities
local.dev.journal.role.identities: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ODOO_SHELL_RUN_ISOLATED=1 \
	  SC_CONFIRM_JOURNAL_RECOVERY=READ_ONLY_ACCOUNTING_ROLE_IDENTITIES \
	  $(MAKE) --no-print-directory ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" \
	  odoo.shell.exec < scripts/verify/local_dev_journal_recovery.py

ACCEPTANCE_ARTIFACT_SHA ?= $(shell git rev-parse HEAD)
export SC_ACCEPTANCE_SOURCE_SHA = $(ACCEPTANCE_ARTIFACT_SHA)

# Exact Git-object custody is independent of the invoking topic worktree.
.PHONY: acceptance.artifact.build acceptance.artifact.verify verify.acceptance.artifact.unit
acceptance.artifact.build: guard.prod.forbid
	@python3 scripts/dev/acceptance_artifact.py build --source-sha "$(ACCEPTANCE_ARTIFACT_SHA)"
acceptance.artifact.verify: guard.prod.forbid acceptance.artifact.build
	@python3 scripts/dev/acceptance_artifact.py verify --source-sha "$(ACCEPTANCE_ARTIFACT_SHA)"
verify.acceptance.artifact.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_acceptance_artifact

.PHONY: verify.workspace.entry_authority.orm
verify.workspace.entry_authority.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_bundle \
	  TEST_TAGS=/smart_construction_bundle:TestWorkspaceExclusiveRoleRoutes,/smart_construction_bundle:TestPublishedRoleReplacementMenus,company_project_refund_workspace,current_account_workspace,team_loan_deduction_workspace

.PHONY: verify.local.dev.capability.tooling.unit
verify.local.dev.capability.tooling.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_local_dev_capability_tooling
	@node --check scripts/verify/local_dev_capability_browser.mjs
	@bash -n scripts/verify/local_dev_capability_browser.sh

.PHONY: verify.local.dev.enterprise_initialization.readonly
verify.local.dev.enterprise_initialization.readonly: guard.prod.forbid local.dev.ready verify.local.dev.enterprise_configuration.consumer.unit
	@$(LOCAL_ENV_ISOLATE) ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" ROOT_DIR="$(ROOT_DIR)" \
	  SC_ENVIRONMENT=dev ENTERPRISE_READ_ONLY=1 CANDIDATE_GIT_HEAD="$(ENTERPRISE_RUNTIME_SHA)" \
	  TEST_TOOL_GIT_HEAD="$$(git rev-parse HEAD)" CONFIG_ADMIN_LOGIN="$(SC_CONFIG_ADMIN_LOGIN)" \
	  CONFIG_ADMIN_USER_ID="$(SC_CONFIG_ADMIN_USER_ID)" CONFIG_COMPANY_ID="$(SC_CONFIG_COMPANY_ID)" \
	  ARTIFACT_DIR="$(ENTERPRISE_ARTIFACT_DIR)" bash scripts/verify/local_dev_enterprise_configuration_consumer.sh

# Fresh enterprise reconstruction: standard product remains fixed; demo XML is
# a reference only. The unique credential file is generated by local.clean.prepare.
RECONSTRUCTION_ENV = $(ROOT_DIR)/.runtime/agent-runs/LOCAL-MAIN-WALKTHROUGH-20261126/reconstruction.env
RECONSTRUCTION_OUT = $(ROOT_DIR)/.runtime/agent-runs/LOCAL-MAIN-WALKTHROUGH-20261126/reconstruction
.PHONY: verify.enterprise.reconstruction.reference verify.enterprise.reconstruction.bootstrap verify.enterprise.reconstruction.browser
verify.enterprise.reconstruction.reference: guard.prod.forbid verify.enterprise.reconstruction.unit
	@mkdir -p "$(RECONSTRUCTION_OUT)"
	@python3 scripts/dev/enterprise_reconstruction.py --output "$(RECONSTRUCTION_OUT)/reference.json"
verify.enterprise.reconstruction.bootstrap: guard.prod.forbid verify.enterprise.reconstruction.reference
	@ROOT_DIR="$(ROOT_DIR)" ENV=dev ENV_FILE="$(RECONSTRUCTION_ENV)" bash -c 'set -e; source scripts/common/env.sh; test "$$COMPOSE_PROJECT_NAME" = sc-init-6b0769da09e2; test "$$DB_NAME" = sc_init_6b0769da09e2; bash scripts/ops/odoo_shell_exec.sh < scripts/dev/enterprise_reconstruction.py'
verify.enterprise.reconstruction.browser: guard.prod.forbid verify.enterprise.reconstruction.reference
	@ROOT_DIR="$(ROOT_DIR)" ENV=dev ENV_FILE="$(RECONSTRUCTION_ENV)" RECONSTRUCTION_OUT="$(RECONSTRUCTION_OUT)" bash -c 'set -e; source scripts/common/env.sh; test "$$COMPOSE_PROJECT_NAME" = sc-init-6b0769da09e2; test "$$DB_NAME" = sc_init_6b0769da09e2; node scripts/verify/enterprise_reconstruction_browser.mjs'

.PHONY: verify.enterprise.reconstruction.baseline
verify.enterprise.reconstruction.baseline: guard.prod.forbid
	@ROOT_DIR="$(ROOT_DIR)" ENV=dev ENV_FILE="$(RECONSTRUCTION_ENV)" FRESH_DB_BASELINE_ONLY=1 bash -c 'set -e; source scripts/common/env.sh; test "$$COMPOSE_PROJECT_NAME" = sc-init-6b0769da09e2; test "$$DB_NAME" = sc_init_6b0769da09e2; bash scripts/ops/odoo_shell_exec.sh < scripts/dev/enterprise_reconstruction.py'

.PHONY: verify.enterprise.reconstruction.unit
verify.enterprise.reconstruction.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_enterprise_reconstruction
	@node --check scripts/verify/enterprise_reconstruction_browser.mjs
	@node --check scripts/verify/enterprise_reconstruction_import_browser.mjs

.PHONY: verify.enterprise.reconstruction.reference_runtime
verify.enterprise.reconstruction.reference_runtime: guard.prod.forbid local.dev.ready
	@$(LOCAL_ENV_ISOLATE) ROOT_DIR="$(ROOT_DIR)" ENV=dev ENV_FILE="$(LOCAL_DEV_ENV_FILE)" FRESH_DB_REFERENCE_ONLY=1 bash -c 'set -e; source scripts/common/env.sh; test "$$DB_NAME" = sc_dev_demo; bash scripts/ops/odoo_shell_exec.sh < scripts/dev/enterprise_reconstruction.py'

.PHONY: verify.enterprise.reconstruction.parity
verify.enterprise.reconstruction.parity: guard.prod.forbid verify.enterprise.reconstruction.unit
	@mkdir -p "$(RECONSTRUCTION_OUT)"
	@$(MAKE) --no-print-directory verify.enterprise.reconstruction.baseline > "$(RECONSTRUCTION_OUT)/facts.log" 2>&1
	@python3 scripts/dev/enterprise_reconstruction.py --facts-log "$(RECONSTRUCTION_OUT)/facts.log" --progress "$(RECONSTRUCTION_OUT)/configuration-progress.json" --output "$(RECONSTRUCTION_OUT)/parity.json"

.PHONY: verify.enterprise.reconstruction.import_browser
verify.enterprise.reconstruction.import_browser: guard.prod.forbid verify.enterprise.reconstruction.unit
	@ROOT_DIR="$(ROOT_DIR)" ENV=dev ENV_FILE="$(RECONSTRUCTION_ENV)" RECONSTRUCTION_OUT="$(RECONSTRUCTION_OUT)" RECONSTRUCTION_IMPORT_SCOPE="$(RECONSTRUCTION_IMPORT_SCOPE)" bash -c 'set -e; source scripts/common/env.sh; test "$$COMPOSE_PROJECT_NAME" = sc-init-6b0769da09e2; test "$$DB_NAME" = sc_init_6b0769da09e2; node scripts/verify/enterprise_reconstruction_import_browser.mjs'

.PHONY: verify.enterprise.reconstruction.authority_recovery
verify.enterprise.reconstruction.authority_recovery: guard.prod.forbid verify.enterprise.reconstruction.unit
	@python3 scripts/dev/enterprise_reconstruction.py --authority-manifest --progress "$(RECONSTRUCTION_OUT)/configuration-progress.json" $(if $(RECONSTRUCTION_AUTHORITY_IMPORT_REPORT),--import-report "$(RECONSTRUCTION_AUTHORITY_IMPORT_REPORT)",) --output "$(RECONSTRUCTION_OUT)/authority-manifest.json"
	@ROOT_DIR="$(ROOT_DIR)" ENV=dev ENV_FILE="$(RECONSTRUCTION_ENV)" FRESH_DB_AUTHORITY_APPLY="$(RECONSTRUCTION_AUTHORITY_APPLY)" bash -c 'set -e; source scripts/common/env.sh; test "$$COMPOSE_PROJECT_NAME" = sc-init-6b0769da09e2; test "$$DB_NAME" = sc_init_6b0769da09e2; export FRESH_DB_AUTHORITY_MANIFEST="$$(cat "$(RECONSTRUCTION_OUT)/authority-manifest.json")"; bash scripts/ops/odoo_shell_exec.sh < scripts/dev/enterprise_reconstruction.py'

.PHONY: verify.enterprise.reconstruction.permissions
verify.enterprise.reconstruction.permissions: guard.prod.forbid verify.enterprise.reconstruction.unit
	@ROOT_DIR="$(ROOT_DIR)" ENV=dev ENV_FILE="$(RECONSTRUCTION_ENV)" FRESH_DB_PERMISSION_AUDIT=1 bash -c 'set -e; source scripts/common/env.sh; test "$$COMPOSE_PROJECT_NAME" = sc-init-6b0769da09e2; test "$$DB_NAME" = sc_init_6b0769da09e2; bash scripts/ops/odoo_shell_exec.sh < scripts/dev/enterprise_reconstruction.py'
