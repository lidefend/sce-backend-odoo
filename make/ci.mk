# ======================================================
# ==================== CI ==============================
# ======================================================
.PHONY: ci.preflight.contract ci.scene.delivery.readiness ci.gate ci.smoke ci.full ci.repro verify.product.client_action_boundary.guard verify.frontend.hierarchy_browser.architecture.guard verify.frontend.action_surface_renderer.architecture.guard verify.frontend.table_primitive.guard \
	test-install-gate test-upgrade-gate \
	ci.clean ci.ps ci.logs gate.boundary

.PHONY: refresh.delivery.readiness.scoreboard
refresh.delivery.readiness.scoreboard: guard.prod.forbid
	@python3 scripts/verify/delivery_readiness_scoreboard_refresh.py

# CI preflight: fail-fast on contract drift before heavier test suites.
verify.product.client_action_boundary.guard: guard.prod.forbid
	@python3 scripts/verify/product_client_action_boundary_guard.py

verify.frontend.hierarchy_browser.architecture.guard: guard.prod.forbid
	@python3 scripts/verify/hierarchy_browser_architecture_guard.py

verify.frontend.action_surface_renderer.architecture.guard: guard.prod.forbid
	@python3 scripts/verify/action_surface_renderer_architecture_guard.py

verify.frontend.table_primitive.guard: guard.prod.forbid
	@python3 scripts/verify/frontend_table_primitive_guard.py

ci.preflight.contract: guard.prod.forbid verify.product.client_action_boundary.guard verify.frontend.hierarchy_browser.architecture.guard verify.frontend.action_surface_renderer.architecture.guard verify.frontend.table_primitive.guard
	@$(MAKE) --no-print-directory verify.contract.preflight
	@$(MAKE) --no-print-directory verify.frontend.home_suggestion_semantics.guard
	@$(MAKE) --no-print-directory verify.frontend.page_contract_boundary.guard

ci.scene.delivery.readiness: guard.prod.forbid
	@CI_SCENE_DELIVERY_PROFILE=$${CI_SCENE_DELIVERY_PROFILE:-strict}; \
	 echo "[ci.scene.delivery.readiness] profile=$$CI_SCENE_DELIVERY_PROFILE"; \
	 if [ "$$CI_SCENE_DELIVERY_PROFILE" = "restricted" ]; then \
	   if SC_SCENE_READY_CONSUMPTION_TREND_REQUIRE_LIVE=0 \
	      SC_SCENE_ACTION_SURFACE_STRATEGY_PAYLOAD_REQUIRE_LIVE=0 \
	      SC_SCENE_ACTION_STRATEGY_LIVE_MATRIX_REQUIRE_LIVE=0 \
	      $(MAKE) --no-print-directory verify.scene.delivery.readiness.role_company_matrix; then \
	     python3 scripts/verify/delivery_readiness_scoreboard_refresh.py --profile $$CI_SCENE_DELIVERY_PROFILE --status PASS; \
	     exit 0; \
	   fi; \
	 else \
	   if $(MAKE) --no-print-directory verify.scene.delivery.readiness.role_company_matrix; then \
	     python3 scripts/verify/delivery_readiness_scoreboard_refresh.py --profile $$CI_SCENE_DELIVERY_PROFILE --status PASS; \
	     exit 0; \
	   fi; \
	 fi; \
	 python3 scripts/verify/delivery_readiness_scoreboard_refresh.py --profile $$CI_SCENE_DELIVERY_PROFILE --status FAIL; \
	 python3 scripts/verify/scene_delivery_failure_brief.py; \
	 python3 scripts/verify/scene_delivery_failure_brief_summary.py; \
	 exit 1

# 只跑守门：权限/绕过（最快定位安全回归）
ci.gate: guard.prod.forbid ci.preflight.contract
	@$(RUN_ENV) TEST_TAGS="sc_gate,sc_perm" bash scripts/ci/run_ci.sh

# 冒烟：基础链路 + 守门
ci.smoke: guard.prod.forbid ci.preflight.contract
	@$(RUN_ENV) TEST_TAGS="sc_smoke,sc_gate" bash scripts/ci/run_ci.sh

# 全量：用 TEST_TAGS（默认 sc_smoke,sc_gate，也可你自定义覆盖）
ci.full: guard.prod.forbid ci.preflight.contract
	@$(RUN_ENV) bash scripts/ci/run_ci.sh

# 复现：不清理 artifacts，保留现场
ci.repro: guard.prod.forbid ci.preflight.contract
	@$(RUN_ENV) CI_ARTIFACT_PURGE=0 bash scripts/ci/run_ci.sh

test-install-gate:
	@$(RUN_ENV) bash scripts/ci/install_gate.sh
test-upgrade-gate:
	@$(RUN_ENV) bash scripts/ci/upgrade_gate.sh

ci.clean: guard.prod.forbid
	@$(RUN_ENV) bash scripts/ci/ci_clean.sh
ci.ps: guard.prod.forbid
	@$(RUN_ENV) bash scripts/ci/ci_ps.sh
ci.logs: guard.prod.forbid
	@$(RUN_ENV) bash scripts/ci/ci_logs.sh

gate.boundary: guard.prod.forbid check-compose-project check-compose-env
	@$(MAKE) audit.boundary.smart_core

# ======================================================
# ==================== Diagnostics ======================
# ======================================================
.PHONY: diag.compose verify.ops gate.audit ci.gate.tp08 audit.boundary.smart_core audit.boundary.smart_core.ci
diag.compose: check-compose-env
	@echo "=== base ==="
	@$(COMPOSE_BASE) config | sed -n '/^services:/,/^volumes:/p' | sed -n '1,200p'
	@echo "=== base+ci ==="
	@$(COMPOSE_CI) config | sed -n '/^services:/,/^volumes:/p' | sed -n '1,200p'
	@echo "=== base+testdeps ==="
	@out="$$( $(COMPOSE_TESTDEPS) config 2>&1 )"; \
	status=$$?; \
	echo "$$out" | sed -n '/^services:/,/^volumes:/p' | sed -n '1,200p'; \
	echo "=== base+testdeps err ==="; \
	if [ $$status -ne 0 ]; then echo "$$out" | sed -n '1,120p'; fi

verify.ops: guard.prod.forbid check-compose-project check-compose-env
	@echo "== verify.ops =="
	@echo "[1] docker daemon"
	@docker info >/dev/null && echo "OK docker daemon" || (echo "FAIL docker daemon" && exit 2)
	@echo "[2] compose project"
	@$(COMPOSE_BASE) ps
	@echo "[3] odoo recreate"
	@$(MAKE) odoo.recreate
	@echo "[4] module upgrade smoke"
	@$(MAKE) mod.upgrade MODULE=$(MODULE)
	@echo "🎉 verify.ops PASSED"

gate.audit: guard.prod.forbid check-compose-project check-compose-env
	@$(RUN_ENV) bash scripts/ci/gate_audit.sh

# ======================================================
# ==================== Boundary Audit ==================
# ======================================================
audit.boundary.smart_core: guard.prod.forbid
	@$(RUN_ENV) python3 scripts/audit/boundary_audit_smart_core.py \
		--root "$(ROOT_DIR)" \
		--scan-dir "addons/smart_core" \
		--json-out "$(BOUNDARY_AUDIT_JSON_OUT)" \
		--md-out "$(BOUNDARY_AUDIT_MD_OUT)" \
		--allowlist "scripts/audit/boundary_allowlist.txt" \
		--generated-at "$(BOUNDARY_AUDIT_GENERATED_AT)" \
		--fail-on-reverse-deps

audit.boundary.smart_core.ci: guard.prod.forbid
	@$(MAKE) --no-print-directory audit.boundary.smart_core \
		BOUNDARY_AUDIT_JSON_OUT=artifacts/ci/boundary_audit/smart_core_hits.json \
		BOUNDARY_AUDIT_MD_OUT=artifacts/ci/boundary_audit/smart_core_hits.md \
		BOUNDARY_AUDIT_GENERATED_AT=ci-artifact

ci.gate.tp08: guard.prod.forbid check-compose-project check-compose-env
	@$(RUN_ENV) bash scripts/ci/gate_audit_tp08.sh

# ======================================================
# ==================== Continue CLI ====================
# ======================================================
# Continue CLI 集成
# 注意: `continue` 是 bash 内置关键字，真正的 CLI 是 `cn`
# 
# 使用方式:
#   make cn.p PROMPT="任务描述"          # 无闪烁批处理模式
#   make cn.tui                          # 交互式 TUI 模式（可能闪烁）
#   echo "任务" | make cn.p.stdin        # 管道输入模式

# 项目配置路径
CN_PROJECT_CONFIG ?= $(ROOT_DIR)/tools/continue/config/continue-deepseek.json

# Continue CLI 脚本路径
CN_PRINT_SCRIPT ?= scripts/ops/cn_print.sh

# Continue CLI 超时设置（秒）
CN_TIMEOUT ?= 180

# 验证提示参数
guard.cn.prompt:
	@if [ -z "$(PROMPT)" ] && [ -t 0 ]; then \
		echo "❌ 错误: 需要提供提示 (PROMPT=... 或通过管道输入)"; \
		echo "用法: make cn.p PROMPT=\"任务描述\""; \
		echo "用法: echo \"任务\" | make cn.p.stdin"; \
		exit 2; \
	fi

# 无闪烁批处理模式
cn.p: guard.cn.prompt
	@echo "▶ 执行 Continue 批处理任务 (无闪烁模式)"
	@echo "提示: $(PROMPT)"
	@echo "配置: $(CN_PROJECT_CONFIG)"
	@echo "超时: $(CN_TIMEOUT)秒"
	@CN_CONFIG="$(CN_PROJECT_CONFIG)" CN_TIMEOUT="$(CN_TIMEOUT)" bash "$(CN_PRINT_SCRIPT)" "$(PROMPT)"

# 管道输入模式
cn.p.stdin: guard.cn.prompt
	@echo "▶ 执行 Continue 批处理任务 (管道输入模式)"
	@echo "配置: $(CN_PROJECT_CONFIG)"
	@echo "超时: $(CN_TIMEOUT)秒"
	@CN_CONFIG="$(CN_PROJECT_CONFIG)" CN_TIMEOUT="$(CN_TIMEOUT)" bash "$(CN_PRINT_SCRIPT)"

# 交互式 TUI 模式 (可能闪烁)
cn.tui:
	@echo "⚠ 警告: 交互式 TUI 模式可能导致屏幕闪烁"
	@echo "提示: 按 Ctrl+C 退出"
	@if [ -f "$(CN_PROJECT_CONFIG)" ]; then \
		cn --config "$(CN_PROJECT_CONFIG)"; \
	else \
		cn; \
	fi

# 测试 Continue CLI 连接
cn.test:
	@echo "▶ 测试 Continue CLI 连接"
	@if command -v cn >/dev/null 2>&1; then \
		echo "✅ Continue CLI 已安装"; \
		cn --version || echo "⚠ 无法获取版本信息"; \
	else \
		echo "❌ Continue CLI 未安装"; \
		echo "安装: npm install -g @continuedev/cli"; \
		exit 1; \
	fi
	@echo ""
	@echo "▶ 测试主链路配置（与 cn.p 使用相同逻辑）"
	@echo "  配置选择逻辑验证..."
	@# 模拟 cn_print.sh 的配置选择逻辑
	@if [ -f "$(HOME)/.continue/config.json" ]; then \
		echo "✅ 使用用户 JSON 配置: $(HOME)/.continue/config.json"; \
		CONFIG_SOURCE="用户JSON配置"; \
	elif [ -f "$(HOME)/.continue/config.yaml" ]; then \
		echo "✅ 使用用户 YAML 配置: $(HOME)/.continue/config.yaml"; \
		CONFIG_SOURCE="用户YAML配置"; \
	elif [ -f "$(CN_PROJECT_CONFIG)" ]; then \
		echo "⚠ 使用项目配置（用户配置不存在）: $(CN_PROJECT_CONFIG)"; \
		CONFIG_SOURCE="项目配置"; \
	else \
		echo "❌ 错误: 未找到 Continue 配置文件"; \
		exit 1; \
	fi
	@echo "✅ 配置选择逻辑正常（与 cn.p 相同）"
	@echo ""
	@echo "▶ 配置源信息"
	@if [ -f "$(HOME)/.continue/config.json" ]; then \
		echo "✅ 用户 JSON 配置存在: $(HOME)/.continue/config.json"; \
	elif [ -f "$(HOME)/.continue/config.yaml" ]; then \
		echo "✅ 用户 YAML 配置存在: $(HOME)/.continue/config.yaml"; \
	else \
		echo "⚠ 用户配置不存在"; \
	fi
	@if [ -f "$(CN_PROJECT_CONFIG)" ]; then \
		echo "✅ 项目配置存在: $(CN_PROJECT_CONFIG)"; \
	else \
		echo "⚠ 项目配置不存在"; \
	fi

# ======================================================
# ==================== Continue Audit ===================
# ======================================================
# 文档字符串审计
CN_AUDIT_MODULE ?= addons/smart_construction_core
CN_AUDIT_OUTDIR ?= artifacts/continue

# 文档字符串审计主任务
cn.audit.docstrings:
	@echo "▶ 开始文档字符串审计"
	@echo "模块: $(CN_AUDIT_MODULE)"
	@echo "输出目录: $(CN_AUDIT_OUTDIR)"
	@echo "扫描器: tools/continue/auditors/docstrings_scanner.py"
	@mkdir -p "$(CN_AUDIT_OUTDIR)"
	@python3 tools/continue/auditors/docstrings_scanner.py "$(CN_AUDIT_MODULE)" "$(CN_AUDIT_OUTDIR)"
	@echo ""
	@echo "📊 审计报告:"
	@echo "  - $(CN_AUDIT_OUTDIR)/audit_docstrings.md (人读报告)"
	@echo "  - $(CN_AUDIT_OUTDIR)/audit_docstrings.json (机器数据)"
	@echo ""
	@echo "✅ 文档字符串审计完成"

# 文档字符串审计测试（小样本）
cn.audit.docstrings.test:
	@echo "▶ 测试文档字符串审计（小样本）"
	@echo "测试目录: addons/smart_construction_core/controllers"
	@echo "输出目录: $(CN_AUDIT_OUTDIR)"
	@mkdir -p "$(CN_AUDIT_OUTDIR)"
	@python3 tools/continue/auditors/docstrings_scanner.py "addons/smart_construction_core/controllers" "$(CN_AUDIT_OUTDIR)"
	@echo ""
	@echo "✅ 测试审计完成（仅扫描controllers目录）"

# 清理审计产物
cn.audit.docstrings.clean:
	@echo "▶ 清理审计产物"
	@rm -rf "$(CN_AUDIT_OUTDIR)/audit_docstrings.md" "$(CN_AUDIT_OUTDIR)/audit_docstrings.json" 2>/dev/null || true
	@echo "✅ 清理完成"

# ======================================================
# ==================== Continue Help ====================
# ======================================================
# 显示帮助信息
cn.help:
	@echo "Continue CLI 集成帮助:"
	@echo ""
	@echo "无闪烁批处理模式:"
	@echo "  make cn.p PROMPT=\"任务描述\""
	@echo "  示例: make cn.p PROMPT=\"分析代码问题\""
	@echo ""
	@echo "管道输入模式:"
	@echo "  echo \"任务描述\" | make cn.p.stdin"
	@echo "  示例: echo \"修复bug\" | make cn.p.stdin"
	@echo ""
	@echo "交互式 TUI 模式 (可能闪烁):"
	@echo "  make cn.tui"
	@echo ""
	@echo "测试连接:"
	@echo "  make cn.test"
	@echo ""
	@echo "审计功能:"
	@echo "  make cn.audit.docstrings          # 文档字符串审计"
	@echo "  make cn.audit.docstrings.test     # 测试审计（小样本）"
	@echo "  make cn.audit.docstrings.clean    # 清理审计产物"
	@echo ""
	@echo "配置路径: $(CN_PROJECT_CONFIG)"
	@echo "脚本路径: $(CN_PRINT_SCRIPT)"
	@echo "审计模块: $(CN_AUDIT_MODULE)"
	@echo "审计输出: $(CN_AUDIT_OUTDIR)"
	@echo ""
	@echo "注意:"
	@echo "  - 闪烁问题由交互式 TUI 引起，批处理模式可避免"
	@echo "  - 确保已安装 Continue CLI: npm install -g @continuedev/cli"

.PHONY: cn.p cn.p.stdin cn.tui cn.test cn.help guard.cn.prompt

.PHONY: verify.native_view.semantic_page.shape
verify.native_view.semantic_page.shape: guard.prod.forbid
	@python3 scripts/verify/native_view_semantic_page_shape_guard.py --dir docs/contract/snapshots/native_view --output artifacts/backend/native_view_semantic_page_shape_guard.json

.PHONY: verify.native_view.semantic_page.schema
verify.native_view.semantic_page.schema: guard.prod.forbid
	@python3 scripts/verify/native_view_semantic_page_schema_guard.py --schema docs/architecture/native_view_contract/semantic_page_contract_shape_v1.schema.json --dir docs/contract/snapshots/native_view --output artifacts/backend/native_view_semantic_page_schema_guard.json

.PHONY: verify.native_view.semantic_page
verify.native_view.semantic_page: verify.native_view.semantic_page.shape verify.native_view.semantic_page.schema

.PHONY: verify.native_view.coverage.report
verify.native_view.coverage.report: guard.prod.forbid verify.native_view.semantic_page
	@python3 scripts/verify/native_view_coverage_report.py

.PHONY: verify.native_view.samples.compare
verify.native_view.samples.compare: guard.prod.forbid verify.native_view.semantic_page
	@python3 scripts/verify/native_view_sample_compare_report.py

.PHONY: verify.native_view.ecosystem.readiness
verify.native_view.ecosystem.readiness: guard.prod.forbid
	@python3 scripts/verify/native_view_ecosystem_readiness_report.py

.PHONY: verify.unified_page_contract.v2.schema
verify.unified_page_contract.v2.schema: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_v2_schema_guard.py --schema docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json --enum-registry docs/architecture/unified_page_contract_v2/enum_registry.json --examples docs/architecture/unified_page_contract_v2/examples
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_unified_page_contract_v2_schema_guard.py

.PHONY: verify.unified_page_contract.v2.guard_inventory
verify.unified_page_contract.v2.guard_inventory: guard.prod.forbid
	@python3 -m py_compile scripts/verify/unified_page_contract_v2_guard_inventory.py scripts/verify/test_unified_page_contract_v2_guard_inventory.py
	@PYTHONPATH=scripts/verify python3 -m unittest scripts.verify.test_unified_page_contract_v2_guard_inventory
	@python3 scripts/verify/unified_page_contract_v2_guard_inventory.py

.PHONY: verify.unified_page_contract.v2.assembler
verify.unified_page_contract.v2.assembler: guard.prod.forbid
	@python3 -m py_compile addons/smart_core/core/unified_page_contract_v2_assembler.py addons/smart_core/core/unified_page_contract_v2_delivery_requirements.py addons/smart_core/tests/test_unified_page_contract_v2_calendar_hierarchy.py addons/smart_core/tests/test_unified_page_contract_v2_delivery_requirements.py addons/smart_construction_core/core_extension_project_layout.py scripts/verify/unified_page_contract_v2_assembler_guard.py scripts/verify/typescript_source_evidence.py scripts/verify/test_typescript_source_evidence.py
	@python3 addons/smart_core/tests/test_unified_page_contract_v2_calendar_hierarchy.py
	@python3 addons/smart_core/tests/test_unified_page_contract_v2_delivery_requirements.py
	@PYTHONPATH=scripts/verify python3 -m unittest scripts.verify.test_unified_page_contract_v2_assembler_guard scripts.verify.test_contract_content_extensions scripts.verify.test_formal_list_configuration_baseline scripts.verify.test_native_subview_descriptors
	@PYTHONPATH=scripts/verify python3 -m unittest scripts.verify.test_typescript_source_evidence
	@python3 scripts/verify/unified_page_contract_v2_assembler_guard.py --fixtures docs/architecture/unified_page_contract_v2/fixtures --snapshot docs/architecture/unified_page_contract_v2/snapshots/assembler_mapping_snapshot_v2.json --enum-registry docs/architecture/unified_page_contract_v2/enum_registry.json --schema docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json

.PHONY: verify.unified_page_contract.v2.status
verify.unified_page_contract.v2.status: guard.prod.forbid
	@python3 -m py_compile addons/smart_core/core/unified_page_contract_v2_status.py scripts/verify/unified_page_contract_v2_status_guard.py
	@python3 scripts/verify/unified_page_contract_v2_status_guard.py --fixture docs/architecture/unified_page_contract_v2/fixtures/status_contract_source.json --snapshot docs/architecture/unified_page_contract_v2/snapshots/status_contract_snapshot_v2.json --enum-registry docs/architecture/unified_page_contract_v2/enum_registry.json

.PHONY: verify.unified_page_contract.v2.action
verify.unified_page_contract.v2.action: guard.prod.forbid
	@python3 -m py_compile addons/smart_core/core/unified_page_contract_v2_action.py scripts/verify/unified_page_contract_v2_action_guard.py
	@python3 scripts/verify/unified_page_contract_v2_action_guard.py --fixture docs/architecture/unified_page_contract_v2/fixtures/action_contract_source.json --patch-fixture docs/architecture/unified_page_contract_v2/fixtures/action_patch_source.json --snapshot docs/architecture/unified_page_contract_v2/snapshots/action_contract_snapshot_v2.json --enum-registry docs/architecture/unified_page_contract_v2/enum_registry.json

.PHONY: verify.payment.approval_state_machine.unit
verify.payment.approval_state_machine.unit: guard.prod.forbid
	@python3 -m py_compile addons/smart_construction_core/models/core/payment_request.py addons/smart_construction_core/models/support/state_machine.py
	@python3 scripts/verify/test_payment_approval_state_machine.py

.PHONY: verify.native_view.workflow_action_coverage
verify.native_view.workflow_action_coverage: guard.prod.forbid verify.native_form.declarations.unit
	@python3 -m py_compile scripts/verify/workflow_contract_profile_loader.py scripts/verify/native_view_workflow_action_coverage_guard.py
	@python3 scripts/verify/native_view_workflow_action_coverage_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_workflow_contract_profile_loader.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_native_view_workflow_action_coverage_guard.py

.PHONY: verify.workflow_state_phase_coverage
verify.workflow_state_phase_coverage: guard.prod.forbid
	@python3 -m py_compile scripts/verify/workflow_state_phase_coverage_guard.py scripts/verify/test_workflow_state_phase_coverage_guard.py
	@python3 scripts/verify/workflow_state_phase_coverage_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_workflow_state_phase_coverage_guard.py

.PHONY: verify.unified_page_contract.v2.data
verify.unified_page_contract.v2.data: guard.prod.forbid
	@python3 -m py_compile addons/smart_core/core/unified_page_contract_v2_data.py scripts/verify/unified_page_contract_v2_data_guard.py
	@python3 scripts/verify/unified_page_contract_v2_data_guard.py --fixture docs/architecture/unified_page_contract_v2/fixtures/data_contract_source.json --snapshot docs/architecture/unified_page_contract_v2/snapshots/data_contract_snapshot_v2.json --schema docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json --enum-registry docs/architecture/unified_page_contract_v2/enum_registry.json

.PHONY: verify.unified_page_contract.v2.runtime
verify.unified_page_contract.v2.runtime: guard.prod.forbid verify.smart_core.search_contract.close_02.unit
	@python3 -m py_compile addons/smart_core/core/unified_page_contract_v2_runtime.py scripts/verify/unified_page_contract_v2_runtime_guard.py addons/smart_core/tests/test_unified_page_contract_v2_runtime.py addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py
	@python3 addons/smart_core/tests/test_unified_page_contract_v2_runtime.py
	@python3 addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py
	@python3 scripts/verify/unified_page_contract_v2_runtime_guard.py --fixture docs/architecture/unified_page_contract_v2/fixtures/runtime_contract_source.json --snapshot docs/architecture/unified_page_contract_v2/snapshots/runtime_contract_snapshot_v2.json --schema docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json --enum-registry docs/architecture/unified_page_contract_v2/enum_registry.json

SC_CLOSE_02_BASE_URL ?= http://127.0.0.1:18081/t/demo
SC_CLOSE_02_LOGIN ?= wutao
SC_CLOSE_02_ENTRY ?=
SC_CLOSE_02_TARGET_MODE ?= local
SC_CLOSE_02_TRANSPORT ?= browser
SC_CLOSE_02_PASSWORD_VAR ?= SC_DEMO_USER_PASSWORD
SC_CLOSE_02_OUTPUT ?= .runtime/agent-runs/CLOSE-02-FIELD-QUERY-SORT-DETAIL-20261118/search_contract_samples

.PHONY: verify.backend.close_02.search_contract.samples
verify.backend.close_02.search_contract.samples: guard.prod.forbid local.dev.ready local.dev.demo_credentials.prepare
	@set -a; . "$(LOCAL_DEV_ENV_FILE)"; set +a; \
	  password_var="$(SC_CLOSE_02_PASSWORD_VAR)"; \
	  eval "close_02_password=\$$password_var"; \
	  SC_CLOSE_02_BASE_URL="$(SC_CLOSE_02_BASE_URL)" \
	  SC_CLOSE_02_LOGIN="$(SC_CLOSE_02_LOGIN)" \
	  SC_CLOSE_02_ENTRY="$(SC_CLOSE_02_ENTRY)" \
	  SC_CLOSE_02_TRANSPORT="$(SC_CLOSE_02_TRANSPORT)" \
	  SC_CLOSE_02_PASSWORD="$(if $(filter SC_ACCEPTANCE_FIXTURE_PASSWORD,$(SC_CLOSE_02_PASSWORD_VAR)),$(SC_ACCEPTANCE_FIXTURE_PASSWORD),$$close_02_password)" \
	  SC_CLOSE_02_EXPECTED_SHA="$$(git rev-parse HEAD)" \
	  SC_CLOSE_02_OUTPUT="$(SC_CLOSE_02_OUTPUT)" \
	  node scripts/verify/close_02_backend_contract_samples.mjs
	@python3 scripts/verify/close_02_backend_contract_samples_validate.py --samples "$(SC_CLOSE_02_OUTPUT)"

.PHONY: verify.smart_core.search_contract.close_02.unit
verify.smart_core.search_contract.close_02.unit: guard.prod.forbid
	@python3 -m py_compile \
	  addons/smart_core/app_config_engine/models/app_search_config.py \
	  addons/smart_core/core/unified_page_contract_v2_assembler.py \
	  addons/smart_core/tests/test_contract_projection_json_boundaries.py \
	  scripts/verify/close_02_backend_contract_samples_validate.py
	@node --check scripts/verify/close_02_backend_contract_samples.mjs
	@node --check scripts/verify/close_02_field_query_browser_journeys.mjs
	@python3 addons/smart_core/tests/test_contract_projection_json_boundaries.py

.PHONY: verify.smart_core.close_02.module_baseline
verify.smart_core.close_02.module_baseline: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_core \
	  $(MAKE) --no-print-directory local.test.test MODULE=smart_core TEST_TAGS=/smart_core

.PHONY: verify.smart_construction_scene.module_baseline
verify.smart_construction_scene.module_baseline: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_scene \
	  $(MAKE) --no-print-directory local.test.test MODULE=smart_construction_scene TEST_TAGS=/smart_construction_scene

.PHONY: verify.smart_construction_core.module_baseline
verify.smart_construction_core.module_baseline: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_core \
	  $(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core

.PHONY: verify.smart_construction_bundle.system_product_baseline.orm
verify.smart_construction_bundle.system_product_baseline.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_bundle \
	  TEST_TAGS=/smart_construction_bundle:TestSystemProductRelease

EXTENSION_NATIVE_ALIGNMENT_TAGS = /smart_core:TestOdooNativeAlignmentBoundaries.test_extension_hook_compat_preserves_empty_result_and_keyword_capability,/smart_core:TestOdooNativeAlignmentBoundaries.test_extension_hook_provider_internal_type_error_fails_explicitly,/smart_core:TestOdooNativeAlignmentBoundaries.test_capability_timing_hook_compat_preserves_old_provider_result,/smart_core:TestOdooNativeAlignmentBoundaries.test_capability_group_hook_remains_available_with_compatible_dispatch

.PHONY: verify.enterprise.initialization.journey.orm verify.extension.runtime_context.orm verify.extension.native_alignment.orm verify.extension.hook_authority.orm verify.extension.lifecycle.orm verify.ui_contract.v2.revalidation.orm verify.scene_contract.v2.atomic_native.orm
verify.enterprise.initialization.journey.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_scene \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_scene TEST_TAGS=/smart_construction_scene:TestEnterpriseInitializationJourney

.PHONY: verify.scene.runtime.contract_chain.orm
verify.scene.runtime.contract_chain.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_core TEST_TAGS=/smart_core:TestSceneRuntimeContractChain

.PHONY: verify.scene.provider.registry.orm
verify.scene.provider.registry.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_scene \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_scene TEST_TAGS=/smart_scene:TestSceneProviderRegistry

verify.extension.runtime_context.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_bundle \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_core TEST_TAGS=/smart_core:TestExecutionFamilyCatalog,/smart_core:TestExtensionRuntimeContext

.PHONY: verify.ui_contract.v2.revalidation.orm
verify.ui_contract.v2.revalidation.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_bundle \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_core TEST_TAGS=/smart_core:TestUiContractV2RevalidationOrm

.PHONY: verify.scene_contract.v2.atomic_native.orm
verify.scene_contract.v2.atomic_native.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_scene \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_scene TEST_TAGS=/smart_construction_scene:TestAtomicSceneNativeDeliveryOrm

verify.extension.native_alignment.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_bundle \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_core TEST_TAGS='$(EXTENSION_NATIVE_ALIGNMENT_TAGS)'

verify.extension.hook_authority.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_bundle \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_construction_scene TEST_TAGS=/smart_construction_scene:TestHookAuthorityConsumer

verify.extension.lifecycle.orm: guard.prod.forbid
	@SC_EXTENSION_LIFECYCLE_MATRIX=1 \
	  LOCAL_TEST_TEMPLATE_MODULE=smart_core \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_core TEST_TAGS=/smart_core:TestExtensionRegistryLifecycle

.PHONY: verify.project_intake.contract_governance.unit
verify.project_intake.contract_governance.unit: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:ProjectIntakeContractGovernanceCase

.PHONY: verify.smart_construction_core.close_03.module_baseline
verify.smart_construction_core.close_03.module_baseline: guard.prod.forbid verify.smart_construction_core.close_03.preview_promotion.orm
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core

.PHONY: verify.smart_construction_core.close_03.preview_promotion.orm
verify.smart_construction_core.close_03.preview_promotion.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:TestLockedMenuPolicyInitialization

.PHONY: verify.local.dev.native_projection.audit.unit
verify.local.dev.native_projection.audit.unit: guard.prod.forbid
	@python3 -m py_compile scripts/verify/local_dev_native_projection_audit.py scripts/verify/test_local_dev_native_projection_audit.py
	@python3 -m unittest scripts.verify.test_local_dev_native_projection_audit

SC_CLOSE_03_BASE_URL ?= http://127.0.0.1:18082
SC_CLOSE_03_LOGIN ?= fixture_role_config_admin
SC_CLOSE_03_OUTPUT ?= .runtime/agent-runs/CLOSE-03-PROJECT-INTAKE-DRAFT-RESTORE-20261119/intake_autosave_samples

.PHONY: verify.backend.close_03.intake_autosave.samples
verify.backend.close_03.intake_autosave.samples: guard.prod.forbid acceptance.artifact.verify backend.acceptance.health
	@SC_CLOSE_03_BASE_URL="$(SC_CLOSE_03_BASE_URL)" \
	  SC_CLOSE_03_LOGIN="$(SC_CLOSE_03_LOGIN)" \
	  SC_CLOSE_03_PASSWORD="$(SC_ACCEPTANCE_FIXTURE_PASSWORD)" \
	  SC_CLOSE_03_EXPECTED_SHA="$$(git rev-parse HEAD)" \
	  SC_CLOSE_03_OUTPUT="$(SC_CLOSE_03_OUTPUT)" \
	  node scripts/verify/close_03_intake_autosave_samples.mjs
	@python3 scripts/verify/close_03_intake_autosave_samples_validate.py --samples "$(SC_CLOSE_03_OUTPUT)"

.PHONY: verify.intake_autosave.contract.unit
verify.intake_autosave.contract.unit: guard.prod.forbid
	@python3 -m py_compile \
	  addons/smart_construction_core/services/contract_governance_overrides.py \
	  addons/smart_construction_core/tests/test_project_intake_contract_governance.py \
	  scripts/verify/close_03_intake_autosave_samples_validate.py
	@node --check scripts/verify/close_03_intake_autosave_samples.mjs
	@node --check scripts/verify/close_03_project_intake_browser.mjs

SC_CLOSE_03_BROWSER_OUTPUT ?= .runtime/agent-runs/CLOSE-03-PROJECT-INTAKE-DRAFT-RESTORE-20261119/browser_journey
SC_CLOSE_03_SAMPLE_SUMMARY ?= .runtime/agent-runs/CLOSE-03-PROJECT-INTAKE-DRAFT-RESTORE-20261119/intake_autosave_samples/summary.json

.PHONY: verify.frontend.close_03.project_intake.browser
verify.frontend.close_03.project_intake.browser: guard.prod.forbid frontend.acceptance.health backend.acceptance.health
	@SC_CLOSE_03_FRONTEND_URL="$${SC_CLOSE_03_FRONTEND_URL:-http://127.0.0.1:5175}" \
	  SC_CLOSE_03_DB="sc_frontend_acceptance" \
	  SC_CLOSE_03_LOGIN="$${SC_CLOSE_03_LOGIN:-fixture_role_config_admin}" \
	  SC_CLOSE_03_PASSWORD="$(SC_ACCEPTANCE_FIXTURE_PASSWORD)" \
	  SC_CLOSE_03_BROWSER_OUTPUT="$(SC_CLOSE_03_BROWSER_OUTPUT)" \
	  SC_CLOSE_03_SAMPLE_SUMMARY="$(SC_CLOSE_03_SAMPLE_SUMMARY)" \
	  node scripts/verify/close_03_project_intake_browser.mjs

SC_CLOSE_02_BROWSER_OUTPUT ?= .runtime/agent-runs/CLOSE-02-FIELD-QUERY-SORT-DETAIL-20261118/browser_journeys

.PHONY: verify.frontend.close_02.field_query.browser
verify.frontend.close_02.field_query.browser: guard.prod.forbid frontend.acceptance.health backend.acceptance.health
	@SC_CLOSE_02_FRONTEND_URL="$${SC_CLOSE_02_FRONTEND_URL:-http://127.0.0.1:5175}" \
	  SC_CLOSE_02_DB="sc_frontend_acceptance" \
	  SC_CLOSE_02_LOGIN="$${SC_CLOSE_02_LOGIN:-fixture_role_config_admin}" \
	  SC_CLOSE_02_PASSWORD="$(SC_ACCEPTANCE_FIXTURE_PASSWORD)" \
	  SC_CLOSE_02_BROWSER_OUTPUT="$(SC_CLOSE_02_BROWSER_OUTPUT)" \
	  SC_CLOSE_02_SAMPLE_SUMMARY=".runtime/agent-runs/CLOSE-02-FIELD-QUERY-SORT-DETAIL-20261118/search_contract_samples/summary.json" \
	  node scripts/verify/close_02_field_query_browser_journeys.mjs

.PHONY: verify.unified_page_contract.v2.client
verify.unified_page_contract.v2.client: guard.prod.forbid
	@python3 -m py_compile addons/smart_core/core/unified_page_contract_v2_client.py scripts/verify/unified_page_contract_v2_client_guard.py
	@python3 scripts/verify/unified_page_contract_v2_client_guard.py --fixture docs/architecture/unified_page_contract_v2/examples/form_project.json --snapshot docs/architecture/unified_page_contract_v2/snapshots/client_trimming_snapshot_v2.json --enum-registry docs/architecture/unified_page_contract_v2/enum_registry.json

.PHONY: verify.unified_page_contract.v2.intent
verify.unified_page_contract.v2.intent: guard.prod.forbid
	@python3 -m py_compile scripts/verify/unified_page_contract_v2_intent_guard.py
	@python3 scripts/verify/unified_page_contract_v2_intent_guard.py

.PHONY: verify.unified_page_contract.v2.harmony_h5_compile_acceptance.host
verify.unified_page_contract.v2.harmony_h5_compile_acceptance.host: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_v2_harmony_h5_compile_acceptance_guard.py --report artifacts/backend/unified_page_contract_v2_harmony_h5_compile_acceptance.json --execute

.PHONY: verify.unified_page_contract.v2.regression_audit.host
verify.unified_page_contract.v2.regression_audit.host: guard.prod.forbid
	@python3 -m py_compile scripts/verify/unified_page_contract_v2_regression_audit.py
	@python3 scripts/verify/unified_page_contract_v2_regression_audit.py

.PHONY: verify.unified_page_contract.v2.web_consumer
verify.unified_page_contract.v2.web_consumer: guard.prod.forbid
	@python3 -m py_compile scripts/verify/js_contract_consumer_markers.py scripts/verify/test_js_contract_consumer_markers.py scripts/verify/unified_page_contract_v2_web_consumer_guard.py scripts/verify/test_unified_page_contract_v2_web_consumer_guard.py scripts/verify/web_unified_page_contract_v2_guard.py scripts/verify/test_web_unified_page_contract_v2_guard_row_identity.py scripts/verify/typescript_source_evidence.py scripts/verify/test_typescript_source_evidence.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_js_contract_consumer_markers.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_web_unified_page_contract_v2_guard_row_identity.py
	@PYTHONPATH=scripts/verify python3 -m unittest scripts.verify.test_unified_page_contract_v2_web_consumer_guard
	@PYTHONPATH=scripts/verify python3 -m unittest scripts.verify.test_typescript_source_evidence
	@python3 scripts/verify/unified_page_contract_v2_web_consumer_guard.py
	@python3 scripts/verify/web_unified_page_contract_v2_guard.py

.PHONY: verify.unified_page_contract.v2.web_architecture
verify.unified_page_contract.v2.web_architecture: guard.prod.forbid
	@python3 -m py_compile scripts/verify/web_contract_v2_frontend_architecture_guard.py scripts/verify/test_web_contract_v2_frontend_architecture_guard.py
	@python3 -m unittest scripts.verify.test_web_contract_v2_frontend_architecture_guard
	@python3 scripts/verify/web_contract_v2_frontend_architecture_guard.py

.PHONY: verify.unified_page_contract.v2.stable_projection
verify.unified_page_contract.v2.stable_projection: guard.prod.forbid
	@python3 -m py_compile scripts/verify/ui_contract_v2_contract_boundary_guard.py scripts/verify/frontend_v2_policy_projection_guard.py
	@python3 scripts/verify/ui_contract_v2_contract_boundary_guard.py
	@python3 scripts/verify/frontend_v2_policy_projection_guard.py
	@python3 -m unittest scripts.verify.test_frontend_v2_policy_projection_guard

.PHONY: verify.unified_page_contract.v2.frontend_static
verify.unified_page_contract.v2.frontend_static: verify.frontend.typecheck.strict verify.frontend.build

.PHONY: verify.unified_page_contract.v2.web_visual_acceptance.host
verify.unified_page_contract.v2.web_visual_acceptance.host: guard.prod.forbid
	@node scripts/verify/unified_page_contract_v2_web_visual_acceptance.js

.PHONY: verify.unified_page_contract.v2.web_form_shadow_browser.host
verify.unified_page_contract.v2.web_form_shadow_browser.host: guard.prod.forbid
	@node scripts/verify/web_contract_v2_form_shadow_browser_smoke.js

.PHONY: audit.workflow_state.inventory
audit.workflow_state.inventory: guard.prod.forbid
	@mkdir -p "$$(dirname "$(WORKFLOW_CONTRACT_INVENTORY_OUT)")"
	@$(RUN_ENV) DB_NAME="$${DB_NAME:-$(WORKFLOW_CONTRACT_DB_NAME)}" bash scripts/ops/odoo_shell_exec.sh < scripts/audit/workflow_state_inventory.py > "$(WORKFLOW_CONTRACT_INVENTORY_OUT)"

# Action semantics completeness reads only source trees and runs its unit
# tests in-process.  Keeping it as its own target lets the contract lanes
# consume it without pulling in the container-backed inventory audit that
# verify.workflow_contract.backend needs, so the guard can no longer exist
# without any automatic lane calling it.
.PHONY: verify.workflow_action_semantics.guard
verify.workflow_action_semantics.guard: guard.prod.forbid
	@python3 -m py_compile scripts/verify/workflow_action_semantics_completeness_guard.py
	@python3 scripts/verify/workflow_action_semantics_completeness_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_workflow_action_semantics_completeness_guard.py

.PHONY: verify.workflow_contract.be_close_01 verify.workflow_contract.be_close_01.unit verify.workflow_contract.be_close_01.orm verify.workflow_contract.be_close_01.samples verify.workflow_contract.be_close_01.samples.capture
verify.workflow_contract.be_close_01:
	@$(MAKE) --no-print-directory verify.workflow_contract.be_close_01.unit
	@$(MAKE) --no-print-directory verify.workflow_contract.be_close_01.orm
	@$(MAKE) --no-print-directory verify.workflow_contract.be_close_01.samples.capture
	@$(MAKE) --no-print-directory verify.workflow_contract.be_close_01.samples

verify.workflow_contract.be_close_01.unit: guard.prod.forbid
	@python3 -m py_compile scripts/verify/be_close_01_workflow_contract_runtime_ids.py scripts/verify/be_close_01_workflow_contract_http_probe.py scripts/verify/test_be_close_01_workflow_contract_http_probe.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_be_close_01_workflow_contract_http_probe.py
	@$(MAKE) --no-print-directory verify.unified_page_contract.v2.schema

verify.workflow_contract.be_close_01.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=be_close_01_workflow_contract

verify.workflow_contract.be_close_01.samples: guard.prod.forbid
	@python3 scripts/verify/be_close_01_workflow_contract_http_probe.py --validate-only \
	  .runtime/agent-runs/BE-CLOSE-01-WORKFLOW-CONTRACT-20261118/be_close_01_workflow_contract_samples_v1.json

verify.workflow_contract.be_close_01.samples.capture: guard.prod.forbid
	@test -n "$${SC_ACCEPTANCE_FIXTURE_PASSWORD:-}" || { echo "SC_ACCEPTANCE_FIXTURE_PASSWORD is required"; exit 2; }
	@set -eu; \
	reset_fixture() { \
	  SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" \
	  SC_ACCEPTANCE_FIXTURE_PASSWORD="$${SC_ACCEPTANCE_FIXTURE_PASSWORD}" \
	  $(MAKE) --no-print-directory acceptance.frontend.fixture \
	    SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" \
	    SC_ACCEPTANCE_FIXTURE_PASSWORD="$${SC_ACCEPTANCE_FIXTURE_PASSWORD}"; \
	}; \
	trap 'status=$$?; if reset_fixture; then exit $$status; else echo "BE-CLOSE-01 fixture reset failed" >&2; exit 2; fi' EXIT; \
	reset_fixture; \
	$(MAKE) --no-print-directory backend.acceptance.up \
	  SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)"; \
	runtime_ids_log=".runtime/agent-runs/BE-CLOSE-01-WORKFLOW-CONTRACT-20261118/runtime_ids.log"; \
	runtime_ids_json=".runtime/agent-runs/BE-CLOSE-01-WORKFLOW-CONTRACT-20261118/be_close_01_workflow_contract_runtime_ids_v1.json"; \
	mkdir -p "$$(dirname "$$runtime_ids_json")"; \
	SC_FRONTEND_RELEASE_CI_ENTRY=1 \
	SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)" \
	  bash scripts/dev/frontend_acceptance_operation_entry.sh be-close-01-runtime-ids \
	  > "$$runtime_ids_log"; \
	runtime_ids="$$(sed -n 's/^BE_CLOSE_01_RUNTIME_IDS=//p' "$$runtime_ids_log" | tail -n 1)"; \
	test -n "$$runtime_ids" || { cat "$$runtime_ids_log" >&2; echo "BE-CLOSE-01 runtime IDs missing" >&2; exit 2; }; \
	printf '%s\n' "$$runtime_ids" | jq . > "$$runtime_ids_json"; \
	SC_ACCEPTANCE_BE_CLOSE01_BASE_URL="http://127.0.0.1:18082" \
	SC_ACCEPTANCE_BE_CLOSE01_EXPECTED_SHA="$$(git rev-parse HEAD)" \
	SC_ACCEPTANCE_BE_CLOSE01_LOGIN="fixture_role_config_admin" \
	SC_ACCEPTANCE_FIXTURE_PASSWORD="$${SC_ACCEPTANCE_FIXTURE_PASSWORD}" \
	SC_ACCEPTANCE_BE_CLOSE01_IDS="$$runtime_ids_json" \
	SC_ACCEPTANCE_BE_CLOSE01_OUTPUT=".runtime/agent-runs/BE-CLOSE-01-WORKFLOW-CONTRACT-20261118/be_close_01_workflow_contract_samples_v1.json" \
	  python3 scripts/verify/be_close_01_workflow_contract_http_probe.py

# Workflow instance company ownership is a source-level fact: the instance
# inherits the owning company from the business document, never from the workflow
# definition or from the caller's environment.  It runs in-process so the rule
# stays provable without the container-backed lane below.
.PHONY: verify.workflow_instance.ownership_boundary
verify.workflow_instance.ownership_boundary: guard.prod.forbid
	@python3 -m py_compile addons/smart_construction_core/models/support/sc_workflow.py addons/smart_construction_core/tests/test_workflow_instance_ownership.py
	@python3 addons/smart_construction_core/tests/test_workflow_instance_ownership.py

# Company ownership of the P1 price libraries (sc.labor.price, sc.equipment.price,
# sc.subcontract.price) is a source-level fact: the company is derived from the
# owning project and the record rules scope the caller's allowed companies.  It
# runs in-process so the boundary stays provable without a container-backed lane.
.PHONY: verify.sc_price.company_ownership_boundary
verify.sc_price.company_ownership_boundary: guard.prod.forbid
	@python3 -m py_compile addons/smart_construction_core/models/core/labor_management.py addons/smart_construction_core/models/core/equipment_management.py addons/smart_construction_core/models/core/subcontract_management.py addons/smart_construction_core/tests/test_price_family_company_ownership.py
	@python3 addons/smart_construction_core/tests/test_price_family_company_ownership.py

# The global company-scope ceilings are derived, not hand-written: the generator
# renders every enforced and deferred model from the same declaration the guard
# reads, so one source owns isolation and a new ceiling is a declaration line.
# `...ceiling.sync` is the regeneration entry a developer types after editing the
# declaration; `...ceiling.check` proves the committed record set has not drifted.
.PHONY: verify.sc_data_scope.ceiling.sync
verify.sc_data_scope.ceiling.sync: guard.prod.forbid
	@python3 -m py_compile scripts/verify/sc_data_scope_ceiling_generate.py
	@python3 scripts/verify/sc_data_scope_ceiling_generate.py

.PHONY: verify.sc_data_scope.ceiling.check
verify.sc_data_scope.ceiling.check: guard.prod.forbid
	@python3 -m py_compile scripts/verify/sc_data_scope_ceiling_generate.py scripts/verify/test_sc_data_scope_ceiling_generate.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_sc_data_scope_ceiling_generate.py
	@python3 scripts/verify/sc_data_scope_ceiling_generate.py --check

# Every declared P1 model carries its company-scope ceiling as one global
# ir.rule, so no group union can widen it.  The declaration next to the guard
# is the single source; an exemption must carry a reason, never an absence.
.PHONY: verify.sc_data_scope.rule_coverage
verify.sc_data_scope.rule_coverage: guard.prod.forbid verify.sc_data_scope.ceiling.check
	@python3 -m py_compile scripts/verify/sc_data_scope_rule_coverage_guard.py scripts/verify/test_sc_data_scope_rule_coverage_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_sc_data_scope_rule_coverage_guard.py
	@python3 scripts/verify/sc_data_scope_rule_coverage_guard.py

# The money fact of a product model has one source as well: which models default
# a new record to the tenant standard currency, and every known caller-context
# currency alignment, are declared in fact_source_declarations.json and verified
# here so an inline currency fact can never drift undeclared.
.PHONY: verify.fact_source.coverage
verify.fact_source.coverage: guard.prod.forbid
	@python3 -m py_compile scripts/verify/fact_source_coverage_guard.py scripts/verify/test_fact_source_coverage_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_fact_source_coverage_guard.py
	@python3 scripts/verify/fact_source_coverage_guard.py

# One backend field fact has exactly one declaration site. Odoo merges
# same-name definitions across class blocks attribute by attribute, so a second
# declaration is a hidden union, not an override. This lane is intentionally
# zero-tolerance: there is no registration escape hatch. Use it before changing
# an inherited core model or adding a field to an owned model.
.PHONY: verify.backend.model_declaration.guard
verify.backend.model_declaration.guard: guard.prod.forbid
	@python3 -m py_compile \
	  scripts/verify/backend_model_field_declarations.py \
	  scripts/verify/backend_model_field_declaration_guard.py \
	  scripts/verify/test_backend_model_field_declaration_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_backend_model_field_declaration_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/backend_model_field_declaration_guard.py

.PHONY: verify.native_selection.reflection.guard
verify.native_selection.reflection.guard: guard.prod.forbid
	@python3 -m py_compile \
	  scripts/verify/native_selection_declaration_guard.py \
	  scripts/verify/test_native_selection_declaration_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_native_selection_declaration_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/native_selection_declaration_guard.py

.PHONY: verify.workflow_contract.backend
verify.workflow_contract.backend: guard.prod.forbid audit.workflow_state.inventory verify.workflow_action_semantics.guard verify.workflow_instance.ownership_boundary
	@python3 -m py_compile addons/smart_core/core/action_semantics_vocabulary.py addons/smart_core/core/workflow_contract_injection.py addons/smart_core/models/workflow_contract.py addons/smart_core/tests/test_workflow_contract_platform.py addons/smart_core/tests/test_workflow_contract_profile_registry.py addons/smart_construction_core/models/support/workflow_contract_service.py addons/smart_construction_core/tests/test_workflow_contract_backend.py addons/smart_construction_core/tests/test_user_feedback_business_views.py scripts/audit/workflow_state_inventory.py scripts/verify/workflow_inventory_profile_method_guard.py scripts/verify/workflow_contract_custom_coverage_guard.py scripts/verify/workflow_action_semantics_completeness_guard.py
	@python3 scripts/verify/workflow_inventory_profile_method_guard.py
	@python3 scripts/verify/workflow_contract_custom_coverage_guard.py
	@python3 addons/smart_core/tests/test_workflow_contract_profile_registry.py
	@DOCS_MOUNT_HOST=./docs DOCS_MOUNT_CONT=/mnt/docs ADDONS_EXTERNAL_MOUNT=/mnt/addons_external/oca_server_ux DB_NAME="$${DB_NAME:-$(WORKFLOW_CONTRACT_DB_NAME)}" MODULE=smart_construction_core TEST_TAGS='/smart_construction_core:TestWorkflowContractBackend' bash scripts/test/test_safe.sh
	@DOCS_MOUNT_HOST=./docs DOCS_MOUNT_CONT=/mnt/docs ADDONS_EXTERNAL_MOUNT=/mnt/addons_external/oca_server_ux DB_NAME="$${DB_NAME:-$(WORKFLOW_CONTRACT_DB_NAME)}" MODULE=smart_construction_core TEST_TAGS='/smart_construction_core:TestUserFeedbackBusinessViews.test_deduction_registration_action_creates_deduction_bill_lines' bash scripts/test/test_safe.sh

.PHONY: verify.workflow_contract.platform.orm
verify.workflow_contract.platform.orm: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_core \
	  $(MAKE) --no-print-directory local.test.test \
	  MODULE=smart_core TEST_TAGS=/smart_core:TestWorkflowContractPlatform

.PHONY: verify.workflow_contract.browser.syntax
verify.workflow_contract.browser.syntax: guard.prod.forbid
	@node --check scripts/verify/workflow_evidence_gate_browser_acceptance.js
	@node --check scripts/verify/workflow_create_statusbar_browser_acceptance.js

.PHONY: verify.workflow_contract.browser.expense_claim.host
verify.workflow_contract.browser.expense_claim.host: guard.prod.forbid verify.workflow_contract.browser.syntax
	@FRONTEND_URL="$${FRONTEND_URL:-$(WORKFLOW_CONTRACT_FRONTEND_URL)}" DB_NAME="$${DB_NAME:-$(WORKFLOW_CONTRACT_DB_NAME)}" MODEL=sc.expense.claim RECORD_ID="$(WORKFLOW_CONTRACT_EXPENSE_RECORD_ID)" EXPECTED_REASON_CODE=DEDUCTION_BILL_MISSING_LINES UNIQUE_BUTTON_PATTERN='^提交审批$$' ARTIFACTS_DIR=artifacts/workflow-evidence-gate-browser-workflow-contract-required node scripts/verify/workflow_evidence_gate_browser_acceptance.js

.PHONY: verify.workflow_contract.browser.contract_close.host
verify.workflow_contract.browser.contract_close.host: guard.prod.forbid verify.workflow_contract.browser.syntax
	@FRONTEND_URL="$${FRONTEND_URL:-$(WORKFLOW_CONTRACT_FRONTEND_URL)}" DB_NAME="$${DB_NAME:-$(WORKFLOW_CONTRACT_DB_NAME)}" MODEL=construction.contract RECORD_ID="$(WORKFLOW_CONTRACT_CLOSE_RECORD_ID)" EXPECTED_TEXT='无合同明细的合同不可关闭，请补充明细。' EXPECTED_REASON_CODE=CONTRACT_MISSING_LINES_FOR_CLOSE TARGET_BUTTON_PATTERN='完成' TARGET_BUTTON_LABEL='完成' UNIQUE_BUTTON_PATTERN='^完成$$' FORBIDDEN_BUTTON_PATTERN='提交审批|审批通过|审批驳回|重置为草稿' ARTIFACTS_DIR=artifacts/workflow-evidence-gate-browser-contract-close-workflow-contract-required node scripts/verify/workflow_evidence_gate_browser_acceptance.js

.PHONY: verify.workflow_contract.browser.create_statusbar.host
verify.workflow_contract.browser.create_statusbar.host: guard.prod.forbid verify.workflow_contract.browser.syntax
	@FRONTEND_URL="$${FRONTEND_URL:-$(WORKFLOW_CONTRACT_FRONTEND_URL)}" DB_NAME="$${DB_NAME:-$(WORKFLOW_CONTRACT_DB_NAME)}" ARTIFACTS_DIR=artifacts/workflow-create-statusbar-browser node scripts/verify/workflow_create_statusbar_browser_acceptance.js

.PHONY: verify.workflow_contract.browser.host
verify.workflow_contract.browser.host: verify.workflow_contract.browser.expense_claim.host verify.workflow_contract.browser.contract_close.host verify.workflow_contract.browser.create_statusbar.host

.PHONY: verify.workflow_contract.frontend
verify.workflow_contract.frontend: verify.contract.page_v1_zero_residue.guard verify.frontend.typecheck.strict verify.unified_page_contract.v2.web_architecture verify.frontend.build
	@python3 -m py_compile scripts/verify/web_unified_page_contract_v2_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_web_unified_page_contract_v2_guard_row_identity.py
	@python3 scripts/verify/web_unified_page_contract_v2_guard.py

.PHONY: verify.workflow_contract
verify.workflow_contract: verify.workflow_contract.backend verify.workflow_contract.frontend verify.workflow_contract.browser.host

.PHONY: verify.unified_page_contract.v2
verify.unified_page_contract.v2: verify.contract.page_v1_zero_residue.guard verify.unified_page_contract.v2.guard_inventory verify.unified_page_contract.v2.schema verify.unified_page_contract.v2.assembler verify.unified_page_contract.v2.status verify.unified_page_contract.v2.action verify.native_view.workflow_action_coverage verify.workflow_state_phase_coverage verify.workflow_action_semantics.guard verify.unified_page_contract.v2.data verify.unified_page_contract.v2.runtime verify.unified_page_contract.v2.client verify.unified_page_contract.v2.intent verify.unified_page_contract.v2.web_consumer verify.unified_page_contract.v2.web_architecture verify.unified_page_contract.v2.stable_projection verify.unified_page_contract.v2.frontend_static

# The professional backend lane verifies every contract carrier and frontend
# policy projection without duplicating the install/typecheck/build authority of
# frontend_release_gate.
.PHONY: verify.unified_page_contract.v2.professional_backend
verify.unified_page_contract.v2.professional_backend: verify.contract.page_v1_zero_residue.guard verify.unified_page_contract.v2.guard_inventory verify.unified_page_contract.v2.schema verify.unified_page_contract.v2.assembler verify.unified_page_contract.v2.status verify.unified_page_contract.v2.action verify.native_view.workflow_action_coverage verify.workflow_state_phase_coverage verify.workflow_action_semantics.guard verify.unified_page_contract.v2.data verify.unified_page_contract.v2.runtime verify.unified_page_contract.v2.client verify.unified_page_contract.v2.intent verify.unified_page_contract.v2.web_consumer verify.unified_page_contract.v2.web_architecture verify.unified_page_contract.v2.stable_projection

.PHONY: verify.unified_page_contract.lite.api_onchange_interface verify.unified_page_contract.lite.api_onchange_intent.container verify.unified_page_contract.lite.startup_negative.container verify.unified_page_contract.lite.load_contract_negative.container verify.unified_page_contract.lite.load_contract_preview_interface verify.unified_page_contract.lite.load_contract_preview_intent.container verify.unified_page_contract.lite.load_contract_preview_matrix.container verify.unified_page_contract.lite.frontend_runtime_negative verify.unified_page_contract.lite.frontend_pilot_implementation verify.unified_page_contract.lite.frontend_pilot_browser.host verify.unified_page_contract.lite.all_tree_browser.host verify.unified_page_contract.lite.all_tree_legacy_browser.host verify.unified_page_contract.lite.all_tree_matrix_browser.host verify.unified_page_contract.lite.all_tree_acceptance_browser.host verify.unified_page_contract.lite.api_onchange_live_scope.container verify.unified_page_contract.lite.load_contract_live_scope.container verify.unified_page_contract.lite.runtime_scope_closure verify.unified_page_contract.lite.phase1_closure verify.unified_page_contract.lite.phase2_candidate_plan verify.unified_page_contract.lite.phase2_load_contract_gate verify.unified_page_contract.lite.phase3_ui_contract_risk verify.unified_page_contract.lite.frontend_pilot_readiness verify.unified_page_contract.lite.contract_freeze_v2_0 verify.unified_page_contract.lite.mainline_absorption verify.unified_page_contract.lite.rollout_switch verify.unified_page_contract.lite.mainline_readiness verify.unified_page_contract.lite.terminal_client_parity verify.unified_page_contract.lite.terminal_coverage_matrix verify.unified_page_contract.lite.terminal_consumer_boundary verify.unified_page_contract.lite.wx_mini_renderer_input_pilot.host verify.unified_page_contract.lite.harmony_h5_renderer_input_pilot.host verify.unified_page_contract.lite.wx_mini_ui_renderer_pilot.host verify.unified_page_contract.lite.harmony_h5_ui_renderer_pilot.host verify.unified_page_contract.lite.wx_mini_page_integration_pilot.host verify.unified_page_contract.lite.harmony_h5_page_integration_pilot.host verify.unified_page_contract.lite.wx_mini_runtime_mount_pilot.host verify.unified_page_contract.lite.harmony_h5_runtime_mount_pilot.host verify.unified_page_contract.lite.wx_mini_compile_pilot.host verify.unified_page_contract.lite.wx_mini_real_compile_pilot.host verify.unified_page_contract.lite.wx_mini_runtime_acceptance_pilot.host verify.unified_page_contract.lite.wx_mini_device_acceptance_pilot.host verify.unified_page_contract.lite.harmony_h5_compile_pilot.host verify.unified_page_contract.lite.harmony_h5_runtime_acceptance_pilot.host verify.unified_page_contract.lite.harmony_h5_device_acceptance_pilot.host verify.unified_page_contract.lite
verify.unified_page_contract.lite.api_onchange_interface: guard.prod.forbid
	@MIGRATION_ARTIFACT_ROOT=/mnt/artifacts/backend DB_NAME=$(DB_NAME) bash scripts/ops/odoo_shell_exec.sh < scripts/verify/unified_page_contract_lite_api_onchange_preview_interface_probe.py

verify.unified_page_contract.lite.api_onchange_intent.container: guard.prod.forbid
	@$(RUN_ENV) $(COMPOSE_BASE) exec -T $(ODOO_SERVICE) sh -lc "E2E_BASE_URL=http://localhost:8069 ARTIFACTS_DIR=/mnt/artifacts DB_NAME=$(DB_NAME) E2E_LOGIN=$(E2E_LOGIN) E2E_PASSWORD=$(E2E_PASSWORD) python3 /mnt/scripts/verify/unified_page_contract_lite_api_onchange_preview_intent_smoke.py"

verify.unified_page_contract.lite.startup_negative.container: guard.prod.forbid
	@$(RUN_ENV) $(COMPOSE_BASE) exec -T $(ODOO_SERVICE) sh -lc "E2E_BASE_URL=http://localhost:8069 ARTIFACTS_DIR=/mnt/artifacts DB_NAME=$(DB_NAME) E2E_LOGIN=$(E2E_LOGIN) E2E_PASSWORD=$(E2E_PASSWORD) python3 /mnt/scripts/verify/unified_page_contract_lite_startup_chain_negative_smoke.py"

verify.unified_page_contract.lite.load_contract_negative.container: guard.prod.forbid
	@$(RUN_ENV) $(COMPOSE_BASE) exec -T $(ODOO_SERVICE) sh -lc "E2E_BASE_URL=http://localhost:8069 ARTIFACTS_DIR=/mnt/artifacts DB_NAME=$(DB_NAME) E2E_LOGIN=$(E2E_LOGIN) E2E_PASSWORD=$(E2E_PASSWORD) python3 /mnt/scripts/verify/unified_page_contract_lite_load_contract_negative_smoke.py"

verify.unified_page_contract.lite.load_contract_preview_interface: guard.prod.forbid
	@MIGRATION_ARTIFACT_ROOT=/mnt/artifacts/backend DB_NAME=$(DB_NAME) bash scripts/ops/odoo_shell_exec.sh < scripts/verify/unified_page_contract_lite_load_contract_preview_interface_probe.py

verify.unified_page_contract.lite.load_contract_preview_intent.container: guard.prod.forbid
	@$(RUN_ENV) $(COMPOSE_BASE) exec -T $(ODOO_SERVICE) sh -lc "E2E_BASE_URL=http://localhost:8069 ARTIFACTS_DIR=/mnt/artifacts DB_NAME=$(DB_NAME) E2E_LOGIN=$(E2E_LOGIN) E2E_PASSWORD=$(E2E_PASSWORD) python3 /mnt/scripts/verify/unified_page_contract_lite_load_contract_preview_intent_smoke.py"

verify.unified_page_contract.lite.load_contract_preview_matrix.container: guard.prod.forbid
	@$(RUN_ENV) $(COMPOSE_BASE) exec -T $(ODOO_SERVICE) sh -lc "E2E_BASE_URL=http://localhost:8069 ARTIFACTS_DIR=/mnt/artifacts DB_NAME=$(DB_NAME) E2E_LOGIN=$(E2E_LOGIN) E2E_PASSWORD=$(E2E_PASSWORD) LITE_LOAD_CONTRACT_MATRIX='$(LITE_LOAD_CONTRACT_MATRIX)' python3 /mnt/scripts/verify/unified_page_contract_lite_load_contract_preview_matrix_smoke.py"

verify.unified_page_contract.lite.frontend_runtime_negative: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_lite_frontend_runtime_negative_guard.py --report artifacts/backend/unified_page_contract_lite_frontend_runtime_negative.json

verify.unified_page_contract.lite.frontend_pilot_implementation: verify.unified_page_contract.lite.frontend_runtime_negative
	@python3 scripts/verify/unified_page_contract_lite_frontend_pilot_implementation_guard.py --makefile Makefile --runtime-negative-report artifacts/backend/unified_page_contract_lite_frontend_runtime_negative.json --report artifacts/backend/unified_page_contract_lite_frontend_pilot_implementation.json

verify.unified_page_contract.lite.frontend_pilot_browser.host: guard.prod.forbid
	@FRONTEND_URL=$${FRONTEND_URL:-http://127.0.0.1:5175} DB_NAME=$(DB_NAME) E2E_LOGIN=$(E2E_LOGIN) E2E_PASSWORD=$(E2E_PASSWORD) LITE_PILOT_ACTION_ID=$${LITE_PILOT_ACTION_ID:-506} node scripts/verify/unified_page_contract_lite_frontend_pilot_browser_smoke.js

verify.unified_page_contract.lite.all_tree_browser.host: guard.prod.forbid
	@FRONTEND_URL=$${FRONTEND_URL:-http://127.0.0.1:5176} DB_NAME=$(DB_NAME) E2E_LOGIN=$(E2E_LOGIN) E2E_PASSWORD=$(E2E_PASSWORD) LITE_ALL_TREE_ACTION_IDS=$${LITE_ALL_TREE_ACTION_IDS:-506} node scripts/verify/unified_page_contract_lite_all_tree_browser_smoke.js

verify.unified_page_contract.lite.all_tree_legacy_browser.host: guard.prod.forbid
	@FRONTEND_URL=$${FRONTEND_URL:-http://127.0.0.1:5176} DB_NAME=$(DB_NAME) E2E_LOGIN=$(E2E_LOGIN) E2E_PASSWORD=$(E2E_PASSWORD) LITE_ALL_TREE_LEGACY_ACTION_ID=$${LITE_ALL_TREE_LEGACY_ACTION_ID:-642} node scripts/verify/unified_page_contract_lite_all_tree_legacy_browser_smoke.js

verify.unified_page_contract.lite.all_tree_matrix_browser.host: guard.prod.forbid
	@FRONTEND_URL=$${FRONTEND_URL:-http://127.0.0.1:5176} API_BASE_URL=$${API_BASE_URL:-http://127.0.0.1:8070} DB_NAME=$(DB_NAME) E2E_LOGIN=$(E2E_LOGIN) E2E_PASSWORD=$(E2E_PASSWORD) LITE_ALL_TREE_MATRIX_LIMIT=$${LITE_ALL_TREE_MATRIX_LIMIT:-8} node scripts/verify/unified_page_contract_lite_all_tree_matrix_browser_smoke.js

verify.unified_page_contract.lite.all_tree_acceptance_browser.host: verify.unified_page_contract.lite.all_tree_browser.host verify.unified_page_contract.lite.all_tree_legacy_browser.host verify.unified_page_contract.lite.all_tree_matrix_browser.host
	@echo "[OK] verify.unified_page_contract.lite.all_tree_acceptance_browser.host done"

verify.unified_page_contract.lite.api_onchange_live_scope.container: verify.unified_page_contract.lite.api_onchange_interface verify.unified_page_contract.lite.api_onchange_intent.container verify.unified_page_contract.lite.startup_negative.container verify.unified_page_contract.lite.load_contract_negative.container verify.unified_page_contract.lite.frontend_runtime_negative
	@echo "[OK] verify.unified_page_contract.lite.api_onchange_live_scope.container done"

verify.unified_page_contract.lite.load_contract_live_scope.container: verify.unified_page_contract.lite.load_contract_preview_interface verify.unified_page_contract.lite.load_contract_preview_intent.container verify.unified_page_contract.lite.load_contract_preview_matrix.container verify.unified_page_contract.lite.load_contract_negative.container verify.unified_page_contract.lite.startup_negative.container verify.unified_page_contract.lite.frontend_runtime_negative
	@echo "[OK] verify.unified_page_contract.lite.load_contract_live_scope.container done"

verify.unified_page_contract.lite.runtime_scope_closure: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_lite_runtime_scope_closure_guard.py --matrix docs/architecture/unified_page_contract_lite/integration_validation_matrix_batch_26.md --closure-doc docs/architecture/unified_page_contract_lite/runtime_scope_closure_batch_32.md --readiness-script scripts/verify/unified_page_contract_lite_phase1_readiness_guard.py --makefile Makefile --report artifacts/backend/unified_page_contract_lite_runtime_scope_closure.json

verify.unified_page_contract.lite.phase1_closure: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_lite_phase1_closure_guard.py --closure-doc docs/architecture/unified_page_contract_lite/phase1_closure_batch_36.md --iteration-log docs/ops/iterations/delivery_context_switch_log_v1.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_phase1_closure.json

verify.unified_page_contract.lite.phase2_candidate_plan: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_lite_phase2_candidate_plan_guard.py --plan docs/architecture/unified_page_contract_lite/phase2_candidate_plan_batch_37.md --phase1-closure docs/architecture/unified_page_contract_lite/phase1_closure_batch_36.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_phase2_candidate_plan.json

verify.unified_page_contract.lite.phase2_load_contract_gate: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_lite_phase2_load_contract_gate_guard.py --gate docs/architecture/unified_page_contract_lite/phase2_load_contract_gate_batch_38.md --candidate-plan docs/architecture/unified_page_contract_lite/phase2_candidate_plan_batch_37.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_phase2_load_contract_gate.json

verify.unified_page_contract.lite.phase3_ui_contract_risk: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_lite_phase3_ui_contract_risk_guard.py --review docs/architecture/unified_page_contract_lite/phase3_ui_contract_risk_review_batch_42.md --preview-doc docs/architecture/unified_page_contract_lite/phase2_load_contract_preview_batch_39.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_phase3_ui_contract_risk.json

verify.unified_page_contract.lite.frontend_pilot_readiness: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_lite_frontend_controlled_pilot_readiness_guard.py --readiness-doc docs/architecture/unified_page_contract_lite/frontend_controlled_pilot_readiness_batch_43.md --risk-review docs/architecture/unified_page_contract_lite/phase3_ui_contract_risk_review_batch_42.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_frontend_pilot_readiness.json

verify.unified_page_contract.lite.contract_freeze_v2_0: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_lite_contract_freeze_v2_0_guard.py --freeze-doc docs/architecture/unified_page_contract_lite/frontend_consumption_contract_freeze_v2_0_batch_44.md --schema docs/architecture/unified_page_contract_lite/unified_page_contract_lite.schema.json --example docs/architecture/unified_page_contract_lite/project_form_lite.example.json --patch docs/architecture/unified_page_contract_lite/patch_lite.example.json --makefile Makefile --report artifacts/backend/unified_page_contract_lite_contract_freeze_v2_0.json

verify.unified_page_contract.lite.mainline_absorption: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_lite_mainline_absorption_guard.py --checkpoint-doc docs/architecture/unified_page_contract_lite/mainline_absorption_checkpoint_batch_47.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_mainline_absorption.json

verify.unified_page_contract.lite.rollout_switch: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_lite_rollout_switch_guard.py --report artifacts/backend/unified_page_contract_lite_rollout_switch.json

verify.unified_page_contract.lite.mainline_readiness: verify.unified_page_contract.lite.rollout_switch
	@python3 scripts/verify/unified_page_contract_lite_mainline_readiness_guard.py --report artifacts/backend/unified_page_contract_lite_mainline_readiness.json

verify.unified_page_contract.lite.terminal_client_parity: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_lite_terminal_client_parity_guard.py --contract docs/architecture/unified_page_contract_lite/project_form_lite.example.json --contract docs/architecture/unified_page_contract_lite/snapshots/project_form_lite_adapter_snapshot_v1.json --contract docs/architecture/unified_page_contract_lite/snapshots/project_tree_lite_adapter_snapshot_v1.json --contract docs/architecture/unified_page_contract_lite/snapshots/project_search_lite_adapter_snapshot_v1.json --patch docs/architecture/unified_page_contract_lite/patch_lite.example.json --patch docs/architecture/unified_page_contract_lite/snapshots/onchange_patch_lite_adapter_snapshot_v1.json --patch docs/architecture/unified_page_contract_lite/snapshots/onchange_patch_complex_lite_adapter_snapshot_v1.json --plan-doc docs/architecture/unified_page_contract_lite/all_terminal_coverage_plan_batch_54.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_terminal_client_parity.json

verify.unified_page_contract.lite.terminal_coverage_matrix: verify.unified_page_contract.lite.terminal_client_parity
	@python3 scripts/verify/unified_page_contract_lite_terminal_coverage_matrix_guard.py --parity-report artifacts/backend/unified_page_contract_lite_terminal_client_parity.json --plan-doc docs/architecture/unified_page_contract_lite/all_terminal_coverage_plan_batch_54.md --parity-doc docs/architecture/unified_page_contract_lite/terminal_client_parity_batch_55.md --matrix-doc docs/architecture/unified_page_contract_lite/terminal_coverage_matrix_batch_56.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_terminal_coverage_matrix.json

verify.unified_page_contract.lite.terminal_consumer_boundary: guard.prod.forbid
	@python3 scripts/verify/unified_page_contract_lite_terminal_consumer_boundary_guard.py --report artifacts/backend/unified_page_contract_lite_terminal_consumer_boundary.json

verify.unified_page_contract.lite.wx_mini_renderer_input_pilot.host: verify.unified_page_contract.lite.terminal_consumer_boundary
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_renderer_input_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_renderer_input_pilot.json

verify.unified_page_contract.lite.harmony_h5_renderer_input_pilot.host: verify.unified_page_contract.lite.terminal_consumer_boundary
	@python3 scripts/verify/unified_page_contract_lite_harmony_h5_renderer_input_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_harmony_h5_renderer_input_pilot.json

verify.unified_page_contract.lite.wx_mini_ui_renderer_pilot.host: verify.unified_page_contract.lite.wx_mini_renderer_input_pilot.host
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_ui_renderer_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_ui_renderer_pilot.json

verify.unified_page_contract.lite.harmony_h5_ui_renderer_pilot.host: verify.unified_page_contract.lite.harmony_h5_renderer_input_pilot.host
	@python3 scripts/verify/unified_page_contract_lite_harmony_h5_ui_renderer_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_harmony_h5_ui_renderer_pilot.json

verify.unified_page_contract.lite.wx_mini_page_integration_pilot.host: verify.unified_page_contract.lite.wx_mini_ui_renderer_pilot.host
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_page_integration_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_page_integration_pilot.json

verify.unified_page_contract.lite.harmony_h5_page_integration_pilot.host: verify.unified_page_contract.lite.harmony_h5_ui_renderer_pilot.host
	@python3 scripts/verify/unified_page_contract_lite_harmony_h5_page_integration_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_harmony_h5_page_integration_pilot.json

verify.unified_page_contract.lite.wx_mini_runtime_mount_pilot.host: verify.unified_page_contract.lite.wx_mini_page_integration_pilot.host
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_runtime_mount_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_runtime_mount_pilot.json

verify.unified_page_contract.lite.harmony_h5_runtime_mount_pilot.host: verify.unified_page_contract.lite.harmony_h5_page_integration_pilot.host
	@python3 scripts/verify/unified_page_contract_lite_harmony_h5_runtime_mount_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_harmony_h5_runtime_mount_pilot.json

verify.unified_page_contract.lite.wx_mini_compile_pilot.host: verify.unified_page_contract.lite.wx_mini_runtime_mount_pilot.host
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_compile_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_compile_pilot.json

verify.unified_page_contract.lite.wx_mini_real_compile_pilot.host: verify.unified_page_contract.lite.wx_mini_compile_pilot.host
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_real_compile_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_real_compile_pilot.json --execute

verify.unified_page_contract.lite.wx_mini_runtime_acceptance_pilot.host: verify.unified_page_contract.lite.wx_mini_real_compile_pilot.host
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_runtime_acceptance_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_runtime_acceptance_pilot.json --execute

verify.unified_page_contract.lite.wx_mini_device_acceptance_pilot.host: verify.unified_page_contract.lite.wx_mini_runtime_acceptance_pilot.host
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_device_acceptance_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_device_acceptance_pilot.json

verify.unified_page_contract.lite.harmony_h5_compile_pilot.host: verify.unified_page_contract.lite.harmony_h5_runtime_mount_pilot.host
	@python3 scripts/verify/unified_page_contract_lite_harmony_h5_compile_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_harmony_h5_compile_pilot.json --execute

verify.unified_page_contract.lite.harmony_h5_runtime_acceptance_pilot.host: verify.unified_page_contract.lite.harmony_h5_compile_pilot.host
	@REPORT=artifacts/backend/unified_page_contract_lite_harmony_h5_runtime_acceptance_pilot.json node scripts/verify/unified_page_contract_lite_harmony_h5_runtime_acceptance_pilot.js

verify.unified_page_contract.lite.harmony_h5_device_acceptance_pilot.host: verify.unified_page_contract.lite.harmony_h5_runtime_acceptance_pilot.host
	@python3 scripts/verify/unified_page_contract_lite_harmony_h5_device_acceptance_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_harmony_h5_device_acceptance_pilot.json

.PHONY: verify.backend_business_fact.model_audit verify.backend_business_fact.model_standard verify.output_invoice.source_gap_audit
verify.output_invoice.source_gap_audit: guard.prod.forbid
	@echo "[DENY] retired verification entry: verify.output_invoice.source_gap_audit. Historical invoice audit implementation was never present in this tree. See docs/ops/iterations/verify_system_closeout_01_r2c_archive.md" >&2; exit 2

verify.backend_business_fact.model_audit: guard.prod.forbid
	@python3 -m py_compile scripts/verify/backend_business_fact_model_audit.py
	@python3 scripts/verify/test_backend_business_fact_model_audit.py
	@python3 scripts/verify/backend_business_fact_model_audit.py --registry docs/architecture/backend_business_fact_model_standard_registry_v1.json --report artifacts/backend/backend_business_fact_model_audit.json --markdown artifacts/backend/backend_business_fact_model_audit.md

verify.backend_business_fact.model_standard: verify.backend_business_fact.model_audit
	@python3 scripts/verify/backend_business_fact_model_audit.py --enforce --registry docs/architecture/backend_business_fact_model_standard_registry_v1.json --report artifacts/backend/backend_business_fact_model_audit.json --markdown artifacts/backend/backend_business_fact_model_audit.md

verify.unified_page_contract.lite: guard.prod.forbid
	@python3 -m py_compile addons/smart_core/core/unified_page_contract_lite_adapter.py addons/smart_core/core/unified_page_contract_lite_source_normalizer.py addons/smart_core/core/unified_page_contract_lite_patch_normalizer.py addons/smart_core/core/unified_page_contract_lite_preview.py addons/smart_core/handlers/api_onchange.py addons/smart_core/handlers/load_contract.py scripts/verify/unified_page_contract_lite_guard.py scripts/verify/unified_page_contract_lite_mapping_guard.py scripts/verify/unified_page_contract_lite_adapter_guard.py scripts/verify/unified_page_contract_lite_runtime_boundary_guard.py scripts/verify/unified_page_contract_lite_source_guard.py scripts/verify/unified_page_contract_lite_source_normalizer_guard.py scripts/verify/unified_page_contract_lite_patch_normalizer_guard.py scripts/verify/unified_page_contract_lite_pipeline_guard.py scripts/verify/unified_page_contract_lite_phase1_readiness_guard.py scripts/verify/unified_page_contract_lite_integration_plan_guard.py scripts/verify/unified_page_contract_lite_opt_in_envelope_guard.py scripts/verify/unified_page_contract_lite_opt_in_response_guard.py scripts/verify/unified_page_contract_lite_opt_in_negative_guard.py scripts/verify/unified_page_contract_lite_acceptance_checklist_guard.py scripts/verify/unified_page_contract_lite_api_onchange_preview_guard.py scripts/verify/unified_page_contract_lite_api_onchange_preview_behavior_guard.py scripts/verify/unified_page_contract_lite_integration_validation_matrix_guard.py scripts/verify/unified_page_contract_lite_api_onchange_preview_interface_probe.py scripts/verify/unified_page_contract_lite_api_onchange_preview_intent_smoke.py scripts/verify/unified_page_contract_lite_startup_chain_negative_smoke.py scripts/verify/unified_page_contract_lite_load_contract_negative_smoke.py scripts/verify/unified_page_contract_lite_load_contract_preview_interface_probe.py scripts/verify/unified_page_contract_lite_load_contract_preview_intent_smoke.py scripts/verify/unified_page_contract_lite_load_contract_preview_matrix_smoke.py scripts/verify/unified_page_contract_lite_frontend_runtime_negative_guard.py scripts/verify/unified_page_contract_lite_runtime_scope_closure_guard.py scripts/verify/unified_page_contract_lite_phase1_closure_guard.py scripts/verify/unified_page_contract_lite_phase2_candidate_plan_guard.py scripts/verify/unified_page_contract_lite_phase2_load_contract_gate_guard.py scripts/verify/unified_page_contract_lite_phase3_ui_contract_risk_guard.py scripts/verify/unified_page_contract_lite_frontend_controlled_pilot_readiness_guard.py scripts/verify/unified_page_contract_lite_contract_freeze_v2_0_guard.py scripts/verify/unified_page_contract_lite_frontend_pilot_implementation_guard.py scripts/verify/unified_page_contract_lite_mainline_absorption_guard.py scripts/verify/unified_page_contract_lite_rollout_switch_guard.py scripts/verify/unified_page_contract_lite_mainline_readiness_guard.py scripts/verify/unified_page_contract_lite_terminal_client_parity_guard.py scripts/verify/unified_page_contract_lite_terminal_coverage_matrix_guard.py scripts/verify/unified_page_contract_lite_terminal_consumer_boundary_guard.py scripts/verify/unified_page_contract_lite_wx_mini_renderer_input_pilot_guard.py scripts/verify/unified_page_contract_lite_harmony_h5_renderer_input_pilot_guard.py scripts/verify/unified_page_contract_lite_wx_mini_ui_renderer_pilot_guard.py scripts/verify/unified_page_contract_lite_harmony_h5_ui_renderer_pilot_guard.py scripts/verify/unified_page_contract_lite_wx_mini_page_integration_pilot_guard.py scripts/verify/unified_page_contract_lite_harmony_h5_page_integration_pilot_guard.py scripts/verify/unified_page_contract_lite_wx_mini_runtime_mount_pilot_guard.py scripts/verify/unified_page_contract_lite_harmony_h5_runtime_mount_pilot_guard.py scripts/verify/unified_page_contract_lite_wx_mini_compile_pilot_guard.py scripts/verify/unified_page_contract_lite_wx_mini_real_compile_pilot_guard.py scripts/verify/unified_page_contract_lite_wx_mini_runtime_acceptance_pilot_guard.py scripts/verify/unified_page_contract_lite_wx_mini_device_acceptance_pilot_guard.py scripts/verify/unified_page_contract_lite_harmony_h5_compile_pilot_guard.py scripts/verify/unified_page_contract_lite_harmony_h5_device_acceptance_pilot_guard.py
	@python3 scripts/verify/unified_page_contract_lite_guard.py --schema docs/architecture/unified_page_contract_lite/unified_page_contract_lite.schema.json --example docs/architecture/unified_page_contract_lite/project_form_lite.example.json --patch docs/architecture/unified_page_contract_lite/patch_lite.example.json
	@python3 scripts/verify/unified_page_contract_lite_source_guard.py --contract-source-schema docs/architecture/unified_page_contract_lite/lite_adapter_source.schema.json --patch-source-schema docs/architecture/unified_page_contract_lite/lite_adapter_patch_source.schema.json --contract-source docs/architecture/unified_page_contract_lite/fixtures/project_form_semantic_source_v1.json --contract-source docs/architecture/unified_page_contract_lite/fixtures/project_tree_semantic_source_v1.json --contract-source docs/architecture/unified_page_contract_lite/fixtures/project_search_semantic_source_v1.json --contract-source docs/architecture/unified_page_contract_lite/snapshots/legacy_project_form_normalized_source_snapshot_v1.json --patch-source docs/architecture/unified_page_contract_lite/fixtures/onchange_patch_source_v1.json --patch-source docs/architecture/unified_page_contract_lite/fixtures/onchange_patch_complex_source_v1.json --patch-source docs/architecture/unified_page_contract_lite/snapshots/legacy_onchange_normalized_patch_source_snapshot_v1.json
	@python3 scripts/verify/unified_page_contract_lite_source_normalizer_guard.py --raw-source docs/architecture/unified_page_contract_lite/fixtures/legacy_project_form_raw_source_v1.json --normalized-snapshot docs/architecture/unified_page_contract_lite/snapshots/legacy_project_form_normalized_source_snapshot_v1.json
	@python3 scripts/verify/unified_page_contract_lite_patch_normalizer_guard.py --raw-patch docs/architecture/unified_page_contract_lite/fixtures/legacy_onchange_raw_patch_source_v1.json --normalized-snapshot docs/architecture/unified_page_contract_lite/snapshots/legacy_onchange_normalized_patch_source_snapshot_v1.json
	@python3 scripts/verify/unified_page_contract_lite_pipeline_guard.py --raw-contract-source docs/architecture/unified_page_contract_lite/fixtures/legacy_project_form_raw_source_v1.json --contract-snapshot docs/architecture/unified_page_contract_lite/snapshots/legacy_project_form_lite_pipeline_snapshot_v1.json --raw-patch-source docs/architecture/unified_page_contract_lite/fixtures/legacy_onchange_raw_patch_source_v1.json --patch-snapshot docs/architecture/unified_page_contract_lite/snapshots/legacy_onchange_lite_patch_pipeline_snapshot_v1.json
	@python3 scripts/verify/unified_page_contract_lite_opt_in_envelope_guard.py --schema docs/architecture/unified_page_contract_lite/lite_runtime_opt_in_envelope.schema.json --example docs/architecture/unified_page_contract_lite/lite_runtime_opt_in_envelope.example.json --plan docs/architecture/unified_page_contract_lite/runtime_integration_plan_batch_14.md
	@python3 scripts/verify/unified_page_contract_lite_opt_in_response_guard.py --schema docs/architecture/unified_page_contract_lite/lite_runtime_opt_in_response.schema.json --example docs/architecture/unified_page_contract_lite/lite_runtime_opt_in_response.example.json --request-schema docs/architecture/unified_page_contract_lite/lite_runtime_opt_in_envelope.schema.json
	@python3 scripts/verify/unified_page_contract_lite_opt_in_negative_guard.py --positive docs/architecture/unified_page_contract_lite/lite_runtime_opt_in_envelope.example.json --negative docs/architecture/unified_page_contract_lite/fixtures/default_load_contract_request_v1.json --negative docs/architecture/unified_page_contract_lite/fixtures/default_ui_contract_request_v1.json --negative docs/architecture/unified_page_contract_lite/fixtures/default_onchange_request_v1.json --negative docs/architecture/unified_page_contract_lite/fixtures/invalid_lite_preview_missing_version_request_v1.json
	@python3 scripts/verify/unified_page_contract_lite_api_onchange_preview_guard.py
	@python3 scripts/verify/unified_page_contract_lite_api_onchange_preview_behavior_guard.py --legacy-response docs/architecture/unified_page_contract_lite/fixtures/api_onchange_legacy_response_v1.json --report artifacts/backend/unified_page_contract_lite_api_onchange_preview_behavior.json
	@python3 scripts/verify/unified_page_contract_lite_mapping_guard.py --mapping docs/architecture/unified_page_contract_lite/semantic_adapter_mapping_inventory_v1.json
	@python3 scripts/verify/unified_page_contract_lite_adapter_guard.py --contract-source docs/architecture/unified_page_contract_lite/fixtures/project_form_semantic_source_v1.json --contract-snapshot docs/architecture/unified_page_contract_lite/snapshots/project_form_lite_adapter_snapshot_v1.json --contract-case docs/architecture/unified_page_contract_lite/fixtures/project_tree_semantic_source_v1.json docs/architecture/unified_page_contract_lite/snapshots/project_tree_lite_adapter_snapshot_v1.json --contract-case docs/architecture/unified_page_contract_lite/fixtures/project_search_semantic_source_v1.json docs/architecture/unified_page_contract_lite/snapshots/project_search_lite_adapter_snapshot_v1.json --patch-source docs/architecture/unified_page_contract_lite/fixtures/onchange_patch_source_v1.json --patch-snapshot docs/architecture/unified_page_contract_lite/snapshots/onchange_patch_lite_adapter_snapshot_v1.json --patch-case docs/architecture/unified_page_contract_lite/fixtures/onchange_patch_complex_source_v1.json docs/architecture/unified_page_contract_lite/snapshots/onchange_patch_complex_lite_adapter_snapshot_v1.json --report artifacts/backend/unified_page_contract_lite_adapter_coverage.json
	@python3 scripts/verify/unified_page_contract_lite_runtime_boundary_guard.py --report artifacts/backend/unified_page_contract_lite_runtime_boundary.json
	@python3 scripts/verify/unified_page_contract_lite_phase1_readiness_guard.py --adapter-coverage artifacts/backend/unified_page_contract_lite_adapter_coverage.json --runtime-boundary artifacts/backend/unified_page_contract_lite_runtime_boundary.json --report artifacts/backend/unified_page_contract_lite_phase1_readiness.json
	@python3 scripts/verify/unified_page_contract_lite_integration_plan_guard.py --plan docs/architecture/unified_page_contract_lite/runtime_integration_plan_batch_14.md --readiness-report artifacts/backend/unified_page_contract_lite_phase1_readiness.json --report artifacts/backend/unified_page_contract_lite_integration_plan.json
	@python3 scripts/verify/unified_page_contract_lite_acceptance_checklist_guard.py --checklist docs/architecture/unified_page_contract_lite/api_onchange_lite_preview_acceptance_batch_18.md --readiness-report artifacts/backend/unified_page_contract_lite_phase1_readiness.json --integration-plan-report artifacts/backend/unified_page_contract_lite_integration_plan.json --report artifacts/backend/unified_page_contract_lite_acceptance_checklist.json
	@python3 scripts/verify/unified_page_contract_lite_integration_validation_matrix_guard.py --matrix docs/architecture/unified_page_contract_lite/integration_validation_matrix_batch_26.md --report artifacts/backend/unified_page_contract_lite_integration_validation_matrix.json
	@python3 scripts/verify/unified_page_contract_lite_runtime_scope_closure_guard.py --matrix docs/architecture/unified_page_contract_lite/integration_validation_matrix_batch_26.md --closure-doc docs/architecture/unified_page_contract_lite/runtime_scope_closure_batch_32.md --readiness-script scripts/verify/unified_page_contract_lite_phase1_readiness_guard.py --makefile Makefile --report artifacts/backend/unified_page_contract_lite_runtime_scope_closure.json
	@python3 scripts/verify/unified_page_contract_lite_phase1_closure_guard.py --closure-doc docs/architecture/unified_page_contract_lite/phase1_closure_batch_36.md --iteration-log docs/ops/iterations/delivery_context_switch_log_v1.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_phase1_closure.json
	@python3 scripts/verify/unified_page_contract_lite_phase2_candidate_plan_guard.py --plan docs/architecture/unified_page_contract_lite/phase2_candidate_plan_batch_37.md --phase1-closure docs/architecture/unified_page_contract_lite/phase1_closure_batch_36.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_phase2_candidate_plan.json
	@python3 scripts/verify/unified_page_contract_lite_phase2_load_contract_gate_guard.py --gate docs/architecture/unified_page_contract_lite/phase2_load_contract_gate_batch_38.md --candidate-plan docs/architecture/unified_page_contract_lite/phase2_candidate_plan_batch_37.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_phase2_load_contract_gate.json
	@python3 scripts/verify/unified_page_contract_lite_phase3_ui_contract_risk_guard.py --review docs/architecture/unified_page_contract_lite/phase3_ui_contract_risk_review_batch_42.md --preview-doc docs/architecture/unified_page_contract_lite/phase2_load_contract_preview_batch_39.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_phase3_ui_contract_risk.json
	@python3 scripts/verify/unified_page_contract_lite_frontend_controlled_pilot_readiness_guard.py --readiness-doc docs/architecture/unified_page_contract_lite/frontend_controlled_pilot_readiness_batch_43.md --risk-review docs/architecture/unified_page_contract_lite/phase3_ui_contract_risk_review_batch_42.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_frontend_pilot_readiness.json
	@python3 scripts/verify/unified_page_contract_lite_contract_freeze_v2_0_guard.py --freeze-doc docs/architecture/unified_page_contract_lite/frontend_consumption_contract_freeze_v2_0_batch_44.md --schema docs/architecture/unified_page_contract_lite/unified_page_contract_lite.schema.json --example docs/architecture/unified_page_contract_lite/project_form_lite.example.json --patch docs/architecture/unified_page_contract_lite/patch_lite.example.json --makefile Makefile --report artifacts/backend/unified_page_contract_lite_contract_freeze_v2_0.json
	@python3 scripts/verify/unified_page_contract_lite_frontend_runtime_negative_guard.py --report artifacts/backend/unified_page_contract_lite_frontend_runtime_negative.json
	@python3 scripts/verify/unified_page_contract_lite_frontend_pilot_implementation_guard.py --makefile Makefile --runtime-negative-report artifacts/backend/unified_page_contract_lite_frontend_runtime_negative.json --report artifacts/backend/unified_page_contract_lite_frontend_pilot_implementation.json
	@python3 scripts/verify/unified_page_contract_lite_mainline_absorption_guard.py --checkpoint-doc docs/architecture/unified_page_contract_lite/mainline_absorption_checkpoint_batch_47.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_mainline_absorption.json
	@python3 scripts/verify/unified_page_contract_lite_rollout_switch_guard.py --report artifacts/backend/unified_page_contract_lite_rollout_switch.json
	@python3 scripts/verify/unified_page_contract_lite_mainline_readiness_guard.py --report artifacts/backend/unified_page_contract_lite_mainline_readiness.json
	@python3 scripts/verify/unified_page_contract_lite_terminal_client_parity_guard.py --contract docs/architecture/unified_page_contract_lite/project_form_lite.example.json --contract docs/architecture/unified_page_contract_lite/snapshots/project_form_lite_adapter_snapshot_v1.json --contract docs/architecture/unified_page_contract_lite/snapshots/project_tree_lite_adapter_snapshot_v1.json --contract docs/architecture/unified_page_contract_lite/snapshots/project_search_lite_adapter_snapshot_v1.json --patch docs/architecture/unified_page_contract_lite/patch_lite.example.json --patch docs/architecture/unified_page_contract_lite/snapshots/onchange_patch_lite_adapter_snapshot_v1.json --patch docs/architecture/unified_page_contract_lite/snapshots/onchange_patch_complex_lite_adapter_snapshot_v1.json --plan-doc docs/architecture/unified_page_contract_lite/all_terminal_coverage_plan_batch_54.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_terminal_client_parity.json
	@python3 scripts/verify/unified_page_contract_lite_terminal_coverage_matrix_guard.py --parity-report artifacts/backend/unified_page_contract_lite_terminal_client_parity.json --plan-doc docs/architecture/unified_page_contract_lite/all_terminal_coverage_plan_batch_54.md --parity-doc docs/architecture/unified_page_contract_lite/terminal_client_parity_batch_55.md --matrix-doc docs/architecture/unified_page_contract_lite/terminal_coverage_matrix_batch_56.md --makefile Makefile --report artifacts/backend/unified_page_contract_lite_terminal_coverage_matrix.json
	@python3 scripts/verify/unified_page_contract_lite_terminal_consumer_boundary_guard.py --report artifacts/backend/unified_page_contract_lite_terminal_consumer_boundary.json
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_renderer_input_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_renderer_input_pilot.json
	@python3 scripts/verify/unified_page_contract_lite_harmony_h5_renderer_input_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_harmony_h5_renderer_input_pilot.json
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_ui_renderer_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_ui_renderer_pilot.json
	@python3 scripts/verify/unified_page_contract_lite_harmony_h5_ui_renderer_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_harmony_h5_ui_renderer_pilot.json
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_page_integration_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_page_integration_pilot.json
	@python3 scripts/verify/unified_page_contract_lite_harmony_h5_page_integration_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_harmony_h5_page_integration_pilot.json
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_runtime_mount_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_runtime_mount_pilot.json
	@python3 scripts/verify/unified_page_contract_lite_harmony_h5_runtime_mount_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_harmony_h5_runtime_mount_pilot.json
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_compile_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_compile_pilot.json
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_real_compile_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_real_compile_pilot.json --execute
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_runtime_acceptance_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_runtime_acceptance_pilot.json --execute
	@python3 scripts/verify/unified_page_contract_lite_wx_mini_device_acceptance_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_wx_mini_device_acceptance_pilot.json
	@python3 scripts/verify/unified_page_contract_lite_harmony_h5_compile_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_harmony_h5_compile_pilot.json --execute
	@REPORT=artifacts/backend/unified_page_contract_lite_harmony_h5_runtime_acceptance_pilot.json node scripts/verify/unified_page_contract_lite_harmony_h5_runtime_acceptance_pilot.js
	@python3 scripts/verify/unified_page_contract_lite_harmony_h5_device_acceptance_pilot_guard.py --report artifacts/backend/unified_page_contract_lite_harmony_h5_device_acceptance_pilot.json

# ----------------------------------------------------------------------
# v1.1 Engineering Convergence quality entries
# ----------------------------------------------------------------------
.PHONY: ci ci.professional.backend ci.local.iteration ci.local.quick ci.local.quick.diagnostic ci.local.quick.gc ci.local.quick.run ci.local.quick.shard ci.local.quick.compose lane.telemetry.record lane.telemetry.report lane.telemetry.check verify.lane.telemetry.unit ci.delivery.freeze.prepare ci.generated_evidence.preflight ci.generated_reports.guard verify.contract_form_split_evidence refresh.contract_form_split_evidence refresh.generated_reports test.frontend test.unit test.odoo.integration test.contract test.e2e.preflight test.e2e.fixed_data.odoo test.e2e test.all test.inventory test.inventory.summary test.e2e.matrix architecture.module_dependency_map architecture.complexity_report architecture.complexity_baseline_lock architecture.split_plan_queue github.remote_execution_plan security.secret_scan security.secrets.scan security.personal_data_scan security.legacy_credential_guard verify.repository.clean_history security.trusted_scan.group security.trusted_scan_group.unit repository.clean_history.scan repository.clean_history.candidate verify.python_name_binding verify.menu_config_tree_editor.behavior verify.contract_form_runtime_state.behavior verify.action_view_runtime_smoke.behavior verify.tenant.data_responsibility_boundary verify.tenant.module_set_matrix ci.tenant.pro03.demo.dispatch verify.contract.structure_lock verify.ci.scheduled_gates

# P4-00 audit-only entry. This is intentionally outside every required gate and
# makes the verification inventory reproducible while the design is reviewed.
.PHONY: audit.change_impact.verification verify.change_impact.verification.unit
verify.change_impact.verification.unit: guard.prod.forbid
	@python3 -m py_compile scripts/audit/generate_change_impact_verification_inventory.py scripts/audit/test_generate_change_impact_verification_inventory.py
	@python3 -m unittest scripts.audit.test_generate_change_impact_verification_inventory

audit.change_impact.verification: guard.prod.forbid verify.change_impact.verification.unit
	@python3 scripts/audit/generate_change_impact_verification_inventory.py --write

CHANGE_IMPACT_BASE ?= origin/main
CHANGE_IMPACT_OUTPUT ?= .runtime/change-impact/plan.json
CHANGE_IMPACT_GRAPH_OUTPUT ?=

.PHONY: verification.change-impact.plan verify.change_impact.plan.unit verify.change_impact.acceptance
verify.change_impact.plan.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/change_impact_planner.py scripts/ops/change_impact_graph.py scripts/ops/change_impact_evidence.py scripts/ops/change_impact_acceptance.py scripts/ops/test_change_impact_planner.py scripts/ops/test_change_impact_graph.py scripts/ops/test_change_impact_evidence.py scripts/ops/test_change_impact_acceptance.py
	@node --check scripts/ops/typescript_change_facts.mjs
	@python3 -m unittest scripts.ops.test_change_impact_planner scripts.ops.test_change_impact_graph scripts.ops.test_change_impact_evidence scripts.ops.test_change_impact_acceptance

verification.change-impact.plan: guard.prod.forbid verify.change_impact.plan.unit verification.validation.plan
# Compatibility alias: both outputs come from the shared adapter invocation below.

CHANGE_IMPACT_ACCEPTANCE_OUTPUT ?= .runtime/change-impact/acceptance.json
verify.change_impact.acceptance: guard.prod.forbid verify.change_impact.plan.unit
	@python3 scripts/ops/change_impact_acceptance.py --output "$(CHANGE_IMPACT_ACCEPTANCE_OUTPUT)"

.PHONY: verify.evidence.identity.unit
verify.evidence.identity.unit: guard.prod.forbid verify.frontend.business_entry.evidence_scope.unit
	@python3 -m py_compile scripts/ops/evidence_scope.py scripts/ops/test_unified_evidence_identity.py
	@python3 -m unittest scripts.ops.test_unified_evidence_identity

.PHONY: verification.validation.plan verify.validation.plan.unit
verify.validation.plan.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/validation_plan.py scripts/ops/test_validation_plan.py
	@python3 -m unittest scripts.ops.test_validation_plan

VALIDATION_STAGE ?= local
VALIDATION_BASE ?= $(CHANGE_IMPACT_BASE)
VALIDATION_HEAD ?= HEAD
VALIDATION_WORKTREE ?= 1
VALIDATION_OUTPUT ?= .runtime/validation-plan/plan.json
VALIDATION_SOURCE_OUTPUT ?= $(CHANGE_IMPACT_OUTPUT)
verification.validation.plan: guard.prod.forbid verify.validation.plan.unit
	@test -n "$(VALIDATION_STAGE)" || { echo "VALIDATION_STAGE is required" >&2; exit 2; }
	@test -n "$(VALIDATION_BASE)" || { echo "VALIDATION_BASE is required" >&2; exit 2; }
	@python3 scripts/ops/validation_plan.py \
		--base "$(VALIDATION_BASE)" --head "$(VALIDATION_HEAD)" \
		--stage "$(VALIDATION_STAGE)" --output "$(VALIDATION_OUTPUT)" \
		--source-output "$(VALIDATION_SOURCE_OUTPUT)" \
		$(if $(CHANGE_IMPACT_GRAPH_OUTPUT),--graph-output "$(CHANGE_IMPACT_GRAPH_OUTPUT)") \
		$(if $(filter 1,$(VALIDATION_WORKTREE)),--worktree,)

# Workflow-integrity contract tests: assert the CI entrypoints themselves cannot
# silently degrade (e.g. an errexit-masked backend suite reporting a truncated
# scope as a pass). Kept separate from verify.ci.scheduled_gates so the required
# professional_quality_gate lane enforces it without pulling in the heavy
# github-actions security sweep.
.PHONY: verify.ci.path_ownership.unit verify.ci.backend_impact_plan.unit verify.ci.workflow.contract
verify.ci.path_ownership.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ci/ci_path_ownership.py scripts/ci/test_ci_path_ownership.py scripts/ci/ci_risk_classifier.py scripts/ci/backend_impact_plan.py
	@PYTHONPATH=scripts/ci python3 -m unittest scripts.ci.test_ci_path_ownership

verify.ci.backend_impact_plan.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ci/backend_impact_plan.py scripts/ci/test_backend_impact_plan.py
	@PYTHONPATH=scripts/ci python3 scripts/ci/test_backend_impact_plan.py

.PHONY: verify.ci.frontend_performance_control_checkout.unit
verify.ci.frontend_performance_control_checkout.unit: guard.prod.forbid
	@bash -n scripts/ci/frontend_performance_control_checkout.sh
	@python3 -m py_compile scripts/ci/test_frontend_performance_control_checkout.py
	@python3 scripts/ci/test_frontend_performance_control_checkout.py

verify.ci.workflow.contract: guard.prod.forbid verify.ci.orm_selection.unit verify.ci.path_ownership.unit verify.test.dependency_baseline.unit
	@python3 -m py_compile scripts/ci/test_self_hosted_runner_cleanup.py
	@python3 -m unittest scripts.ci.test_self_hosted_runner_cleanup
	@python3 scripts/ci/test_contract_only_scope.py
	@python3 scripts/ci/test_complexity_baseline_report.py
	@python3 scripts/ci/enforce_complexity_baseline_lock.py
	@python3 scripts/verify/frontend_product_page_header_guard.py
	@python3 -m unittest scripts.verify.test_backend_contract_fact_readback_probe
	@python3 scripts/ci/test_backend_test_receipt.py
	@python3 scripts/ci/test_backend_impact_plan.py
	@python3 scripts/ci/test_backend_suite_plan.py
	@python3 scripts/ci/test_backend_changed_test_coverage.py
	@python3 scripts/ci/test_select_authoritative_workflow_run.py
	@python3 scripts/ci/test_release_condition.py
	@python3 scripts/verify/test_pr_publish_preflight.py
	@PYTHONPATH=scripts/ci:scripts/verify python3 -m unittest scripts.ci.test_ci_path_ownership scripts.ci.test_ci_risk_workflow_contract scripts.ci.test_merge_policy_gate scripts.verify.test_gitee_gate_plan scripts.verify.test_gitee_formal_executor
	@python3 -m py_compile scripts/ci/test_backend_test_suite_dispatch_contract.py
	@python3 scripts/ci/test_backend_test_suite_dispatch_contract.py
	@echo "[verify.ci.workflow.contract] PASS"

# Exercise only the changed CI selection/evidence surface in independent orders.
.PHONY: verify.ci.execution_alignment.orders
verify.ci.execution_alignment.orders: guard.prod.forbid
	@mkdir -p .runtime/ci-execution-alignment/orders
	@set -e; for order in forward reverse random; do \
	  python3 -c 'import sys; from pathlib import Path; from scripts.verify.test_baseline_contract import child; sys.exit(child(["scripts.ci.test_backend_suite_plan", "scripts.ci.test_backend_test_receipt", "scripts.ci.test_backend_changed_test_coverage", "scripts.ci.test_ci_risk_classifier", "scripts.ci.test_select_authoritative_workflow_run", "scripts.ci.test_merge_policy_gate", "scripts.ci.test_ci_risk_workflow_contract", "scripts.ci.test_backend_test_suite_dispatch_contract"], sys.argv[1], 20261026, Path(".runtime/ci-execution-alignment/orders") / (sys.argv[1]+".json")))' "$$order"; \
	done
	@python3 -c 'import json; from pathlib import Path; from scripts.verify.test_baseline_contract import compare; root=Path(".runtime/ci-execution-alignment/orders"); print("[ci.execution_alignment.orders] PASS cases=" + str(compare([json.loads((root/(order+".json")).read_text()) for order in ("forward", "reverse", "random")])))'

# CI checks the real CI output root; local tool verification uses its own writable worktree output.
CI_HOST_ARTIFACT_ROOT ?= $(if $(filter true,$(GITHUB_ACTIONS)),artifacts,.runtime/ci-host-artifacts)
verify.ci.scheduled_gates: guard.prod.forbid verify.github_actions.security verify.ci.main_full_release.unit
	@python3 -m py_compile scripts/verify/frontend_release_gate.py scripts/verify/test_frontend_release_gate.py scripts/verify/ci_artifact_host_write_guard.py scripts/verify/test_ci_artifact_host_write_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_frontend_release_gate.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_frontend_release_ci_guard.py
	@python3 scripts/verify/test_frontend_release_ci_identity.py
	@$(MAKE) --no-print-directory verify.ci.frontend_performance_control_checkout.unit
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_ci_artifact_host_write_guard.py
	@python3 scripts/ci/test_ci_risk_workflow_contract.py
	@python3 scripts/ci/test_merge_policy_gate.py
	@python3 scripts/ci/test_release_candidate_gate.py
	@python3 scripts/ci/test_release_condition.py
	@python3 scripts/verify/ci_artifact_host_write_guard.py --artifacts "$(CI_HOST_ARTIFACT_ROOT)"
	@echo "[verify.ci.scheduled_gates] PASS"

ci: guard.prod.forbid verify.contract.page_v1_zero_residue.guard security.legacy_credential_guard verify.repository.clean_history verify.tenant.data_responsibility_boundary verify.tenant.module_set_matrix verify.tenant.payload_boundary verify.tenant.product_legacy_boundary verify.tenant.legacy_xmlid_boundary verify.tenant.product_fresh_install ci.generated_reports.guard architecture.complexity_baseline_lock verify.contract.structure_lock verify.unified_page_contract.v2 test.unit test.frontend test.contract test.e2e.preflight
	@git diff --check
	@echo "[OK] v1.1 PR quality gate passed"

# Backend/static half of the professional gate. The required frontend workflow is
# the single authority for frontend install, lint, typecheck, build and browsers.
# CI invokes the three shards serially because they share the repository
# artifacts bind mount; container-capable tests run last.
ci.professional.backend: guard.prod.forbid verify.contract.page_v1_zero_residue.guard verify.guard.registry verify.test.coverage.registry security.legacy_credential_guard verify.repository.clean_history verify.tenant.data_responsibility_boundary verify.tenant.module_set_matrix verify.tenant.payload_boundary verify.tenant.product_legacy_boundary verify.tenant.legacy_xmlid_boundary verify.tenant.product_fresh_install ci.generated_reports.guard architecture.complexity_baseline_lock verify.contract.structure_lock verify.unified_page_contract.v2.professional_backend test.unit test.contract test.e2e.preflight verify.ci.workflow.contract
	@git diff --check
	@echo "[OK] professional backend/static quality gate passed"

# Shard 1: verification and security checks
ci.professional.backend.shard-verify: guard.prod.forbid verify.capability.module_tooling.unit verify.construction.diary.list_contract.unit verify.contract.page_v1_zero_residue.guard verify.guard.registry verify.test.coverage.registry security.legacy_credential_guard verify.repository.clean_history verify.product.release.version verify.tenant.data_responsibility_boundary verify.tenant.module_set_matrix verify.tenant.payload_boundary verify.tenant.product_legacy_boundary verify.tenant.legacy_xmlid_boundary verify.tenant.product_fresh_install verify.contract.structure_lock verify.unified_page_contract.v2.professional_backend verify.frontend.playwright_vendor_coupling.guard verify.frontend.role_surface_exposure_declaration.guard verify.identity_resolver.landing.unit verify.smart_core.api_data_list_boundaries.unit verify.ci.workflow.contract verify.contract.architecture.suite verify.quick.input_scope.unit verify.quick.evidence.unit
	@echo "[OK] professional backend shard-verify passed"

# Shard 2: generated reports and architecture checks
ci.professional.backend.shard-reports: guard.prod.forbid ci.generated_reports.guard architecture.complexity_baseline_lock
	@echo "[OK] professional backend shard-reports passed"

# Shard 3: unit, contract and e2e preflight tests (container-capable; run last)
ci.professional.backend.shard-tests: guard.prod.forbid test.unit test.contract test.e2e.preflight
	@echo "[OK] professional backend shard-tests passed"

ci.generated_reports.guard: guard.prod.forbid
	@python3 scripts/ci/generate_test_inventory.py
	@python3 scripts/ci/summarize_test_inventory.py
	@python3 scripts/ci/generate_e2e_journey_matrix.py
	@python3 scripts/ci/generate_module_dependency_map.py
	@python3 scripts/ci/generate_complexity_budget_report.py
	@python3 scripts/ci/generate_split_plan_queue.py
	@python3 scripts/ci/generate_github_remote_execution_plan.py
	@python3 scripts/ci/generate_contract_structure_fingerprint.py --diff
	@echo "[OK] tracked generated reports are current"

verify.contract_form_split_evidence: guard.prod.forbid
	@python3 scripts/ci/verify_contract_form_split_evidence.py

refresh.contract_form_split_evidence: guard.prod.forbid
	@python3 scripts/ci/verify_contract_form_split_evidence.py --write

ci.generated_evidence.preflight: guard.prod.forbid verify.frontend.decision_authority.guard ci.generated_reports.guard verify.frontend.component_driver_takeover.unit verify.contract_form_split_evidence
	@echo "[ci.generated_evidence.preflight] PASS all content-bound generated evidence is current"

.PHONY: verify.scene.fact_data.boundary.unit
verify.scene.fact_data.boundary.unit: guard.prod.forbid
	@python3 scripts/verify/scene_fact_data_boundary_guard.py

ci.delivery.freeze.prepare: guard.prod.forbid verify.g1.acceptance.baseline contract.semantic.registry.generate verify.frontend.contract_basis.enforce verify.agent.ledger.unit verify.frontend.list_surface_evidence_binding.unit verify.frontend.contract_consumption_verdicts.unit verify.daily.runtime.release_orchestration.unit verify.scene.fact_data.boundary.unit
	@$(MAKE) --no-print-directory ci.delivery.plan.merge
	@$(MAKE) --no-print-directory refresh.generated_evidence
	@$(MAKE) --no-print-directory ci.generated_evidence.preflight
	@echo "[ci.delivery.freeze.prepare] PASS candidate=unfrozen next=review_generated_changes_commit_freeze_then_run_quick_once"

verify.menu_config_tree_editor.behavior: guard.prod.forbid
	@scripts/verify/menu_config_tree_editor_behavior_guard.sh

# 同类边界：运行时状态行为守卫用工作区 tsc 编译 frontend/apps/web 源码，
# 需要已安装的前端依赖。与 verify.menu_config_tree_editor.behavior 同样归位到
# 前端车道（verify.frontend.pr.unit / verify.frontend.release.unit）与本地精确
# HEAD 车道，绝不放进 verify.contract.architecture.suite：远端后端 full 车道不
# 安装前端依赖，放进去只会得到 "node_modules/.bin/tsc: No such file or directory"
# 而不是真实门禁结论。
verify.contract_form_runtime_state.behavior: guard.prod.forbid verify.frontend.feedback_evaluation.unit verify.frontend.node_component.unit verify.frontend.project_detail_summary.browser
	@scripts/verify/contract_form_runtime_state_behavior_guard.sh

# 同类边界第四实例（2026-10-12）：这三个 node smoke 脚本用
# require('../../frontend/apps/web/node_modules/typescript') 在 vm 里编译
# frontend/apps/web 源码，需要已安装的前端依赖。远端后端 full 车道（
# ci.professional.backend.shard-verify）不装前端依赖，放进去只会得到
# 'Cannot find module .../frontend/apps/web/node_modules/typescript' 而不是真实
# 门禁结论。与 verify.menu_config_tree_editor.behavior /
# verify.contract_form_runtime_state.behavior 同样归位到前端车道与本地精确 HEAD
# 车道，绝不放进 verify.contract.architecture.suite。
verify.action_view_runtime_smoke.behavior: guard.prod.forbid
	@node scripts/verify/action_view_route_runtime_smoke.js
	@node scripts/verify/action_view_contract_action_runtime_smoke.js
	@node scripts/verify/navigation_context_smoke.js

refresh.generated_reports: guard.prod.forbid
	@python3 scripts/ci/generate_test_inventory.py --write
	@python3 scripts/ci/summarize_test_inventory.py --write
	@python3 scripts/ci/generate_e2e_journey_matrix.py --write
	@python3 scripts/ci/generate_module_dependency_map.py --write
	@python3 scripts/ci/generate_complexity_budget_report.py --write
	@python3 scripts/ci/generate_split_plan_queue.py --write
	@python3 scripts/ci/generate_github_remote_execution_plan.py --write
	@python3 scripts/ci/generate_contract_structure_fingerprint.py --write
	@python3 scripts/verify/test_coverage_registry_audit.py --export
	@python3 scripts/verify/frontend_decision_authority.py --export
	@echo "[OK] tracked generated reports refreshed; review and commit any changes before push"

# The single refresh-only surface. Auto-refresh before commit; the Quick and
# push preflight stay read-only and fail only when the generators drift or a
# derived file was edited by hand.
.PHONY: refresh.generated_evidence
refresh.generated_evidence: guard.prod.forbid refresh.generated_reports refresh.frontend.component_driver_takeover.inventory refresh.contract_form_split_evidence contract.semantic.registry.generate
	@echo "[refresh.generated_evidence] derived artifacts refreshed; stage and commit before push"

verify.tenant.data_responsibility_boundary: guard.prod.forbid
	@python3 scripts/verify/tenant_data_responsibility_boundary.py

verify.tenant.module_set_matrix: guard.prod.forbid
	@python3 scripts/verify/tenant_module_set_matrix.py

verify.formal_product_field_purity: guard.prod.forbid
	@python3 scripts/verify/formal_product_field_purity_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_formal_product_field_purity_guard.py

.PHONY: verify.tenant_extension_storage
verify.tenant_extension_storage: guard.prod.forbid
	@python3 scripts/verify/tenant_extension_storage_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_tenant_extension_storage_guard.py
	@PYTHONPATH=scripts/tenant_payload python3 scripts/tenant_payload/test_tenant_extension_migration_plan.py

ci.tenant.pro03.demo.dispatch: guard.prod.forbid
	@branch="$$(git rev-parse --abbrev-ref HEAD)"; \
	gh workflow run demo-ci.yml --ref "$$branch"

BACKEND_SUITE ?= product
BACKEND_ITERATION_TIMEOUT_SECONDS ?= 7200
BACKEND_ITERATION_DISCOVERY_SECONDS ?= 900
BACKEND_ITERATION_PROFESSIONAL_WAIT_SECONDS ?= 1200
BACKEND_ITERATION_POLL_SECONDS ?= 15
BACKEND_ITERATION_RECEIPT ?= .runtime/backend-iteration/$(EXPECTED_HEAD).json

.PHONY: verify.backend_iteration_lanes.unit ci.backend.iteration.close
verify.backend_iteration_lanes.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ci/backend_iteration_lanes.py scripts/ci/test_backend_iteration_lanes.py
	@python3 scripts/ci/test_backend_iteration_lanes.py

ci.backend.iteration.close: guard.prod.forbid
	@bash -c '\
	set -euo pipefail; \
	test -n "$${EXPECTED_HEAD:-}" || { echo "[DENY] ci.backend.iteration.close: EXPECTED_HEAD is required"; exit 2; }; \
	branch="$$(git branch --show-current)"; \
	python3 scripts/ci/backend_iteration_lanes.py close \
	  --branch "$$branch" \
	  --expected-head "$${EXPECTED_HEAD}" \
	  --output "$(BACKEND_ITERATION_RECEIPT)" \
	  --timeout-seconds "$(BACKEND_ITERATION_TIMEOUT_SECONDS)" \
	  --discovery-seconds "$(BACKEND_ITERATION_DISCOVERY_SECONDS)" \
	  --professional-wait-seconds "$(BACKEND_ITERATION_PROFESSIONAL_WAIT_SECONDS)" \
	  --poll-seconds "$(BACKEND_ITERATION_POLL_SECONDS)" \
	'

.PHONY: ci.backend_test_suite.dispatch
ci.backend_test_suite.dispatch: guard.prod.forbid
	@bash -lc '\
	set -euo pipefail; \
	branch="$$(git branch --show-current)"; \
	if ! echo "$$branch" | grep -Eq "$(CODEX_ALLOWED_WRITE_BRANCH_REGEX)"; then \
	  echo "[DENY] ci.backend_test_suite.dispatch: branch not allowed: $$branch"; exit 2; \
	fi; \
	if [ "$${ENV:-dev}" = "prod" ] || [ -n "$${PROD_DANGER:-}" ]; then \
	  echo "[DENY] ci.backend_test_suite.dispatch: production context is forbidden"; exit 3; \
	fi; \
	suite="$(BACKEND_SUITE)"; \
	case "$$suite" in product|demo|acceptance) ;; *) \
	  echo "[DENY] ci.backend_test_suite.dispatch: BACKEND_SUITE must be product, demo or acceptance"; exit 4; \
	esac; \
	expected="$${EXPECTED_HEAD:-}"; \
	if ! [[ "$$expected" =~ ^[0-9a-f]{40}$$ ]]; then \
	  echo "[DENY] ci.backend_test_suite.dispatch: EXPECTED_HEAD must be a full 40-character lowercase commit SHA"; exit 4; \
	fi; \
	if [ -n "$$(git status --porcelain)" ]; then \
	  echo "[DENY] ci.backend_test_suite.dispatch: worktree must be clean"; exit 5; \
	fi; \
	local_head="$$(git rev-parse HEAD)"; \
	if [ "$$local_head" != "$$expected" ]; then \
	  echo "[DENY] ci.backend_test_suite.dispatch: local HEAD $$local_head does not match EXPECTED_HEAD $$expected"; exit 6; \
	fi; \
	repo="$$(gh repo view --json nameWithOwner --jq .nameWithOwner)"; \
	if [ "$$repo" != "lidefend/sce-backend-odoo" ]; then \
	  echo "[DENY] ci.backend_test_suite.dispatch: unexpected GitHub repository $$repo"; exit 7; \
	fi; \
	remote_head="$$(git ls-remote --heads origin "refs/heads/$$branch" | cut -f1)"; \
	if [ "$$remote_head" != "$$expected" ]; then \
	  echo "[DENY] ci.backend_test_suite.dispatch: remote branch HEAD $$remote_head does not match EXPECTED_HEAD $$expected"; exit 8; \
	fi; \
	pr_head="$$(gh pr view --json headRefOid --jq .headRefOid)"; \
	if [ "$$pr_head" != "$$expected" ]; then \
	  echo "[DENY] ci.backend_test_suite.dispatch: open PR HEAD $$pr_head does not match EXPECTED_HEAD $$expected"; exit 9; \
	fi; \
	echo "[ci.backend_test_suite.dispatch] repo=$$repo branch=$$branch exact_head=$$expected suite=$$suite"; \
	gh workflow run backend_test_suite.yml --ref "$$branch" -f "head_ref=$$branch" -f "head_sha=$$expected" -f "suite=$$suite"; \
	echo "[ci.backend_test_suite.dispatch] dispatched $$suite backend suite for exact_head=$$expected"; \
	'

.PHONY: ci.auxiliary_backend_suite.dispatch
ci.auxiliary_backend_suite.dispatch: guard.prod.forbid
	@bash -lc '\
	set -euo pipefail; \
	branch="$$(git branch --show-current)"; \
	if ! echo "$$branch" | grep -Eq "$(CODEX_ALLOWED_WRITE_BRANCH_REGEX)"; then \
	  echo "[DENY] ci.auxiliary_backend_suite.dispatch: branch not allowed: $$branch"; exit 2; \
	fi; \
	if [ "$${ENV:-dev}" = "prod" ] || [ -n "$${PROD_DANGER:-}" ]; then \
	  echo "[DENY] ci.auxiliary_backend_suite.dispatch: production context is forbidden"; exit 3; \
	fi; \
	expected="$${EXPECTED_HEAD:-}"; \
	if ! [[ "$$expected" =~ ^[0-9a-f]{40}$$ ]]; then \
	  echo "[DENY] ci.auxiliary_backend_suite.dispatch: EXPECTED_HEAD must be a full 40-character lowercase commit SHA"; exit 4; \
	fi; \
	if [ -n "$$(git status --porcelain)" ]; then \
	  echo "[DENY] ci.auxiliary_backend_suite.dispatch: worktree must be clean"; exit 5; \
	fi; \
	local_head="$$(git rev-parse HEAD)"; \
	if [ "$$local_head" != "$$expected" ]; then \
	  echo "[DENY] ci.auxiliary_backend_suite.dispatch: local HEAD $$local_head does not match EXPECTED_HEAD $$expected"; exit 6; \
	fi; \
	repo="$$(gh repo view --json nameWithOwner --jq .nameWithOwner)"; \
	if [ "$$repo" != "lidefend/sce-backend-odoo" ]; then \
	  echo "[DENY] ci.auxiliary_backend_suite.dispatch: unexpected GitHub repository $$repo"; exit 7; \
	fi; \
	remote_head="$$(git ls-remote --heads origin "refs/heads/$$branch" | cut -f1)"; \
	if [ "$$remote_head" != "$$expected" ]; then \
	  echo "[DENY] ci.auxiliary_backend_suite.dispatch: remote branch HEAD $$remote_head does not match EXPECTED_HEAD $$expected"; exit 8; \
	fi; \
	pr_head="$$(gh pr view --json headRefOid --jq .headRefOid)"; \
	if [ "$$pr_head" != "$$expected" ]; then \
	  echo "[DENY] ci.auxiliary_backend_suite.dispatch: open PR HEAD $$pr_head does not match EXPECTED_HEAD $$expected"; exit 9; \
	fi; \
	echo "[ci.auxiliary_backend_suite.dispatch] repo=$$repo branch=$$branch exact_head=$$expected"; \
	gh workflow run auxiliary_backend_suite.yml --ref "$$branch"; \
	echo "[ci.auxiliary_backend_suite.dispatch] dispatched demo and acceptance suites for exact_head=$$expected"; \
	'

MAIN_FULL_RELEASE_EXPECTED_MAIN ?= $(EXPECTED_MAIN)
MAIN_FULL_RELEASE_MANIFEST ?= .runtime/main-full-release/$(MAIN_FULL_RELEASE_EXPECTED_MAIN).json
MAIN_FULL_RELEASE_DISCOVERY_SECONDS ?= 180
MAIN_FULL_RELEASE_WAIT_SECONDS ?= 21600
MAIN_FULL_RELEASE_POLL_SECONDS ?= 10

.PHONY: release.main_full release.main_full.dispatch release.main_full.verify verify.ci.main_full_release.unit
release.main_full.dispatch: guard.prod.forbid
	@test -n "$(MAIN_FULL_RELEASE_EXPECTED_MAIN)" || { echo "[DENY] release.main_full.dispatch: EXPECTED_MAIN is required"; exit 2; }
	@python3 scripts/ci/main_full_release_dispatch.py dispatch \
		--expected-main "$(MAIN_FULL_RELEASE_EXPECTED_MAIN)" \
		--manifest "$(MAIN_FULL_RELEASE_MANIFEST)" \
		--discovery-seconds "$(MAIN_FULL_RELEASE_DISCOVERY_SECONDS)" \
		--poll-seconds "$(MAIN_FULL_RELEASE_POLL_SECONDS)"

release.main_full.verify: guard.prod.forbid
	@test -n "$(MAIN_FULL_RELEASE_EXPECTED_MAIN)" || { echo "[DENY] release.main_full.verify: EXPECTED_MAIN is required"; exit 2; }
	@python3 scripts/ci/main_full_release_dispatch.py verify \
		--expected-main "$(MAIN_FULL_RELEASE_EXPECTED_MAIN)" \
		--manifest "$(MAIN_FULL_RELEASE_MANIFEST)" \
		--wait-seconds "$(MAIN_FULL_RELEASE_WAIT_SECONDS)" \
		--poll-seconds "$(MAIN_FULL_RELEASE_POLL_SECONDS)"

release.main_full: guard.prod.forbid
	@$(MAKE) --no-print-directory release.main_full.dispatch
	@$(MAKE) --no-print-directory release.main_full.verify

verify.ci.main_full_release.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ci/main_full_release_dispatch.py scripts/ci/test_main_full_release_dispatch.py
	@python3 scripts/ci/test_main_full_release_dispatch.py
	@python3 scripts/ci/test_main_full_release_evidence.py

.PHONY: verify.owned_logic_validation.unit
verify.owned_logic_validation.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ops/owned_logic_validation.py scripts/ci/test_owned_logic_validation.py scripts/ci/owned_logic_validation_plan.py scripts/ci/test_owned_logic_validation_plan.py
	@python3 -m unittest scripts.ci.test_owned_logic_validation scripts.ci.test_owned_logic_validation_plan

.PHONY: ci.frontend_release_gate.dispatch
PAYMENT_REQUEST_DIAGNOSTIC ?= 0
NATIVE_PAYMENT_CREATE_DIAGNOSTIC ?= 0
PAYMENT_PHASE_DIAGNOSTIC ?= 0
PERFORMANCE_DIAGNOSTIC_CONTROL_SHA ?=
ci.frontend_release_gate.dispatch: export PERFORMANCE_DIAGNOSTIC_CONTROL_SHA := $(PERFORMANCE_DIAGNOSTIC_CONTROL_SHA)
ci.frontend_release_gate.dispatch: guard.prod.forbid
	@bash -c '\
	set -euo pipefail; \
	if [ "$${ENV:-dev}" = "prod" ] || [ -n "$${PROD_DANGER:-}" ]; then \
	  echo "[DENY] ci.frontend_release_gate.dispatch: production context is forbidden"; exit 2; \
	fi; \
	expected="$(EXPECTED_HEAD)"; \
	if ! [[ "$$expected" =~ ^[0-9a-f]{40}$$ ]]; then \
	  echo "[DENY] ci.frontend_release_gate.dispatch: EXPECTED_HEAD must be a full 40-character lowercase commit SHA"; exit 3; \
	fi; \
	branch="$(CI_DISPATCH_BRANCH)"; \
	if ! [[ "$$branch" =~ ^[A-Za-z0-9._/-]+$$ ]]; then \
	  echo "[DENY] ci.frontend_release_gate.dispatch: invalid branch"; exit 4; \
	fi; \
	if [ -n "$$(git status --porcelain)" ]; then \
	  echo "[DENY] ci.frontend_release_gate.dispatch: worktree must be clean"; exit 5; \
	fi; \
	repo="$$(gh repo view --json nameWithOwner --jq .nameWithOwner)"; \
	if [ "$$repo" != "lidefend/sce-backend-odoo" ]; then \
	  echo "[DENY] ci.frontend_release_gate.dispatch: unexpected GitHub repository $$repo"; exit 6; \
	fi; \
	remote_head="$$(git ls-remote --heads origin "refs/heads/$$branch" | cut -f1)"; \
	if [ "$$remote_head" != "$$expected" ]; then \
	  echo "[DENY] ci.frontend_release_gate.dispatch: remote branch HEAD $$remote_head does not match EXPECTED_HEAD $$expected"; exit 7; \
	fi; \
	before_ids="$$(gh run list --workflow frontend_release_gate.yml --branch "$$branch" --event workflow_dispatch --limit 100 --json databaseId --jq ".[].databaseId")"; \
	echo "[ci.frontend_release_gate.dispatch] repo=$$repo branch=$$branch exact_head=$$expected"; \
	control="$${PERFORMANCE_DIAGNOSTIC_CONTROL_SHA:-}"; \
	if [ -n "$$control" ]; then \
	  test "$$branch" != main; \
	  test "$(PAYMENT_REQUEST_DIAGNOSTIC)" != 1; \
	  test "$(NATIVE_PAYMENT_CREATE_DIAGNOSTIC)" != 1; \
	  [[ "$$control" =~ ^[0-9a-f]{40}$$ ]]; \
	  test "$$control" != "$$expected"; \
	  git merge-base --is-ancestor "$$control" "$$expected"; \
	  gh workflow run frontend_release_gate.yml --ref "$$branch" -f "performance_diagnostic_control_sha=$$control"; \
	elif [ "$(NATIVE_PAYMENT_CREATE_DIAGNOSTIC)" = "1" ]; then \
	  test "$$branch" != main; \
	  test "$(PAYMENT_REQUEST_DIAGNOSTIC)" != 1; \
	  gh workflow run frontend_release_gate.yml --ref "$$branch" -f native_payment_create_diagnostic=true; \
	elif [ "$(PAYMENT_PHASE_DIAGNOSTIC)" = "1" ]; then \
	  test "$$branch" != main; \
	  test "$(PAYMENT_REQUEST_DIAGNOSTIC)" != 1; \
	  gh workflow run frontend_release_gate.yml --ref "$$branch" -f payment_phase_diagnostic=true; \
	elif [ "$(PAYMENT_REQUEST_DIAGNOSTIC)" = "1" ]; then \
	  gh workflow run frontend_release_gate.yml --ref "$$branch" -f payment_request_diagnostic=true; \
	else \
	  gh workflow run frontend_release_gate.yml --ref "$$branch"; \
	fi; \
	for attempt in $$(seq 1 30); do \
	  while IFS=$$'\''\t'\'' read -r run_id head_sha run_url; do \
	    [ -n "$$run_id" ] || continue; \
	    [ "$$head_sha" = "$$expected" ] || continue; \
	    if ! grep -Fxq "$$run_id" <<<"$$before_ids"; then \
	      echo "[ci.frontend_release_gate.dispatch] PASS run_id=$$run_id head=$$head_sha url=$$run_url"; \
	      exit 0; \
	    fi; \
	  done < <(gh run list --workflow frontend_release_gate.yml --branch "$$branch" --event workflow_dispatch --limit 100 --json databaseId,headSha,url --jq ".[] | [.databaseId,.headSha,.url] | @tsv"); \
	  sleep 2; \
	done; \
	echo "[DENY] ci.frontend_release_gate.dispatch: dispatched run was not readable for exact head"; exit 8; \
	'

.PHONY: verify.visualization.chart.capability
verify.visualization.chart.capability: guard.prod.forbid
	@python3 -m py_compile addons/smart_construction_core/services/visualization_chart_registry.py addons/smart_construction_core/services/visualization_chart_definitions.py addons/smart_construction_core/services/project_dashboard_builders/project_chart_builder.py addons/smart_construction_core/services/project_dashboard_builders/project_payment_chart_builder.py addons/smart_construction_core/handlers/visualization_chart_fetch.py addons/smart_construction_core/tests/test_visualization_chart_capability.py addons/smart_construction_core/tests/test_project_chart_builder.py
	@python3 addons/smart_construction_core/tests/test_visualization_chart_capability.py
	@python3 addons/smart_construction_core/tests/test_project_chart_builder.py

.PHONY: verify.boq.export.capability
verify.boq.export.capability: guard.prod.forbid
	@python3 -m py_compile addons/smart_construction_core/services/boq_export_service.py addons/smart_construction_core/handlers/boq_export_request.py addons/smart_construction_core/tests/test_boq_export_request_handler.py
	@python3 addons/smart_construction_core/tests/test_boq_export_request_handler.py

.PHONY: verify.write.idempotency.capability
verify.write.idempotency.capability: guard.prod.forbid
	@python3 -m py_compile addons/smart_core/models/idempotency_record.py addons/smart_core/utils/idempotency.py addons/smart_core/utils/reason_codes.py addons/smart_construction_core/handlers/my_work_complete.py addons/smart_core/tests/test_write_idempotency_claim.py
	@python3 addons/smart_core/tests/test_write_idempotency_claim.py
	@python3 addons/smart_core/tests/test_idempotency_boundaries.py

.PHONY: verify.boq.dangerous.import.capability
verify.boq.dangerous.import.capability: guard.prod.forbid
	@python3 -m py_compile addons/smart_construction_core/services/boq_dangerous_import_service.py addons/smart_construction_core/handlers/boq_dangerous_import.py addons/smart_construction_core/core_extension_intent_handlers.py addons/smart_construction_core/tests/test_boq_dangerous_import_handler.py
	@python3 addons/smart_construction_core/tests/test_boq_dangerous_import_handler.py

.PHONY: verify.boq.line.patch.capability
verify.boq.line.patch.capability: guard.prod.forbid
	@python3 -m py_compile addons/smart_construction_core/services/boq_line_patch_service.py addons/smart_construction_core/services/boq_quantity_operation.py addons/smart_construction_core/core_extension_intent_handlers.py addons/smart_construction_core/tests/test_boq_line_patch_handler.py
	@python3 addons/smart_construction_core/tests/test_boq_line_patch_handler.py

.PHONY: verify.overview.rich.text.patch.capability
verify.overview.rich.text.patch.capability: guard.prod.forbid
	@python3 -m py_compile addons/smart_construction_core/services/overview_rich_text_patch_service.py addons/smart_construction_core/handlers/overview_rich_text_patch.py addons/smart_construction_core/core_extension_intent_handlers.py addons/smart_construction_core/tests/test_overview_rich_text_patch_handler.py addons/smart_construction_core/services/project_dashboard_builders/project_overview_builder.py addons/smart_construction_core/tests/test_project_overview_builder.py
	@python3 addons/smart_construction_core/tests/test_overview_rich_text_patch_handler.py
	@python3 addons/smart_construction_core/tests/test_project_overview_builder.py

.PHONY: verify.platform.duty.contract.unit
verify.platform.duty.contract.unit: guard.prod.forbid
	@python3 -m py_compile addons/smart_core/core/platform_duty_contract.py addons/smart_core/core/platform_capability_catalog.py addons/smart_core/handlers/platform_capability_catalog.py addons/smart_core/tests/test_platform_capability_catalog.py addons/smart_core/core/system_init_identity_payload.py addons/smart_core/controllers/platform_duty_controller.py addons/smart_core/controllers/platform_ops_controller.py
	@python3 addons/smart_core/tests/test_platform_admin_duty_contract.py
	@python3 addons/smart_core/tests/test_platform_capability_catalog.py
	@cd frontend/apps/web && mkdir -p node_modules/.cache && ./node_modules/.bin/esbuild src/components/platform-duty/dutyAction.test.ts --bundle --platform=node --format=esm --outfile=node_modules/.cache/duty-action.test.mjs >/dev/null && node node_modules/.cache/duty-action.test.mjs

ci.local.iteration: guard.prod.forbid verify.baseline.iteration.execution.policy verify.platform.admin.credential.unit
	@python3 scripts/ops/agent_run_context.py
	@$(MAKE) --no-print-directory ci.delivery.plan.merge
	@git diff --check
	@python3 scripts/ops/local_quick_evidence.py preflight
	@python3 scripts/verify/construction_core_extension_intent_handlers_split_guard.py
	@python3 scripts/verify/frontend_page_contract_boundary_guard.py --check-only
	@python3 scripts/verify/frontend_dev_incremental.py --execute-worktree
	@python3 scripts/ci/trusted_scan_scope.py

.PHONY: ci.local.backend.iteration ci.local.frontend.iteration
ci.local.backend.iteration: guard.prod.forbid verify.baseline.iteration.execution.policy verify.platform.admin.credential.unit
	@python3 scripts/ops/agent_run_context.py
	@$(MAKE) --no-print-directory ci.delivery.plan.merge
	@git diff --check
	@python3 scripts/ops/local_quick_evidence.py preflight
	@python3 scripts/verify/construction_core_extension_intent_handlers_split_guard.py
	@python3 scripts/verify/frontend_page_contract_boundary_guard.py --check-only
	@python3 scripts/verify/frontend_dev_incremental.py --execute-worktree --channel backend
	@python3 scripts/ci/trusted_scan_scope.py

LOCAL_UNIFIED_PLAN ?=
LOCAL_UNIFIED_SOURCE ?=
ci.local.frontend.iteration: guard.prod.forbid verify.baseline.iteration.execution.policy verify.platform.admin.credential.unit
	@python3 scripts/ops/agent_run_context.py
	@$(MAKE) --no-print-directory ci.delivery.plan.merge
	@git diff --check
	@python3 scripts/ops/local_quick_evidence.py preflight
	@python3 scripts/verify/construction_core_extension_intent_handlers_split_guard.py
	@python3 scripts/verify/frontend_page_contract_boundary_guard.py --check-only
	@python3 scripts/verify/frontend_dev_incremental.py --execute-worktree --channel frontend $(if $(LOCAL_UNIFIED_PLAN),--unified-plan "$(LOCAL_UNIFIED_PLAN)") $(if $(LOCAL_UNIFIED_SOURCE),--unified-source "$(LOCAL_UNIFIED_SOURCE)")
	@python3 scripts/ci/trusted_scan_scope.py

# The frozen-head Quick entry. It shards the declared ci.local.quick.run target
# list so an interrupted candidate keeps every shard part that already passed,
# reuse-resumes the parts that still match the identical head+tree+scan
# authority, and composes the standard exact-head receipt. A dirty tree is
# refused outright: one receipt is bound to one committed HEAD, so running the
# whole suite with a silent "evidence disabled" and a zero exit status proved
# nothing. QUICK_SHARDS tunes the part count; it never changes the covered set,
# which is always exactly the ci.local.quick.run prerequisite list.
QUICK_SHARDS ?= 8
QUICK_RECEIPT_KEEP ?= 50
# Shard workers. Empty means "derive one worker per two CPUs and per 3 GiB of
# available memory, never more workers than shards", so a small machine keeps
# the serial order instead of thrashing. SC_QUICK_SERIAL=1 and QUICK_JOBS=1 are
# the explicit serial fallbacks.
QUICK_JOBS ?=

ci.local.quick: guard.prod.forbid
	@python3 scripts/ops/local_quick_evidence.py run --require-incremental $(if $(strip $(QUICK_MAX_TARGETS)),--max-targets "$(QUICK_MAX_TARGETS)",) --shards "$(QUICK_SHARDS)" $(if $(strip $(QUICK_JOBS)),--jobs "$(QUICK_JOBS)",)

# Bounded continuation: no implicit full gate when ancestor evidence is missing
# or stale. Plan uses this same Make environment and never issues a receipt.
.PHONY: ci.local.quick.plan ci.local.quick.incremental ci.local.quick.full
ci.local.quick.plan: guard.prod.forbid
	@python3 scripts/ops/local_quick_evidence.py plan

ci.local.quick.incremental: ci.local.quick

# Explicit bootstrap/rebaseline lane; never selected as incremental fallback.
ci.local.quick.full: guard.prod.forbid
	@python3 scripts/ops/local_quick_evidence.py run --shards "$(QUICK_SHARDS)" $(if $(strip $(QUICK_JOBS)),--jobs "$(QUICK_JOBS)",)

# Explicit receipt-free mode for a dirty development tree. It runs the suite and
# reports the result, but it issues no exact-head receipt and satisfies no gate.
ci.local.quick.diagnostic: guard.prod.forbid
	@python3 scripts/ops/local_quick_evidence.py run --diagnostic

# Bound the receipt folder. Receipts are also the incremental-scan base source,
# so this keeps the newest QUICK_RECEIPT_KEEP receipts (plus the current HEAD)
# and drops the older ones with their shard folders.
ci.local.quick.gc: guard.prod.forbid
	@python3 scripts/ops/local_quick_evidence.py prune --keep "$(QUICK_RECEIPT_KEEP)"

# Lane telemetry: observability for the declared execution lanes, keyed by the
# same lane names the verification lane coverage auditor measures. It records
# real duration, outcome and failure attribution so a lane that is green but
# keeps paying the full scan is visible instead of merely slow. Recording never
# runs a lane, signs coverage or relaxes a check.
LANE ?=
ENTRYPOINT ?=
STATUS ?=
DURATION ?=
DEGRADED ?=
FAILURE_OWNER ?=
TELEMETRY_JSON ?=
TELEMETRY_BY_HEAD ?=

lane.telemetry.record: guard.prod.forbid
	@test -n "$(LANE)" -a -n "$(ENTRYPOINT)" -a -n "$(STATUS)" -a -n "$(DURATION)" || { echo "[DENY] lane.telemetry.record requires LANE= ENTRYPOINT= STATUS= DURATION= (optional DEGRADED= FAILURE_OWNER=)"; exit 2; }
	@python3 scripts/ci/lane_telemetry.py record --lane "$(LANE)" --entrypoint "$(ENTRYPOINT)" --status "$(STATUS)" --duration-seconds "$(DURATION)" $(if $(strip $(DEGRADED)),$(foreach reason,$(DEGRADED),--degraded $(reason))) $(if $(strip $(FAILURE_OWNER)),--failure-owner "$(FAILURE_OWNER)")

lane.telemetry.report: guard.prod.forbid
	@python3 scripts/ci/lane_telemetry.py report $(if $(strip $(TELEMETRY_JSON)),--json "$(TELEMETRY_JSON)") $(if $(strip $(TELEMETRY_BY_HEAD)),--by-head)

lane.telemetry.check: guard.prod.forbid
	@python3 scripts/ci/lane_telemetry.py check

verify.lane.telemetry.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ci/lane_telemetry.py scripts/ci/test_lane_telemetry.py
	@python3 scripts/ci/test_lane_telemetry.py

# Sharded composition of the exact-head ci.local.quick evidence.
#
# The monolithic run above signs one receipt only after the whole declared target
# list passes, so an interrupted or partially failed candidate proves nothing and
# a long suite cannot be split. These two entrypoints prove the identical receipt
# from bounded shard parts: each part is bound to the same head+tree, the union of
# the parts must equal the ci.local.quick.run prerequisite list exactly, and the
# scanner coverage proofs are revalidated before the standard receipt is signed.
# Shards run serially and never cross heads or trees; no assertion, ACL, field
# permission, negative case or required target is relaxed.
ci.local.quick.shard: guard.prod.forbid
	@test -n "$(QUICK_SHARDS)" -a -n "$(QUICK_SHARD)" || { echo "[DENY] ci.local.quick.shard requires QUICK_SHARDS=<n> QUICK_SHARD=<i>"; exit 2; }
	@python3 scripts/ops/local_quick_evidence.py shard --shards "$(QUICK_SHARDS)" --shard "$(QUICK_SHARD)"

ci.local.quick.compose: guard.prod.forbid
	@test -n "$(QUICK_SHARDS)" || { echo "[DENY] ci.local.quick.compose requires QUICK_SHARDS=<n>"; exit 2; }
	@python3 scripts/ops/local_quick_evidence.py compose --shards "$(QUICK_SHARDS)" $(if $(strip $(EXPECTED_HEAD)),--expected-head "$(EXPECTED_HEAD)")

.NOTPARALLEL: ci.local.quick.run ci.local.quick.shard ci.local.quick.compose ci.generated_evidence.preflight

# ---------------------------------------------------------------------------
# Contract & architecture guard suite - SINGLE SOURCE
#
# This target is the one declaration of the contract/architecture guard set.
# It is consumed as a prerequisite by BOTH the remote required backend gate
# (ci.professional.backend.shard-verify, invoked by professional_quality_gate.yml)
# and the local exact-head lane (ci.local.quick.run). A guard can therefore no
# longer be enforced on only one side. The 2026-10-11 systemic audit found 73
# guards that ran only locally: "remote green" could not prove contract integrity,
# and a remote pass could not be reused as a local pass. Adding a guard here wires
# it to both lanes; there is no second list to keep in sync.
#
# Only deterministic static guards belong here. Anything needing a live database,
# a browser, the pnpm toolchain or developer-local state belongs to a runtime or
# frontend lane and must not be added here.
# Concrete case: verify.menu_config_tree_editor.behavior bundles
# frontend/apps/web sources through esbuild, so it needs both the pinned pnpm
# toolchain and installed frontend dependencies. It is enforced by the frontend
# lanes (verify.frontend.pr.unit / verify.frontend.release.unit) and by the local
# exact-head lane, and deliberately NOT by this static suite: the remote backend
# gate installs no frontend dependencies, so a wire here can only fail with
# "esbuild not found" instead of a real gate result.
# ---------------------------------------------------------------------------
# Single-application lock on the list preference contract (R5): the contract /
# page-assembly layer never reads the preference store, the one server-side
# application helper lives only in the preference handler, and the frontend has
# exactly one application site. It is a static structural guard and is not part
# of the architecture suite above; the runtime behaviour is owned by
# verify.local.dev.user_view_preference.runtime.orm.
.PHONY: verify.contract.list_preference.single_application
verify.contract.list_preference.single_application: guard.prod.forbid
	@python3 scripts/verify/list_preference_single_application_guard.py --output artifacts/backend/list_preference_single_application_guard.json

.PHONY: verify.contract.architecture.suite
verify.contract.architecture.suite: verify.construction.policy_maps.unit verify.native_advisory.unit verify.native_action.view_set.unit verify.native_action.search_view.unit verify.native_action.contract.unit verify.native_occurrence.contract.unit verify.native_widget.provenance.unit verify.node_component_capabilities.unit verify.node_component_validation.unit verify.onchange.feedback_evaluation.unit verify.record_error_proof.unit \
	verify.workspace.branch.sync-github.unit \
	guard.prod.forbid \
	verify.backend.authority_closure.unit \
	verify.system.permission_role.assignment.unit \
	verify.system.permission_role.runtime_probe.unit \
	verify.system.permission.concurrency.unit \
	verify.user_permission_view_contract_boundary.unit \
	verify.path_namespace.acceptance.unit \
	verify.formal_product_field_purity \
	verify.tenant_extension_storage \
	verify.backend.contract_lifecycle.authority \
	verify.g1.acceptance.baseline \
	verify.acceptance.evolution.binding \
	verify.validation.delivery.unit \
	verify.login_envelope.consumption.guard \
	verify.contract_form_split_evidence \
	verify.guard.registry \
	verify.test.coverage.registry \
	verify.frontend.role_surface_exposure_declaration.guard \
	verify.frontend.playwright_vendor_coupling.guard \
	verify.ci.workflow.contract \
	verify.layout.vocabulary.lint \
	verify.contract.collection_capability_projection.unit \
	verify.contract.entry_equivalence.guard \
	verify.contract.unbound_structural_form_contract.repair.unit \
	verify.verification.lane_coverage \
	verify.frontend.list_surface_evidence_binding.unit \
	verify.product.menu.monotonic.unit \
	verify.product.menu.native_inventory.unit \
	verify.local.clean.frontend_output.unit \
	verify.payment_slice.data_authority.unit \
	verify.data_space.policy.unit \
	verify.database.strategy.guard \
	verify.platform.database.governance.guard \
	verify.data_space.provisioning.guard \
	verify.local.dev.layout_authority.unit \
	verify.sc_price.company_ownership_boundary \
	verify.sc_data_scope.rule_coverage \
	verify.agent.dispatch.unit \
	verify.backend.model_declaration.guard \
	verify.native_selection.reflection.guard \
	verify.fact_source.coverage
	@python3 scripts/verify/static_suite_frontend_toolchain_guard.py
	@PYTHONPATH=scripts/verify python3 scripts/verify/test_static_suite_frontend_toolchain_guard.py
	@python3 scripts/verify/contract_form_runtime_state_protocol_guard.py
	@python3 scripts/verify/contract_form_side_effect_regression_guard.py
	@python3 scripts/verify/contract_form_behavior_regression_runbook_guard.py
	@python3 scripts/verify/contract_form_onchange_normalization_guard.py
	@python3 scripts/verify/contract_form_action_plan_builder_guard.py
	@python3 scripts/verify/contract_form_save_payload_builder_guard.py
	@python3 scripts/verify/contract_governance_responsibility_map_guard.py
	@python3 scripts/verify/contract_governance_registry_split_guard.py
	@python3 scripts/verify/contract_governance_user_surface_split_guard.py
	@python3 scripts/verify/contract_governance_capabilities_split_guard.py
	@python3 scripts/verify/contract_governance_scenes_split_guard.py
	@python3 scripts/verify/contract_governance_list_surface_split_guard.py
	@python3 scripts/verify/contract_governance_native_bridge_split_guard.py
	@python3 scripts/verify/contract_governance_labels_split_guard.py
	@python3 scripts/verify/contract_governance_access_policy_split_guard.py
	@python3 scripts/verify/contract_governance_canonicalization_split_guard.py
	@python3 scripts/verify/contract_governance_surface_mapping_split_guard.py
	@python3 scripts/verify/contract_governance_create_profile_split_guard.py
	@python3 scripts/verify/contract_governance_field_semantics_split_guard.py
	@python3 scripts/verify/list_field_semantic_integrity_guard.py
	@python3 scripts/verify/contract_governance_form_layout_split_guard.py
	@python3 scripts/verify/contract_governance_form_actions_split_guard.py
	@python3 scripts/verify/contract_governance_form_render_split_guard.py
	@python3 scripts/verify/contract_governance_form_validation_split_guard.py
	@python3 scripts/verify/contract_governance_form_fields_split_guard.py
	@python3 scripts/verify/contract_governance_project_form_split_guard.py
	@python3 scripts/verify/contract_governance_enterprise_forms_split_guard.py
	@python3 scripts/verify/contract_governance_contract_detection_split_guard.py
	@python3 scripts/verify/contract_governance_domain_overrides_split_guard.py
	@python3 scripts/verify/construction_core_extension_project_layout_split_guard.py
	@python3 scripts/verify/construction_core_extension_contract_helpers_split_guard.py
	@python3 scripts/verify/construction_core_extension_policy_maps_split_guard.py
	@python3 scripts/verify/construction_core_extension_system_init_rows_split_guard.py
	@python3 scripts/verify/construction_core_extension_capability_rows_split_guard.py
	@python3 scripts/verify/construction_core_extension_hook_facts_split_guard.py
	@python3 scripts/verify/construction_core_extension_policy_accessors_split_guard.py
	@python3 scripts/verify/construction_core_extension_contract_normalizers_split_guard.py
	@python3 scripts/verify/construction_core_extension_intent_handlers_split_guard.py
	@python3 scripts/verify/construction_core_extension_service_builders_split_guard.py
	@python3 scripts/verify/construction_core_extension_actor_roles_split_guard.py
	@python3 scripts/verify/construction_core_extension_relation_entry_policy_split_guard.py
	@python3 scripts/verify/file_line_budget_uniform_guard.py
	@python3 addons/smart_core/tests/test_app_menu_config_insert_lock.py
	@python3 -m unittest scripts.verify.test_construction_create_default_hooks
	@python3 scripts/verify/construction_core_extension_responsibility_map_guard.py
	@python3 scripts/verify/ui_contract_v2_responsibility_map_guard.py
	@python3 scripts/verify/v1_1_convergence_status_guard.py
	@python3 scripts/verify/action_view_responsibility_map_guard.py
	@python3 scripts/verify/frontend_page_contract_boundary_guard.py
	@python3 scripts/verify/frontend_page_contract_orchestration_consumption_guard.py
	@python3 scripts/verify/frontend_contract_consumer_intrusion_guard.py
	@python3 scripts/verify/frontend_shared_surface_semantic_boundary_guard.py
	@python3 scripts/verify/product_client_action_boundary_guard.py
	@python3 scripts/verify/test_frontend_release_evidence_bundle.py
	@python3 scripts/ci/node_syntax_check.py
	@echo "[OK] contract & architecture guard suite passed"

ci.local.quick.run: guard.prod.forbid verify.frontend.performance.decision.unit verify.frontend.performance.gate.unit verify.capability.module_tooling.unit verify.construction.diary.list_contract.unit verify.frontend.workspace_scenario_lifecycle.unit verify.frontend.contract_basis.unit ci.generated_evidence.preflight verify.contract.page_v1_zero_residue.guard security.legacy_credential_guard verify.repository.clean_history verify.product.release.version verify.tenant.data_responsibility_boundary verify.tenant.module_set_matrix verify.tenant.payload_boundary verify.tenant.product_legacy_boundary verify.tenant.legacy_xmlid_boundary verify.tenant.product_fresh_install architecture.complexity_baseline_lock verify.contract.structure_lock verify.unified_page_contract.v2 verify.visualization.chart.capability verify.boq.export.capability verify.write.idempotency.capability verify.boq.dangerous.import.capability verify.boq.line.patch.capability verify.overview.rich.text.patch.capability verify.pr.push.unit verify.frontend.dev.incremental.unit verify.frontend.scene_primitive_adapter.unit verify.frontend.chart_engine.guard verify.frontend.chart_dataset.unit verify.frontend.boq_line_patch.unit verify.frontend.overview_rich_text.unit verify.menu_config_tree_editor.behavior verify.contract_form_runtime_state.behavior verify.action_view_runtime_smoke.behavior verify.frontend.lint.src verify.ui_contract.delivery_surface.unit verify.contract.architecture.suite verify.native_occurrence.contract.orm verify.contract.list_preference.single_application verify.contract.gate_case_normalisation.unit verify.product.menu.metadata_batch.unit verify.local.dev.runtime.performance.unit verify.system.performance.baseline.unit verify.frontend.scoped_preference.runtime.unit verify.frontend.static.image.decoupling verify.smart_core.ui_base_asset_refresh.unit verify.quick.input_scope.unit verify.quick.evidence.unit verify.test.determinism verify.test.isolation verify.test.baseline verify.tender_award_fact.orm verify.p0_contract_producer.p0c.orm
	@git diff --check
	@echo "[OK] local quick gate passed"

test.frontend: guard.prod.forbid verify.menu_config_tree_editor.behavior
	@scripts/dev/pnpm_exec.sh -C frontend/apps/web lint:src
	@scripts/dev/pnpm_exec.sh -C frontend/apps/web typecheck:strict
	@scripts/dev/pnpm_exec.sh -C frontend/apps/web build

verify.python_name_binding: guard.prod.forbid
	@python3 -m py_compile scripts/verify/python_name_binding_guard.py scripts/verify/test_python_name_binding_guard.py
	@python3 scripts/verify/test_python_name_binding_guard.py
	@python3 scripts/verify/python_name_binding_guard.py

test.unit: guard.prod.forbid verify.python_name_binding
	@python3 scripts/ci/python_syntax_check.py addons/smart_core addons/smart_construction_core scripts/ci scripts/audit scripts/common scripts/e2e
	@python3 scripts/ci/test_node_syntax_check.py
	@python3 scripts/test_render_odoo_conf.py

test.odoo.integration: guard.prod.forbid
	@$(MAKE) --no-print-directory ci.smoke

test.contract: guard.prod.forbid
	@python3 scripts/ci/node_syntax_check.py

test.e2e.preflight: guard.prod.forbid
	@python3 scripts/e2e/e2e_boq_import_fixed_data_preflight.py >/dev/null
	@python3 scripts/e2e/e2e_boq_to_wbs_task_preflight.py >/dev/null
	@python3 scripts/e2e/e2e_settlement_approval_preflight.py >/dev/null
	@echo "[OK] v1.1 E2E preflight passed"

test.e2e.fixed_data.odoo: guard.prod.forbid
	@$(RUN_ENV) DB_CI=sc_test_e2e_fixed TEST_TAGS=e2e_fixed_journey CI_LOG=test-e2e-fixed.log CI_ARTIFACT_PURGE=0 bash scripts/ci/run_ci.sh

test.e2e: guard.prod.forbid
	@$(MAKE) --no-print-directory verify.system_user_experience.full_browser

test.all: guard.prod.forbid test.unit test.odoo.integration test.contract test.e2e
	@echo "[OK] v1.1 full test stack passed"

test.inventory:
	@python3 scripts/ci/generate_test_inventory.py

test.inventory.summary:
	@python3 scripts/ci/summarize_test_inventory.py

test.e2e.matrix:
	@python3 scripts/ci/generate_e2e_journey_matrix.py

architecture.module_dependency_map:
	@python3 scripts/ci/generate_module_dependency_map.py

architecture.complexity_report:
	@python3 scripts/ci/generate_complexity_budget_report.py

architecture.complexity_baseline_lock:
	@python3 scripts/ci/enforce_complexity_baseline_lock.py

verify.contract.structure_lock: guard.prod.forbid
	@python3 scripts/ci/enforce_contract_structure_lock.py

architecture.split_plan_queue:
	@python3 scripts/ci/generate_split_plan_queue.py

github.remote_execution_plan:
	@python3 scripts/ci/generate_github_remote_execution_plan.py

.PHONY: security.parallel_scan.unit security.online_capture.unit security.personal_data.unit verify.repository.clean_history.unit

# The three governed scans now share one batch-read and parallel-map mechanism.
# Its unit entry is a prerequisite of every scan unit entry so a change to the
# shared mechanism cannot pass by being exercised through only one scan kind.
security.parallel_scan.unit: guard.prod.forbid
	@python3 -m py_compile scripts/ci/parallel_scan.py scripts/ci/test_parallel_scan.py
	@python3 scripts/ci/test_parallel_scan.py

security.online_capture.unit: security.parallel_scan.unit
	@python3 scripts/ci/test_trusted_scan_scope.py
	@python3 scripts/ci/test_secret_scan.py

security.secrets.scan: security.online_capture.unit
	@python3 scripts/ci/secret_scan.py --scope all --auto-trusted-base

security.secret_scan: security.secrets.scan

security.personal_data.unit: security.parallel_scan.unit
	@python3 -m py_compile scripts/ci/personal_data_scan.py scripts/ci/test_personal_data_scan.py
	@python3 scripts/ci/test_personal_data_scan.py

security.personal_data_scan: security.personal_data.unit
	@python3 scripts/ci/personal_data_scan.py --scope all --auto-trusted-base

security.legacy_credential_guard:
	@python3 scripts/ci/secret_scan.py --legacy-only

.PHONY: verify.branch.governance.consistency verify.baseline.iteration.execution.policy verify.github_actions.security
verify.branch.governance.consistency:
	@python3 -m py_compile scripts/verify/branch_governance_consistency_guard.py scripts/verify/test_branch_governance_consistency_guard.py scripts/ops/local_quick_evidence.py scripts/verify/test_local_quick_evidence.py
	@python3 scripts/verify/test_local_quick_evidence.py
	@python3 scripts/verify/test_branch_governance_consistency_guard.py
	@python3 scripts/verify/branch_governance_consistency_guard.py

verify.baseline.iteration.execution.policy:
	@python3 -m py_compile scripts/verify/baseline_iteration_execution_policy_guard.py scripts/verify/test_baseline_iteration_execution_policy_guard.py
	@python3 scripts/verify/test_baseline_iteration_execution_policy_guard.py
	@python3 scripts/verify/baseline_iteration_execution_policy_guard.py

verify.github_actions.security:
	@python3 -m py_compile scripts/verify/github_actions_security_guard.py scripts/verify/test_github_actions_security_guard.py
	@python3 scripts/verify/test_github_actions_security_guard.py
	@python3 scripts/verify/github_actions_security_guard.py

verify.repository.clean_history: verify.repository.clean_history.unit guard.prod.forbid security.trusted_scan.group verify.tenant.product_payload_boundary verify.branch.governance.consistency verify.baseline.iteration.execution.policy verify.github_actions.security verify.gitee.webhook.ci
	@echo "[verify.repository.clean_history] PASS history+secrets+personal via security.trusted_scan.group"

# The three trusted scans are independent read-only passes over the same
# repository: each resolves its own trusted scope, writes only its own per-kind
# coverage proof, and asserts its own result. Declaring them as a serial
# prerequisite chain made every lane pay their sum, and a full rescan is exactly
# what a change to the scan authority costs. The group runs the same governed
# targets as separate make processes, so every member keeps its own entry point,
# unit prerequisite and fail-closed exit, coverage is identical, and only the
# wall clock moves. Make-level -j cannot do this here: this makefile declares
# .NOTPARALLEL for the local lane, so an in-make -j is accepted and ignored
# (measured 7m14s, the serial signature). SC_TRUSTED_SCAN_JOBS=1 restores the
# serial order.
security.trusted_scan.group: guard.prod.forbid security.trusted_scan_group.unit
	@python3 scripts/ci/trusted_scan_group.py $(if $(strip $(SC_TRUSTED_SCAN_JOBS)),--jobs "$(SC_TRUSTED_SCAN_JOBS)",)

security.trusted_scan_group.unit: guard.prod.forbid security.parallel_scan.unit
	@python3 -m py_compile scripts/ci/trusted_scan_group.py scripts/ci/test_trusted_scan_group.py
	@python3 scripts/ci/test_trusted_scan_group.py

# The history pass keeps its own leaf target: the parallel group needs a make
# entry point that owns the command, and a serial lane can still call it alone.
repository.clean_history.scan: guard.prod.forbid
	@python3 scripts/verify/repository_clean_history_guard.py --auto-trusted-base

.PHONY: repository.clean_history.candidate
repository.clean_history.candidate: guard.prod.forbid
	@python3 scripts/verify/repository_clean_history_guard.py --candidate-head "$$(git rev-parse HEAD)"

verify.repository.clean_history.unit: security.parallel_scan.unit
	@python3 -m py_compile scripts/verify/repository_clean_history_guard.py scripts/verify/test_repository_clean_history_guard.py
	@python3 scripts/verify/test_repository_clean_history_guard.py

.PHONY: verify.repository.local_hygiene verify.repository.release_hygiene verify.repository.public_old_sha
.PHONY: verify.clean_product_tree
verify.clean_product_tree:
	@test -n "$(CLEAN_PRODUCT_SCAN_REPORT)" || (echo "CLEAN_PRODUCT_SCAN_REPORT is required"; exit 2)
	@python3 scripts/verify/test_clean_product_tree_guard.py
	@python3 scripts/verify/clean_product_tree_guard.py --report "$(CLEAN_PRODUCT_SCAN_REPORT)"

verify.repository.local_hygiene:
	@python3 scripts/verify/repository_clean_history_guard.py --local-hygiene

# Deliberately excluded from ci.local.quick: harmless dangling objects are a
# release-workspace concern, not a normal development failure.
verify.repository.release_hygiene: guard.prod.forbid verify.repository.clean_history.unit
	@python3 scripts/verify/repository_clean_history_guard.py --local-hygiene --auto-trusted-base

verify.repository.public_old_sha:
	@test -n "$(OLD_PUBLIC_COMMIT_URL)" || (echo "OLD_PUBLIC_COMMIT_URL is required"; exit 2)
	@python3 scripts/verify/test_public_old_commit_probe.py
	@python3 scripts/verify/public_old_commit_probe.py --url "$(OLD_PUBLIC_COMMIT_URL)"

.PHONY: verify.role_surface.landing.contract.unit
verify.role_surface.landing.contract.unit: guard.prod.forbid
	@python3 -m py_compile addons/smart_construction_core/services/locked_menu_policy_contract.py addons/smart_construction_core/services/role_surface_contract.py scripts/release/test_locked_menu_policy_contract.py
	@python3 scripts/verify/baseline_policy_integrity_guard.py
	@python3 scripts/release/test_locked_menu_policy_contract.py
	@echo "[verify.role_surface.landing.contract.unit] PASS"

.PHONY: verify.identity_resolver.landing.unit
verify.identity_resolver.landing.unit: guard.prod.forbid
	@python3 -m py_compile addons/smart_core/identity/identity_resolver.py addons/smart_core/tests/test_identity_resolver_entry_target.py
	@python3 addons/smart_core/tests/test_identity_resolver_entry_target.py TestIdentityResolverEntryTarget.test_landing_always_ends_at_the_platform_safe_surface TestIdentityResolverEntryTarget.test_declared_landing_order_is_respected_before_the_safe_fallback
	@echo "[verify.identity_resolver.landing.unit] PASS"

.PHONY: verify.construction.create_defaults.unit
verify.construction.create_defaults.unit: guard.prod.forbid
	@python3 -m unittest scripts.verify.test_construction_create_default_hooks
	@python3 addons/smart_core/tests/test_api_data_sudo_scope_order_boundaries.py
	@python3 scripts/verify/construction_core_extension_actor_roles_split_guard.py
	@python3 scripts/verify/construction_core_extension_relation_entry_policy_split_guard.py
	@python3 scripts/verify/construction_core_extension_policy_accessors_split_guard.py
	@python3 scripts/verify/construction_core_extension_policy_maps_split_guard.py

.PHONY: verify.smart_core.api_data_list_boundaries.unit
verify.smart_core.api_data_list_boundaries.unit: guard.prod.forbid
	@python3 -m py_compile addons/smart_core/handlers/api_data.py addons/smart_core/tests/test_api_data_list_param_boundaries.py
	@python3 addons/smart_core/tests/test_api_data_list_param_boundaries.py
	@echo "[verify.smart_core.api_data_list_boundaries.unit] PASS"

.PHONY: verify.test.dependency_baseline.unit
verify.test.dependency_baseline.unit: guard.prod.forbid
	@python3 -m unittest scripts.test.test_dependency_baseline

.PHONY: verify.smart_construction_bundle.extension_module_baseline
verify.smart_construction_bundle.extension_module_baseline: guard.prod.forbid verify.smart_construction_bundle.system_product_baseline.orm
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_bundle \
	  $(MAKE) --no-print-directory local.test.test MODULE=smart_construction_bundle TEST_TAGS=/smart_construction_bundle

.PHONY: verify.smart_construction_portal.extension_module_baseline
verify.smart_construction_portal.extension_module_baseline: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_construction_portal \
	  $(MAKE) --no-print-directory local.test.test MODULE=smart_construction_portal TEST_TAGS=/smart_construction_portal

.PHONY: verify.smart_license_core.extension_module_baseline
verify.smart_license_core.extension_module_baseline: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_license_core \
	  $(MAKE) --no-print-directory local.test.test MODULE=smart_license_core TEST_TAGS=/smart_license_core

.PHONY: verify.smart_owner_core.extension_module_baseline
verify.smart_owner_core.extension_module_baseline: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_owner_core \
	  $(MAKE) --no-print-directory local.test.test MODULE=smart_owner_core TEST_TAGS=/smart_owner_core

.PHONY: verify.smart_owner_bundle.extension_module_baseline
verify.smart_owner_bundle.extension_module_baseline: guard.prod.forbid
	@LOCAL_TEST_TEMPLATE_MODULE=smart_owner_bundle \
	  $(MAKE) --no-print-directory local.test.test MODULE=smart_owner_bundle TEST_TAGS=/smart_owner_bundle

.PHONY: verify.smart_core.api_data_import.unit
verify.smart_core.api_data_import.unit: guard.prod.forbid
	@python3 addons/smart_core/tests/test_api_data_import_mapping.py
ci.professional.backend.shard-verify: verify.smart_core.api_data_import.unit verify.smart_core.chatter_post.unit verify.smart_core.file_upload.unit

.PHONY: verify.smart_core.chatter_post.unit
verify.smart_core.chatter_post.unit: guard.prod.forbid
	@python3 -m py_compile \
		addons/smart_core/handlers/chatter_post.py \
		addons/smart_core/tests/test_chatter_post_boundaries.py
	@python3 addons/smart_core/tests/test_chatter_post_boundaries.py

.PHONY: verify.smart_core.chatter_events_poll.unit
verify.smart_core.chatter_events_poll.unit: guard.prod.forbid
	@python3 -m py_compile \
		addons/smart_core/handlers/chatter_events_poll.py \
		addons/smart_core/tests/test_chatter_events_poll_boundaries.py
	@python3 addons/smart_core/tests/test_chatter_events_poll_boundaries.py

.PHONY: verify.smart_core.file_download.orm
verify.smart_core.file_download.orm: guard.prod.forbid
	@$(MAKE) local.test.test MODULE=smart_core TEST_TAGS=/smart_core:TestFileDownloadAuthorization

.PHONY: verify.smart_core.file_download.unit
verify.smart_core.file_download.unit: guard.prod.forbid
	@python3 -m py_compile addons/smart_core/handlers/file_download.py addons/smart_core/tests/test_file_download_locator_policy.py
	@python3 addons/smart_core/tests/test_file_download_locator_policy.py

.PHONY: verify.smart_core.file_upload.unit
verify.smart_core.file_upload.unit: guard.prod.forbid
	@python3 -m py_compile \
		addons/smart_core/core/file_transfer_policy.py \
		addons/smart_core/handlers/file_upload.py \
		addons/smart_core/tests/test_file_upload_boundaries.py
	@python3 addons/smart_core/tests/test_file_upload_boundaries.py

.PHONY: verify.smart_core.chatter_timeline.unit
verify.smart_core.chatter_timeline.unit: guard.prod.forbid
	@python3 -m py_compile \
		addons/smart_core/handlers/chatter_timeline.py \
		addons/smart_core/tests/test_chatter_timeline_boundaries.py
	@python3 addons/smart_core/tests/test_chatter_timeline_boundaries.py

.PHONY: verify.contract.content_extensions.orm
verify.contract.content_extensions.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS='/smart_construction_core:TestCoreExtensionV2Finalize,/smart_construction_core:SubmissionReadinessNoticeP1Tests,/smart_construction_core:TestWorkflowContractBackend'

.PHONY: verify.contract.embedded_projection.orm
verify.contract.embedded_projection.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_core TEST_TAGS=/smart_core:TestRelationEntryOverrideFailClosed,/smart_core:TestRuntimeViewContractFailClosed

.PHONY: verify.contract.native_context.orm
verify.contract.native_context.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS='/smart_construction_core:TestNativeContextConfigurationRegression'

# Local responsibility edits verify their owning guards without the architecture aggregate.
.PHONY: verify.construction.extension.boundaries
verify.construction.extension.boundaries: guard.prod.forbid
	@python3 scripts/verify/construction_core_extension_capability_rows_split_guard.py
	@python3 scripts/verify/construction_core_extension_contract_normalizers_split_guard.py
	@python3 scripts/verify/construction_core_extension_responsibility_map_guard.py

# Independent mechanism influence decision, consumed by existing plan/CI entries.
.PHONY: verify.contract.mechanism_impact.unit
verify.contract.mechanism_impact.unit: guard.prod.forbid
	@PYTHONPATH=. python3 scripts/ci/test_contract_mechanism_impact.py

verify.ci.orm_selection.unit: verify.contract.mechanism_impact.unit

.PHONY: verify.configuration.fact_validity.orm
verify.configuration.fact_validity.orm: guard.prod.forbid
	@python3 scripts/ci/contract_mechanism_impact.py --configuration-test

# Sole product-iteration proof: installation plus direct fact/contract reconciliation.
.PHONY: verify.product.fact_closure.orm verify.configuration.database_facts
verify.product.fact_closure.orm: guard.prod.forbid
	@$(MAKE) --no-print-directory local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:TestScenarioDirectInitialization.test_installed_database_facts_match_contract

verify.configuration.database_facts: verify.product.fact_closure.orm

# The selection logic changed; verify its decisions without booting Odoo.
.PHONY: verify.ci.precise_selection.unit
verify.ci.precise_selection.unit: guard.prod.forbid
	@PYTHONPATH=scripts/ci python3 -m unittest scripts/ci/test_backend_iteration_lanes.py scripts/ci/test_backend_suite_plan.py scripts/ci/test_ci_risk_classifier.py scripts/ci/test_contract_mechanism_impact.py scripts/ci/test_ci_risk_workflow_contract.py

BACKEND_PLAN_BASE ?= $(shell git merge-base origin/main HEAD)
BACKEND_PLAN_HEAD ?= $(shell git rev-parse HEAD)
BACKEND_PLAN_SUITE ?= product

.PHONY: verify.ci.backend_plan.exact
verify.ci.backend_plan.exact: guard.prod.forbid
	@plan_dir="$$(mktemp -d)"; trap 'rm -rf "$$plan_dir"' EXIT; \
	python3 scripts/ci/backend_suite_plan.py \
	  --base "$(BACKEND_PLAN_BASE)" \
	  --head "$(BACKEND_PLAN_HEAD)" \
	  --suite "$(BACKEND_PLAN_SUITE)" \
	  --output "$$plan_dir/backend-plan.json" \
	  --focused \
	  --discover-receipts

# Explicit generation-baseline rebuild after removing product-specific overlays.
# This is not a prerequisite for unchanged-mechanism configuration iterations.
.PHONY: verify.contract.generation.baseline.unit verify.contract.generation.baseline.installed verify.contract.generation.baseline
verify.contract.generation.baseline.unit: guard.prod.forbid verify.contract.schema.declaration.sync verify.contract.generation.baseline.supplement
	@python3 addons/smart_core/tests/test_ui_contract_v2_boundaries.py TestUiContractV2Boundaries.test_resolved_native_form_layout_emits_workspace_presentation_mode_without_overlay TestUiContractV2Boundaries.test_form_structure_projection_uses_current_user_field_authority TestUiContractV2Boundaries.test_form_structure_projection_accepts_authorized_field_descriptor TestUiContractV2Boundaries.test_form_structure_projection_does_not_use_registry_metadata_for_unknown_fields TestUiContractV2Boundaries.test_business_operation_projection_uses_source_form_fields_for_generic_object TestUiContractV2Boundaries.test_resolved_native_form_layout_requires_workspace_contract_without_overlay
	@python3 addons/smart_core/tests/test_relation_entry_contract.py TestRelationEntryContract.test_relation_contract_uses_native_field_target_and_access_metadata TestRelationEntryContract.test_relation_contract_rejects_descriptor_model_mismatch TestRelationEntryContract.test_relation_contract_rejects_unreadable_native_field TestRelationEntryContract.test_self_relation_search_dialog_uses_model_display_metadata
	@python3 addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py TestUnifiedPageContractV2MobileCompact.test_form_structure_projects_only_fields_owned_by_final_layout TestUnifiedPageContractV2MobileCompact.test_native_authority_projects_explicit_occurrence_label
	@python3 addons/smart_core/tests/test_load_contract_response_cache.py TestLoadContractResponseCache.test_projection_source_token_changes_with_runtime_source_fingerprint

verify.contract.generation.baseline: verify.contract.generation.baseline.unit verify.contract.generation.baseline.installed

verify.contract.generation.baseline.installed: guard.prod.forbid
	@$(MAKE) --no-print-directory verify.product.fact_closure.orm

.PHONY: verify.contract.generation.baseline.supplement
verify.contract.generation.baseline.supplement: guard.prod.forbid
	@python3 addons/smart_core/tests/test_system_init_payload_builder_semantics.py TestRetiredCategoryNavigationIdentity
	@python3 addons/smart_core/tests/test_load_contract_response_cache.py TestAssembledCacheIdentityInvalidation.test_business_policy_definition_change_reaches_the_source_token TestAssembledCacheIdentityInvalidation.test_unchanged_authorities_produce_a_stable_source_token

