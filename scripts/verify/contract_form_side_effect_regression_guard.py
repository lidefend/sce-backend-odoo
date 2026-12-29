#!/usr/bin/env python3
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs/engineering_convergence/contract_form_side_effect_map.md"
PAGE = ROOT / "frontend/apps/web/src/pages/ContractFormPage.vue"
ACTION_RUNTIME = ROOT / "frontend/apps/web/src/pages/contractForm/useFormActionRuntime.ts"
SAVE_RUNTIME = ROOT / "frontend/apps/web/src/pages/contractForm/useRecordFormActions.ts"
FORM_STATE_RUNTIME = ROOT / "frontend/apps/web/src/pages/contractForm/useRecordFormState.ts"
CI = ROOT / "make/ci.mk"

REQUIRED_GUARDS = [
    "contract_form_runtime_state_protocol_guard.py",
    "contract_form_runtime_state_behavior_guard.sh",
    "contract_form_onchange_normalization_guard.py",
    "contract_form_action_plan_builder_guard.py",
    "contract_form_save_payload_builder_guard.py",
    "frontend_page_contract_boundary_guard.py",
    "frontend_page_contract_orchestration_consumption_guard.py",
]

REQUIRED_SCENARIOS = [
    "Edit existing record",
    "Create record",
    "Save validation failure",
    "Save API failure",
    "Normal action",
    "Tier or prompt action",
    "Config save",
    "Inline field policy",
    "Contract mode action",
    "Onchange field patch",
    "Relation onchange",
    "Native structures",
    "Duplicate click",
    "Network or action error",
]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""


def _block_body(source: str, start: int) -> str:
    depth = 1
    for braces in re.finditer(r"[{}]", source[start:]):
        depth += 1 if braces.group() == "{" else -1
        if depth == 0:
            return source[start:start + braces.start()]
    return ""


def _function_body(source: str, name: str) -> str:
    match = re.search(rf"\bfunction\s+{re.escape(name)}\([^)]*\)[^{{]*\{{", source)
    return _block_body(source, match.end()) if match else ""


def _compact(source: str) -> str:
    return re.sub(r"\s+", "", source)


def main() -> int:
    errors: list[str] = []
    doc = _read(DOC)
    page = _read(PAGE)
    action_runtime = _read(ACTION_RUNTIME)
    save_runtime = _read(SAVE_RUNTIME)
    form_state_runtime = _read(FORM_STATE_RUNTIME)
    ci = _read(CI)

    if not doc:
        errors.append(f"missing side-effect map: {DOC.relative_to(ROOT)}")
    if not page:
        errors.append(f"missing ContractFormPage: {PAGE.relative_to(ROOT)}")
    if not action_runtime:
        errors.append(f"missing action runtime: {ACTION_RUNTIME.relative_to(ROOT)}")

    required_doc_tokens = [
        "## Behavior Regression Matrix",
        "does not authorize moving transaction owners out of the page/runtime",
        "Manual form regression means exercising the path in a browser or containerized",
        "`saveRecord`",
        "`runAction`",
        "`runOnchangeRoundtrip`",
    ]
    for token in required_doc_tokens:
        if token not in doc:
            errors.append(f"side-effect map missing token: {token}")

    for scenario in REQUIRED_SCENARIOS:
        row_marker = f"| {scenario} |"
        if row_marker not in doc:
            errors.append(f"behavior regression matrix missing scenario: {scenario}")

    for guard in REQUIRED_GUARDS:
        if guard not in doc:
            errors.append(f"behavior regression matrix must cite guard: {guard}")
        if guard not in ci:
            errors.append(f"ci.local.quick must run or retain guard: {guard}")

    if "contract_form_side_effect_regression_guard.py" not in ci:
        errors.append("ci.local.quick must run contract_form_side_effect_regression_guard.py")

    save_body = _function_body(save_runtime, "saveRecord")
    if not save_body:
        errors.append("useRecordFormActions.ts must keep saveRecord transaction owner")
    else:
        flat_save_body = _compact(save_body)
        validate_draft = _compact(_function_body(save_body, "validateDraft"))
        validation_start = flat_save_body.find("letvalidation=awaitvalidateDraft(true);")
        busy_start = flat_save_body.find("beginFormRuntimeBusy({busyKind,busyActionIdentity},'saveRecord','save','form.save');")
        finally_match = re.search(r"}finally\{", flat_save_body)
        finally_body = _block_body(flat_save_body, finally_match.end()) if finally_match else ""
        owner_match = re.search(r"if\(busyOwnerOperationId===operation.id\)\{", finally_body)
        release_body = _block_body(finally_body, owner_match.end()) if owner_match else ""
        if not all(token in validate_draft for token in (
            "awaitrunAdoptedFormValidation()",
            "adoptedValidation.superseded||!adoptedValidation.ok||!ownsSave()",
            "returnvalidateBeforeSaveRecord({",
        )):
            errors.append("saveRecord precheck must validate the adopted draft through validateBeforeSaveRecord")
        if validation_start < 0 or busy_start < 0 or validation_start >= busy_start:
            errors.append("saveRecord must validate the current draft before acquiring save busy")
        if not re.search(
            r"awaituploadPendingNativeAttachments\(Number\(created.id\),\(\)=>saveOperationOwnsSurface\(operation\),?\)",
            flat_save_body,
        ):
            errors.append("saveRecord must upload against the created record and its owning save")
        for token in [
            "if (!validation.ok || !validation.editableMap) {",
            "return false;",
            "await writeContractFormRecord({",
            "await createContractFormRecord({",
            "await navigateCreatedRecord({",
            "validationErrors.value = [message];",
            "submissionFeedback.value = { kind: 'error'",
        ]:
            if token not in save_body:
                errors.append(f"saveRecord missing side-effect boundary token: {token}")
        if not all(token in release_body for token in (
            "endFormRuntimeBusy({busyKind,busyActionIdentity},'saveRecord','form.save');",
            "busyOwnerOperationId=0;",
        )):
            errors.append("saveRecord must clear save busy inside the owning operation's finally block")
        if "busyKind.value=" in flat_save_body:
            errors.append("saveRecord must route save busy changes through runtimeStateApplier")

    onchange_dispatch = _compact(_function_body(form_state_runtime, "runOnchangeRoundtrip"))
    for token in (
        "constticket=onchangeRequests.begin('onchange');",
        "constdraft=buildOnchangeDraftSnapshot(onchangeDraftFields(),comparableDraftValue);",
        "applyOnchangeRoundtrip(ticket,draft,values,{changed,initializing})",
        "if(activeOnchange?.ticket===ticket)activeOnchange=undefined;",
    ):
        if token not in onchange_dispatch:
            errors.append(f"runOnchangeRoundtrip missing dispatch boundary: {token}")

    ownership = re.search(
        r"^\s*const ownsOnchangeDraft\b.*?=>\s*\((.*?)^\s*\);",
        form_state_runtime, re.MULTILINE | re.DOTALL,
    )
    owner_predicate = _compact(ownership.group(1)) if ownership else ""
    if (
        "canDispatchOnchange()&&onchangeRequests.isCurrent(ticket)"
        "&&matchesOnchangeDraft(draft,onchangeDraftFields(),comparableDraftValue)"
    ) not in owner_predicate:
        errors.append("ownsOnchangeDraft must require dispatch, current request and matching draft ownership")

    onchange_apply = _compact(_function_body(form_state_runtime, "applyOnchangeRoundtrip"))
    for token in (
        "constresponse=await(context.requestOnchange||triggerOnchange)({",
        "if(!ownsOnchangeDraft(ticket,draft))returnfalse;",
        "changed_fields:roundtrip.initializing?[]:roundtrip.changed,",
        "returncommitOnchangeResponse(normalizeOnchangeResponse(response),roundtrip.changed);",
    ):
        if token not in onchange_apply:
            errors.append(f"applyOnchangeRoundtrip missing behavior boundary: {token}")
    commit_body = _compact(_function_body(form_state_runtime, "commitOnchangeResponse"))
    for token in (
        "context.formData[name]=normalized.value;",
        "context.onchangeWarnings.value=warnings;",
        "context.onchangeLinePatches.value=linePatches;",
        "context.applyOnchangeLinePatches(linePatches);",
    ):
        if token not in commit_body:
            errors.append(f"commitOnchangeResponse missing behavior boundary: {token}")
    failure_owner = re.search(r"catch\(error\)\{if\(ownsOnchangeDraft\(ticket,draft\)\)\{", onchange_apply)
    failure_body = _block_body(onchange_apply, failure_owner.end()) if failure_owner else ""
    if not all(token in failure_body for token in (
        "context.validationErrors.value=[isContractGapError(error)?error.message",
        "sanitizeUiErrorMessage(",
    )):
        errors.append("applyOnchangeRoundtrip must report the error within the current draft's failure handler")
    success_gate = onchange_apply.find("if(!ownsOnchangeDraft(ticket,draft))returnfalse;")
    for commit in ("commitOnchangeResponse(", "context.formData[", "context.onchangeWarnings.value=",
                   "context.onchangeLinePatches.value=", "context.applyOnchangeLinePatches("):
        if 0 <= onchange_apply.find(commit) < success_gate:
            errors.append(f"applyOnchangeRoundtrip must check ownership before {commit}")
    if "busyKind.value" in onchange_dispatch or "busyKind.value" in onchange_apply:
        errors.append("the onchange roundtrip must not own global busyKind")

    # The action-feedback ownership predicate (owner.owns()) is part of the locked
    # duplicate-click boundary: a superseded run must not confirm, save or clobber state.
    action_body = _function_body(action_runtime, "runAction")
    if not action_body:
        errors.append("useFormActionRuntime.ts must keep runAction transaction owner")
    else:
        for token in [
            "if (!action.enabled || params.busyKind.value) return;",
            "if (!ownsOperation() || !await params.confirmActionSafety(action) || !ownsOperation()) return;",
            "const plan = buildFormActionExecutionPlan({",
            "if (plan.kind === 'scene_mutation')",
            "if (actionParams === null || !ownsOperation() || params.busyKind.value) return;",
            "beginFormRuntimeBusy(params, 'runAction', 'action', actionIdentity);",
            "await params.executeSceneMutation({",
            "if (plan.recordId !== null",
            "&& (!await params.ensureSavedBeforeRecordAction() || !ownsOperation())) return;",
            "const actionParams = await params.collectActionParams(action);",
            "const response = await executeRecordButton(buildFormButtonRequest(plan, {",
            "}, action.executionScope, actionParams));",
            "applyFormRuntimeStatusEvent(params, {",
            "releaseBusy();",
        ]:
            if token not in action_body:
                errors.append(f"runAction missing behavior token: {token}")
        if "params.busyKind.value =" in action_body:
            errors.append("runAction must route action busy changes through runtimeStateApplier")

    if errors:
        print("[contract_form_side_effect_regression_guard] FAIL")
        for error in errors:
            print(f"- {error}")
        return 1
    print("[contract_form_side_effect_regression_guard] PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
