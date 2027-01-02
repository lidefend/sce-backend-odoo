# ======================================================
# ==================== Codex Targets ===================
# ======================================================
CODEX_ALLOWED_WRITE_BRANCH_REGEX := ^(feature|fix|refactor|audit|release|codex)/.+
CODEX_ALLOWED_WRITE_BRANCH_PREFIXES := feature/* fix/* refactor/* audit/* release/* codex/*

.PHONY: codex.fast codex.gate codex.print codex.pr codex.cleanup codex.sync-main codex.cli
.PHONY: verify.gitee.webhook.ci gitee.ci.server.install gitee.ci.server.status
.PHONY: gitee.github.mirror.install gitee.github.mirror.seed gitee.github.mirror.run
.PHONY: github.mirror.ruleset.configure github.mirror.non_mirror_push.test
.PHONY: gitee.pr.bot.create gitee.pr.bot.status gitee.pr.bot.merge gitee.pr.checks.fetch verify.gitee.pr_bot.unit verify.gitee.check_run_ids.unit
.PHONY: gitee.pr.bot.professional.run
.PHONY: gitee.ci.https.install gitee.ci.https.status gitee.ci.repository.configure
.PHONY: verify.codex.agent_controller agent.controller.install agent.controller.config.check
.PHONY: agent.controller.notify.test agent.controller.enable agent.controller.disable
.PHONY: agent.controller.status agent.controller.logs agent.controller.watch agent.controller.issue.create
.PHONY: verify.github.issue_reconciliation.unit github.issue.close_verified
.PHONY: agent.controller.linger.enable
.PHONY: agent.feishu_bridge.install agent.feishu_bridge.config.check agent.feishu_bridge.enable
.PHONY: agent.feishu_bridge.disable agent.feishu_bridge.status agent.feishu_bridge.logs

verify.codex.agent_controller: guard.prod.forbid
	@python3 -m py_compile scripts/ops/agent_progress.py scripts/ops/codex_agent_controller.py scripts/ops/codex_agent_watch.py scripts/ops/feishu_agent_bridge.py scripts/verify/test_codex_agent_controller.py scripts/verify/test_feishu_agent_bridge.py
	@python3 -m unittest scripts.verify.test_codex_agent_controller scripts.verify.test_feishu_agent_bridge
	@bash -n scripts/ops/install_codex_agent_controller.sh
	@unit="$$(mktemp --suffix=.service)"; \
	  trap 'rm -f "$$unit"' EXIT; \
	  sed 's|@@REPOSITORY_ROOT@@|$(CURDIR)|g' deploy/agent-controller/sce-agent-controller.service.in > "$$unit"; \
	  systemd-analyze --user verify "$$unit"
	@unit="$$(mktemp --suffix=.service)"; \
	  trap 'rm -f "$$unit"' EXIT; \
	  sed -e 's|@@REPOSITORY_ROOT@@|$(CURDIR)|g' -e 's|@@PYTHON_BIN@@|/usr/bin/python3|g' deploy/agent-controller/sce-agent-feishu-bridge.service.in > "$$unit"; \
	  systemd-analyze --user verify "$$unit"
	@echo "[verify.codex.agent_controller] PASS"

agent.controller.install: guard.prod.forbid
	@AGENT_CONTROLLER_INSTALL_CONFIRM="$(AGENT_CONTROLLER_INSTALL_CONFIRM)" \
	  bash scripts/ops/install_codex_agent_controller.sh install

agent.controller.config.check: guard.prod.forbid
	@bash scripts/ops/install_codex_agent_controller.sh check

agent.controller.notify.test: guard.prod.forbid
	@bash scripts/ops/install_codex_agent_controller.sh notify-test

agent.controller.enable: guard.prod.forbid
	@AGENT_CONTROLLER_ENABLE_CONFIRM="$(AGENT_CONTROLLER_ENABLE_CONFIRM)" \
	  bash scripts/ops/install_codex_agent_controller.sh enable

agent.controller.disable: guard.prod.forbid
	@AGENT_CONTROLLER_DISABLE_CONFIRM="$(AGENT_CONTROLLER_DISABLE_CONFIRM)" \
	  bash scripts/ops/install_codex_agent_controller.sh disable

agent.controller.linger.enable: guard.prod.forbid
	@AGENT_CONTROLLER_LINGER_CONFIRM="$(AGENT_CONTROLLER_LINGER_CONFIRM)" \
	  bash scripts/ops/install_codex_agent_controller.sh linger-enable

agent.controller.status: guard.prod.forbid
	@bash scripts/ops/install_codex_agent_controller.sh status

agent.controller.logs: guard.prod.forbid
	@bash scripts/ops/install_codex_agent_controller.sh logs

agent.controller.watch: guard.prod.forbid
	@python3 scripts/ops/codex_agent_watch.py

agent.controller.audit.command: guard.prod.forbid
	@test -n "$(AGENT_CONTROLLER_COMMAND_FILE)" || (echo "❌ command file is required"; exit 2)
	@test -n "$(AGENT_CONTROLLER_GITHUB_REPOSITORY)" || (echo "❌ repository is required"; exit 2)
	@test -n "$(AGENT_CONTROLLER_GITHUB_CONTROL_ISSUE)" || (echo "❌ issue is required"; exit 2)
	@AGENT_STATE_ROOT="$(CURDIR)/.runtime/agent-controller" \
	  python3 scripts/ops/feishu_agent_bridge.py validate-command-file --file "$(AGENT_CONTROLLER_COMMAND_FILE)"
	@gh issue comment "$(AGENT_CONTROLLER_GITHUB_CONTROL_ISSUE)" \
	  --repo "$(AGENT_CONTROLLER_GITHUB_REPOSITORY)" \
	  --body-file "$(AGENT_CONTROLLER_COMMAND_FILE)" >/dev/null

agent.feishu_bridge.install: guard.prod.forbid
	@AGENT_FEISHU_BRIDGE_INSTALL_CONFIRM="$(AGENT_FEISHU_BRIDGE_INSTALL_CONFIRM)" \
	  bash scripts/ops/install_codex_agent_controller.sh feishu-install

agent.feishu_bridge.config.check: guard.prod.forbid
	@bash scripts/ops/install_codex_agent_controller.sh feishu-check

agent.feishu_bridge.enable: guard.prod.forbid
	@AGENT_FEISHU_BRIDGE_ENABLE_CONFIRM="$(AGENT_FEISHU_BRIDGE_ENABLE_CONFIRM)" \
	  bash scripts/ops/install_codex_agent_controller.sh feishu-enable

agent.feishu_bridge.disable: guard.prod.forbid
	@AGENT_FEISHU_BRIDGE_DISABLE_CONFIRM="$(AGENT_FEISHU_BRIDGE_DISABLE_CONFIRM)" \
	  bash scripts/ops/install_codex_agent_controller.sh feishu-disable

agent.feishu_bridge.status: guard.prod.forbid
	@bash scripts/ops/install_codex_agent_controller.sh feishu-status

agent.feishu_bridge.logs: guard.prod.forbid
	@bash scripts/ops/install_codex_agent_controller.sh feishu-logs

agent.controller.issue.create: guard.prod.forbid
	@test "$(AGENT_CONTROLLER_ISSUE_CREATE_CONFIRM)" = "CREATE_AGENT_CONTROL_ISSUE" || \
	  (echo "❌ exact issue creation confirmation is required"; exit 2)
	@test -n "$(AGENT_CONTROLLER_GITHUB_REPOSITORY)" || \
	  (echo "❌ AGENT_CONTROLLER_GITHUB_REPOSITORY=owner/repository is required"; exit 2)
	@gh issue create --repo "$(AGENT_CONTROLLER_GITHUB_REPOSITORY)" \
	  --title "Codex 长期任务控制台" \
	  --body-file deploy/agent-controller/control_issue_body.md

GITHUB_ISSUE_REPOSITORY ?= lidefend/sce-backend-odoo
GITHUB_ISSUE_NUMBER ?=
GITHUB_ISSUE_EXPECTED_MAIN ?=
GITHUB_ISSUE_EVIDENCE_FILE ?=
GITHUB_ISSUE_GH_CONFIG_DIR ?= /home/lidefend/.config/gh-new-account
GITHUB_ISSUE_REPORT ?= .runtime/github-issue-reconciliation/issue-$(GITHUB_ISSUE_NUMBER).json
GITHUB_ISSUE_CONFIRM ?=

verify.github.issue_reconciliation.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/github_issue_reconciliation.py scripts/ops/test_github_issue_reconciliation.py
	@python3 scripts/ops/test_github_issue_reconciliation.py

github.issue.close_verified: guard.prod.forbid
	@test -n "$(GITHUB_ISSUE_NUMBER)" || { echo "❌ GITHUB_ISSUE_NUMBER is required"; exit 2; }
	@test -n "$(GITHUB_ISSUE_EXPECTED_MAIN)" || { echo "❌ GITHUB_ISSUE_EXPECTED_MAIN is required"; exit 2; }
	@test -n "$(GITHUB_ISSUE_EVIDENCE_FILE)" || { echo "❌ GITHUB_ISSUE_EVIDENCE_FILE is required"; exit 2; }
	@python3 scripts/ops/github_issue_reconciliation.py \
		--repository "$(GITHUB_ISSUE_REPOSITORY)" \
		--issue "$(GITHUB_ISSUE_NUMBER)" \
		--expected-main "$(GITHUB_ISSUE_EXPECTED_MAIN)" \
		--evidence-file "$(GITHUB_ISSUE_EVIDENCE_FILE)" \
		--gh-config-dir "$(GITHUB_ISSUE_GH_CONFIG_DIR)" \
		--confirm "$(GITHUB_ISSUE_CONFIRM)" \
		--report "$(GITHUB_ISSUE_REPORT)"

verify.gitee.webhook.ci: guard.prod.forbid
	@python3 -m py_compile scripts/ci/gitee_webhook_ci.py scripts/verify/test_gitee_webhook_ci.py scripts/verify/test_gitee_to_github_mirror.py scripts/verify/test_controlled_main_cutover.py scripts/ops/configure_gitee_ci_repository.py scripts/ops/controlled_main_cutover.py scripts/ops/gitee_pr_bot.py
	@python3 scripts/verify/test_gitee_webhook_ci.py
	@python3 scripts/verify/test_gitee_to_github_mirror.py
	@python3 scripts/verify/test_controlled_main_cutover.py
	@bash -n scripts/ci/gitee_ci_run.sh scripts/ops/install_gitee_webhook_ci.sh scripts/ops/install_gitee_ci_https.sh scripts/ops/gitee_to_github_mirror.sh scripts/ops/install_gitee_to_github_mirror.sh scripts/ops/configure_github_mirror_ruleset.sh scripts/ops/run_gitee_pr_professional_gate.sh deploy/gitee-ci/install.sh deploy/gitee-ci/install_https.sh deploy/gitee-mirror/install.sh

gitee.ci.server.install: guard.prod.forbid
	@GITEE_CI_SERVER_CONFIRM="$(GITEE_CI_SERVER_CONFIRM)" bash scripts/ops/install_gitee_webhook_ci.sh

gitee.ci.server.status: guard.prod.forbid
	@ssh -o BatchMode=yes root@1.95.2.123 'systemctl --no-pager --full status gitee-webhook-ci.service gitee-ci-worker.service; curl --fail --silent http://127.0.0.1:9080/healthz'

gitee.github.mirror.install: guard.prod.forbid
	@GITEE_MIRROR_SERVER_CONFIRM="$(GITEE_MIRROR_SERVER_CONFIRM)" bash scripts/ops/install_gitee_to_github_mirror.sh

gitee.github.mirror.seed: guard.prod.forbid
	@GITEE_MIRROR_SEED_CONFIRM="$(GITEE_MIRROR_SEED_CONFIRM)" \
	 GITEE_MIRROR_SEED_SHA="$(GITEE_MIRROR_SEED_SHA)" \
	 bash scripts/ops/seed_gitee_to_github_mirror.sh

gitee.github.mirror.run: guard.prod.forbid
	@GITEE_MIRROR_RUN_CONFIRM="$(GITEE_MIRROR_RUN_CONFIRM)" bash scripts/ops/run_gitee_to_github_mirror.sh

github.mirror.ruleset.configure: guard.prod.forbid
	@GITHUB_AUTHORITY_RULESET_CONFIRM="$(GITHUB_AUTHORITY_RULESET_CONFIRM)" \
	 GITHUB_AUTHORITY_RULESET_EXPECTED_SHA="$(GITHUB_AUTHORITY_RULESET_EXPECTED_SHA)" \
	 GITHUB_MIRROR_PUBLIC_KEY_FILE="$(GITHUB_MIRROR_PUBLIC_KEY_FILE)" \
	 bash scripts/ops/configure_github_mirror_ruleset.sh

github.mirror.non_mirror_push.test: guard.prod.forbid
	@bash scripts/verify/github_non_mirror_push_denied.sh

gitee.pr.bot.create: guard.prod.forbid
	@test -n "$(GITEE_PR_BOT_TOKEN_FILE)" || (echo "GITEE_PR_BOT_TOKEN_FILE is required"; exit 2)
	@python3 scripts/ops/gitee_pr_bot.py create --token-file "$(GITEE_PR_BOT_TOKEN_FILE)"

gitee.pr.bot.status: guard.prod.forbid
	@test -n "$(GITEE_PR_BOT_TOKEN_FILE)" || (echo "GITEE_PR_BOT_TOKEN_FILE is required"; exit 2)
	@python3 scripts/ops/gitee_pr_bot.py status --token-file "$(GITEE_PR_BOT_TOKEN_FILE)"

# Parameterized protected-lane merge: the four required checks are read back from
# the platform and must belong to EXPECTED_HEAD. The token is only ever read from
# the private file; main is never pushed.
gitee.pr.bot.merge: guard.prod.forbid
	@test -n "$(GITEE_PR_BOT_TOKEN_FILE)" || (echo "GITEE_PR_BOT_TOKEN_FILE is required"; exit 2)
	@test -n "$(GITEE_PR_NUMBER)" || (echo "GITEE_PR_NUMBER is required"; exit 2)
	@test -n "$(EXPECTED_HEAD)" || (echo "EXPECTED_HEAD is required"; exit 2)
	@test -n "$(GITEE_EXPECTED_MAIN)" || (echo "GITEE_EXPECTED_MAIN is required"; exit 2)
	@python3 scripts/ops/gitee_pr_bot.py merge --token-file "$(GITEE_PR_BOT_TOKEN_FILE)" --number "$(GITEE_PR_NUMBER)" --expected-head "$(EXPECTED_HEAD)" --expected-main "$(GITEE_EXPECTED_MAIN)" $(if $(GITEE_EXPECTED_SOURCE),--expected-source "$(GITEE_EXPECTED_SOURCE)",) $(if $(GITEE_PR_MERGE_METHOD),--merge-method "$(GITEE_PR_MERGE_METHOD)",) $(if $(GITEE_PR_EVIDENCE_FILE),--evidence "$(GITEE_PR_EVIDENCE_FILE)",) $(foreach c,$(GITEE_PR_CHECK_RUNS),--check-run $(c))

.PHONY: verify.gitee.pr_bot.unit
verify.gitee.pr_bot.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/gitee_pr_bot.py scripts/verify/test_gitee_pr_bot.py
	@python3 -m unittest scripts.verify.test_gitee_pr_bot

# The platform's commit check-run list is empty in this repository, so the merge
# entry needs the run ids observed by the trusted CI worker.  Read-only: it never
# merges, and it refuses rather than reporting a partial or stale set.
gitee.pr.checks.fetch: guard.prod.forbid
	@test -n "$(GITEE_PR_BOT_TOKEN_FILE)" || (echo "GITEE_PR_BOT_TOKEN_FILE is required"; exit 2)
	@test -n "$(EXPECTED_HEAD)" || (echo "EXPECTED_HEAD is required"; exit 2)
	@test -n "$(GITEE_EXPECTED_MAIN)" || (echo "GITEE_EXPECTED_MAIN is required"; exit 2)
	@python3 scripts/ops/gitee_check_run_ids.py --head "$(EXPECTED_HEAD)" --main "$(GITEE_EXPECTED_MAIN)" --token-file "$(GITEE_PR_BOT_TOKEN_FILE)" $(if $(GITEE_CI_HOST),--host "$(GITEE_CI_HOST)",) $(if $(GITEE_CI_USER),--user "$(GITEE_CI_USER)",) $(if $(GITEE_CI_LEDGER_DB),--db "$(GITEE_CI_LEDGER_DB)",)

verify.gitee.check_run_ids.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/gitee_check_run_ids.py scripts/verify/test_gitee_check_run_ids.py
	@python3 -m unittest scripts.verify.test_gitee_check_run_ids

gitee.pr.bot.professional.run: guard.prod.forbid
	@GITEE_PR_PROFESSIONAL_CONFIRM="$(GITEE_PR_PROFESSIONAL_CONFIRM)" bash scripts/ops/run_gitee_pr_professional_gate.sh

gitee.ci.https.install: guard.prod.forbid
	@GITEE_CI_HTTPS_CONFIRM="$(GITEE_CI_HTTPS_CONFIRM)" bash scripts/ops/install_gitee_ci_https.sh

gitee.ci.https.status: guard.prod.forbid
	@curl --fail --silent --show-error https://1.95.2.123/healthz

gitee.ci.repository.configure: guard.prod.forbid
	@test -n "$(GITEE_TOKEN_FILE)" || (echo "GITEE_TOKEN_FILE is required"; exit 2)
	@python3 scripts/ops/configure_gitee_ci_repository.py --token-file "$(GITEE_TOKEN_FILE)"

codex.print:
	@echo "== Codex SOP =="
	@echo "CODEX_MODE=$(CODEX_MODE) CODEX_DB=$(CODEX_DB) CODEX_MODULES=$(CODEX_MODULES) CODEX_NEED_UPGRADE=$(CODEX_NEED_UPGRADE)"
	@echo "SC_GATE_STRICT=$(SC_GATE_STRICT) SC_SCENE_OBS_STRICT=$(SC_SCENE_OBS_STRICT) SCENE_OBSERVABILITY_PREFLIGHT_STRICT=$(SCENE_OBSERVABILITY_PREFLIGHT_STRICT)"
	@echo "BASELINE_FREEZE_ENFORCE=$(BASELINE_FREEZE_ENFORCE)"
	@echo "BUSINESS_INCREMENT_PROFILE=$(BUSINESS_INCREMENT_PROFILE)"
	@echo "fast: restart (optional upgrade only if CODEX_NEED_UPGRADE=1) ; forbid demo.reset/gate.full"
	@echo "gate: optional upgrade + demo.reset + contract.export_all + gate.full"

CODEX_CLI_ARGS ?=
codex.cli: guard.prod.forbid
	@bash scripts/ops/codex_cli.sh $(CODEX_CLI_ARGS)

codex.fast: guard.prod.forbid check-compose-project check-compose-env
	@echo "[codex.fast] mode=fast db=$(CODEX_DB) modules=$(CODEX_MODULES) need_upgrade=$(CODEX_NEED_UPGRADE)"
	@$(MAKE) restart CODEX_MODE=fast DB=$(CODEX_DB)
	@if [ "$(CODEX_NEED_UPGRADE)" = "1" ]; then \
	  echo "[codex.fast] upgrading modules (explicitly allowed) ..."; \
	  $(MAKE) mod.upgrade CODEX_MODE=fast CODEX_NEED_UPGRADE=1 MODULE="$(CODEX_MODULES)" DB="$(CODEX_DB)"; \
	else \
	  echo "[codex.fast] skip module upgrade (default)"; \
	fi
	@echo "[codex.fast] done. (No demo.reset / No gate.full)"

codex.gate: guard.prod.forbid check-compose-project check-compose-env
	@echo "[codex.gate] mode=gate db=$(CODEX_DB) modules=$(CODEX_MODULES) need_upgrade=$(CODEX_NEED_UPGRADE)"
	@if [ "$(CODEX_NEED_UPGRADE)" = "1" ]; then \
	  echo "[codex.gate] upgrading modules ..."; \
	  $(MAKE) mod.upgrade CODEX_MODE=gate CODEX_NEED_UPGRADE=1 MODULE="$(CODEX_MODULES)" DB="$(CODEX_DB)"; \
	else \
	  echo "[codex.gate] skip module upgrade (not needed)"; \
	fi
	@$(MAKE) demo.reset CODEX_MODE=gate DB="$(CODEX_DB)"
	@$(MAKE) contract.export_all DB="$(CODEX_DB)"
	@$(MAKE) gate.full CODEX_MODE=gate BD="$(CODEX_DB)"
	@echo "[codex.gate] ✅ gate flow done."

codex.snapshot: guard.prod.forbid check-compose-project check-compose-env
	@echo "[codex.snapshot] db=$(CODEX_DB)"
	@$(MAKE) contract.export_all DB="$(CODEX_DB)"

.PHONY: codex.snapshot.export verify.backend.guard verify.portal.smoke
codex.snapshot.export: guard.prod.forbid
	@$(MAKE) --no-print-directory codex.snapshot

verify.backend.guard: guard.prod.forbid verify.execute_button.authority.unit
	@$(MAKE) --no-print-directory verify.boundary.guard

.PHONY: verify.execute_button.authority.unit
verify.execute_button.authority.unit: guard.prod.forbid
	@python3 addons/smart_core/tests/test_execute_button_server_action_boundaries.py

verify.portal.smoke: guard.prod.forbid check-compose-project check-compose-env
	@$(MAKE) --no-print-directory verify.portal.fe_smoke.container

.PHONY: codex.pr codex.cleanup codex.sync-main

codex.pr: guard.prod.forbid
	@$(MAKE) codex.pr.body
	@$(MAKE) pr.push
	@$(MAKE) pr.create

codex.cleanup: guard.prod.forbid
	@$(MAKE) branch.cleanup

codex.sync-main: guard.prod.forbid
	@$(MAKE) main.sync

.PHONY: codex.run
codex.run: guard.prod.forbid
	@if [ -z "$(FLOW)" ]; then \
	  echo "❌ FLOW is required (fast|snapshot|gate|pr|merge|cleanup|rollback|release|main)"; exit 2; \
	fi
	@case "$(FLOW)" in \
	  fast) FLOW=fast bash scripts/ops/codex_run.sh ;; \
	  snapshot) FLOW=snapshot bash scripts/ops/codex_run.sh ;; \
	  gate) FLOW=gate bash scripts/ops/codex_run.sh ;; \
	  pr) $(MAKE) codex.pr ;; \
	  merge) $(MAKE) codex.merge ;; \
	  rollback) $(MAKE) codex.rollback ;; \
	  release) $(MAKE) codex.release.note ;; \
	  cleanup) $(MAKE) codex.cleanup ;; \
	  main) $(MAKE) codex.sync-main ;; \
	  *) echo "❌ unknown FLOW=$(FLOW)"; exit 2 ;; \
	esac

# ------------------ PR (Codex-safe) ------------------
.PHONY: pr.publish.preflight pr.create pr.status pr.push pr.update pr.retarget pr.review pr.ready pr.merge pr.merge.local_quick_gate verify.pr.push.unit verify.pr.review.unit

PR_BASE ?= main
PR_STACK ?= 0
PR_PUBLISH_MODE ?= merge
PR_PUBLISH_TARGETED_CHECKS ?=
PR_BACKEND_PLAN_BASE ?= $(shell git merge-base origin/main HEAD)
PR_BACKEND_PLAN_HEAD ?= $(shell git rev-parse HEAD)
PR_TITLE ?=
PR_BODY_FILE ?= artifacts/pr_body.md
PR_DRAFT ?= 0
PR_MERGE_METHOD ?= squash
PR_MERGE_SUBJECT ?=
PR_MERGE_BODY ?= Merged by Codex through make pr.merge.
EXPECTED_HEAD ?=
PR_BACKLOG_MANIFEST ?=
PR_BACKLOG_MANIFEST_SHA256 ?=
PR_BACKLOG_RECOVERY_BUNDLE ?= .runtime/pr-backlog-closure/recovery.bundle
PR_BACKLOG_REPORT ?= .runtime/pr-backlog-closure/report.json
PR_BACKLOG_CONFIRM ?=

export PR PR_MERGE_METHOD PR_MERGE_SUBJECT PR_MERGE_BODY EXPECTED_HEAD

pr.create: guard.prod.forbid pr.publish.preflight
	@branch="$$(git rev-parse --abbrev-ref HEAD)"; \
	if ! echo "$$branch" | grep -qE "$(CODEX_ALLOWED_WRITE_BRANCH_REGEX)"; then \
	  echo "❌ pr.create only allowed on $(CODEX_ALLOWED_WRITE_BRANCH_PREFIXES) (current=$$branch)"; exit 2; \
	fi; \
	local_head="$$(git rev-parse HEAD)"; \
	if [ -n "$(EXPECTED_HEAD)" ] && [ "$$local_head" != "$(EXPECTED_HEAD)" ]; then \
	  echo "❌ pr.create: local HEAD does not match EXPECTED_HEAD"; exit 11; \
	fi; \
	remote_head="$$(git ls-remote origin "refs/heads/$$branch" 2>/dev/null | awk '{print $$1}')"; \
	if [ -n "$$remote_head" ] && [ "$$remote_head" != "$$local_head" ]; then \
	  echo "❌ pr.create: remote branch HEAD $$remote_head does not match local HEAD $$local_head"; exit 12; \
	fi; \
	if [ -z "$(PR_TITLE)" ]; then \
	  echo "❌ PR_TITLE is required"; exit 2; \
	fi; \
	if [ ! -f "$(PR_BODY_FILE)" ]; then \
	  echo "❌ PR_BODY_FILE not found: $(PR_BODY_FILE)"; exit 2; \
	fi; \
	case "$(PR_DRAFT)" in 0) draft_arg="" ;; 1) draft_arg="--draft" ;; \
	  *) echo "❌ PR_DRAFT must be 0 or 1"; exit 2 ;; \
	esac; \
	echo "[pr.create] base=$(PR_BASE) head=$$branch local=$$local_head remote=$${remote_head:-none} title=$(PR_TITLE) body=$(PR_BODY_FILE) draft=$(PR_DRAFT)"; \
	gh pr create --base "$(PR_BASE)" --head "$$branch" --title "$(PR_TITLE)" --body-file "$(PR_BODY_FILE)" $$draft_arg

pr.update: guard.prod.forbid
	@bash -lc '\
	set -euo pipefail; \
	BR="$$(git rev-parse --abbrev-ref HEAD)"; \
	if ! echo "$$BR" | grep -Eq "$(CODEX_ALLOWED_WRITE_BRANCH_REGEX)"; then \
	  echo "[DENY] pr.update: branch not allowed: $$BR"; exit 2; \
	fi; \
	ENV_NAME="$${ENV:-dev}"; \
	if [ "$$ENV_NAME" = "prod" ]; then \
	  echo "[DENY] pr.update: ENV=prod is forbidden"; exit 3; \
	fi; \
	if [ -n "$${PROD_DANGER:-}" ]; then \
	  echo "[DENY] pr.update: PROD_DANGER is set (forbidden)"; exit 4; \
	fi; \
	if ! command -v gh >/dev/null 2>&1; then \
	  echo "[DENY] pr.update: gh CLI not found"; exit 5; \
	fi; \
	PR="$${PR:-}"; \
	if [ -z "$$PR" ]; then \
	  echo "[DENY] pr.update: missing PR=<number>"; exit 6; \
	fi; \
	ARGS=""; \
	if [ -n "$${TITLE:-}" ]; then ARGS="$$ARGS --title \"$${TITLE}\""; fi; \
	if [ -n "$${BODY:-}" ]; then ARGS="$$ARGS --body \"$${BODY}\""; fi; \
	if [ -n "$${BODY_FILE:-}" ]; then ARGS="$$ARGS --body-file \"$${BODY_FILE}\""; fi; \
	if [ -n "$${LABELS:-}" ]; then ARGS="$$ARGS --add-label \"$${LABELS}\""; fi; \
	if [ -n "$${REMOVE_LABELS:-}" ]; then ARGS="$$ARGS --remove-label \"$${REMOVE_LABELS}\""; fi; \
	if [ -z "$$ARGS" ]; then \
	  echo "[DENY] pr.update: nothing to update (set TITLE/BODY/BODY_FILE/LABELS/REMOVE_LABELS)"; exit 7; \
	fi; \
	echo "[pr.update] branch=$$BR ENV=$$ENV_NAME PR=$$PR"; \
	eval "gh pr edit $$PR $$ARGS"; \
	'

PR_RETARGET_FROM ?=
PR_RETARGET_MAIN ?=

# Move an open stacked PR to main only after its exact published head has been
# synchronized with that main. Readback is part of the mutation.
pr.retarget: guard.prod.forbid
	@bash -lc '\
	set -euo pipefail; \
	BR="$$(git rev-parse --abbrev-ref HEAD)"; \
	if ! echo "$$BR" | grep -Eq "$(CODEX_ALLOWED_WRITE_BRANCH_REGEX)"; then \
	  echo "[DENY] pr.retarget: branch not allowed: $$BR"; exit 2; \
	fi; \
	ENV_NAME="$${ENV:-dev}"; \
	if [ "$$ENV_NAME" = "prod" ]; then \
	  echo "[DENY] pr.retarget: ENV=prod is forbidden"; exit 3; \
	fi; \
	PR="$${PR:-}"; \
	if ! [[ "$$PR" =~ ^[0-9]+$$ ]]; then \
	  echo "[DENY] pr.retarget: PR must be a numeric pull request number"; exit 4; \
	fi; \
	EXPECTED="$${EXPECTED_HEAD:-}"; \
	if ! [[ "$$EXPECTED" =~ ^[0-9a-f]{40}$$ ]]; then \
	  echo "[DENY] pr.retarget: EXPECTED_HEAD must be a full lowercase commit SHA"; exit 5; \
	fi; \
	FROM="$${PR_RETARGET_FROM:-}"; \
	MAIN="$${PR_RETARGET_MAIN:-}"; \
	if [ -z "$$FROM" ] || ! [[ "$$MAIN" =~ ^[0-9a-f]{40}$$ ]]; then \
	  echo "[DENY] pr.retarget: PR_RETARGET_FROM and full PR_RETARGET_MAIN are required"; exit 6; \
	fi; \
	if [ -n "$$(git status --porcelain --untracked-files=all)" ]; then \
	  echo "[DENY] pr.retarget: worktree must be clean"; exit 7; \
	fi; \
	if [ "$$(git rev-parse HEAD)" != "$$EXPECTED" ]; then \
	  echo "[DENY] pr.retarget: local HEAD does not match EXPECTED_HEAD"; exit 8; \
	fi; \
	REMOTE_BRANCH="$$(git ls-remote --heads origin "refs/heads/$$BR" | awk "{print \$$1}")"; \
	if [ "$$REMOTE_BRANCH" != "$$EXPECTED" ]; then \
	  echo "[DENY] pr.retarget: remote branch head does not match EXPECTED_HEAD"; exit 9; \
	fi; \
	LIVE_MAIN="$$(git ls-remote --heads origin refs/heads/main | awk "{print \$$1}")"; \
	if [ "$$LIVE_MAIN" != "$$MAIN" ]; then \
	  echo "[DENY] pr.retarget: live main does not match PR_RETARGET_MAIN"; exit 10; \
	fi; \
	read -r ACTUAL BASE STATE DRAFT < <(gh pr view "$$PR" \
	  --json headRefOid,baseRefName,state,isDraft \
	  --jq "[.headRefOid,.baseRefName,.state,(.isDraft|tostring)]|@tsv"); \
	if [ "$$ACTUAL" != "$$EXPECTED" ] || [ "$$BASE" != "$$FROM" ] || [ "$$STATE" != "OPEN" ]; then \
	  echo "[DENY] pr.retarget: PR identity/base/state mismatch actual=$$ACTUAL base=$$BASE state=$$STATE"; exit 11; \
	fi; \
	echo "[pr.retarget] PR=$$PR base=$$BASE->main head=$$ACTUAL main=$$MAIN draft=$$DRAFT"; \
	gh pr edit "$$PR" --base main; \
	read -r READBACK_BASE READBACK_STATE < <(gh pr view "$$PR" \
	  --json baseRefName,state --jq "[.baseRefName,.state]|@tsv"); \
	if [ "$$READBACK_BASE" != "main" ] || [ "$$READBACK_STATE" != "OPEN" ]; then \
	  echo "[DENY] pr.retarget: readback failed base=$$READBACK_BASE state=$$READBACK_STATE"; exit 12; \
	fi; \
	echo "[pr.retarget] PASS PR=$$PR base=main head=$$EXPECTED"; \
	'

PR_REVIEW_CONFIG_DIR ?=
PR_REVIEW_EXPECTED_LOGIN ?=
PR_REVIEW_ACTION ?= APPROVE
PR_REVIEW_BODY_FILE ?=
PR_REVIEW_REQUIRE_CI ?= 1
PR_REVIEW_CONFIRM ?=

# Submit one exact-head review with a dedicated reviewer identity. The
# credential comes only from PR_REVIEW_CONFIG_DIR; this target never falls back
# to the author account from the workspace delivery-auth directory.
pr.review: guard.prod.forbid verify.pr.review.unit
	@test -n "$(PR)" || { echo "[DENY] pr.review: PR is required"; exit 2; }
	@test -n "$(EXPECTED_HEAD)" || { echo "[DENY] pr.review: EXPECTED_HEAD is required"; exit 2; }
	@test -n "$(GITHUB_EXPECTED_MAIN)" || { echo "[DENY] pr.review: GITHUB_EXPECTED_MAIN is required"; exit 2; }
	@test -n "$(PR_REVIEW_CONFIG_DIR)" || { echo "[DENY] pr.review: PR_REVIEW_CONFIG_DIR is required"; exit 2; }
	@test -n "$(PR_REVIEW_EXPECTED_LOGIN)" || { echo "[DENY] pr.review: PR_REVIEW_EXPECTED_LOGIN is required"; exit 2; }
	@test -f "$(PR_REVIEW_BODY_FILE)" || { echo "[DENY] pr.review: PR_REVIEW_BODY_FILE not found"; exit 2; }
	@python3 scripts/ops/pr_review_submit.py \
		--root "$(CURDIR)" \
		--pr "$(PR)" \
		--expected-head "$(EXPECTED_HEAD)" \
		--expected-main "$(GITHUB_EXPECTED_MAIN)" \
		--expected-login "$(PR_REVIEW_EXPECTED_LOGIN)" \
		--config-dir "$(PR_REVIEW_CONFIG_DIR)" \
		--action "$(PR_REVIEW_ACTION)" \
		--body-file "$(PR_REVIEW_BODY_FILE)" \
		$(if $(filter 0,$(PR_REVIEW_REQUIRE_CI)),--skip-ci-check,) \
		$(if $(filter 1,$(APPLY)),--apply --confirm "$(PR_REVIEW_CONFIRM)",)

pr.ready: guard.prod.forbid
	@bash -c '\
	set -euo pipefail; \
	BR="$$(git rev-parse --abbrev-ref HEAD)"; \
	if ! echo "$$BR" | grep -Eq "$(CODEX_ALLOWED_WRITE_BRANCH_REGEX)"; then \
	  echo "[DENY] pr.ready: branch not allowed: $$BR"; exit 2; \
	fi; \
	ENV_NAME="$${ENV:-dev}"; \
	if [ "$$ENV_NAME" = "prod" ]; then \
	  echo "[DENY] pr.ready: ENV=prod is forbidden"; exit 3; \
	fi; \
	if [ -n "$${PROD_DANGER:-}" ]; then \
	  echo "[DENY] pr.ready: PROD_DANGER is set (forbidden)"; exit 4; \
	fi; \
	if ! command -v gh >/dev/null 2>&1; then \
	  echo "[DENY] pr.ready: gh CLI not found"; exit 5; \
	fi; \
	PR="$${PR:-}"; \
	if ! [[ "$$PR" =~ ^[0-9]+$$ ]]; then \
	  echo "[DENY] pr.ready: PR must be a numeric pull request number"; exit 6; \
	fi; \
	EXPECTED="$${EXPECTED_HEAD:-}"; \
	if ! [[ "$$EXPECTED" =~ ^[0-9a-f]{40}$$ ]]; then \
	  echo "[DENY] pr.ready: EXPECTED_HEAD must be a full 40-character lowercase commit SHA"; exit 7; \
	fi; \
	read -r ACTUAL DRAFT < <(gh pr view "$$PR" --json headRefOid,isDraft --jq "[.headRefOid, (.isDraft|tostring)] | @tsv"); \
	if ! [[ "$$ACTUAL" =~ ^[0-9a-f]{40}$$ ]]; then \
	  echo "[DENY] pr.ready: live PR head is invalid"; exit 8; \
	fi; \
	echo "[pr.ready] expected_head=$$EXPECTED actual_head=$$ACTUAL draft=$$DRAFT"; \
	if [ "$$ACTUAL" != "$$EXPECTED" ]; then \
	  echo "[DENY] pr.ready: live PR head does not match EXPECTED_HEAD"; exit 9; \
	fi; \
	if [ "$$DRAFT" != "true" ]; then \
	  echo "[DENY] pr.ready: PR is not draft"; exit 10; \
	fi; \
	echo "[pr.ready] branch=$$BR ENV=$$ENV_NAME PR=$$PR expected_head=$$EXPECTED"; \
	gh pr ready "$$PR"; \
	'

pr.publish.preflight: guard.prod.forbid
	@bash -c '\
	set -euo pipefail; \
	EXPECTED="$${EXPECTED_HEAD:-}"; \
	if ! [[ "$$EXPECTED" =~ ^[0-9a-f]{40}$$ ]]; then \
	  echo "[DENY] pr.publish.preflight: EXPECTED_HEAD must be a full 40-character commit SHA"; exit 7; \
	fi; \
	if [ "$$(git rev-parse HEAD)" != "$$EXPECTED" ]; then \
	  echo "[DENY] pr.publish.preflight: local HEAD does not match EXPECTED_HEAD"; exit 11; \
	fi; \
	if [ -n "$$(git status --porcelain)" ]; then \
	  echo "[DENY] pr.publish.preflight: working tree must be clean"; exit 12; \
	fi; \
	echo "[pr.publish.preflight] head=$$EXPECTED clean=ok"; \
	'
	@changed_paths="$$(git diff --name-only "$(PR_BACKEND_PLAN_BASE)" "$(PR_BACKEND_PLAN_HEAD)")"; \
	if [ -n "$$changed_paths" ]; then \
	  mapfile -t ownership_paths <<< "$$changed_paths"; \
	  echo "[pr.publish.preflight] ownership paths=$${#ownership_paths[@]}"; \
	  python3 scripts/ci/ci_path_ownership.py "$${ownership_paths[@]}"; \
	fi
	@set -eo pipefail; \
	python3 scripts/ci/ci_risk_classifier.py --event pull_request \
	  --base "$$(git rev-parse --verify "$(PR_BACKEND_PLAN_BASE)^{commit}")" \
	  --head "$(EXPECTED_HEAD)" --head-ref "$$(git branch --show-current)" | \
	  python3 -c 'import json,sys; review=json.load(sys.stdin)["native_reuse_review"]; print(json.dumps(review,ensure_ascii=False)); sys.exit(0 if review["status"] in ("not_required","ready_for_review") else "NATIVE_REUSE_REVIEW_EVIDENCE_REQUIRED")'
	@if [ -n "$(strip $(PR_PUBLISH_TARGETED_CHECKS))" ]; then \
	  for target in $(PR_PUBLISH_TARGETED_CHECKS); do \
	    case "$$target" in verify.*) ;; \
	      *) echo "[DENY] pr.publish.preflight: targeted check must be a verify.* target: $$target"; exit 13 ;; \
	    esac; \
	  done; \
	  $(MAKE) --no-print-directory $(PR_PUBLISH_TARGETED_CHECKS); \
	elif python3 scripts/verify/frontend_dev_incremental.py --reuse-clean-worktree; then \
	  echo "[pr.publish.preflight] reused verified clean-HEAD iteration receipt"; \
	else \
	  $(MAKE) --no-print-directory ci.local.iteration; \
	fi
	@if git diff --name-only "$(PR_BACKEND_PLAN_BASE)" "$(PR_BACKEND_PLAN_HEAD)" \
	  | grep -Eq '^(addons|demo_addons|customer_addons|migrations|tests)/'; then \
	  $(MAKE) --no-print-directory verify.ci.backend_plan.exact \
	    BACKEND_PLAN_BASE="$(PR_BACKEND_PLAN_BASE)" \
	    BACKEND_PLAN_HEAD="$(PR_BACKEND_PLAN_HEAD)"; \
	  $(MAKE) --no-print-directory verify.unified_page_contract.v2.assembler; \
	fi
	@case "$(PR_PUBLISH_MODE)" in \
	  merge) \
	    python3 scripts/ops/validation_delivery_plan.py --expected-head "$(EXPECTED_HEAD)" --stage merge --require-ready ;; \
	  review) \
	    echo "[pr.publish.preflight] REVIEW_ONLY merge-time runtime evidence may remain pending"; \
	    python3 scripts/ops/validation_delivery_plan.py --expected-head "$(EXPECTED_HEAD)" --stage merge ;; \
	  *) \
	    echo "❌ pr.publish.preflight: PR_PUBLISH_MODE must be merge or review" >&2; exit 2 ;; \
	esac

pr.push: guard.prod.forbid pr.publish.preflight
	@GITHUB_AUTH_REMOTE="$(or $(GITHUB_AUTH_REMOTE),origin)" bash scripts/ops/git_safe_push.sh

# One invocation shares the exact same preflight prerequisite. Explicit serial
# execution preserves push-before-create even when the caller uses make -j.
.PHONY: pr.publish
pr.publish: guard.prod.forbid
	@$(MAKE) --no-print-directory --jobs=1 --no-keep-going pr.push pr.create

# Temporary outage lane. The default is read-only; origin is never rewritten.
.PHONY: gitee.integration.inspect main.gitee.catchup pr.push.gitee verify.gitee.integration.unit
gitee.integration.inspect: guard.prod.forbid
	@python3 scripts/ops/gitee_temporary_integration.py inspect --expected-head "$(EXPECTED_HEAD)" --expected-main "$(GITEE_EXPECTED_MAIN)"

main.gitee.catchup: guard.prod.forbid
	@python3 scripts/ops/gitee_temporary_integration.py catchup --expected-head "$(EXPECTED_HEAD)" --expected-main "$(GITEE_EXPECTED_MAIN)" $(if $(filter 1,$(APPLY)),--apply,) --confirm "$(GITEE_INTEGRATION_CONFIRM)"

GITEE_PUBLICATION_PURPOSE ?= integration
pr.push.gitee: guard.prod.forbid
	@GITEE_CI_EVIDENCE="$(GITEE_CI_EVIDENCE)" GITEE_CI_EVIDENCE_SHA256="$(GITEE_CI_EVIDENCE_SHA256)" python3 scripts/ops/gitee_temporary_integration.py publish --purpose "$(GITEE_PUBLICATION_PURPOSE)" --expected-head "$(EXPECTED_HEAD)" --expected-main "$(GITEE_EXPECTED_MAIN)" $(if $(filter 1,$(APPLY)),--apply,) --confirm "$(GITEE_INTEGRATION_CONFIRM)"

verify.gitee.integration.unit: guard.prod.forbid
	@python3 -m unittest scripts.ops.test_gitee_temporary_integration

.PHONY: verify.gitee.publication_gate.unit
verify.gitee.publication_gate.unit: guard.prod.forbid
	@python3 -m unittest scripts.ops.test_gitee_ci_publication_gate

verify.pr.push.unit: guard.prod.forbid
	@bash scripts/ops/git_safe_push.sh --self-test
	@python3 scripts/verify/test_pr_publish_preflight.py

verify.pr.review.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/pr_review_submit.py scripts/ops/test_pr_review_submit.py
	@python3 -m unittest scripts.ops.test_pr_review_submit

# Explicit full-local diagnostic. This target is intentionally not a
# prerequisite of pr.merge: ordinary candidates use ci.local.iteration plus
# risk-selected affected checks, while the remote PR gates own merge eligibility.
pr.merge.local_quick_gate:
	@bash -c '\
	set -euo pipefail; \
	EXPECTED="$${EXPECTED_HEAD:-}"; \
	if ! [[ "$$EXPECTED" =~ ^[0-9a-f]{40}$$ ]]; then \
	  echo "[DENY] pr.merge.local_quick_gate: EXPECTED_HEAD must be a full 40-character lowercase commit SHA"; exit 7; \
	fi; \
	LOCAL_HEAD="$$(git rev-parse HEAD)"; \
	if [ "$$LOCAL_HEAD" != "$$EXPECTED" ]; then \
	  echo "[DENY] pr.merge.local_quick_gate: local HEAD $$LOCAL_HEAD does not match EXPECTED_HEAD $$EXPECTED; checkout the PR head first"; exit 11; \
	fi; \
	if [ -n "$$(git status --porcelain)" ]; then \
	  echo "[DENY] pr.merge.local_quick_gate: working tree must be clean (ci.local.quick must run on the exact PR head)"; \
	  git status --porcelain; exit 12; \
	fi; \
	if [ "$${PR_MERGE_LOCAL_QUICK_GATE_SKIP:-0}" = "1" ]; then \
	  echo "[pr.merge.local_quick_gate] SKIP: PR_MERGE_LOCAL_QUICK_GATE_SKIP=1 (unit-test harness; quick suite not run)"; exit 0; \
	fi; \
	if python3 scripts/ops/local_quick_evidence.py verify --expected-head "$$EXPECTED" >/dev/null 2>&1; then \
	  echo "[pr.merge.local_quick_gate] REUSE: exact-head ci.local.quick evidence verified for $$EXPECTED"; exit 0; \
	fi; \
	if [ -n "$${PR_MERGE_BOOKKEEPING_TERMINAL_RETIRE:-}" ]; then \
	  echo "[pr.merge.local_quick_gate] BOOKKEEPING TERMINAL RETIRE acknowledged reason=$${PR_MERGE_BOOKKEEPING_TERMINAL_RETIRE}"; \
	else \
	  BB_REF="$${PR_MERGE_BOOKKEEPING_BASE_REF:-origin/main}"; \
	  BB_BASE="$$(git merge-base "$$EXPECTED" "$$BB_REF" 2>/dev/null || true)"; \
	  BB_CHANGED=""; \
	  if [ -n "$$BB_BASE" ] && BB_CHANGED="$$(python3 scripts/ops/local_quick_evidence.py bookkeeping-delta --base "$$BB_BASE" --expected-head "$$EXPECTED" 2>/dev/null)"; then \
	    echo "[pr.merge.local_quick_gate] DENY: bookkeeping-only candidate without a reusable ancestor receipt (diff vs $$BB_BASE is confined to declared bookkeeping paths)"; \
	    printf "%s\n" "$$BB_CHANGED" | sed "s|^|  bookkeeping-path: |"; \
	    echo "[pr.merge.local_quick_gate] an unchanged runtime tree can carry an ancestor ci.local.quick receipt forward; no such receipt was usable here. Run/goal/docs bookkeeping should ride along with the adjacent product candidate, or establish one receipt with make ci.local.quick."; \
	    echo "[pr.merge.local_quick_gate] for an actual terminal goal retirement, rerun with PR_MERGE_BOOKKEEPING_TERMINAL_RETIRE=<reason>."; \
	    exit 13; \
	  fi; \
	fi; \
	echo "[pr.merge.local_quick_gate] evidence miss; running fail-closed fallback"; \
	echo "[pr.merge.local_quick_gate] running make ci.local.quick on $$EXPECTED (this takes several minutes)"; \
	env -u MAKEOVERRIDES -u MAKEFLAGS -u MFLAGS $(MAKE) --no-print-directory ci.local.quick; \
	python3 scripts/ops/local_quick_evidence.py verify --expected-head "$$EXPECTED" >/dev/null; \
	echo "[pr.merge.local_quick_gate] PASS"; \
	'

DELIVERY_MERGE_PREFLIGHT_REPORT ?= .runtime/validation-delivery/merge-preflight.json

.PHONY: pr.merge.preflight
pr.merge.preflight: guard.prod.forbid
	@case "$(PR_STACK)" in 0|1) ;; *) echo "[DENY] pr.merge.preflight: PR_STACK must be 0 or 1"; exit 2 ;; esac
	@python3 scripts/ops/validation_delivery_plan.py --pr "$(PR)" --expected-head "$(EXPECTED_HEAD)" --expected-base "$(PR_BASE)" --manifest "$(ACCEPTANCE_EVOLUTION_EVIDENCE)" --output "$(DELIVERY_MERGE_PREFLIGHT_REPORT)" --require-ready

# Read-only preparation: existing affected evidence/identity and live
# PR readiness checks. Never route this name to pr.merge.prep (remote POST).
# `make -n pr.merge.prepare ...` displays the entire plan without executing it.
.PHONY: pr.merge.prepare
pr.merge.prepare: pr.merge.preflight
	@python3 scripts/ops/integration_cycle.py merge-readiness --pr "$(PR)" $(if $(filter 1,$(PR_STACK)),--stack --expected-base "$(PR_BASE)",)

# Ordinary incremental integration: remote gates own merge eligibility.
# The explicit legacy Quick diagnostic target is not a merge prerequisite.
pr.merge: guard.prod.forbid pr.merge.preflight
	@python3 scripts/ops/integration_cycle.py merge-readiness --pr "$(PR)" $(if $(filter 1,$(PR_STACK)),--stack --expected-base "$(PR_BASE)",)
	@python3 scripts/ops/validation_delivery_plan.py --pr "$(PR)" --expected-head "$(EXPECTED_HEAD)" --expected-base "$(PR_BASE)" --manifest "$(ACCEPTANCE_EVOLUTION_EVIDENCE)" --output "$(DELIVERY_MERGE_PREFLIGHT_REPORT)" --verify-pr-identity
	@bash -c '\
	set -euo pipefail; \
	BR="$$(git rev-parse --abbrev-ref HEAD)"; \
	if ! echo "$$BR" | grep -Eq "$(CODEX_ALLOWED_WRITE_BRANCH_REGEX)"; then \
	  echo "[DENY] pr.merge: branch not allowed: $$BR"; exit 2; \
	fi; \
	ENV_NAME="$${ENV:-dev}"; \
	if [ "$$ENV_NAME" = "prod" ]; then \
	  echo "[DENY] pr.merge: ENV=prod is forbidden"; exit 3; \
	fi; \
	if [ -n "$${PROD_DANGER:-}" ]; then \
	  echo "[DENY] pr.merge: PROD_DANGER is set (forbidden)"; exit 4; \
	fi; \
	if ! command -v gh >/dev/null 2>&1; then \
	  echo "[DENY] pr.merge: gh CLI not found"; exit 5; \
	fi; \
	PR="$${PR:-}"; \
	if ! [[ "$$PR" =~ ^[0-9]+$$ ]]; then \
	  echo "[DENY] pr.merge: PR must be a numeric pull request number"; exit 6; \
	fi; \
	EXPECTED="$${EXPECTED_HEAD:-}"; \
	if ! [[ "$$EXPECTED" =~ ^[0-9a-f]{40}$$ ]]; then \
	  echo "[DENY] pr.merge: EXPECTED_HEAD must be a full 40-character lowercase commit SHA"; exit 7; \
	fi; \
	METHOD="$${PR_MERGE_METHOD:-squash}"; \
	case "$$METHOD" in merge|squash|rebase) ;; *) echo "[DENY] pr.merge: invalid PR_MERGE_METHOD=$$METHOD"; exit 7 ;; esac; \
	MERGE_HELP="$$(gh pr merge --help 2>&1)" || { echo "[DENY] pr.merge: unable to inspect gh merge capabilities"; exit 8; }; \
	if [[ "$$MERGE_HELP" != *"--match-head-commit"* ]]; then \
	  echo "[DENY] pr.merge: gh CLI lacks --match-head-commit support"; exit 8; \
	fi; \
	ACTUAL="$$(gh pr view "$$PR" --json headRefOid --jq .headRefOid)"; \
	if ! [[ "$$ACTUAL" =~ ^[0-9a-f]{40}$$ ]]; then \
	  echo "[DENY] pr.merge: live PR head is invalid"; exit 9; \
	fi; \
	echo "[pr.merge] expected_head=$$EXPECTED actual_head=$$ACTUAL"; \
	if [ "$$ACTUAL" != "$$EXPECTED" ]; then \
	  echo "[DENY] pr.merge: live PR head does not match EXPECTED_HEAD"; exit 10; \
	fi; \
	SUBJECT="$${PR_MERGE_SUBJECT:-}"; \
	if [ -z "$$SUBJECT" ]; then SUBJECT="Merge PR #$$PR"; fi; \
	BODY="$${PR_MERGE_BODY:-Merged by Codex through make pr.merge.}"; \
	MERGE_ARGS=("$$PR" "--$$METHOD" "--match-head-commit" "$$EXPECTED" "--subject" "$$SUBJECT" "--body" "$$BODY"); \
	echo "[pr.merge] branch=$$BR ENV=$$ENV_NAME PR=$$PR method=$$METHOD expected_head=$$EXPECTED"; \
	gh pr merge "$${MERGE_ARGS[@]}"; \
	'

# Gate preparation before pr.merge.
#
# The merge-eligibility gates are dispatched via workflow_dispatch (the
# PR workflows deliberately omit `synchronize`, so pushes do not auto-run
# them). A workflow_dispatch run is NOT attached to the PR check suite, so
# the base-branch ruleset (required_status_checks: merge_policy_gate) cannot
# see it. This target verifies every gate is green on the exact PR head and
# then reports the merge_policy_gate commit status, unblocking pr.merge.
# Publication eligibility is separate and governed by release_candidate_gate.
pr.merge.prep:
	@bash -c '\
	set -euo pipefail; \
	PR="$${PR:-}"; \
	if ! [[ "$$PR" =~ ^[0-9]+$$ ]]; then \
	  echo "[DENY] pr.merge.prep: PR must be a numeric pull request number"; exit 1; \
	fi; \
	ACTUAL="$$(gh pr view "$$PR" --json headRefOid --jq .headRefOid)"; \
	if ! [[ "$$ACTUAL" =~ ^[0-9a-f]{40}$$ ]]; then \
	  echo "[DENY] pr.merge.prep: live PR head is invalid"; exit 2; \
	fi; \
	REPO="$$(gh repo view --json nameWithOwner --jq .nameWithOwner)"; \
	for WF in frontend_release_gate merge_policy_gate public_guard professional_quality_gate; do \
	  GATE_STATE="$$(gh api "repos/$$REPO/actions/workflows/$${WF}.yml/runs?head_sha=$${ACTUAL}&per_page=1" --jq ".workflow_runs[0].conclusion // \"missing\"" 2>/dev/null || echo missing)"; \
	  if [ "$$GATE_STATE" != "success" ]; then \
	    echo "[DENY] pr.merge.prep: gate $${WF} not success ($${GATE_STATE}) on PR#$$PR head=$${ACTUAL}; run the gates first"; exit 3; \
	  fi; \
	  echo "[pr.merge.prep] gate $${WF}=success"; \
	done; \
	gh api -X POST "repos/$$REPO/statuses/$${ACTUAL}" \
	  -f state=success -f context=merge_policy_gate \
	  -f description="merge_policy_gate passed (reported by make pr.merge.prep)" \
	  >/dev/null 2>&1 || { echo "[pr.merge.prep] WARN: merge_policy_gate status report failed (non-fatal)"; }; \
	echo "[pr.merge.prep] merge_policy_gate status reported; PR#$$PR ready to merge"; \
	'

pr.status:
	@gh pr status || true

# ------------------ Branch cleanup (Codex-safe) ------------------
.PHONY: branch.cleanup branch.cleanup.feature branch.retire.historical verify.branch.retire.historical workspace.worktree.create workspace.evidence.archive workspace.worktree.cleanup workspace.branch.sync-main workspace.branch.sync-main.extended verify.workspace.branch.sync-main verify.workspace.worktree.guard

CLEAN_BRANCH ?=
CLEAN_BRANCH_REMOTE ?= origin
CREATE_WORKTREE ?=
CREATE_WORKTREE_BRANCH ?=
CREATE_WORKTREE_BASE ?=
CREATE_WORKTREE_CONFIRM ?=
WORKTREE_PREPARE_TARGETS ?= agent.pitfalls.read fe.install.cached
WORKTREE_PREPARE_ENV_FILE ?= $(abspath $(dir $(shell git -C "$(ROOT_DIR)" rev-parse --path-format=absolute --git-common-dir))/.env.dev)
CANDIDATE_WORKTREE ?= $(ROOT_DIR)
EVIDENCE_ARCHIVE_MANIFEST ?=
EVIDENCE_ARCHIVE_ROOT ?=
EVIDENCE_ARCHIVE_CONFIRM ?=
CLEAN_WORKTREE_KEEP_BRANCH ?=
CLEAN_WORKTREE_EXPECTED_HEAD ?=
CLEAN_WORKTREE_CONFIRM ?=
CLEAN_WORKTREE_EVIDENCE_RECEIPT ?=
CLEAN_WORKTREE_RETIREMENT_RECORD ?=
CLEAN_WORKTREE_RECOVERY_BUNDLE ?=
CLEAN_WORKTREE_SUPERSEDED ?=
WORKSPACE_BRANCH_SYNC_ROOT ?= $(ROOT_DIR)
EXPECTED_BRANCH ?=
EXPECTED_OLD_BASE ?=
EXPECTED_MAIN ?=
COVERED_PREFIX ?=
COVERED_MERGE ?=
CONFIRM_WORKSPACE_BRANCH_SYNC ?=
HISTORICAL_RETIREMENT_MANIFEST ?=
HISTORICAL_RETIREMENT_REPORT ?=
HISTORICAL_RETIREMENT_BUNDLE ?=
HISTORICAL_RETIREMENT_MANIFEST_SHA256 ?=
HISTORICAL_RETIREMENT_CONFIRM ?=
HISTORICAL_RETIREMENT_REMOTE ?= origin
HISTORICAL_RETIREMENT_EXPECTED_MAIN ?=
HISTORICAL_RETIREMENT_OPEN_PR_PROVIDER ?= github
HISTORICAL_RETIREMENT_EMIT_MANIFEST ?=
HISTORICAL_RETIREMENT_EMIT_INVENTORY ?=

branch.cleanup: guard.prod.forbid
	@if [ -z "$(CLEAN_BRANCH)" ]; then echo "❌ CLEAN_BRANCH is required"; exit 2; fi
	@if ! echo "$(CLEAN_BRANCH)" | grep -qE '^codex/'; then echo "❌ only codex/* can be deleted"; exit 2; fi
	@echo "[branch.cleanup] governed SHA-bound entry for $(CLEAN_BRANCH) on $(CLEAN_BRANCH_REMOTE)"
	@test -n "$$(git rev-parse --verify --quiet "refs/heads/$(CLEAN_BRANCH)^{commit}")" || { echo "❌ local branch not found: $(CLEAN_BRANCH)"; exit 2; }
	@git fetch "$(CLEAN_BRANCH_REMOTE)" main >/dev/null 2>&1 || true
	@EXPECTED_BRANCH_SHA="$$(git rev-parse --verify "refs/heads/$(CLEAN_BRANCH)^{commit}")" \
	 EXPECTED_MAIN_SHA="$$(git rev-parse --verify "refs/remotes/$(CLEAN_BRANCH_REMOTE)/main^{commit}" 2>/dev/null || git rev-parse --verify "refs/heads/main^{commit}")" \
	 CLEAN_BRANCH_REMOTE="$(CLEAN_BRANCH_REMOTE)" \
	 APPLY="$${APPLY:-0}" \
	 CLEAN_BRANCH_CONFIRM="$${CLEAN_BRANCH_CONFIRM:-}" \
	 bash scripts/ops/branch_cleanup_safe.sh "$(CLEAN_BRANCH)"

branch.cleanup.feature: guard.prod.forbid
	@bash scripts/ops/branch_cleanup_safe.sh "$(CLEAN_BRANCH)"

branch.retire.historical: guard.prod.forbid
	$(if $(filter 1,$(CLOSE_SUPERSEDED_PR)),$(MAKE) --no-print-directory pr.close.superseded,)
	@if [ -z "$(HISTORICAL_RETIREMENT_MANIFEST)" ] && [ -z "$(HISTORICAL_RETIREMENT_EMIT_MANIFEST)$(HISTORICAL_RETIREMENT_EMIT_INVENTORY)" ]; then echo "❌ HISTORICAL_RETIREMENT_MANIFEST is required (or request a read-only --emit output)"; exit 2; fi
	@test -n "$(HISTORICAL_RETIREMENT_EXPECTED_MAIN)" || { echo "❌ HISTORICAL_RETIREMENT_EXPECTED_MAIN is required (full SHA of $(HISTORICAL_RETIREMENT_REMOTE)/main)"; exit 2; }
	@python3 scripts/ops/retire_historical_branch_refs.py \
		$(if $(HISTORICAL_RETIREMENT_MANIFEST),--manifest "$(HISTORICAL_RETIREMENT_MANIFEST)",) \
		--remote "$(HISTORICAL_RETIREMENT_REMOTE)" \
		--expected-main "$(HISTORICAL_RETIREMENT_EXPECTED_MAIN)" \
		--open-pr-provider "$(HISTORICAL_RETIREMENT_OPEN_PR_PROVIDER)" \
		$(if $(HISTORICAL_RETIREMENT_REPORT),--report "$(HISTORICAL_RETIREMENT_REPORT)",) \
		$(if $(HISTORICAL_RETIREMENT_EMIT_MANIFEST),--emit-manifest "$(HISTORICAL_RETIREMENT_EMIT_MANIFEST)",) \
		$(if $(HISTORICAL_RETIREMENT_EMIT_INVENTORY),--emit-inventory "$(HISTORICAL_RETIREMENT_EMIT_INVENTORY)",) \
		$(if $(filter 1,$(PREPARE_BUNDLE)),--prepare-bundle --bundle-output "$(HISTORICAL_RETIREMENT_BUNDLE)",) \
		$(if $(filter 1,$(APPLY)),--apply --bundle-output "$(HISTORICAL_RETIREMENT_BUNDLE)" --approved-manifest-sha256 "$(HISTORICAL_RETIREMENT_MANIFEST_SHA256)" --confirm "$(HISTORICAL_RETIREMENT_CONFIRM)",)

verify.branch.retire.historical: guard.prod.forbid
	$(if $(filter 1,$(CLOSE_SUPERSEDED_PR)),$(MAKE) --no-print-directory pr.close.superseded,)
	@python3 -m py_compile scripts/ops/retire_historical_branch_refs.py scripts/ops/test_retire_historical_branch_refs.py
	@python3 -m unittest scripts/ops/test_retire_historical_branch_refs.py

workspace.worktree.create: guard.prod.forbid
	@test -n "$(CREATE_WORKTREE)" || { echo "❌ CREATE_WORKTREE is required"; exit 2; }
	@test -n "$(CREATE_WORKTREE_BRANCH)" || { echo "❌ CREATE_WORKTREE_BRANCH is required"; exit 2; }
	@test -n "$(CREATE_WORKTREE_BASE)" || { echo "❌ CREATE_WORKTREE_BASE is required"; exit 2; }
	@python3 scripts/ops/safe_worktree_create.py \
		--path "$(CREATE_WORKTREE)" \
		--branch "$(CREATE_WORKTREE_BRANCH)" \
		--base "$(CREATE_WORKTREE_BASE)" \
		$(if $(filter 1,$(APPLY)),--apply --confirm "$(CREATE_WORKTREE_CONFIRM)",)
	@if [ "$(APPLY)" = "1" ]; then \
	  test -f "$(WORKTREE_PREPARE_ENV_FILE)" || { echo "❌ worktree preparation ENV_FILE not found: $(WORKTREE_PREPARE_ENV_FILE)"; exit 2; }; \
	  $(MAKE) --no-print-directory -C "$(CREATE_WORKTREE)" \
	    ENV=dev ENV_FILE="$(WORKTREE_PREPARE_ENV_FILE)" $(WORKTREE_PREPARE_TARGETS); \
	fi

workspace.evidence.archive: guard.prod.forbid
	@test -n "$(EVIDENCE_ARCHIVE_MANIFEST)" || { echo "❌ EVIDENCE_ARCHIVE_MANIFEST is required"; exit 2; }
	@python3 scripts/ops/archive_worktree_delivery_evidence.py \
		--worktree "$(CANDIDATE_WORKTREE)" \
		--manifest "$(EVIDENCE_ARCHIVE_MANIFEST)" \
		$(if $(EVIDENCE_ARCHIVE_ROOT),--archive-root "$(EVIDENCE_ARCHIVE_ROOT)",) \
		$(if $(filter 1,$(APPLY)),--apply --confirm "$(EVIDENCE_ARCHIVE_CONFIRM)",)

workspace.worktree.cleanup: guard.prod.forbid
	@if [ -z "$(CLEAN_WORKTREE)" ]; then echo "❌ CLEAN_WORKTREE is required"; exit 2; fi
	@python3 scripts/ops/safe_worktree_cleanup.py \
		--path "$(CLEAN_WORKTREE)" \
		$(if $(CLEAN_WORKTREE_EVIDENCE_RECEIPT),--evidence-receipt "$(CLEAN_WORKTREE_EVIDENCE_RECEIPT)",) \
		$(if $(CLEAN_WORKTREE_RETIREMENT_RECORD),--retirement-record "$(CLEAN_WORKTREE_RETIREMENT_RECORD)",) \
		$(if $(CLEAN_WORKTREE_RECOVERY_BUNDLE),--recovery-bundle "$(CLEAN_WORKTREE_RECOVERY_BUNDLE)",) \
		$(if $(filter 1,$(CLEAN_WORKTREE_SUPERSEDED)),--superseded-retirement,) \
		$(if $(filter 1,$(APPLY)),--apply,) \
		$(if $(filter 1,$(CLEAN_WORKTREE_KEEP_BRANCH)),--detach-keep-branch --expected-head "$(CLEAN_WORKTREE_EXPECTED_HEAD)",) \
		$(if $(CLEAN_WORKTREE_CONFIRM),--confirm "$(CLEAN_WORKTREE_CONFIRM)",)

workspace.branch.sync-main: guard.prod.forbid
	@test -d "$(WORKSPACE_BRANCH_SYNC_ROOT)" || { echo "❌ WORKSPACE_BRANCH_SYNC_ROOT is not a directory"; exit 2; }
	@cd "$(WORKSPACE_BRANCH_SYNC_ROOT)" && python3 "$(ROOT_DIR)/scripts/ops/safe_branch_sync_main.py" \
		--expected-root "$(WORKSPACE_BRANCH_SYNC_ROOT)" \
		--governance-root "$(ROOT_DIR)" \
		--expected-branch "$(EXPECTED_BRANCH)" \
		--expected-head "$(EXPECTED_HEAD)" \
		--expected-old-base "$(EXPECTED_OLD_BASE)" \
		--expected-main "$(EXPECTED_MAIN)" \
		$(if $(filter 1,$(REGENERATE_GENERATED_EVIDENCE)),--regenerate-evidence,) \
		$(if $(DEPENDENCY_PR),--dependency-pr "$(DEPENDENCY_PR)",) \
		$(if $(DEPENDENCY_HEAD),--dependency-head "$(DEPENDENCY_HEAD)",) \
		$(if $(DEPENDENCY_MERGE),--dependency-merge "$(DEPENDENCY_MERGE)",) \
		--confirm "$(CONFIRM_WORKSPACE_BRANCH_SYNC)"

workspace.branch.sync-main.extended: guard.prod.forbid
	@test -d "$(WORKSPACE_BRANCH_SYNC_ROOT)" || { echo "❌ WORKSPACE_BRANCH_SYNC_ROOT is not a directory"; exit 2; }
	@test -n "$(EXPECTED_COMMIT_COUNT)" || { echo "❌ EXPECTED_COMMIT_COUNT is required"; exit 2; }
	@cd "$(WORKSPACE_BRANCH_SYNC_ROOT)" && python3 "$(ROOT_DIR)/scripts/ops/safe_branch_sync_main.py" \
		--expected-root "$(WORKSPACE_BRANCH_SYNC_ROOT)" \
		--governance-root "$(ROOT_DIR)" \
		--expected-branch "$(EXPECTED_BRANCH)" \
		--expected-head "$(EXPECTED_HEAD)" \
		--expected-old-base "$(EXPECTED_OLD_BASE)" \
		--expected-main "$(EXPECTED_MAIN)" \
		$(if $(filter 1,$(REGENERATE_GENERATED_EVIDENCE)),--regenerate-evidence,) \
		$(if $(DEPENDENCY_PR),--dependency-pr "$(DEPENDENCY_PR)",) \
		$(if $(DEPENDENCY_HEAD),--dependency-head "$(DEPENDENCY_HEAD)",) \
		$(if $(DEPENDENCY_MERGE),--dependency-merge "$(DEPENDENCY_MERGE)",) \
		$(if $(COVERED_PREFIX),--covered-prefix "$(COVERED_PREFIX)",) \
		$(if $(COVERED_MERGE),--covered-merge "$(COVERED_MERGE)",) \
		--expected-commit-count "$(EXPECTED_COMMIT_COUNT)" \
		--allow-extended-history \
		--confirm "$(CONFIRM_WORKSPACE_BRANCH_SYNC)"

# Published branches merge main without rewriting any reviewed commit. Start
# freezes a recovery bundle; finish requires reviewed, staged conflict resolution.
.PHONY: workspace.branch.merge-main
workspace.branch.merge-main: guard.prod.forbid
	@cd "$(WORKSPACE_BRANCH_SYNC_ROOT)" && python3 "$(ROOT_DIR)/scripts/ops/safe_branch_sync_main.py" \
		--expected-root "$(WORKSPACE_BRANCH_SYNC_ROOT)" --governance-root "$(ROOT_DIR)" \
		--expected-branch "$(EXPECTED_BRANCH)" --expected-head "$(EXPECTED_HEAD)" \
		--expected-old-base "$(EXPECTED_OLD_BASE)" --expected-main "$(EXPECTED_MAIN)" \
		--expected-remote-head "$(EXPECTED_REMOTE_HEAD)" \
		--expected-commit-count "$(EXPECTED_COMMIT_COUNT)" --allow-extended-history \
		--published-merge-phase "$(PUBLISHED_MERGE_PHASE)" \
		--confirm "$(CONFIRM_WORKSPACE_BRANCH_SYNC)"

verify.workspace.branch.sync-main: guard.prod.forbid
	@python3 -m py_compile scripts/ops/safe_branch_sync_main.py scripts/ops/test_safe_branch_sync_main.py
	@python3 -m unittest scripts/ops/test_safe_branch_sync_main.py

verify.workspace.worktree.guard: guard.prod.forbid
	@python3 -m py_compile scripts/ops/safe_worktree_create.py scripts/ops/test_safe_worktree_create.py scripts/ops/safe_worktree_cleanup.py scripts/ops/test_safe_worktree_cleanup.py
	@python3 -m unittest scripts/ops/test_safe_worktree_create.py scripts/ops/test_safe_worktree_cleanup.py

# ------------------ Main sync (safe) ------------------
.PHONY: main.sync daily.runtime.main.bundle_sync verify.daily.runtime.main.bundle_sync daily.runtime.candidate.bundle_sync verify.daily.runtime.candidate.bundle_sync mirror.main.gitee main.cutover.controlled candidate.required_checks.dispatch candidate.mirror.gitee daily.runtime.source_revision.align verify.daily.runtime.source_revision.align daily.runtime.frontend.build verify.daily.runtime.frontend.build daily.runtime.build_identity.record verify.daily.runtime.build_identity verify.daily.runtime.build_identity.unit verify.daily.runtime.deployment_identity.unit daily.runtime.main.release daily.runtime.candidate.release verify.daily.runtime.release_orchestration.unit

DAILY_RUNTIME_SSH_HOST ?= sc-root
DAILY_RUNTIME_EXPECTED_SHA ?=
DAILY_RUNTIME_EXPECTED_OLD_SHA ?=
DAILY_RUNTIME_EXPECTED_CANDIDATE_SHA ?=
DAILY_RUNTIME_CANDIDATE_SHA_FLAG ?= $(if $(DAILY_RUNTIME_EXPECTED_CANDIDATE_SHA), --expected-candidate-sha "$(DAILY_RUNTIME_EXPECTED_CANDIDATE_SHA)")
DAILY_RUNTIME_BUNDLE_SYNC_REPORT ?= .runtime/final-acceptance/daily-deployed/bundle-sync.json
DAILY_CANDIDATE_SOURCE_BRANCH ?= $(shell git branch --show-current)
DAILY_CANDIDATE_SOURCE_REPOSITORY ?= $(CURDIR)
DAILY_CANDIDATE_EXPECTED_SHA ?= $(shell git rev-parse HEAD 2>/dev/null)
DAILY_CANDIDATE_EXPECTED_OLD_SHA ?=
DAILY_CANDIDATE_BUNDLE_SYNC_REPORT ?= .runtime/final-acceptance/daily-deployed/candidate-bundle-sync.json

main.sync: guard.prod.forbid
	@echo "[main.sync] checkout main + fast-forward pull"
	@git checkout main
	@git pull --ff-only origin main

verify.daily.runtime.main.bundle_sync: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_bundle_sync.py scripts/ops/test_daily_runtime_bundle_sync.py
	@python3 scripts/ops/test_daily_runtime_bundle_sync.py

daily.runtime.main.bundle_sync: guard.prod.forbid verify.daily.runtime.main.bundle_sync
	@test "$${CONFIRM_DAILY_RUNTIME_BUNDLE_SYNC:-}" = "SYNC_EXACT_DAILY_MAIN_SHA_WITH_BUNDLE" || { echo "exact daily runtime bundle sync confirmation is required" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_bundle_sync.py \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--expected-old-sha "$(DAILY_RUNTIME_EXPECTED_OLD_SHA)" \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)"$(DAILY_RUNTIME_CANDIDATE_SHA_FLAG) \
		--report "$(DAILY_RUNTIME_BUNDLE_SYNC_REPORT)"

verify.daily.runtime.candidate.bundle_sync: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_candidate_bundle_sync.py scripts/ops/test_daily_candidate_bundle_sync.py
	@python3 scripts/ops/test_daily_candidate_bundle_sync.py

daily.runtime.candidate.bundle_sync: guard.prod.forbid verify.daily.runtime.candidate.bundle_sync
	@test "$${CONFIRM_DAILY_CANDIDATE_BUNDLE_SYNC:-}" = "SYNC_EXACT_DAILY_CANDIDATE_SHA_WITH_BUNDLE" || { echo "exact daily candidate bundle sync confirmation is required" >&2; exit 2; }
	@python3 scripts/ops/daily_candidate_bundle_sync.py \
		--source-repository "$(DAILY_CANDIDATE_SOURCE_REPOSITORY)" \
		--source-branch "$(DAILY_CANDIDATE_SOURCE_BRANCH)" \
		--expected-sha "$(DAILY_CANDIDATE_EXPECTED_SHA)" \
		--expected-old-sha "$(DAILY_CANDIDATE_EXPECTED_OLD_SHA)" \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--report "$(DAILY_CANDIDATE_BUNDLE_SYNC_REPORT)"

# The governed code-sync entry checks out an exact SHA but does not declare it.
# The daily runtime serves /api/runtime-version from the SC_SOURCE_REVISION env
# var, so the served identity can lag the deployed tree and make the acceptance
# identity check bind a stale value. This entry declares the exact running HEAD,
# restarts, readbacks the served endpoint and restores the env file on failure.
DAILY_RUNTIME_SOURCE_REVISION_SHA ?= $(DAILY_CANDIDATE_EXPECTED_SHA)
DAILY_RUNTIME_ENV_NAME ?= dev
DAILY_RUNTIME_ENV_FILE ?= .env.dev
DAILY_RUNTIME_SOURCE_REVISION_BASE_URL ?= http://127.0.0.1:18081$(DAILY_RUNTIME_FRONTEND_BUILD_ENTRY_PREFIX)
DAILY_RUNTIME_SOURCE_REVISION_REPORT ?= .runtime/final-acceptance/daily-deployed/source-revision-align.json

verify.daily.runtime.source_revision.align: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_source_revision_align.py scripts/ops/test_daily_runtime_source_revision_align.py
	@python3 scripts/ops/test_daily_runtime_source_revision_align.py

daily.runtime.source_revision.align: guard.prod.forbid verify.daily.runtime.source_revision.align
	@test "$${CONFIRM_DAILY_RUNTIME_SOURCE_REVISION_ALIGN:-}" = "ALIGN_DAILY_RUNTIME_SOURCE_REVISION_WITH_DEPLOYED_HEAD" || { echo "exact daily runtime source-revision alignment confirmation is required" >&2; exit 2; }
	@$(DAILY_RUNTIME_DUTY_BINDING_REQUIRED)
	@python3 scripts/ops/daily_runtime_source_revision_align.py \
		--expected-sha "$(DAILY_RUNTIME_SOURCE_REVISION_SHA)" \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--duty "$(DAILY_RUNTIME_DUTY)" \
		--deployment-environment "$(DAILY_RUNTIME_DEPLOY_ENV)" \
		--base-url "$(DAILY_RUNTIME_SOURCE_REVISION_BASE_URL)" \
		--report "$(DAILY_RUNTIME_SOURCE_REVISION_REPORT)"

# The daily runtime serves a prebuilt static frontend from the nginx bind mount
# (`FRONTEND_DIST_DIR`), but the governed code sync only fast-forwards the git
# tree. A mainline merge that changes frontend sources therefore leaves the
# *served* bundle one generation behind while `/api/runtime-version` reports the
# new commit, and user-level acceptance silently exercises the stale rendering
# surface. This entry builds the served bundle at the exact deployed HEAD with
# the existing governed `make verify.frontend.build`, computes the artifact
# fingerprint with the existing governed `frontend_build_fingerprint.sh`,
# declares that fingerprint as `FRONTEND_BUILD_SHA256` so the runtime revision
# endpoint exposes the served bundle, recreates the governed runtime, and
# readbacks both the declared identity and the served entry asset. A recorded
# receipt for the same exact commit lets an unchanged generation be reused
# without rebuilding.
DAILY_RUNTIME_FRONTEND_BUILD_SHA ?=
# The served face at 18081 belongs to the demo duty, so the database the build
# bakes is that duty's declared database - read from the same declaration the
# duty entry validates, exactly like the platform-admin binding above. A
# hand-maintained copy here would silently bake a stale name after a
# declaration change, and a bare database name does not identify a carrier.
DAILY_RUNTIME_FRONTEND_BUILD_DATABASE ?= $(shell python3 -c 'import json; d=json.load(open("config/ops/daily_runtime_database_duties.v1.json")); print([x["database"] for x in d["duties"] if x["duty"] == "demo"][0])')
DAILY_RUNTIME_FRONTEND_BUILD_BASE_URL ?= http://127.0.0.1:18081
DAILY_RUNTIME_FRONTEND_BUILD_RECEIPT ?= .runtime/final-acceptance/daily-deployed/frontend-build.json
DAILY_RUNTIME_FRONTEND_BUILD_REPORT ?= $(DAILY_RUNTIME_FRONTEND_BUILD_RECEIPT)
# The platform-admin database is a governance fact, so the build input is derived
# from the same duty declaration the duty entry validates instead of being typed
# a second time here: two hand-maintained copies of the authority the
# platform-admin entry mounts would be two dialects of the same fact.
DAILY_RUNTIME_FRONTEND_BUILD_PLATFORM_ADMIN_DB ?= $(shell python3 -c 'import json; print(json.load(open("config/ops/daily_runtime_database_duties.v1.json"))["platform_admin_database"])')
# Batch C: the served identity is published under the demo namespace prefix,
# not at the bare /api path, which is refused with NS_NAMESPACE_REQUIRED.
DAILY_RUNTIME_FRONTEND_BUILD_ENTRY_PREFIX ?= $(shell python3 -c 'import json; print(json.load(open("config/ops/daily_runtime_entry.v1.json"))["public_entry"]["demo_path"])')
DAILY_RUNTIME_DEPLOY_ENV ?= daily
DAILY_RUNTIME_BUILD_IDENTITY_RECEIPT_ROOT ?= .runtime/final-acceptance/daily-deployed/$(DAILY_RUNTIME_DEPLOY_ENV)
DAILY_RUNTIME_BUILD_IDENTITY_RECEIPT ?=
DAILY_RUNTIME_BUILD_IDENTITY_REPORT ?= .runtime/final-acceptance/daily-deployed/build-identity-verification.json
DAILY_RUNTIME_BUILD_IDENTITY_OPERATOR ?= $(shell id -un)

verify.daily.runtime.frontend.build: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_frontend_build_align.py scripts/ops/test_daily_runtime_frontend_build_align.py
	@python3 -m unittest scripts.ops.test_daily_runtime_frontend_build_align

daily.runtime.frontend.build: guard.prod.forbid verify.daily.runtime.frontend.build
	@test "$${CONFIRM_DAILY_RUNTIME_FRONTEND_BUILD:-}" = "BUILD_AND_DECLARE_DAILY_RUNTIME_FRONTEND_AT_DEPLOYED_HEAD" || { echo "exact daily runtime frontend build confirmation is required" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_frontend_build_align.py \
		--expected-sha "$(DAILY_RUNTIME_FRONTEND_BUILD_SHA)" \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--env-name "$(DAILY_RUNTIME_ENV_NAME)" \
		--env-file "$(DAILY_RUNTIME_ENV_FILE)" \
		--database "$(DAILY_RUNTIME_FRONTEND_BUILD_DATABASE)" \
		--base-url "$(DAILY_RUNTIME_FRONTEND_BUILD_BASE_URL)" \
		--platform-admin-database "$(DAILY_RUNTIME_FRONTEND_BUILD_PLATFORM_ADMIN_DB)" \
		--entry-prefix "$(DAILY_RUNTIME_FRONTEND_BUILD_ENTRY_PREFIX)" \
		--deployment-environment "$(DAILY_RUNTIME_DEPLOY_ENV)" \
		--receipt "$(DAILY_RUNTIME_FRONTEND_BUILD_RECEIPT)" \
		--report "$(DAILY_RUNTIME_FRONTEND_BUILD_REPORT)"

verify.daily.runtime.build_identity.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_build_identity.py scripts/ops/test_daily_runtime_build_identity.py
	@python3 scripts/ops/test_daily_runtime_build_identity.py

verify.daily.runtime.build_identity: guard.prod.forbid verify.daily.runtime.build_identity.unit
	@python3 scripts/ops/daily_runtime_build_identity.py verify \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--deployment-environment "$(DAILY_RUNTIME_DEPLOY_ENV)" \
		--receipt "$(DAILY_RUNTIME_BUILD_IDENTITY_RECEIPT)" \
		--report "$(DAILY_RUNTIME_BUILD_IDENTITY_REPORT)"

daily.runtime.build_identity.record: guard.prod.forbid verify.daily.runtime.build_identity.unit
	@test "$${CONFIRM_DAILY_RUNTIME_BUILD_IDENTITY_RECORD:-}" = "RECORD_EXACT_DAILY_RUNTIME_BUILD_IDENTITY" || { echo "exact daily runtime build-identity receipt confirmation is required" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_build_identity.py record \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--deployment-environment "$(DAILY_RUNTIME_DEPLOY_ENV)" \
		--receipt-root "$(DAILY_RUNTIME_BUILD_IDENTITY_RECEIPT_ROOT)" \
		--operator "$(DAILY_RUNTIME_BUILD_IDENTITY_OPERATOR)"

# The daily runtime has no outgoing-mail sender declared, so product transitions
# that notify a reviewer fail inside mail.mail._send and roll the whole business
# transition back. This entry declares one sender identity through the existing
# governed `make odoo.shell.exec` entry and proves it with the existing read-only
# `make prod.guard.mail_from` guard. It writes only mail-sender configuration.
.PHONY: daily.runtime.mail_sender.prepare verify.daily.runtime.mail_sender.prepare
# Empty on purpose: a database name no longer identifies a target.  Every
# governed daily-runtime entry binds a declared duty through
# ``DAILY_RUNTIME_DUTY`` and the rebuilt demo carrier and the preserved
# pre-governance source both answer to ``sc_demo``.  An explicit value
# stays available to a deliberate cross-carrier audit, and the tools
# refuse it when a duty would have to be guessed.
DAILY_RUNTIME_DATABASE ?=
# Which declared duty a read-only daily-runtime inventory binds to. The owner
# ruling of 2026-10-16 makes a database *name* insufficient: the rebuilt demo
# carrier and the preserved historic source both carry ``sc_demo``, so an entry
# that measures one served face has to name the carrier it means. It is
# required rather than defaulted -- a lane-chosen default would be the entry
# picking the target, which is exactly the decision this selector exists to
# force. The tools refuse a name two carriers share; this variable is how the
# runbook answers that refusal.
DAILY_RUNTIME_DUTY ?=
DAILY_RUNTIME_DUTY_FLAG ?= $(if $(DAILY_RUNTIME_DUTY),--duty "$(DAILY_RUNTIME_DUTY)",)
DAILY_RUNTIME_DUTY_BINDING_REQUIRED = test -n "$(DAILY_RUNTIME_DUTY)" || { echo "DAILY_RUNTIME_DUTY must name the declared duty this entry binds; a database name alone no longer identifies a target" >&2; exit 2; }
DAILY_RUNTIME_MAIL_SENDER_FROM ?= noreply@sc-daily.local
DAILY_RUNTIME_MAIL_SENDER_BASE_URL ?= http://1.95.85.92:18081
DAILY_RUNTIME_MAIL_SENDER_REPORT ?= .runtime/final-acceptance/daily-deployed/mail-sender-prepare.json

verify.daily.runtime.mail_sender.prepare: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_mail_sender_prepare.py scripts/ops/test_daily_runtime_mail_sender_prepare.py
	@python3 -m unittest scripts.ops.test_daily_runtime_mail_sender_prepare

daily.runtime.mail_sender.prepare: guard.prod.forbid verify.daily.runtime.mail_sender.prepare
	@test "$${CONFIRM_DAILY_RUNTIME_MAIL_SENDER_PREPARE:-}" = "PREPARE_DAILY_RUNTIME_OUTGOING_MAIL_SENDER" || { echo "exact daily runtime mail-sender preparation confirmation is required" >&2; exit 2; }
	@$(DAILY_RUNTIME_DUTY_BINDING_REQUIRED)
	@python3 scripts/ops/daily_runtime_mail_sender_prepare.py \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--sender "$(DAILY_RUNTIME_MAIL_SENDER_FROM)" \
		--database "$(DAILY_RUNTIME_DATABASE)" \
		$(DAILY_RUNTIME_DUTY_FLAG) \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--base-url "$(DAILY_RUNTIME_MAIL_SENDER_BASE_URL)" \
		--report "$(DAILY_RUNTIME_MAIL_SENDER_REPORT)"

# The daily runtime carried 34,891 payment requests before any data space was
# declared. Every company ceiling resolves row visibility through
# `user._sc_data_company_ids()`, which reads the declared environment role and
# `sc.tenant.company.registration`, so an undeclared role with no registration
# made every business row invisible to every principal and the product served an
# empty surface. This entry performs the governed onboarding the platform already
# owns (declare the role, onboard the environment main company as the demo data
# space through the shape this database needs, enroll its operators) through the
# existing governed `make odoo.shell.exec`
# entry. It never edits a business row; without the exact confirmation it is a
# read-only plan, and `--plan` forces that mode.
.PHONY: daily.runtime.data_space.onboard verify.daily.runtime.data_space.onboard
DAILY_RUNTIME_DATA_SPACE_ROLE ?= platform_internal_demo
DAILY_RUNTIME_DATA_SPACE_TENANT_KEY ?= sc-demo-main
DAILY_RUNTIME_DATA_SPACE_REPORT ?= .runtime/final-acceptance/daily-deployed/data-space-onboard.json

verify.daily.runtime.data_space.onboard: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_data_space_onboard.py scripts/ops/test_daily_runtime_data_space_onboard.py
	@python3 -m unittest scripts.ops.test_daily_runtime_data_space_onboard

daily.runtime.data_space.onboard.plan: guard.prod.forbid verify.daily.runtime.data_space.onboard
	@$(DAILY_RUNTIME_DUTY_BINDING_REQUIRED)
	@python3 scripts/ops/daily_runtime_data_space_onboard.py \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--database "$(DAILY_RUNTIME_DATABASE)" \
		$(DAILY_RUNTIME_DUTY_FLAG) \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--role "$(DAILY_RUNTIME_DATA_SPACE_ROLE)" \
		--tenant-key "$(DAILY_RUNTIME_DATA_SPACE_TENANT_KEY)" \
		--base-url "$(DAILY_RUNTIME_MAIL_SENDER_BASE_URL)" \
		--plan \
		--report "$(DAILY_RUNTIME_DATA_SPACE_REPORT)"

daily.runtime.data_space.onboard: guard.prod.forbid verify.daily.runtime.data_space.onboard
	@test "$${CONFIRM_DAILY_RUNTIME_DATA_SPACE_ONBOARD:-}" = "ONBOARD_DAILY_RUNTIME_DEMO_DATA_SPACE" || { echo "exact daily runtime data-space onboarding confirmation is required" >&2; exit 2; }
	@$(DAILY_RUNTIME_DUTY_BINDING_REQUIRED)
	@python3 scripts/ops/daily_runtime_data_space_onboard.py \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--database "$(DAILY_RUNTIME_DATABASE)" \
		$(DAILY_RUNTIME_DUTY_FLAG) \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--role "$(DAILY_RUNTIME_DATA_SPACE_ROLE)" \
		--tenant-key "$(DAILY_RUNTIME_DATA_SPACE_TENANT_KEY)" \
		--base-url "$(DAILY_RUNTIME_MAIL_SENDER_BASE_URL)" \
		--report "$(DAILY_RUNTIME_DATA_SPACE_REPORT)"


.PHONY: verify.daily.runtime.database.identity.inventory daily.runtime.database.identity.inventory
DAILY_RUNTIME_DATABASE_IDENTITY_REPORT ?= .runtime/final-acceptance/daily-deployed/database-identity-inventory.json

verify.daily.runtime.database.identity.inventory: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_database_identity_inventory.py scripts/ops/test_daily_runtime_database_identity_inventory.py
	@python3 -m unittest scripts.ops.test_daily_runtime_database_identity_inventory

daily.runtime.database.identity.inventory: guard.prod.forbid verify.daily.runtime.database.identity.inventory
	@test -n "$(DAILY_RUNTIME_EXPECTED_SHA)" || { echo "DAILY_RUNTIME_EXPECTED_SHA must be the deployed runtime source revision" >&2; exit 2; }
	@$(DAILY_RUNTIME_DUTY_BINDING_REQUIRED)
	@python3 scripts/ops/daily_runtime_database_identity_inventory.py \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--database "$(DAILY_RUNTIME_DATABASE)" \
		$(DAILY_RUNTIME_DUTY_FLAG) \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--report "$(DAILY_RUNTIME_DATABASE_IDENTITY_REPORT)"


# The identity inventory answers the cluster question. The tenant topology
# inventory answers the tenant question: which registration (and declared
# data purpose) exists in each database, which product-line revision each
# database has installed, and how many business rows each model carries per
# owning company -- including rows no company owns. A database *name* is not
# evidence about what it carries, so this is what the section 11 role binding
# reads before a database task may write. It also checks two invariants that
# must hold whatever the operator binds: a kernel-only database carries no
# business rows, and every company that owns rows is registered with an explicit
# purpose. Read-only; `--report` only writes a local file.
.PHONY: verify.daily.runtime.tenant.topology.inventory daily.runtime.tenant.topology.inventory
DAILY_RUNTIME_TENANT_TOPOLOGY_REPORT ?= .runtime/final-acceptance/daily-deployed/tenant-topology-inventory.json
DAILY_RUNTIME_TOPOLOGY_DATABASES ?= sc_demo,sc_odoo,sc_platform_core,sc_platform_control
# The tenant's own customer addon, when the tenant declares one. Absent means the
# database installs the product line only; the module name itself is never
# carried by this tree.
DAILY_RUNTIME_TOPOLOGY_CUSTOMER_MODULE ?=

verify.daily.runtime.tenant.topology.inventory: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_tenant_topology_inventory.py scripts/ops/test_daily_runtime_tenant_topology_inventory.py
	@python3 -m unittest scripts.ops.test_daily_runtime_tenant_topology_inventory

daily.runtime.tenant.topology.inventory: guard.prod.forbid verify.daily.runtime.tenant.topology.inventory
	@test -n "$(DAILY_RUNTIME_EXPECTED_SHA)" || { echo "DAILY_RUNTIME_EXPECTED_SHA must be the deployed runtime source revision" >&2; exit 2; }
	@$(DAILY_RUNTIME_DUTY_BINDING_REQUIRED)
	@python3 scripts/ops/daily_runtime_tenant_topology_inventory.py \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--database "$(DAILY_RUNTIME_DATABASE)" \
		$(DAILY_RUNTIME_DUTY_FLAG) \
		--databases "$(DAILY_RUNTIME_TOPOLOGY_DATABASES)" \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		$(if $(DAILY_RUNTIME_TOPOLOGY_CUSTOMER_MODULE),--customer-module "$(DAILY_RUNTIME_TOPOLOGY_CUSTOMER_MODULE)") \
		--report "$(DAILY_RUNTIME_TENANT_TOPOLOGY_REPORT)"


# The identity inventory answers the cluster question and the tenant topology
# inventory answers the tenant question. This entry answers the routing question:
# which running Odoo instance serves which database, with which exact filter,
# which published host port and which data volume, and how many live postmasters
# own one cluster data directory. The policy makes a tenant environment a whole
# lifecycle unit and forbids proving isolation by renaming a container or moving
# a port, so the role binding needs the routing fact too. Read-only; `--report`
# only writes a local file.
.PHONY: verify.daily.runtime.routing.inventory daily.runtime.routing.inventory
DAILY_RUNTIME_ROUTING_REPORT ?= .runtime/final-acceptance/daily-deployed/routing-inventory.json
# Empty on purpose: the routing inventory reads the catalog of the cluster its
# *bound duty* declares, and a remembered container name here would silently have the
# entry audit a different carrier once two carriers share a database name. An explicit
# value stays available only for a deliberate cross-carrier audit.
DAILY_RUNTIME_ROUTING_CLUSTER_CONTAINER ?=
DAILY_RUNTIME_RETIRED_STACKS ?= config/ops/daily_runtime_retired_stacks.v1.json

verify.daily.runtime.routing.inventory: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_routing_inventory.py scripts/ops/test_daily_runtime_routing_inventory.py
	@python3 -m unittest scripts.ops.test_daily_runtime_routing_inventory

daily.runtime.routing.inventory: guard.prod.forbid verify.daily.runtime.routing.inventory
	@test -n "$(DAILY_RUNTIME_EXPECTED_SHA)" || { echo "DAILY_RUNTIME_EXPECTED_SHA must be the deployed runtime source revision" >&2; exit 2; }
	@$(DAILY_RUNTIME_DUTY_BINDING_REQUIRED)
	@python3 scripts/ops/daily_runtime_routing_inventory.py \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--database "$(DAILY_RUNTIME_DATABASE)" \
		$(DAILY_RUNTIME_DUTY_FLAG) \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		$(if $(DAILY_RUNTIME_ROUTING_CLUSTER_CONTAINER),--cluster-container "$(DAILY_RUNTIME_ROUTING_CLUSTER_CONTAINER)",) \
		--retired-stacks "$(DAILY_RUNTIME_RETIRED_STACKS)" \
		--report "$(DAILY_RUNTIME_ROUTING_REPORT)"


# One retired stack that is running again is a second writer on a shared data
# volume. The leftovers cannot be removed with `docker stop`: the database
# container declares StopSignal=SIGINT, which PostgreSQL documents as *Fast
# Shutdown* -- the orphan would write a shutdown checkpoint into the WAL the
# surviving live postmaster is using. The reviewed method is the documented
# *Immediate Shutdown* (SIGQUIT, no checkpoint), and redis is stopped without a
# shutdown handler because a graceful Redis stop writes RDB/AOF into the shared
# volume. The entry freezes container/log/volume identity evidence on the host
# before the first state change, never removes a container, volume or WAL file,
# and never runs `pg_resetwal`. The plan is read-only; apply additionally needs
# the exact confirmation token and the digest of the reviewed plan.
.PHONY: verify.daily.runtime.legacy_stack.retire daily.runtime.legacy_stack.retire.plan daily.runtime.legacy_stack.retire.apply
DAILY_RUNTIME_LEGACY_RETIRE_EVIDENCE_ROOT ?= /opt/projects/backups/daily-runtime-legacy-retire
DAILY_RUNTIME_LEGACY_RETIRE_PLAN_REPORT ?= .runtime/final-acceptance/daily-deployed/legacy-stack-retire-plan.json
DAILY_RUNTIME_LEGACY_RETIRE_APPLY_REPORT ?= .runtime/final-acceptance/daily-deployed/legacy-stack-retire-apply.json
DAILY_RUNTIME_LEGACY_RETIRE_PLAN_DIGEST ?=
DAILY_RUNTIME_LEGACY_EXPECTED_SHA_FLAG ?= $(if $(DAILY_RUNTIME_EXPECTED_SHA),--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)")

verify.daily.runtime.legacy_stack.retire: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_legacy_stack_retire.py scripts/ops/test_daily_runtime_legacy_stack_retire.py
	@python3 -m unittest scripts.ops.test_daily_runtime_legacy_stack_retire

daily.runtime.legacy_stack.retire.plan: guard.prod.forbid verify.daily.runtime.legacy_stack.retire
	@python3 scripts/ops/daily_runtime_legacy_stack_retire.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_RETIRED_STACKS)" \
		--evidence-root "$(DAILY_RUNTIME_LEGACY_RETIRE_EVIDENCE_ROOT)" \
		$(DAILY_RUNTIME_LEGACY_EXPECTED_SHA_FLAG) \
		--report "$(DAILY_RUNTIME_LEGACY_RETIRE_PLAN_REPORT)"

daily.runtime.legacy_stack.retire.apply: guard.prod.forbid verify.daily.runtime.legacy_stack.retire
	@test "$${SC_CONFIRM_DAILY_RUNTIME_LEGACY_STACK_RETIRE:-}" = "RETIRE_DAILY_RUNTIME_LEGACY_STACK" || { echo "SC_CONFIRM_DAILY_RUNTIME_LEGACY_STACK_RETIRE=RETIRE_DAILY_RUNTIME_LEGACY_STACK is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_LEGACY_RETIRE_PLAN_DIGEST)" || { echo "DAILY_RUNTIME_LEGACY_RETIRE_PLAN_DIGEST must be the digest of the reviewed plan" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_legacy_stack_retire.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_RETIRED_STACKS)" \
		--evidence-root "$(DAILY_RUNTIME_LEGACY_RETIRE_EVIDENCE_ROOT)" \
		$(DAILY_RUNTIME_LEGACY_EXPECTED_SHA_FLAG) \
		--apply \
		--expect-plan-digest "$(DAILY_RUNTIME_LEGACY_RETIRE_PLAN_DIGEST)" \
		--report "$(DAILY_RUNTIME_LEGACY_RETIRE_APPLY_REPORT)"


# The owner ruling of 2026-10-15 makes every daily database a declared duty: a
# role, a tenant, an environment, a storage namespace and one exact route, with
# "one data directory, one writer" as a fail-closed property rather than a
# convention. This entry is the ops-tool half of that rule. It renders the
# reviewed duty stack definition, creates the application role plus its database
# inside the duty's own cluster, and proves the custody facts from the cluster
# catalog. It never registers a lifecycle state (the platform model owns
# registration) and never installs or upgrades a module. A duty whose declaration
# still says "to be created" is the only shape this entry may mutate: an existing
# duty is observed, never re-rendered or restarted. The plan is read-only and
# writes one local file; apply additionally needs the confirmation token and the
# digest of the reviewed declaration, so an unreviewed edit cannot provision.
.PHONY: verify.daily.runtime.database.duty verify.daily.runtime.duty.identity.unit daily.runtime.database.duty.plan daily.runtime.database.duty.apply
DAILY_RUNTIME_DATABASE_DUTY_DECLARATION ?= config/ops/daily_runtime_database_duties.v1.json
DAILY_RUNTIME_DATABASE_DUTY_PLAN_REPORT ?= .runtime/final-acceptance/daily-deployed/database-duty-plan.json
DAILY_RUNTIME_DATABASE_DUTY_APPLY_REPORT ?= .runtime/final-acceptance/daily-deployed/database-duty-apply.json
DAILY_RUNTIME_DATABASE_DUTY_INITIALIZE_REPORT ?= .runtime/final-acceptance/daily-deployed/database-duty-initialize.json
DAILY_RUNTIME_DATABASE_DUTY_REFRESH_REPORT ?= .runtime/final-acceptance/daily-deployed/database-duty-refresh.json
DAILY_RUNTIME_DATABASE_DUTY_UPGRADE_REPORT ?= .runtime/final-acceptance/daily-deployed/database-duty-upgrade.json
DAILY_RUNTIME_DATABASE_DUTY_SEED_REPORT ?= .runtime/final-acceptance/daily-deployed/database-duty-seed.json
DAILY_RUNTIME_DATABASE_DUTY_RECREATE_REPORT ?= .runtime/final-acceptance/daily-deployed/database-duty-recreate.json
DAILY_RUNTIME_DATABASE_DUTY_RESET_REPORT ?= .runtime/final-acceptance/daily-deployed/customer-tenant-reset.json
DAILY_RUNTIME_DATABASE_DUTY_RESET_PLAN_FOR ?=
DAILY_RUNTIME_DUTY_EXPECT_RESET_MANIFEST_SHA256 ?=
DAILY_RUNTIME_DUTY_SKIP_RECOVERY_POINT ?= 0
DAILY_RUNTIME_DUTY_SKIP_RECOVERY_POINT_REASON ?=
DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST ?=
DAILY_RUNTIME_DATABASE_DUTY_SELECTION ?=
DAILY_RUNTIME_DATABASE_DUTY_PHASE ?= all
DAILY_RUNTIME_DATABASE_DUTY_EXPECTED_SHA_FLAG ?= $(if $(DAILY_RUNTIME_EXPECTED_SHA),--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)")
DAILY_RUNTIME_DATABASE_DUTY_SELECTION_FLAGS ?= $(foreach duty,$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION),--duty "$(duty)")
DAILY_RUNTIME_ENTRY_DECLARATION ?= config/ops/daily_runtime_entry.v1.json
DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST ?=
DAILY_RUNTIME_ENTRY_FLAGS ?= --entry "$(DAILY_RUNTIME_ENTRY_DECLARATION)" $(if $(DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST),--expect-entry-digest "$(DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST)")
DAILY_RUNTIME_ENTRY_VERIFY_REPORT ?= .runtime/final-acceptance/daily-deployed/entry-verify.json
DAILY_RUNTIME_ENTRY_HTTPS_REPORT ?= .runtime/final-acceptance/daily-deployed/entry-https-install.json
DAILY_RUNTIME_ENTRY_HTTPS_MODE ?= verify
DAILY_ENTRY_HTTPS_CONFIRM ?=
DAILY_RUNTIME_NAMESPACE_ENVIRONMENT_ID ?= daily-dev
DAILY_RUNTIME_NAMESPACE_PROJECTION ?=
DAILY_RUNTIME_NAMESPACE_PROJECTION_REPORT ?= .runtime/final-acceptance/daily-deployed/platform-namespace-projection.json
DAILY_RUNTIME_GENERATED_ENTRY ?= .runtime/final-acceptance/daily-deployed/runtime-entry.generated.json
DAILY_RUNTIME_NAMESPACE_ROUTE_REPORT ?= .runtime/final-acceptance/daily-deployed/namespace-route-entry.json
DAILY_RUNTIME_NAMESPACE_CONTROL_DUTY ?=
DAILY_RUNTIME_NAMESPACE_CONTROL_OPERATION ?=
DAILY_RUNTIME_NAMESPACE_CONTROL_NAMESPACE_ID ?=
DAILY_RUNTIME_NAMESPACE_CONTROL_ALIAS ?=
DAILY_RUNTIME_NAMESPACE_CONTROL_DISPLAY_NAME ?=
DAILY_RUNTIME_NAMESPACE_CONTROL_REASON ?=
DAILY_RUNTIME_NAMESPACE_CONTROL_EVIDENCE ?= .runtime/final-acceptance/daily-deployed/namespace-control.json
DAILY_RUNTIME_TENANT_NAMESPACE_DUTY ?=
DAILY_RUNTIME_TENANT_NAMESPACE_OPERATION ?= readback
DAILY_RUNTIME_TENANT_NAMESPACE_EVIDENCE ?= .runtime/final-acceptance/daily-deployed/tenant-namespace-projection.json
DAILY_RUNTIME_TENANT_BOOTSTRAP_DUTY ?=
DAILY_RUNTIME_TENANT_BOOTSTRAP_ALL ?= 0
DAILY_RUNTIME_TENANT_BOOTSTRAP_CARRIER_ROOT ?=
DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION ?= readback
DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLISH_PROOF ?= 0
DAILY_RUNTIME_TENANT_BOOTSTRAP_EXISTING_PASSWORD_STDIN ?= 0
DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST ?=
DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE ?=
DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY ?=
DAILY_RUNTIME_TENANT_BOOTSTRAP_EVIDENCE ?= .runtime/final-acceptance/daily-deployed/tenant-customer-bootstrap.json

# The resolver's own refusals and the customer-binding write path. The product
# tree may not carry a customer identity, so the concrete binding lives 0600
# under ops_root, and both the merge and the write have to be proven without a
# host. This target is the non-zero check the frontend_dev_incremental mapping
# routes those files to, so an in-place edit of the declaration or the resolver
# stops in the inner loop instead of at the frozen candidate.
verify.daily.runtime.duty.identity.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_duty_identity.py scripts/ops/daily_runtime_database_duty.py scripts/ops/test_daily_runtime_duty_identity.py scripts/ops/daily_runtime_duty_odoo_shell.py scripts/ops/test_daily_runtime_duty_odoo_shell.py
	@python3 -m unittest scripts.ops.test_daily_runtime_duty_identity
	@python3 -m unittest scripts.ops.test_daily_runtime_duty_odoo_shell

verify.daily.runtime.database.duty: guard.prod.forbid verify.daily.runtime.duty.identity.unit verify.daily.runtime.entry
	@python3 -m py_compile scripts/ops/daily_runtime_database_duty.py scripts/ops/test_daily_runtime_database_duty.py
	@python3 -m unittest scripts.ops.test_daily_runtime_database_duty

.PHONY: verify.daily.runtime.entry
verify.daily.runtime.entry: guard.prod.forbid
	@python3 -m py_compile scripts/verify/daily_runtime_entry_guard.py scripts/ops/test_daily_runtime_entry.py
	@bash -n deploy/daily-entry/install_https.sh scripts/ops/install_daily_entry_https.sh
	@python3 -m unittest scripts.ops.test_daily_runtime_entry
	@python3 scripts/verify/daily_runtime_entry_guard.py

.PHONY: verify.daily.runtime.namespace.route_entry.unit verify.daily.runtime.namespace.control.unit verify.daily.runtime.namespace.projection.unit verify.daily.runtime.tenant.customer_bootstrap.unit daily.runtime.namespace.control daily.runtime.namespace.projection daily.runtime.tenant.customer_bootstrap daily.runtime.tenant.customer_reset daily.runtime.namespace.route_entry
verify.daily.runtime.namespace.route_entry.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_namespace_route_entry.py scripts/ops/test_daily_runtime_namespace_route_entry.py
	@python3 -m unittest scripts.ops.test_daily_runtime_namespace_route_entry

verify.daily.runtime.namespace.control.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_namespace_control.py scripts/ops/test_daily_runtime_namespace_control.py
	@python3 -m unittest scripts.ops.test_daily_runtime_namespace_control

verify.daily.runtime.namespace.projection.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_tenant_namespace_projection.py scripts/ops/test_daily_runtime_tenant_namespace_projection.py
	@python3 -m unittest scripts.ops.test_daily_runtime_tenant_namespace_projection

verify.daily.runtime.tenant.customer_bootstrap.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_tenant_customer_bootstrap.py scripts/ops/test_daily_runtime_tenant_customer_bootstrap.py
	@python3 -m unittest scripts.ops.test_daily_runtime_tenant_customer_bootstrap

daily.runtime.namespace.control: guard.prod.forbid verify.daily.runtime.namespace.control.unit
	@if [ -n "$(DAILY_RUNTIME_NAMESPACE_CONTROL_DUTY)" ]; then \
	  test -n "$(DAILY_RUNTIME_NAMESPACE_CONTROL_OPERATION)" || { echo "DAILY_RUNTIME_NAMESPACE_CONTROL_OPERATION is required" >&2; exit 2; }; \
	  test -n "$(DAILY_RUNTIME_NAMESPACE_CONTROL_REASON)" || { echo "DAILY_RUNTIME_NAMESPACE_CONTROL_REASON is required" >&2; exit 2; }; \
	  test "$${SC_CONFIRM_DAILY_RUNTIME_NAMESPACE_CONTROL:-}" = "APPLY_GOVERNED_DAILY_RUNTIME_NAMESPACE_OPERATION" || { echo "exact daily runtime namespace control confirmation is required" >&2; exit 2; }; \
	  python3 scripts/ops/daily_runtime_namespace_control.py \
	    --ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
	    --declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
	    --entry "$(DAILY_RUNTIME_ENTRY_DECLARATION)" \
	    --duty "$(DAILY_RUNTIME_NAMESPACE_CONTROL_DUTY)" \
	    --operation "$(DAILY_RUNTIME_NAMESPACE_CONTROL_OPERATION)" \
	    $(if $(DAILY_RUNTIME_NAMESPACE_CONTROL_NAMESPACE_ID),--namespace-id "$(DAILY_RUNTIME_NAMESPACE_CONTROL_NAMESPACE_ID)",) \
	    $(if $(DAILY_RUNTIME_NAMESPACE_CONTROL_ALIAS),--alias "$(DAILY_RUNTIME_NAMESPACE_CONTROL_ALIAS)",) \
	    $(if $(DAILY_RUNTIME_NAMESPACE_CONTROL_DISPLAY_NAME),--display-name "$(DAILY_RUNTIME_NAMESPACE_CONTROL_DISPLAY_NAME)",) \
	    --reason "$(DAILY_RUNTIME_NAMESPACE_CONTROL_REASON)" \
	    --evidence "$(DAILY_RUNTIME_NAMESPACE_CONTROL_EVIDENCE)"; \
	else \
	  echo "[daily.runtime.namespace.control] no explicit operation requested"; \
	fi

daily.runtime.namespace.projection: guard.prod.forbid verify.daily.runtime.namespace.projection.unit
	@test -n "$(DAILY_RUNTIME_TENANT_NAMESPACE_DUTY)" || { echo "DAILY_RUNTIME_TENANT_NAMESPACE_DUTY is required" >&2; exit 2; }
	@test "$(DAILY_RUNTIME_TENANT_NAMESPACE_OPERATION)" = "readback" -o "$(DAILY_RUNTIME_TENANT_NAMESPACE_OPERATION)" = "apply" || { echo "invalid tenant namespace operation" >&2; exit 2; }
	@if [ "$(DAILY_RUNTIME_TENANT_NAMESPACE_OPERATION)" = "apply" ]; then \
	  test "$${SC_CONFIRM_DAILY_RUNTIME_TENANT_NAMESPACE:-}" = "PROJECT_ACTIVE_TENANT_NAMESPACE" || { echo "exact tenant namespace projection confirmation is required" >&2; exit 2; }; \
	fi
	@python3 scripts/ops/daily_runtime_tenant_namespace_projection.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		--duty "$(DAILY_RUNTIME_TENANT_NAMESPACE_DUTY)" \
		--environment-id "$(DAILY_RUNTIME_NAMESPACE_ENVIRONMENT_ID)" \
		--operation "$(DAILY_RUNTIME_TENANT_NAMESPACE_OPERATION)" \
		--evidence "$(DAILY_RUNTIME_TENANT_NAMESPACE_EVIDENCE)"

daily.runtime.tenant.customer_bootstrap: guard.prod.forbid verify.daily.runtime.tenant.customer_bootstrap.unit
ifeq ($(DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION),dispatch)
	@test "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_ALL)" != "1" || { echo "opening dispatch requires explicit customer duties" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_tenant_customer_bootstrap.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		$(foreach duty,$(DAILY_RUNTIME_TENANT_BOOTSTRAP_DUTY),--duty "$(duty)") \
		--carrier-root "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_CARRIER_ROOT)" \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--operation dispatch \
		--evidence "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_EVIDENCE)"
else
	@if [ "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_ALL)" = "1" ]; then \
	  test -n "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_CARRIER_ROOT)" || { echo "DAILY_RUNTIME_TENANT_BOOTSTRAP_CARRIER_ROOT is required for all-tenant mode" >&2; exit 2; }; \
	else \
	  test -n "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_DUTY)" || { echo "DAILY_RUNTIME_TENANT_BOOTSTRAP_DUTY is required" >&2; exit 2; }; \
	  test -n "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST)" || { echo "DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST is required" >&2; exit 2; }; \
	  test -n "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE)" || { echo "DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE is required" >&2; exit 2; }; \
	  test -n "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY)" || { echo "DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY is required" >&2; exit 2; }; \
	fi
	@test "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION)" = "readback" -o "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION)" = "apply" -o "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION)" = "reserve-restore" -o "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION)" = "reconcile-legacy-plan" -o "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION)" = "reconcile-legacy" -o "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION)" = "supplement-role-plan" -o "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION)" = "supplement-role" -o "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION)" = "tenant-owner-grant" -o "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION)" = "tenant-owner-revoke" || { echo "invalid customer bootstrap operation" >&2; exit 2; }
	@if [ "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_ALL)" = "1" ]; then \
	  python3 scripts/ops/daily_runtime_tenant_customer_bootstrap.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		--all-customer-dev \
		--carrier-root "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_CARRIER_ROOT)" \
		--operation "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION)" \
		$(if $(filter 1,$(DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLISH_PROOF)),--publish-platform-proof,) \
		$(if $(filter 1,$(DAILY_RUNTIME_TENANT_BOOTSTRAP_EXISTING_PASSWORD_STDIN)),--existing-admin-password-stdin,) \
		--evidence "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_EVIDENCE)"; \
	else \
	  python3 scripts/ops/daily_runtime_tenant_customer_bootstrap.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		--duty "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_DUTY)" \
		--manifest "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST)" \
		--signature "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE)" \
		--public-key "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY)" \
		--operation "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_OPERATION)" \
		$(if $(DAILY_RUNTIME_EXPECTED_SHA),--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)",) \
		$(if $(DAILY_RUNTIME_TENANT_INSTANCE_RECONCILE_EVIDENCE),--reconcile-instance-evidence "$(DAILY_RUNTIME_TENANT_INSTANCE_RECONCILE_EVIDENCE)",) \
		$(if $(DAILY_RUNTIME_TENANT_PREVIOUS_INSTANCE_GENERATION),--previous-instance-generation "$(DAILY_RUNTIME_TENANT_PREVIOUS_INSTANCE_GENERATION)",) \
		$(if $(filter 1,$(DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLISH_PROOF)),--publish-platform-proof,) \
		$(if $(filter 1,$(DAILY_RUNTIME_TENANT_BOOTSTRAP_EXISTING_PASSWORD_STDIN)),--existing-admin-password-stdin,) \
		--evidence "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_EVIDENCE)"; \
	fi
endif

DAILY_RUNTIME_TENANT_RESET_EVIDENCE ?= .runtime/final-acceptance/daily-deployed/customer-tenant-reset-bootstrap.json
DAILY_RUNTIME_TENANT_RESET_SKIP_RECOVERY ?= 0
DAILY_RUNTIME_TENANT_RESET_REASON ?=

# This is the single governed reset entry for every declared customer dev
# tenant. The signed manifest is verified before any database mutation. The
# database reset and signed bootstrap apply/readback run in one immutable
# sequence; no direct URL, demo seed, or caller-supplied tenant id is accepted.
daily.runtime.tenant.customer_reset: guard.prod.forbid verify.daily.runtime.tenant.customer_bootstrap.unit $(if $(filter 1,$(DAILY_RUNTIME_TENANT_BOOTSTRAP_ALL)),,daily.runtime.namespace.route_entry)
	@if [ "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_ALL)" = "1" ]; then \
	  test -n "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_CARRIER_ROOT)" || { echo "DAILY_RUNTIME_TENANT_BOOTSTRAP_CARRIER_ROOT is required for all-tenant mode" >&2; exit 2; }; \
	else \
	  test -n "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_DUTY)" || { echo "DAILY_RUNTIME_TENANT_BOOTSTRAP_DUTY is required" >&2; exit 2; }; \
	  test -n "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST)" || { echo "DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST is required" >&2; exit 2; }; \
	  test -n "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE)" || { echo "DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE is required" >&2; exit 2; }; \
	  test -n "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY)" || { echo "DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY is required" >&2; exit 2; }; \
	fi
	@test -n "$(DAILY_RUNTIME_EXPECTED_SHA)" || { echo "DAILY_RUNTIME_EXPECTED_SHA is required" >&2; exit 2; }
	@test "$${CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_BOOTSTRAP:-}" = "CREATE_FIRST_BUSINESS_ADMIN_IN_CUSTOMER_DEV_TENANT" || { echo "customer bootstrap confirmation is required" >&2; exit 2; }
	@test "$${CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_RESET:-}" = "RESET_CUSTOMER_TENANT_TO_SIGNED_BOOTSTRAP" || { echo "customer reset confirmation is required" >&2; exit 2; }
	@if [ "$(DAILY_RUNTIME_TENANT_RESET_SKIP_RECOVERY)" = "1" ]; then \
	  test "$${CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_RESET_WITHOUT_RECOVERY:-}" = "RESET_SYNTHETIC_CUSTOMER_TENANT_WITHOUT_RECOVERY_POINT" || { echo "no-backup customer reset confirmation is required" >&2; exit 2; }; \
	  test -n "$(DAILY_RUNTIME_TENANT_RESET_REASON)" || { echo "DAILY_RUNTIME_TENANT_RESET_REASON is required for no-backup reset" >&2; exit 2; }; \
	fi
	@if [ "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_ALL)" = "1" ]; then \
	  python3 scripts/ops/daily_runtime_tenant_customer_bootstrap.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		--all-customer-dev \
		--carrier-root "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_CARRIER_ROOT)" \
		--operation reset \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		$(if $(filter 1,$(DAILY_RUNTIME_TENANT_RESET_SKIP_RECOVERY)),--skip-recovery-point --reset-reason "$(DAILY_RUNTIME_TENANT_RESET_REASON)",) \
		--evidence "$(DAILY_RUNTIME_TENANT_RESET_EVIDENCE)"; \
	else \
	  python3 scripts/ops/daily_runtime_tenant_customer_bootstrap.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		--duty "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_DUTY)" \
		--manifest "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST)" \
		--signature "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE)" \
		--public-key "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY)" \
		--operation reset \
		--entry "$(DAILY_RUNTIME_GENERATED_ENTRY)" \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		$(if $(filter 1,$(DAILY_RUNTIME_TENANT_RESET_SKIP_RECOVERY)),--skip-recovery-point --reset-reason "$(DAILY_RUNTIME_TENANT_RESET_REASON)",) \
		--evidence "$(DAILY_RUNTIME_TENANT_RESET_EVIDENCE)"; \
	fi

# Read-only platform projection plus managed duty bindings produce an ignored
# runtime entry. The tracked bootstrap entry remains customer-agnostic; the
# generated file is the only place a customer route identity can appear.
daily.runtime.namespace.route_entry: guard.prod.forbid verify.daily.runtime.namespace.route_entry.unit daily.runtime.namespace.control
	@args="--ssh-host $(DAILY_RUNTIME_SSH_HOST) --declaration $(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION) --base-entry $(DAILY_RUNTIME_ENTRY_DECLARATION) --environment-id $(DAILY_RUNTIME_NAMESPACE_ENVIRONMENT_ID) --projection-output $(DAILY_RUNTIME_NAMESPACE_PROJECTION_REPORT) --output $(DAILY_RUNTIME_GENERATED_ENTRY) --report $(DAILY_RUNTIME_NAMESPACE_ROUTE_REPORT)"; \
	if [ -n "$(DAILY_RUNTIME_NAMESPACE_PROJECTION)" ]; then args="$$args --projection $(DAILY_RUNTIME_NAMESPACE_PROJECTION)"; fi; \
	python3 scripts/ops/daily_runtime_namespace_route_entry.py $$args

# Live acceptance of the one public entry.  The guard above proves the
# declaration and the reviewed files agree; this target proves the running host
# actually publishes exactly that face.  It is read-only against the host.
.PHONY: daily.runtime.entry.verify
daily.runtime.entry.verify: guard.prod.forbid verify.daily.runtime.entry
ifeq ($(DAILY_RUNTIME_ENTRY_HTTPS_MODE),verify)
	@python3 -m py_compile scripts/ops/daily_runtime_entry_verify.py
	@python3 scripts/ops/daily_runtime_entry_verify.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--entry "$(DAILY_RUNTIME_ENTRY_DECLARATION)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--report "$(DAILY_RUNTIME_ENTRY_VERIFY_REPORT)"
else ifeq ($(DAILY_RUNTIME_ENTRY_HTTPS_MODE),plan)
	@DAILY_RUNTIME_SSH_HOST="$(DAILY_RUNTIME_SSH_HOST)" \
		bash scripts/ops/install_daily_entry_https.sh plan
else ifeq ($(DAILY_RUNTIME_ENTRY_HTTPS_MODE),install)
	@mkdir -p "$(dir $(DAILY_RUNTIME_ENTRY_HTTPS_REPORT))"
	@DAILY_RUNTIME_SSH_HOST="$(DAILY_RUNTIME_SSH_HOST)" \
		DAILY_ENTRY_HTTPS_CONFIRM="$(DAILY_ENTRY_HTTPS_CONFIRM)" \
		bash scripts/ops/install_daily_entry_https.sh apply | \
		tee "$(DAILY_RUNTIME_ENTRY_HTTPS_REPORT)"
else
	@echo "invalid DAILY_RUNTIME_ENTRY_HTTPS_MODE=$(DAILY_RUNTIME_ENTRY_HTTPS_MODE); expected verify, plan or install" >&2; exit 2
endif

daily.runtime.database.duty.plan: guard.prod.forbid verify.daily.runtime.database.duty
	@python3 scripts/ops/daily_runtime_database_duty.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		$(DAILY_RUNTIME_ENTRY_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION_FLAGS) \
		$(foreach duty,$(DAILY_RUNTIME_DATABASE_DUTY_PUBLISHED_FACE_SELECTION),--published-face-duty "$(duty)") \
		$(DAILY_RUNTIME_DATABASE_DUTY_EXPECTED_SHA_FLAG) \
		$(if $(DAILY_RUNTIME_DATABASE_DUTY_RESET_PLAN_FOR),--phase reset --reset-plan-for "$(DAILY_RUNTIME_DATABASE_DUTY_RESET_PLAN_FOR)" --customer-bootstrap-manifest "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST)" --customer-bootstrap-signature "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE)" --customer-bootstrap-public-key "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY)" --expect-reset-manifest-sha256 "$(DAILY_RUNTIME_DUTY_EXPECT_RESET_MANIFEST_SHA256)",) \
		--report "$(DAILY_RUNTIME_DATABASE_DUTY_PLAN_REPORT)"

daily.runtime.database.duty.apply: guard.prod.forbid verify.daily.runtime.database.duty
	@test "$${SC_CONFIRM_DAILY_RUNTIME_DATABASE_DUTY:-}" = "PROVISION_DAILY_RUNTIME_DATABASE_DUTY" || { echo "SC_CONFIRM_DAILY_RUNTIME_DATABASE_DUTY=PROVISION_DAILY_RUNTIME_DATABASE_DUTY is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST must be the digest of the reviewed declaration" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST must be the digest of the reviewed entry declaration" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_database_duty.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		$(DAILY_RUNTIME_ENTRY_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_EXPECTED_SHA_FLAG) \
		--apply \
		--phase "$(DAILY_RUNTIME_DATABASE_DUTY_PHASE)" \
		--expect-declaration-digest "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" \
		--report "$(DAILY_RUNTIME_DATABASE_DUTY_APPLY_REPORT)"

# The application face of an existing duty is a separate mutation from creating
# its cluster: it brings up exactly the services the duty declares and installs
# exactly the module set the duty declares, with demo data always off. It is the
# only phase allowed to touch a duty that already exists, and only when the
# declaration still says ``service_face=to_be_initialized`` -- the declaration
# the owner ruling requires instead of an ops tool choosing a module set. The
# control-plane minimum is therefore a governance decision recorded in
# `config/ops/daily_runtime_database_duties.v1.json`, not an argument here.
.PHONY: daily.runtime.database.duty.initialize
daily.runtime.database.duty.initialize: guard.prod.forbid verify.daily.runtime.database.duty
	@test "$${SC_CONFIRM_DAILY_RUNTIME_DATABASE_DUTY:-}" = "PROVISION_DAILY_RUNTIME_DATABASE_DUTY" || { echo "SC_CONFIRM_DAILY_RUNTIME_DATABASE_DUTY=PROVISION_DAILY_RUNTIME_DATABASE_DUTY is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST must be the digest of the reviewed declaration" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST must be the digest of the reviewed entry declaration" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_database_duty.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		$(DAILY_RUNTIME_ENTRY_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_EXPECTED_SHA_FLAG) \
		--apply \
		--phase initialize \
		--customer-bootstrap-manifest "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST)" \
		--customer-bootstrap-signature "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE)" \
		--customer-bootstrap-public-key "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY)" \
		--expect-declaration-digest "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" \
		--report "$(DAILY_RUNTIME_DATABASE_DUTY_INITIALIZE_REPORT)"


# A duty that already serves keeps the stack it was created from. That is
# correct until the *reviewed* stack definition changes: the container then
# reads an environment the declaration no longer names, and the disagreement is
# invisible because the duty still reports itself healthy. This entry re-renders
# the reviewed definition into exactly the selected, already-serving duties and
# recreates their declared services, so the running container is observed to
# read the declared runtime environment. It creates no cluster object, installs
# no module and never touches a duty that is not declared as serving.
.PHONY: daily.runtime.database.duty.refresh
daily.runtime.database.duty.refresh: guard.prod.forbid verify.daily.runtime.database.duty
	@test "$${SC_CONFIRM_DAILY_RUNTIME_DUTY_REFRESH:-}" = "REFRESH_DAILY_RUNTIME_DUTY_STACK_AND_APPLICATION" || { echo "SC_CONFIRM_DAILY_RUNTIME_DUTY_REFRESH=REFRESH_DAILY_RUNTIME_DUTY_STACK_AND_APPLICATION is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION)" || { echo "DAILY_RUNTIME_DATABASE_DUTY_SELECTION must name the duties to refresh" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST must be the digest of the reviewed declaration" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST must be the digest of the reviewed entry declaration" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_database_duty.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		$(DAILY_RUNTIME_ENTRY_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_EXPECTED_SHA_FLAG) \
		--apply \
		--phase refresh \
		--expect-declaration-digest "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" \
		--report "$(DAILY_RUNTIME_DATABASE_DUTY_REFRESH_REPORT)"
	@$(if $(filter platform_control,$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION)),$(MAKE) --no-print-directory daily.runtime.platform.admin.credential.converge,echo "[refresh] platform_control not selected; the declared platform administrator credential was not reconciled")


# An upgrade rewrites the declared module set of a duty that already serves from
# the deployed source tree, which makes it the only phase that runs the declared
# modules' migrations -- so it names its own token instead of inheriting the
# refresh one and reading as a re-render. It takes no module argument of its own:
# the set comes from the reviewed declaration, the same set ``initialize``
# installs. Before it writes, the entry captures and *verifies* a pre-upgrade
# recovery point inside the duty's own declared backup namespace, and it refuses
# a duty whose bootstrap never finished installing ``base``.
.PHONY: daily.runtime.database.duty.upgrade
daily.runtime.database.duty.upgrade: guard.prod.forbid verify.daily.runtime.database.duty
	@test "$${SC_CONFIRM_DAILY_RUNTIME_DUTY_UPGRADE:-}" = "UPGRADE_DAILY_RUNTIME_DUTY_DECLARED_MODULES" || { echo "SC_CONFIRM_DAILY_RUNTIME_DUTY_UPGRADE=UPGRADE_DAILY_RUNTIME_DUTY_DECLARED_MODULES is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION)" || { echo "DAILY_RUNTIME_DATABASE_DUTY_SELECTION must name the duties to upgrade" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST must be the digest of the reviewed declaration" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST must be the digest of the reviewed entry declaration" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_database_duty.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		$(DAILY_RUNTIME_ENTRY_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_EXPECTED_SHA_FLAG) \
		--apply \
		--phase upgrade \
		--expect-declaration-digest "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" \
		--report "$(DAILY_RUNTIME_DATABASE_DUTY_UPGRADE_REPORT)"


# Demo data is produced by the product's own seed chain, never by a substitute
# fixture lane and never by writing a terminal business state from an ops entry.
# This target is that chain's governed entry: the declaration names the carrier
# and the profile, the entry refuses any other carrier or a duty that does not
# declare ``data_purpose=demo``, and the module's own guard re-checks the
# database, the runtime environment and the explicit demo-data switch from
# inside the running container before a single row is written.
.PHONY: daily.runtime.database.duty.seed
daily.runtime.database.duty.seed: guard.prod.forbid verify.daily.runtime.database.duty
	@test "$${SC_CONFIRM_DAILY_RUNTIME_DUTY_SEED:-}" = "SEED_DAILY_RUNTIME_DUTY_DEMO_DATA" || { echo "SC_CONFIRM_DAILY_RUNTIME_DUTY_SEED=SEED_DAILY_RUNTIME_DUTY_DEMO_DATA is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION)" || { echo "DAILY_RUNTIME_DATABASE_DUTY_SELECTION must name the demo duty to seed" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST must be the digest of the reviewed declaration" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST must be the digest of the reviewed entry declaration" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_database_duty.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		$(DAILY_RUNTIME_ENTRY_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_EXPECTED_SHA_FLAG) \
		--apply \
		--phase seed \
		--expect-declaration-digest "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" \
		--report "$(DAILY_RUNTIME_DATABASE_DUTY_SEED_REPORT)"


# Rebuilding a demo duty is the only phase that drops business rows. It is
# narrowed to duties that declare ``data_purpose=demo`` and whose carrier is not
# a preserved historic source, captures and verifies a recovery point inside the
# duty's own backup namespace first, then replays the same governed sequence a
# first build uses: declared stack, container base bootstrap, declared modules,
# declared demo chain. A demo is reproducible data, so "make it again" is a
# supported operation; a customer duty's rows are not, and this token never
# touches one.
.PHONY: daily.runtime.database.duty.recreate
daily.runtime.database.duty.recreate: guard.prod.forbid verify.daily.runtime.database.duty
	@test "$${SC_CONFIRM_DAILY_RUNTIME_DUTY_RECREATE:-}" = "RECREATE_DAILY_RUNTIME_DUTY_FROM_DECLARED_SEED" || { echo "SC_CONFIRM_DAILY_RUNTIME_DUTY_RECREATE=RECREATE_DAILY_RUNTIME_DUTY_FROM_DECLARED_SEED is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION)" || { echo "DAILY_RUNTIME_DATABASE_DUTY_SELECTION must name the demo duty to rebuild" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST must be the digest of the reviewed declaration" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST must be the digest of the reviewed entry declaration" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_database_duty.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		$(DAILY_RUNTIME_ENTRY_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_EXPECTED_SHA_FLAG) \
		--apply \
		--phase recreate \
		--expect-declaration-digest "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" \
		--report "$(DAILY_RUNTIME_DATABASE_DUTY_RECREATE_REPORT)"


# A customer reset drops and recreates one declared development tenant database,
# installs its declared modules, and leaves the application ready for the signed
# first-business bootstrap. It never creates demo rows. Other customer tenants
# require a verified recovery point; a synthetic no-backup reset requires both
# the exact reset token and the bootstrap orchestrator's separate skip token.
.PHONY: daily.runtime.database.duty.reset
daily.runtime.database.duty.reset: guard.prod.forbid verify.daily.runtime.database.duty
	@test "$${SC_CONFIRM_DAILY_RUNTIME_DUTY_RESET:-}" = "RESET_DAILY_RUNTIME_CUSTOMER_TENANT_FROM_SIGNED_BOOTSTRAP" || { echo "SC_CONFIRM_DAILY_RUNTIME_DUTY_RESET=RESET_DAILY_RUNTIME_CUSTOMER_TENANT_FROM_SIGNED_BOOTSTRAP is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION)" || { echo "DAILY_RUNTIME_DATABASE_DUTY_SELECTION must name the customer duty to reset" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST)" || { echo "DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST is required" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_database_duty.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--declaration "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION)" \
		$(DAILY_RUNTIME_ENTRY_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_SELECTION_FLAGS) \
		$(DAILY_RUNTIME_DATABASE_DUTY_EXPECTED_SHA_FLAG) \
		--apply \
		--phase reset \
		--expect-reset-manifest-sha256 "$(DAILY_RUNTIME_DUTY_EXPECT_RESET_MANIFEST_SHA256)" \
		--customer-bootstrap-manifest "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST)" \
		--customer-bootstrap-signature "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE)" \
		--customer-bootstrap-public-key "$(DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY)" \
		--expect-declaration-digest "$(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)" \
		$(if $(filter 1,$(DAILY_RUNTIME_DUTY_SKIP_RECOVERY_POINT)),--skip-recovery-point --skip-recovery-point-reason "$(DAILY_RUNTIME_DUTY_SKIP_RECOVERY_POINT_REASON)",) \
		--report "$(DAILY_RUNTIME_DATABASE_DUTY_RESET_REPORT)"


# The daily runtime serves a customer tenant duty from a *customer* addons tree
# (P2 content owned by the customer delivery repository), so that tree has to
# reach the governed daily namespace before any install can be reviewed. This
# entry delivers one exact customer commit into `/opt/sce/tenant-addons/daily`
# read-only and content-addressed, and proves the delivered tree equals the
# archive that was sent. The read-only plan is the default; only `--apply` writes.
.PHONY: verify.daily.runtime.tenant.addons daily.runtime.tenant.addons.plan daily.runtime.tenant.addons.deliver
DAILY_RUNTIME_TENANT_CUSTOMER_REPOSITORY ?=
DAILY_RUNTIME_TENANT_SHA ?=
# The modules the reviewed customer commit must carry, space separated. The
# product tree ships no customer module name: naming one here would deliver that
# tenant's identity to every tenant that reads the tree, so the operator names
# the modules and the entry refuses an empty list.
DAILY_RUNTIME_TENANT_MODULES ?=
DAILY_RUNTIME_TENANT_ADDONS_REPORT ?= .runtime/final-acceptance/daily-deployed/tenant-addons-delivery.json

verify.daily.runtime.tenant.addons: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_tenant_addons_deliver.py scripts/ops/test_daily_runtime_tenant_addons_deliver.py
	@python3 -m unittest scripts.ops.test_daily_runtime_tenant_addons_deliver

daily.runtime.tenant.addons.plan: guard.prod.forbid verify.daily.runtime.tenant.addons
	@test -n "$(DAILY_RUNTIME_TENANT_CUSTOMER_REPOSITORY)" || { echo "DAILY_RUNTIME_TENANT_CUSTOMER_REPOSITORY is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_TENANT_SHA)" || { echo "DAILY_RUNTIME_TENANT_SHA must be the reviewed exact customer commit" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_TENANT_MODULES)" || { echo "DAILY_RUNTIME_TENANT_MODULES must name the modules the reviewed commit carries" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_tenant_addons_deliver.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--customer-repository "$(DAILY_RUNTIME_TENANT_CUSTOMER_REPOSITORY)" \
		--tenant-sha "$(DAILY_RUNTIME_TENANT_SHA)" \
		$(foreach module,$(DAILY_RUNTIME_TENANT_MODULES),--require-module "$(module)") \
		--report "$(DAILY_RUNTIME_TENANT_ADDONS_REPORT)"

daily.runtime.tenant.addons.deliver: guard.prod.forbid verify.daily.runtime.tenant.addons
	@test -n "$(DAILY_RUNTIME_TENANT_CUSTOMER_REPOSITORY)" || { echo "DAILY_RUNTIME_TENANT_CUSTOMER_REPOSITORY is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_TENANT_SHA)" || { echo "DAILY_RUNTIME_TENANT_SHA must be the reviewed exact customer commit" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_TENANT_MODULES)" || { echo "DAILY_RUNTIME_TENANT_MODULES must name the modules the reviewed commit carries" >&2; exit 2; }
	@test "$${SC_CONFIRM_DAILY_RUNTIME_TENANT_ADDONS:-}" = "DELIVER_EXACT_DAILY_RUNTIME_TENANT_ADDONS" || { echo "SC_CONFIRM_DAILY_RUNTIME_TENANT_ADDONS=DELIVER_EXACT_DAILY_RUNTIME_TENANT_ADDONS is required" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_tenant_addons_deliver.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--customer-repository "$(DAILY_RUNTIME_TENANT_CUSTOMER_REPOSITORY)" \
		--tenant-sha "$(DAILY_RUNTIME_TENANT_SHA)" \
		$(foreach module,$(DAILY_RUNTIME_TENANT_MODULES),--require-module "$(module)") \
		--apply \
		--report "$(DAILY_RUNTIME_TENANT_ADDONS_REPORT)"

# Every declared model is bounded by `user._sc_data_company_ids()`, which reads
# the declared environment role and `sc.tenant.company.registration`. A business
# row whose owning company was never registered, or whose model declares that an
# owner is mandatory, is therefore invisible to *every* principal — including
# administrators. This entry records that fact read-only through the same
# governed remote carrier: it scans every declared model, records which rules are
# actually installed, and asserts the observation against this checkout's
# declarations. It never writes a business row; `--report` only writes a local
# file. A zero exit code is not the verdict; the report's `assertions` block is.
.PHONY: verify.daily.runtime.data_ownership.probe daily.runtime.data_ownership.probe
DAILY_RUNTIME_DATA_OWNERSHIP_REPORT ?= .runtime/final-acceptance/daily-deployed/data-ownership-probe.json

verify.daily.runtime.data_ownership.probe: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_data_ownership_probe.py scripts/ops/test_daily_runtime_data_ownership_probe.py
	@python3 -m unittest scripts.ops.test_daily_runtime_data_ownership_probe

daily.runtime.data_ownership.probe: guard.prod.forbid verify.daily.runtime.data_ownership.probe
	@test -n "$(DAILY_RUNTIME_EXPECTED_SHA)" || { echo "DAILY_RUNTIME_EXPECTED_SHA must be the deployed runtime source revision" >&2; exit 2; }
	@$(DAILY_RUNTIME_DUTY_BINDING_REQUIRED)
	@python3 scripts/ops/daily_runtime_data_ownership_probe.py \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--database "$(DAILY_RUNTIME_DATABASE)" \
		$(DAILY_RUNTIME_DUTY_FLAG) \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--report "$(DAILY_RUNTIME_DATA_OWNERSHIP_REPORT)"


# The project-lifecycle browser acceptance walks a dedicated fixture carrier from
# `draft` to its terminal `closed`. That carrier is a row of the existing
# `daily_dev` acceptance fixture scope, so it is materialised through the same
# governed `make odoo.shell.exec` entry and proven with a readback of the carrier
# identity and declared start state. It writes only fixture rows.
.PHONY: daily.runtime.lifecycle_fixture.prepare verify.daily.runtime.lifecycle_fixture.prepare
DAILY_RUNTIME_LIFECYCLE_FIXTURE_BASE_URL ?= http://1.95.85.92:18081
DAILY_RUNTIME_LIFECYCLE_FIXTURE_REPORT ?= .runtime/final-acceptance/daily-deployed/lifecycle-fixture-prepare.json

verify.daily.runtime.lifecycle_fixture.prepare: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_lifecycle_fixture_prepare.py scripts/ops/test_daily_runtime_lifecycle_fixture_prepare.py
	@python3 -m unittest scripts.ops.test_daily_runtime_lifecycle_fixture_prepare

daily.runtime.lifecycle_fixture.prepare: guard.prod.forbid verify.daily.runtime.lifecycle_fixture.prepare
	@test "$${CONFIRM_DAILY_RUNTIME_LIFECYCLE_FIXTURE:-}" = "DRIVE_DAILY_SC_DEMO_PROJECT_LIFECYCLE" || { echo "exact daily runtime lifecycle fixture confirmation is required" >&2; exit 2; }
	@test -n "$${SC_ACCEPTANCE_FIXTURE_PASSWORD:-}" || { echo "SC_ACCEPTANCE_FIXTURE_PASSWORD must be supplied through the environment" >&2; exit 2; }
	@$(DAILY_RUNTIME_DUTY_BINDING_REQUIRED)
	@python3 scripts/ops/daily_runtime_lifecycle_fixture_prepare.py \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--database "$(DAILY_RUNTIME_DATABASE)" \
		$(DAILY_RUNTIME_DUTY_FLAG) \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--base-url "$(DAILY_RUNTIME_LIFECYCLE_FIXTURE_BASE_URL)" \
		--password "$${SC_ACCEPTANCE_FIXTURE_PASSWORD}" \
		--report "$(DAILY_RUNTIME_LIFECYCLE_FIXTURE_REPORT)"

# The route-authority browser lane authenticates as the governed nav_pro_* users
# and walks the contract-driven navigation surface on the daily runtime. Those
# users and the single NAV-PRO-01R carrier are acceptance fixture rows, and
# `nav.pro01.runtime.prepare` drives the *local* compose stack, so it cannot land
# them on the deployed daily database. This entry drives the working tree's
# nav_pro fixture builder through the same governed remote shell carrier the
# other `daily.runtime.*` entries use (`sc-root`, `ENV=dev`, `.env.dev`,
# `sc_demo`), binds the exact served revision, and proves the outcome with a
# readback of the resolved user ids and carrier ids. It writes only acceptance
# fixture rows inside the owner-authorized daily acceptance scope.
.PHONY: daily.runtime.nav_pro_fixture.prepare verify.daily.runtime.nav_pro_fixture.prepare
DAILY_RUNTIME_NAV_PRO_FIXTURE_BASE_URL ?= http://1.95.85.92:18081
DAILY_RUNTIME_NAV_PRO_FIXTURE_REPORT ?= .runtime/final-acceptance/daily-deployed/nav-pro-fixture-prepare.json

verify.daily.runtime.nav_pro_fixture.prepare: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_nav_pro_fixture_prepare.py scripts/ops/test_daily_runtime_nav_pro_fixture_prepare.py
	@python3 -m unittest scripts.ops.test_daily_runtime_nav_pro_fixture_prepare

daily.runtime.nav_pro_fixture.prepare: guard.prod.forbid verify.daily.runtime.nav_pro_fixture.prepare
	@test "$${CONFIRM_DAILY_RUNTIME_NAV_PRO_FIXTURE:-}" = "PROVISION_DAILY_SC_DEMO_NAV_PRO_FIXTURE" || { echo "exact daily runtime nav_pro fixture confirmation is required" >&2; exit 2; }
	@test -n "$${NAV_PRO_PASSWORD:-}" || { echo "NAV_PRO_PASSWORD must be supplied through the environment" >&2; exit 2; }
	@$(DAILY_RUNTIME_DUTY_BINDING_REQUIRED)
	@python3 scripts/ops/daily_runtime_nav_pro_fixture_prepare.py \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--database "$(DAILY_RUNTIME_DATABASE)" \
		$(DAILY_RUNTIME_DUTY_FLAG) \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--base-url "$(DAILY_RUNTIME_NAV_PRO_FIXTURE_BASE_URL)" \
		--password "$${NAV_PRO_PASSWORD}" \
		--report "$(DAILY_RUNTIME_NAV_PRO_FIXTURE_REPORT)"

# Every browser acceptance lane binds the *served* identity of its fixture
# carrier, never a locally guessed database id. The daily runtime rebuilds its
# fixture rows whenever the lifecycle carrier is recreated, so a captured numeric
# id goes stale silently and the lane then opens a dead route. This entry drives
# the working tree's governed resolver through the existing `make odoo.shell.exec`
# entry and writes the resolved identity in the canonical governed envelope the
# repository's resolution consumers read. It writes only the identity artifact
# and its own report.
.PHONY: daily.runtime.record_identity.resolve verify.daily.runtime.record_identity.resolve
DAILY_RUNTIME_RECORD_IDENTITY_BASE_URL ?= http://1.95.85.92:18081
DAILY_RUNTIME_RECORD_IDENTITY_REPORT ?= .runtime/final-acceptance/daily-deployed/record-identity-resolve.json

verify.daily.runtime.record_identity.resolve: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_record_identity_resolve.py scripts/ops/test_daily_runtime_record_identity_resolve.py
	@python3 -m unittest scripts.ops.test_daily_runtime_record_identity_resolve

daily.runtime.record_identity.resolve: guard.prod.forbid verify.daily.runtime.record_identity.resolve
	@test "$${CONFIRM_DAILY_RUNTIME_RECORD_IDENTITY:-}" = "RESOLVE_DAILY_SC_DEMO_RECORD_IDENTITY" || { echo "exact daily runtime record identity confirmation is required" >&2; exit 2; }
	@$(DAILY_RUNTIME_DUTY_BINDING_REQUIRED)
	@python3 scripts/ops/daily_runtime_record_identity_resolve.py \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--database "$(DAILY_RUNTIME_DATABASE)" \
		$(DAILY_RUNTIME_DUTY_FLAG) \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--base-url "$(DAILY_RUNTIME_RECORD_IDENTITY_BASE_URL)" \
		--output "$(ACCEPTANCE_RECORD_RESOLUTION)" \
		--report "$(DAILY_RUNTIME_RECORD_IDENTITY_REPORT)"

# The daily runtime has two independently released faces: the code/rendering face
# (`daily.runtime.*`: bundle sync, module upgrade, served revision, built
# frontend) and the published product face (the active edition-release snapshot
# that the navigation release gate actually reads). Only the published face
# decides whether an entry may be opened, so a locked-contract change could reach
# the served runtime while the published face still froze the previous contract:
# the gated navigation then silently served the older contract and a declared,
# user-visible menu entry disappeared with no failing deploy step. This entry
# owns both faces in one governed sequence - bind the exact candidate revision,
# re-freeze every published product snapshot from the locked contract, reload the
# served runtime, then re-prove the released face through the release-gate guard.
# `daily.runtime.candidate.release` is the single daily deploy entry; the two
# faces must not be released separately.  The served identity is declared before
# the published face is refreshed, because the face is frozen through the module
# code at that exact revision and the acceptance identity check reads the served
# revision back.
DAILY_RUNTIME_PUBLISHED_FACE_EXPECTED_SHA ?= $(DAILY_CANDIDATE_EXPECTED_SHA)
DAILY_RUNTIME_PUBLISHED_FACE_LOGIN ?= $(DAILY_PRODUCT_MENU_FULL_PRODUCT_LOGIN)
# The bound duty declaration owns the product scope. An explicit value may
# only confirm that full scope; an empty value lets the remote entry derive it.
DAILY_RUNTIME_PUBLISHED_FACE_PRODUCT_KEYS ?=
# The published face is frozen *from* the locked contract through the module code
# that projects it, so the projection code must be live before the freeze; a face
# frozen from stale projection code silently publishes the previous contract.
DAILY_RUNTIME_PUBLISHED_FACE_UPGRADE_MODULES ?= smart_core
# The upgrade is only re-run when the declared module trees are not byte-identical
# to the last verified convergence (the entry binds them by git tree oid and the
# remote re-resolves them before skipping). Set this non-empty to force the
# upgrade anyway - the drift-repair path when no code changed but the database
# must be reconciled.
DAILY_RUNTIME_PUBLISHED_FACE_FORCE_UPGRADE ?=
DAILY_RUNTIME_PUBLISHED_FACE_REPORT ?= .runtime/final-acceptance/daily-deployed/published-face-converge.json

verify.daily.runtime.published_face.converge: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_published_face_converge.py scripts/ops/test_daily_runtime_published_face_converge.py
	@python3 -m unittest scripts.ops.test_daily_runtime_published_face_converge

daily.runtime.published_face.converge: guard.prod.forbid verify.daily.runtime.published_face.converge
	@test "$${CONFIRM_DAILY_RUNTIME_PUBLISHED_FACE:-}" = "REFRESH_DAILY_RUNTIME_PUBLISHED_FACE_FROM_LOCKED_CONTRACT" || { echo "exact daily runtime published-face confirmation is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_PUBLISHED_FACE_LOGIN)" || { echo "DAILY_RUNTIME_PUBLISHED_FACE_LOGIN must name the daily full-product principal (set DAILY_PRODUCT_MENU_FULL_PRODUCT_LOGIN or ACCEPTANCE_LOGIN)" >&2; exit 2; }
	@$(DAILY_RUNTIME_DUTY_BINDING_REQUIRED)
	@python3 scripts/ops/daily_runtime_published_face_converge.py \
		--expected-sha "$(DAILY_RUNTIME_PUBLISHED_FACE_EXPECTED_SHA)" \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		$(DAILY_RUNTIME_DUTY_FLAG) \
		--database "$(DAILY_RUNTIME_DATABASE)" \
		--login "$(DAILY_RUNTIME_PUBLISHED_FACE_LOGIN)" \
		--product-keys "$(DAILY_RUNTIME_PUBLISHED_FACE_PRODUCT_KEYS)" \
		--upgrade-modules "$(DAILY_RUNTIME_PUBLISHED_FACE_UPGRADE_MODULES)" \
		--repository "$(CURDIR)" \
		$(if $(DAILY_RUNTIME_PUBLISHED_FACE_FORCE_UPGRADE),--force-upgrade,) \
		--report "$(DAILY_RUNTIME_PUBLISHED_FACE_REPORT)"

DAILY_RUNTIME_RELEASE_EXPECTED_SHA ?= $(DAILY_CANDIDATE_EXPECTED_SHA)
DAILY_RUNTIME_RELEASE_EXPECTED_OLD_SHA ?= $(DAILY_CANDIDATE_EXPECTED_OLD_SHA)
DAILY_RUNTIME_RELEASE_EXPECTED_CANDIDATE_SHA ?= $(DAILY_RUNTIME_EXPECTED_CANDIDATE_SHA)
DAILY_RUNTIME_RELEASE_SOURCE_BRANCH ?= $(DAILY_CANDIDATE_SOURCE_BRANCH)
DAILY_RUNTIME_RELEASE_DECLARATION_DIGEST ?= $(DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST)
DAILY_RUNTIME_RELEASE_ENTRY_DIGEST ?= $(DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST)
DAILY_RUNTIME_RELEASE_PUBLISHED_FACE_LOGIN ?=
DAILY_RUNTIME_RELEASE_REPORT_ROOT ?= .runtime/final-acceptance/daily-deployed/release
DAILY_RUNTIME_RELEASE_PLAN ?= 0
DAILY_RUNTIME_RELEASE_RESUME_FROM ?=
DAILY_RUNTIME_PRODUCT_VERSION_BASE ?= $(shell cat VERSION)
DAILY_RUNTIME_PRODUCT_VERSION_DUTIES ?= demo platform_control
DAILY_RUNTIME_PRODUCT_VERSION_BUILD_ENV ?= /opt/projects/repos/sce-product-odoo/.env.dev
DAILY_RUNTIME_PRODUCT_VERSION_REPORT ?= .runtime/final-acceptance/daily-deployed/product-version.json

.PHONY: verify.daily.runtime.product_version.unit daily.runtime.product_version.prepare
verify.daily.runtime.product_version.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/daily_runtime_product_version.py scripts/ops/test_daily_runtime_product_version.py
	@python3 scripts/ops/test_daily_runtime_product_version.py

daily.runtime.product_version.prepare: guard.prod.forbid verify.daily.runtime.product_version.unit
	@test "$${CONFIRM_DAILY_RUNTIME_PRODUCT_VERSION:-}" = "PREPARE_NEXT_DAILY_RUNTIME_RC" || { echo "exact daily runtime product-version confirmation is required" >&2; exit 2; }
	@python3 scripts/ops/daily_runtime_product_version.py \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--expected-sha "$(DAILY_RUNTIME_EXPECTED_SHA)" \
		--duties $(DAILY_RUNTIME_PRODUCT_VERSION_DUTIES) \
		--base-version "$(DAILY_RUNTIME_PRODUCT_VERSION_BASE)" \
		--build-env "$(DAILY_RUNTIME_PRODUCT_VERSION_BUILD_ENV)" \
		--report "$(DAILY_RUNTIME_PRODUCT_VERSION_REPORT)"

DAILY_RUNTIME_RELEASE_ARGS = \
	--repo-root "$(CURDIR)" \
	--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
	--expected-sha "$(DAILY_RUNTIME_RELEASE_EXPECTED_SHA)" \
	--expected-old-sha "$(DAILY_RUNTIME_RELEASE_EXPECTED_OLD_SHA)" \
	--expected-candidate-sha "$(DAILY_RUNTIME_RELEASE_EXPECTED_CANDIDATE_SHA)" \
	--source-branch "$(DAILY_RUNTIME_RELEASE_SOURCE_BRANCH)" \
	--declaration-digest "$(DAILY_RUNTIME_RELEASE_DECLARATION_DIGEST)" \
	--entry-digest "$(DAILY_RUNTIME_RELEASE_ENTRY_DIGEST)" \
	--published-face-login "$(DAILY_RUNTIME_RELEASE_PUBLISHED_FACE_LOGIN)" \
	--report-root "$(DAILY_RUNTIME_RELEASE_REPORT_ROOT)" \
	$(if $(DAILY_RUNTIME_RELEASE_RESUME_FROM),--resume-from "$(DAILY_RUNTIME_RELEASE_RESUME_FROM)",)

verify.daily.runtime.deployment_identity.unit: guard.prod.forbid verify.platform.runtime_identity.unit
	@python3 -m py_compile \
		scripts/ops/daily_runtime_release_orchestration.py \
		scripts/ops/test_daily_runtime_release_orchestration.py \
		scripts/ops/daily_runtime_build_identity.py \
		scripts/ops/test_daily_runtime_build_identity.py \
		scripts/ops/daily_runtime_frontend_build_align.py \
		scripts/ops/test_daily_runtime_frontend_build_align.py \
		scripts/ops/daily_runtime_source_revision_align.py \
		scripts/ops/test_daily_runtime_source_revision_align.py
	@python3 -m unittest \
		scripts.ops.test_daily_runtime_release_orchestration \
		scripts.ops.test_daily_runtime_build_identity \
		scripts.ops.test_daily_runtime_frontend_build_align \
		scripts.ops.test_daily_runtime_source_revision_align

verify.daily.runtime.release_orchestration.unit: verify.daily.runtime.deployment_identity.unit

.PHONY: verify.quick.input_scope.unit
verify.quick.input_scope.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/quick_input_scope.py scripts/ops/test_quick_input_scope.py
	@python3 scripts/ops/test_quick_input_scope.py
	@python3 -m unittest scripts.ops.test_quick_suite_fingerprint

.PHONY: verify.quick.evidence.unit
verify.quick.evidence.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/local_quick_evidence.py scripts/ops/test_local_quick_evidence.py
	@python3 scripts/ops/test_local_quick_evidence.py

.PHONY: agent.hooks.install
agent.hooks.install: guard.prod.forbid
	@set -eu; hook_dir="$$(git rev-parse --git-path hooks)"; mkdir -p "$$hook_dir"; \
	tmp=$$(mktemp "$$hook_dir/.pre-commit.XXXXXXXX"); trap 'rm -f "$$tmp"' EXIT; \
	printf '%s\n' '#!/usr/bin/env bash' 'exec bash scripts/ops/pre-commit_refresh_generated.sh' > "$$tmp"; \
	chmod +x "$$tmp"; mv -f "$$tmp" "$$hook_dir/pre-commit"
	@echo "[agent.hooks.install] pre-commit auto-refresh hook installed"

# Release can consume a namespace projection. A separately confirmed namespace
# mutation must never run as this prerequisite before release preflight.
daily.runtime.main.release daily.runtime.frontend.hotfix: override DAILY_RUNTIME_NAMESPACE_CONTROL_DUTY =

daily.runtime.main.release: guard.prod.forbid verify.daily.runtime.release_orchestration.unit daily.runtime.namespace.route_entry
	@CONFIRM_DAILY_RUNTIME_RELEASE="$${CONFIRM_DAILY_RUNTIME_RELEASE:-}" python3 scripts/ops/daily_runtime_release_orchestration.py --mode main --entry-declaration "$(DAILY_RUNTIME_GENERATED_ENTRY)" --namespace-route-report "$(DAILY_RUNTIME_NAMESPACE_ROUTE_REPORT)" $(DAILY_RUNTIME_RELEASE_ARGS) $(if $(filter 1,$(DAILY_RUNTIME_RELEASE_PLAN)),--plan,)

daily.runtime.candidate.release: guard.prod.forbid verify.daily.runtime.release_orchestration.unit
	@CONFIRM_DAILY_RUNTIME_RELEASE="$${CONFIRM_DAILY_RUNTIME_RELEASE:-}" python3 scripts/ops/daily_runtime_release_orchestration.py --mode candidate $(DAILY_RUNTIME_RELEASE_ARGS) $(if $(filter 1,$(DAILY_RUNTIME_RELEASE_PLAN)),--plan,)

DAILY_RUNTIME_HOTFIX_EXPECTED_SHA ?=
DAILY_RUNTIME_HOTFIX_EXPECTED_OLD_SHA ?=
DAILY_RUNTIME_HOTFIX_SOURCE_BRANCH ?= $(shell git branch --show-current)
DAILY_RUNTIME_HOTFIX_REPORT_ROOT ?= .runtime/final-acceptance/daily-deployed/frontend-hotfix

.PHONY: daily.runtime.frontend.hotfix
daily.runtime.frontend.hotfix: guard.prod.forbid verify.daily.runtime.release_orchestration.unit daily.runtime.namespace.route_entry
	@test -n "$(DAILY_RUNTIME_HOTFIX_EXPECTED_SHA)" || { echo "DAILY_RUNTIME_HOTFIX_EXPECTED_SHA is required" >&2; exit 2; }
	@test -n "$(DAILY_RUNTIME_HOTFIX_EXPECTED_OLD_SHA)" || { echo "DAILY_RUNTIME_HOTFIX_EXPECTED_OLD_SHA is required" >&2; exit 2; }
	@CONFIRM_DAILY_RUNTIME_FRONTEND_HOTFIX="$${CONFIRM_DAILY_RUNTIME_FRONTEND_HOTFIX:-}" python3 scripts/ops/daily_runtime_release_orchestration.py \
		--mode frontend_hotfix \
		--repo-root "$(CURDIR)" \
		--expected-sha "$(DAILY_RUNTIME_HOTFIX_EXPECTED_SHA)" \
		--expected-old-sha "$(DAILY_RUNTIME_HOTFIX_EXPECTED_OLD_SHA)" \
		--source-branch "$(DAILY_RUNTIME_HOTFIX_SOURCE_BRANCH)" \
		--ssh-host "$(DAILY_RUNTIME_SSH_HOST)" \
		--entry-declaration "$(DAILY_RUNTIME_GENERATED_ENTRY)" \
		--namespace-route-report "$(DAILY_RUNTIME_NAMESPACE_ROUTE_REPORT)" \
		--report-root "$(DAILY_RUNTIME_HOTFIX_REPORT_ROOT)" \
		$(if $(filter 1,$(DAILY_RUNTIME_HOTFIX_PLAN)),--plan,)

mirror.main.gitee: guard.prod.forbid
	@bash scripts/ops/mirror_main_gitee.sh

# Explicit candidate publication qualification belongs to formal release/* PRs.
# Ordinary product iterations stop at their affected local/PR checks.
candidate.required_checks.dispatch: guard.prod.forbid
	@bash -c '\
	set -euo pipefail; \
	branch="$$(git branch --show-current)"; \
	echo "$$branch" | grep -Eq "$(CODEX_ALLOWED_WRITE_BRANCH_REGEX)" || { echo "[candidate.required_checks.dispatch] BLOCKED invalid_branch"; exit 2; }; \
	expected="$(CANDIDATE_EXPECTED_SHA)"; \
	[[ "$$expected" =~ ^[0-9a-f]{40}$$ ]] || { echo "[candidate.required_checks.dispatch] BLOCKED full_expected_sha_required"; exit 2; }; \
	[ -z "$$(git status --porcelain)" ] || { echo "[candidate.required_checks.dispatch] BLOCKED worktree_not_clean"; exit 2; }; \
	[ "$$(git rev-parse HEAD)" = "$$expected" ] || { echo "[candidate.required_checks.dispatch] BLOCKED local_sha_mismatch"; exit 2; }; \
	remote_sha="$$(git ls-remote origin "refs/heads/$$branch" | awk "{print \$$1}")"; \
	[ "$$remote_sha" = "$$expected" ] || { echo "[candidate.required_checks.dispatch] BLOCKED remote_sha_mismatch"; exit 2; }; \
	read -r pr_number live_head base_sha head_ref < <(gh pr list --head "$$branch" --state open --json number,headRefOid,baseRefOid,headRefName --jq "if length == 1 then .[0] | [.number, .headRefOid, .baseRefOid, .headRefName] | @tsv else empty end"); \
	[ -n "$$pr_number" ] || { echo "[candidate.required_checks.dispatch] BLOCKED exactly_one_open_pr_required"; exit 2; }; \
	[ "$$live_head" = "$$expected" ] || { echo "[candidate.required_checks.dispatch] BLOCKED pr_head_mismatch"; exit 2; }; \
	[[ "$$base_sha" =~ ^[0-9a-f]{40}$$ ]] || { echo "[candidate.required_checks.dispatch] BLOCKED invalid_pr_base"; exit 2; }; \
	python3 scripts/ci/candidate_publication_boundary.py \
	  --event pull_request \
	  --ref "refs/pull/$${pr_number}/merge" \
	  --head-ref "$$head_ref" \
	  --candidate-requested true; \
	gh label create ci:candidate --color 1d76db --description "Run exact-head candidate publication qualification" --force >/dev/null; \
	if gh pr view "$$pr_number" --json labels --jq ".labels[].name" | grep -Fxq ci:candidate; then \
	  gh pr edit "$$pr_number" --remove-label ci:candidate >/dev/null; \
	fi; \
	[ "$$(gh pr view "$$pr_number" --json headRefOid --jq .headRefOid)" = "$$expected" ] || { echo "[candidate.required_checks.dispatch] BLOCKED pr_head_changed_before_dispatch"; exit 2; }; \
	gh pr edit "$$pr_number" --add-label ci:candidate >/dev/null; \
	echo "[candidate.required_checks.dispatch] PASS branch=$$branch pr=$$pr_number sha=$$expected base=$$base_sha trigger=ci:candidate"; \
	'

candidate.mirror.gitee: guard.prod.forbid
	@bash -c '\
	set -euo pipefail; \
	branch="$$(git branch --show-current)"; \
	echo "$$branch" | grep -Eq "$(CODEX_ALLOWED_WRITE_BRANCH_REGEX)" || { echo "[candidate.mirror.gitee] BLOCKED invalid_branch"; exit 2; }; \
	expected="$(CANDIDATE_EXPECTED_SHA)"; \
	[[ "$$expected" =~ ^[0-9a-f]{40}$$ ]] || { echo "[candidate.mirror.gitee] BLOCKED full_expected_sha_required"; exit 2; }; \
	[ -z "$$(git status --porcelain)" ] || { echo "[candidate.mirror.gitee] BLOCKED worktree_not_clean"; exit 2; }; \
	[ "$$(git rev-parse HEAD)" = "$$expected" ] || { echo "[candidate.mirror.gitee] BLOCKED local_sha_mismatch"; exit 2; }; \
	github_sha="$$(git ls-remote origin "refs/heads/$$branch" | awk "{print \$$1}")"; \
	[ "$$github_sha" = "$$expected" ] || { echo "[candidate.mirror.gitee] BLOCKED github_candidate_mismatch"; exit 2; }; \
	gitee_sha="$$(git ls-remote gitee-mirror "refs/heads/$$branch" | awk "{print \$$1}")"; \
	if [ -n "$$gitee_sha" ]; then \
	  git merge-base --is-ancestor "$$gitee_sha" "$$expected" || { echo "[candidate.mirror.gitee] BLOCKED non_fast_forward"; exit 2; }; \
	fi; \
	git push gitee-mirror "$$expected:refs/heads/$$branch"; \
	[ "$$(git ls-remote gitee-mirror "refs/heads/$$branch" | awk "{print \$$1}")" = "$$expected" ] || { echo "[candidate.mirror.gitee] BLOCKED post_push_mismatch"; exit 2; }; \
	echo "[candidate.mirror.gitee] PASS branch=$$branch sha=$$expected mode=fast_forward_only"; \
	'

main.cutover.controlled: guard.prod.forbid
	@test -n "$(CUTOVER_TARGET_SHA)" || (echo "CUTOVER_TARGET_SHA is required"; exit 2)
	@test -n "$(CUTOVER_TARGET_TREE)" || (echo "CUTOVER_TARGET_TREE is required"; exit 2)
	@test -n "$(CUTOVER_GITHUB_OLD_SHA)" || (echo "CUTOVER_GITHUB_OLD_SHA is required"; exit 2)
	@test -n "$(CUTOVER_GITEE_OLD_SHA)" || (echo "CUTOVER_GITEE_OLD_SHA is required"; exit 2)
	@test -n "$(CUTOVER_GITEE_TOKEN_FILE)" || (echo "CUTOVER_GITEE_TOKEN_FILE is required"; exit 2)
	@test -n "$(CUTOVER_RECOVERY_ROOT)" || (echo "CUTOVER_RECOVERY_ROOT is required"; exit 2)
	@test -n "$(CUTOVER_EVIDENCE_DIR)" || (echo "CUTOVER_EVIDENCE_DIR is required"; exit 2)
	@test -n "$(CUTOVER_AUTHORIZATION_ID)" || (echo "CUTOVER_AUTHORIZATION_ID is required"; exit 2)
	@python3 scripts/ops/controlled_main_cutover.py \
		--target-sha "$(CUTOVER_TARGET_SHA)" \
		--target-tree "$(CUTOVER_TARGET_TREE)" \
		--github-old-sha "$(CUTOVER_GITHUB_OLD_SHA)" \
		--gitee-old-sha "$(CUTOVER_GITEE_OLD_SHA)" \
		--gitee-token-file "$(CUTOVER_GITEE_TOKEN_FILE)" \
		--recovery-root "$(CUTOVER_RECOVERY_ROOT)" \
		--evidence-dir "$(CUTOVER_EVIDENCE_DIR)" \
		--authorization-id "$(CUTOVER_AUTHORIZATION_ID)" \
		$(if $(CUTOVER_RUN_ID),--run-id "$(CUTOVER_RUN_ID)",) \
		$(if $(filter 1,$(APPLY)),--apply --confirm CONTROLLED_MAIN_CUTOVER_APPLY,)

.PHONY: verify.gitee.ci_only.unit
verify.gitee.ci_only.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_gitee_ci_acceptance

.PHONY: gitee.ci.server.update verify.gitee.ci_update.unit
gitee.ci.server.update: guard.prod.forbid
	@python3 scripts/ops/gitee_ci_incremental_update.py --expected-head "$(EXPECTED_HEAD)" $(if $(filter 1,$(GITEE_FORMAL)),--formal --node-archive "$(GITEE_NODE_ARCHIVE)",) $(if $(filter 1,$(APPLY)),--apply,) --plan-sha256 "$(GITEE_UPDATE_PLAN_SHA256)" --confirm "$(GITEE_UPDATE_CONFIRM)" $(if $(GITEE_CHECKS_TOKEN_FILE),--checks-token-file "$(GITEE_CHECKS_TOKEN_FILE)",)

verify.gitee.ci_update.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_gitee_ci_incremental_update

.PHONY: gitee.ci.sandbox.probe
gitee.ci.sandbox.probe: guard.prod.forbid
	@python3 scripts/ops/gitee_ci_incremental_update.py --expected-head "$(EXPECTED_HEAD)" --probe-only

.PHONY: gitee.ci.secret.rotate
gitee.ci.secret.rotate: guard.prod.forbid
	@python3 scripts/ops/gitee_ci_rotate_secret.py --secret-file "$(GITEE_ROTATION_FILE)" --expected-env-sha256 "$(GITEE_RECEIVER_ENV_SHA256)" --confirm "$(GITEE_ROTATION_CONFIRM)"

.PHONY: verify.gitee.publication_scope.unit
verify.gitee.publication_scope.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_gitee_publication_scope

.PHONY: gitee.ci.mirror.isolate
gitee.ci.mirror.isolate: guard.prod.forbid
	@test "$(GITEE_ISOLATION_CONFIRM)" = "ISOLATE_EXISTING_REVERSE_MIRROR" || (echo 'exact isolation confirmation required'; exit 2)
	@ssh -o BatchMode=yes root@1.95.2.123 'set -eu; systemctl show gitee-to-github-mirror.timer gitee-to-github-mirror.service --property=Id,ActiveState,UnitFileState,MainPID; systemctl disable --now gitee-to-github-mirror.timer; systemctl stop gitee-to-github-mirror.service; test "$$(systemctl show gitee-to-github-mirror.timer --property=UnitFileState --value)" = disabled; test "$$(systemctl show gitee-to-github-mirror.timer --property=ActiveState --value)" = inactive; case "$$(systemctl show gitee-to-github-mirror.service --property=ActiveState --value)" in inactive|failed) ;; *) exit 2;; esac; test "$$(systemctl show gitee-to-github-mirror.service --property=MainPID --value)" = 0; systemctl show gitee-to-github-mirror.timer gitee-to-github-mirror.service --property=Id,ActiveState,UnitFileState,MainPID'

.PHONY: gitee.ci.sandbox.profile.install
gitee.ci.sandbox.profile.install: guard.prod.forbid
	@test "$(GITEE_SANDBOX_CONFIRM)" = "INSTALL_UPSTREAM_BWRAP_PROFILE" || (echo 'exact sandbox confirmation required'; exit 2)
	@ssh -o BatchMode=yes root@1.95.2.123 'set -eu; test ! -e /etc/apparmor.d/bwrap-userns-restrict; test ! -e /etc/apparmor.d/bwrap; umask 022; tmp=$$(mktemp /etc/apparmor.d/.gitee-bwrap.XXXXXX); trap '\''rm -f "$$tmp"'\'' EXIT; cat > "$$tmp"; apparmor_parser -Q -T "$$tmp"; install -m 0644 "$$tmp" /etc/apparmor.d/bwrap-userns-restrict; apparmor_parser -r /etc/apparmor.d/bwrap-userns-restrict; sha256sum /etc/apparmor.d/bwrap-userns-restrict' < deploy/gitee-ci/bwrap-userns-restrict

.PHONY: verify.gitee.checks.unit
verify.gitee.checks.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_gitee_ci_checks

.PHONY: gitee.ci.gates.plan verify.gitee.gates.unit
gitee.ci.gates.plan: guard.prod.forbid
	@python3 -m scripts.ci.gitee_gate_plan --head "$(EXPECTED_HEAD)" --base "$(GITEE_EXPECTED_MAIN)" --source-branch "$(GITEE_SOURCE_BRANCH)" --pr-number "$(GITEE_PR_NUMBER)" $(if $(filter 1,$(GITEE_CANDIDATE)),--candidate,) $(if $(GITEE_CHECKS_TOKEN_FILE),--token-file "$(GITEE_CHECKS_TOKEN_FILE)",)

verify.gitee.gates.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_gitee_gate_plan scripts.verify.test_gitee_pr_identity

.PHONY: gitee.ci.pr.inspect
gitee.ci.pr.inspect: guard.prod.forbid
	@python3 -m scripts.ci.gitee_pr_identity --token-file "$(GITEE_CHECKS_TOKEN_FILE)" --head "$(EXPECTED_HEAD)" --base "$(GITEE_EXPECTED_MAIN)" --source-branch "$(GITEE_SOURCE_BRANCH)" --pr-number "$(GITEE_PR_NUMBER)"

.PHONY: verify.gitee.formal_executor.unit
verify.gitee.formal_executor.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_gitee_formal_executor

.PHONY: verify.gitee.formal_queue.unit
verify.gitee.formal_queue.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_gitee_formal_queue

.PHONY: verify.gitee.formal_worker.unit
verify.gitee.formal_worker.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_gitee_formal_worker

.PHONY: gitee.ci.pr.create verify.gitee.formal_pr.unit
export GITEE_SOURCE_BRANCH GITEE_PR_TITLE GITEE_PR_BODY_FILE GITEE_PR_TOKEN_FILE
gitee.ci.pr.create: guard.prod.forbid
	@test -n "$$GITEE_PR_TOKEN_FILE" || { echo "GITEE_PR_TOKEN_FILE is required (independent owner integration token; no CI token fallback)"; exit 2; }
	@python3 -m scripts.ops.gitee_formal_pr --expected-head "$(EXPECTED_HEAD)" --expected-main "$(GITEE_EXPECTED_MAIN)" --token-file "$$GITEE_PR_TOKEN_FILE" --source-branch "$$GITEE_SOURCE_BRANCH" --title "$$GITEE_PR_TITLE" --body-file "$$GITEE_PR_BODY_FILE" $(if $(filter 1,$(APPLY)),--apply,)
verify.gitee.formal_pr.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_gitee_formal_pr

.PHONY: gitee.ci.frontend.prepare verify.gitee.frontend_cache.unit
gitee.ci.frontend.prepare: guard.prod.forbid
	@python3 -m scripts.ops.gitee_frontend_cache --output "$(GITEE_FRONTEND_OUTPUT)" --node-archive "$(GITEE_NODE_ARCHIVE)" --pnpm-archive "$(GITEE_PNPM_ARCHIVE)" --store "$(GITEE_PNPM_STORE)"
verify.gitee.frontend_cache.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_gitee_frontend_cache scripts/verify/test_gitee_frontend_reuse.py

.PHONY: gitee.ci.frontend.reuse.publish
gitee.ci.frontend.reuse.publish: guard.prod.forbid
	@python3 -m scripts.ops.gitee_frontend_reuse --head "$(EXPECTED_HEAD)" --base "$(GITEE_EXPECTED_MAIN)" --pr-number "$(GITEE_PR_NUMBER)" --prepared "$(GITEE_FRONTEND_OUTPUT)" --node-archive "$(GITEE_NODE_ARCHIVE)" $(if $(filter 1,$(APPLY)),--apply,) --confirm "$(GITEE_FRONTEND_REUSE_CONFIRM)"

.PHONY: gitee.ci.frontend.verify
gitee.ci.frontend.verify: guard.prod.forbid
	@python3 -m scripts.ops.gitee_frontend_cache --verify --output "$(GITEE_FRONTEND_OUTPUT)" --node-archive "$(GITEE_NODE_ARCHIVE)"

.PHONY: gitee.ci.frontend.cache.install verify.gitee.frontend_cache_install.unit
gitee.ci.frontend.cache.install: guard.prod.forbid
	@python3 -m scripts.ops.gitee_frontend_cache_install --expected-head "$(EXPECTED_HEAD)" --prepared "$(GITEE_FRONTEND_OUTPUT)" --archive-sha256 "$(GITEE_FRONTEND_ARCHIVE_SHA256)" $(if $(filter 1,$(APPLY)),--apply,) --confirm "$(GITEE_FRONTEND_CONFIRM)"
verify.gitee.frontend_cache_install.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_gitee_frontend_cache_install

# Published Gitee candidates keep their history: append exact main, never rebase.
.PHONY: workspace.branch.sync-gitee-published
workspace.branch.sync-gitee-published: guard.prod.forbid
	@python3 scripts/ops/gitee_published_branch_sync.py --root "$(SYNC_ROOT)" --branch "$(EXPECTED_BRANCH)" --head "$(EXPECTED_HEAD)" --main "$(GITEE_EXPECTED_MAIN)" $(if $(GITEE_EXPECTED_SOURCE),--remote-head "$(GITEE_EXPECTED_SOURCE)",) $(if $(filter 1,$(APPLY)),--apply --confirm "$(GITEE_SYNC_CONFIRM)",)

.PHONY: workspace.branch.sync-gitee-unpublished verify.workspace.branch.sync-gitee.unit
# Unpublished Gitee candidates have no same-name remote branch yet. Absence is
# proven by a successful ls-remote, exact main is appended, history is kept and
# nothing is pushed. Publication still uses pr.push.gitee, which re-checks the
# remote identity and stops if a same-name branch appeared meanwhile.
workspace.branch.sync-gitee-unpublished: guard.prod.forbid
	@python3 scripts/ops/gitee_published_branch_sync.py --root "$(SYNC_ROOT)" --branch "$(EXPECTED_BRANCH)" --head "$(EXPECTED_HEAD)" --main "$(GITEE_EXPECTED_MAIN)" --allow-absent $(if $(filter 1,$(APPLY)),--apply --confirm "$(GITEE_SYNC_CONFIRM)",)

verify.workspace.branch.sync-gitee.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/gitee_published_branch_sync.py scripts/ops/test_gitee_published_branch_sync.py
	@cd scripts/ops && python3 -m unittest test_gitee_published_branch_sync

.PHONY: main.sync.gitee
main.sync.gitee: guard.prod.forbid
	@python3 scripts/ops/gitee_published_branch_sync.py --local-main --root "$(CURDIR)" --branch "$(EXPECTED_BRANCH)" --head "$(EXPECTED_HEAD)" --main "$(GITEE_EXPECTED_MAIN)" --old-main "$(EXPECTED_LOCAL_MAIN)" $(if $(filter 1,$(APPLY)),--apply --confirm "$(GITEE_SYNC_CONFIRM)",)

# Explicit abandonment is local-only and retains a verified external recovery bundle.
.PHONY: workspace.branch.discard-local
workspace.branch.discard-local: guard.prod.forbid
	@python3 scripts/ops/gitee_published_branch_sync.py --discard-local --root "$(CURDIR)" --branch "$(EXPECTED_BRANCH)" --head "$(EXPECTED_HEAD)" --main "$(EXPECTED_LOCAL_MAIN)" --target "$(DISCARD_BRANCH)" --target-head "$(DISCARD_HEAD)" --bundle "$(DISCARD_RECOVERY_BUNDLE)" $(if $(filter 1,$(APPLY)),--apply --confirm "$(DISCARD_CONFIRM)",)

.PHONY: workspace.retain-main-only
workspace.retain-main-only: guard.prod.forbid
	@python3 scripts/ops/gitee_published_branch_sync.py --retain-main-only --root "$(CURDIR)" --branch "$(EXPECTED_BRANCH)" --head "$(EXPECTED_HEAD)" --main "$(GITEE_EXPECTED_MAIN)" --bundle "$(LOCAL_CLEANUP_BUNDLE)" --plan-sha256 "$(LOCAL_CLEANUP_PLAN_SHA256)" $(if $(filter 1,$(APPLY)),--apply --confirm "$(LOCAL_CLEANUP_CONFIRM)",)

# P4 mandatory historical-pitfall reading and bounded run evidence.
AGENT_PITFALL_ID ?=
AGENT_PITFALL_TITLE ?=
AGENT_PITFALL_SYMPTOM ?=
AGENT_PITFALL_ROOT_CAUSE ?=
AGENT_PITFALL_RULE ?=
AGENT_PITFALL_VERIFICATION ?=
AGENT_PITFALL_SOURCE ?=

.PHONY: agent.pitfalls.read agent.pitfalls.guard agent.pitfalls.record
agent.pitfalls.read: guard.prod.forbid
	@python3 scripts/ops/agent_execution_pitfalls.py read

agent.pitfalls.guard: guard.prod.forbid
	@python3 scripts/ops/agent_execution_pitfalls.py guard >&2

agent.pitfalls.record: guard.prod.forbid
	@python3 scripts/ops/agent_execution_pitfalls.py record \
		--title "$(AGENT_PITFALL_TITLE)" \
		--symptom "$(AGENT_PITFALL_SYMPTOM)" \
		--root-cause "$(AGENT_PITFALL_ROOT_CAUSE)" \
		--rule "$(AGENT_PITFALL_RULE)" \
		--verification "$(AGENT_PITFALL_VERIFICATION)" \
		--source "$(AGENT_PITFALL_SOURCE)"

.PHONY: agent.run.resume agent.run.record verify.agent.resume.unit verify.agent.pitfalls.unit
agent.run.resume: guard.prod.forbid agent.pitfalls.guard
	@python3 scripts/ops/agent_run_context.py

agent.run.record: guard.prod.forbid agent.pitfalls.guard
	@if [ "$(AGENT_CHECK_STATUS)" = "failed" ]; then \
		python3 scripts/ops/agent_execution_pitfalls.py ensure-failure \
			--check "$(AGENT_CHECK)" \
			--pitfall-id "$(AGENT_PITFALL_ID)" \
			--title "$(AGENT_PITFALL_TITLE)" \
			--symptom "$(AGENT_PITFALL_SYMPTOM)" \
			--root-cause "$(AGENT_PITFALL_ROOT_CAUSE)" \
			--rule "$(AGENT_PITFALL_RULE)" \
			--verification "$(AGENT_PITFALL_VERIFICATION)" \
			--source "$(AGENT_PITFALL_SOURCE)"; \
	fi
	@python3 scripts/ops/agent_run_context.py --record "$(AGENT_CHECK)" --status "$(AGENT_CHECK_STATUS)" --test-count "$(AGENT_TEST_COUNT)" --log "$(AGENT_TEST_LOG)"

verify.agent.pitfalls.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/agent_execution_pitfalls.py scripts/verify/test_agent_execution_pitfalls.py
	@python3 -m unittest scripts.verify.test_agent_execution_pitfalls

verify.agent.resume.unit: guard.prod.forbid verify.agent.pitfalls.unit
	@python3 -m py_compile scripts/ops/agent_run_context.py scripts/verify/test_agent_run_context.py
	@python3 -m unittest scripts.verify.test_agent_run_context

# P4 ledger consistency: goal/run status drift, dangling active-run index entries
# and unreadable goal documents become mechanically detected defects instead of a
# manual ledger re-audit every round. Read-only over .agent; never mutates it.
.PHONY: verify.agent.ledger.unit
verify.agent.ledger.unit: guard.prod.forbid
	@python3 -m py_compile scripts/verify/agent_ledger_consistency_guard.py scripts/verify/test_agent_ledger_consistency_guard.py
	@python3 -m unittest scripts.verify.test_agent_ledger_consistency_guard
	@python3 scripts/verify/agent_ledger_consistency_guard.py

.PHONY: agent.run.begin
agent.run.begin: guard.prod.forbid agent.pitfalls.guard
	@python3 scripts/ops/agent_run_context.py --begin "$(AGENT_CHECK)"

.PHONY: integration.cycle verify.integration.cycle.unit
# Operator-facing integration helper. It never edits product code, freezes
# evidence, or merges a PR; it only snapshots ownership, aggregates the
# high-yield local gates, starts/polls an exact-head Quick, and reports merge
# readiness.
integration.cycle: guard.prod.forbid
	@python3 scripts/ops/integration_cycle.py $(SUBCOMMAND) $(ARGS)

verify.integration.cycle.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/integration_cycle.py scripts/ops/test_integration_cycle.py
	@python3 -m unittest scripts.ops.test_integration_cycle

.PHONY: verify.trusted_scan.unit
verify.trusted_scan.unit: security.online_capture.unit

.PHONY: verify.ci.orm_selection.unit
verify.ci.orm_selection.unit:
	@python3 -m py_compile scripts/ci/native_view_label_scope.py scripts/ci/test_native_view_label_scope.py scripts/ci/test_ci_risk_classifier.py
	@python3 -m unittest scripts.ci.test_native_view_label_scope scripts.ci.test_ci_risk_classifier
	@python3 scripts/ci/test_ci_risk_workflow_contract.py

# Private receipt transport; review proposals never execute tasks.
.PHONY: agent.dispatch.status agent.dispatch.submit agent.dispatch.review verify.agent.dispatch.unit
AGENT_DISPATCH_ROOT ?= $(HOME)/workspace/.sce-dispatch
agent.dispatch.status: guard.prod.forbid
	@python3 scripts/ops/agent_dispatch_inbox.py --root "$(AGENT_DISPATCH_ROOT)" status
agent.dispatch.submit: guard.prod.forbid
	@python3 scripts/ops/agent_dispatch_inbox.py --root "$(AGENT_DISPATCH_ROOT)" submit --lane "$(DISPATCH_LANE)" --report "$(DISPATCH_REPORT)"
agent.dispatch.review: guard.prod.forbid
	@python3 scripts/ops/agent_dispatch_inbox.py --root "$(AGENT_DISPATCH_ROOT)" review-once
verify.agent.dispatch.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_agent_dispatch_inbox

.PHONY: workspace.branch.sync-github-published verify.workspace.branch.sync-github.unit
workspace.branch.sync-github-published: guard.prod.forbid
	@python3 scripts/ops/github_published_branch_sync.py --root "$(CURDIR)" --branch "$(EXPECTED_BRANCH)" --head "$(EXPECTED_HEAD)" --main "$(GITHUB_EXPECTED_MAIN)" --remote-head "$(GITHUB_EXPECTED_SOURCE)" --pr "$(PR)" $(if $(filter 1,$(APPLY)),--apply --confirm "$(GITHUB_SYNC_CONFIRM)",)

verify.workspace.branch.sync-github.unit: guard.prod.forbid
	@PYTHONPATH=scripts/ops python3 -m unittest scripts.ops.test_github_published_branch_sync scripts.ops.test_gitee_published_branch_sync

.PHONY: pr.close.superseded verify.pr.close.superseded
pr.close.superseded: guard.prod.forbid
	@if [ -n "$(PR_BACKLOG_MANIFEST)" ]; then \
		test -n "$(PR_BACKLOG_MANIFEST_SHA256)" || { echo "[DENY] pr.close.superseded: PR_BACKLOG_MANIFEST_SHA256 is required"; exit 2; }; \
		test -n "$(HISTORICAL_RETIREMENT_EXPECTED_MAIN)" || { echo "[DENY] pr.close.superseded: HISTORICAL_RETIREMENT_EXPECTED_MAIN is required"; exit 2; }; \
		python3 scripts/ops/close_stale_pull_requests.py \
			--manifest "$(PR_BACKLOG_MANIFEST)" \
			--manifest-sha256 "$(PR_BACKLOG_MANIFEST_SHA256)" \
			--expected-main "$(HISTORICAL_RETIREMENT_EXPECTED_MAIN)" \
			--bundle "$(PR_BACKLOG_RECOVERY_BUNDLE)" \
			--report "$(PR_BACKLOG_REPORT)" \
			$(if $(filter 1,$(APPLY)),--apply --confirm "$(PR_BACKLOG_CONFIRM)",); \
	else \
		python3 scripts/ops/close_superseded_pr.py --pr "$(PR)" --replacement "$(REPLACEMENT_PR)" \
			--manifest "$(HISTORICAL_RETIREMENT_MANIFEST)" --manifest-sha256 "$(HISTORICAL_RETIREMENT_MANIFEST_SHA256)" \
			--expected-main "$(HISTORICAL_RETIREMENT_EXPECTED_MAIN)" --bundle "$(HISTORICAL_RETIREMENT_BUNDLE)" \
			--report "$(SUPERSEDED_PR_REPORT)" $(if $(filter 1,$(APPLY)),--apply --confirm "$(SUPERSEDED_PR_CONFIRM)",); \
	fi

verify.pr.close.superseded: guard.prod.forbid
	@python3 -m unittest scripts.ops.test_close_superseded_pr scripts.ops.test_close_stale_pull_requests
