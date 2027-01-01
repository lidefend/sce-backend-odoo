#!/usr/bin/env python3
"""Guard the platform-level Unified Page Contract v2 intent."""

from __future__ import annotations

import ast
import importlib.util
import sys
import types
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CORE_DIR = ROOT / "addons/smart_core/core"
HANDLER_PATH = ROOT / "addons/smart_core/handlers/ui_contract_v2.py"
ONCHANGE_HANDLER_PATH = ROOT / "addons/smart_core/handlers/api_onchange.py"
ASSEMBLER_PATH = ROOT / "addons/smart_core/core/unified_page_contract_v2_assembler.py"
CLIENT_PATH = ROOT / "addons/smart_core/core/unified_page_contract_v2_client.py"
MOBILE_CONTRACT_PAGE = ROOT / "frontend/apps/mobile/src/pages/contract/index.vue"
FORBIDDEN_INDUSTRY_PATH = ROOT / "addons/smart_construction_core/handlers/mobile_contract.py"


def _load(path: Path, name: str):
    sys.modules.setdefault("odoo", types.ModuleType("odoo"))
    sys.modules.setdefault("odoo.addons", types.ModuleType("odoo.addons"))
    smart_core_pkg = sys.modules.setdefault("odoo.addons.smart_core", types.ModuleType("odoo.addons.smart_core"))
    smart_core_pkg.__path__ = [str(CORE_DIR.parent)]
    core_pkg = sys.modules.setdefault("odoo.addons.smart_core.core", types.ModuleType("odoo.addons.smart_core.core"))
    core_pkg.__path__ = [str(CORE_DIR)]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load module from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fail(errors: list[str], message: str) -> None:
    errors.append(message)


def _literal_assignments(tree: ast.AST) -> dict[str, str]:
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
            continue
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            out[node.targets[0].id] = node.value.value
    return out


def main() -> int:
    errors: list[str] = []
    if not HANDLER_PATH.exists():
        _fail(errors, "smart_core must expose ui_contract_v2 handler")
    if FORBIDDEN_INDUSTRY_PATH.exists():
        _fail(errors, "mobile contract protocol must not live in smart_construction_core")

    source = HANDLER_PATH.read_text(encoding="utf-8") if HANDLER_PATH.exists() else ""
    onchange_source = ONCHANGE_HANDLER_PATH.read_text(encoding="utf-8") if ONCHANGE_HANDLER_PATH.exists() else ""
    mobile_source = MOBILE_CONTRACT_PAGE.read_text(encoding="utf-8") if MOBILE_CONTRACT_PAGE.exists() else ""
    mobile_failures = MOBILE_CONTRACT_PAGE.with_name("intentFailure.ts").read_text(encoding="utf-8")
    mobile_attachment_timeline = MOBILE_CONTRACT_PAGE.with_name("attachmentTimeline.ts").read_text(encoding="utf-8")
    tree = ast.parse(source or "\n")
    assignments = _literal_assignments(tree)
    if assignments.get("INTENT_TYPE") != "ui.contract.v2":
        _fail(errors, "handler INTENT_TYPE must be ui.contract.v2")
    if "UiContractV2Handler" not in source:
        _fail(errors, "v2 intent must use UiContractV2Handler as source authority")
    if "assemble_unified_page_contract_v2" not in source:
        _fail(errors, "v2 intent must assemble Unified Page Contract v2")
    if "trim_unified_page_contract_v2" not in source:
        _fail(errors, "v2 intent must apply terminal client trimming")
    if "resolve_delivery_profile" not in source:
        _fail(errors, "v2 intent must resolve terminal delivery profile")
    for forbidden in ("mobile_contract", "mobileContract", "deviceContract", "construction.contract.mobile"):
        if forbidden in source:
            _fail(errors, f"handler must not introduce mobile private schema: {forbidden}")
    for token in ("statusContract", "globalStatus", "containerStatus", "widgetStatus", "buttonStatus", "collectGlobalStatus", "collectContainerStatus", "collectWidgetStatus", "collectButtonStatus"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must consume v2 status contract token: {token}")
    for token in ("selectorStatus", "collectSelectorStatus", "resolveSelectorStatus", "matchesSelector", "pattern.endsWith('.*')", "selector.startsWith(pattern.slice(0, -1))"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must consume v2 selectorStatus token: {token}")
    for token in ("isPageReadable", "isPageReadonly", "pageAuth", "pageVisible"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must honor v2 globalStatus token: {token}")
    for token in ("containerVisible", "containerDisabled", "walkContainers(asList(row.children), nextState)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must inherit v2 containerStatus token: {token}")
    for token in ("assemble_unified_page_patch_v2", "unified_page_patch_v2", "include_v2_patch"):
        if token not in onchange_source:
            _fail(errors, f"api.onchange must expose opt-in v2 patch token: {token}")
    for token in ("applyUnifiedPagePatchV2", "dataPatch", "statusPatch", "mergeStatusRows"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must be able to apply v2 patch token: {token}")
    for token in ("layoutPatch", "runtimePatch", "hasLayoutPatch", "hasRuntimePatch", "layoutContract: nextLayout", "runtimeContract: nextRuntime"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must preserve v2 layout/runtime patch token: {token}")
    for token in ("runtimeContract", "contractMeta", "traceLabel", "runtimeLabel", "contractMeta.value.traceId || contractMeta.value.requestId || contractMeta.value.etag || contractMeta.value.snapshotId", "runtimeContract.value.cachePolicy", "retryPolicy.maxRetries"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must expose v2 meta/runtime observability token: {token}")
    for token in ("requestIntentWithRetry", "requestIntentOnce", "currentRuntimeRetryPolicy", "shouldRetryMobileIntentError(err)", "retryDelayMs", "function delay", "retryPolicy.maxRetries ?? retryPolicy.max_retries", "retryPolicy.timeoutMs || retryPolicy.timeout_ms || retryPolicy.requestTimeoutMs || retryPolicy.request_timeout_ms", "setTimeout(resolve, ms)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must execute v2 runtime retry policy token: {token}")
    for token in ("error.retryable === false || isMobileIntentSessionFailure(error) || isPermissionFailure(error)",
                  "new Set([408, 429])", "error.transportFailure === true || transientStatuses.has(status) || status >= 500"):
        if token not in mobile_failures:
            _fail(errors, f"mobile intent failures must limit retries to transient errors: {token}")
    for token in ("contractTraceParams", "contractTraceContext", "...contractTraceParams(nextContract)", "...contractTraceParams(contract.value)", "...contractTraceContext(contract.value)", "out.trace_id = traceId", "out.request_id = requestId", "out.contract_etag = meta.etag", "out.snapshot_id = meta.snapshotId || meta.snapshot_id"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must propagate v2 trace context token: {token}")
    for token in ("readMobileIntentResponse(Number(response.statusCode || 0), response.data, response.header)",
                  "normalizeMobileIntentError as normalizeError", "normalizeError(err, '业务数据读取失败')",
                  "normalizeError(err, '子表加载失败')",
                  "commandFailure.value = normalizeError(err, '动作执行失败', feedback?.rejected ? feedback.message : undefined)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must surface v2 diagnostic errors token: {token}")
    for token in ("error.reason_code || error.reasonCode || body.reason_code || body.reasonCode",
                  "error.trace_id || error.traceId || asDict(body.meta).trace_id || body.trace_id || responseHeader",
                  "[text(error.reason_code || error.code), text(error.trace_id)]"):
        if token not in mobile_failures:
            _fail(errors, f"mobile intent failures must retain reason and trace identifiers: {token}")
    for token in ("tableRowsPatch", "relationSnapshots", "treeDataPatch", "ganttDataPatch", "dictDataPatch", "paginationPatch", "hasDataContractPatch", "dataContract: nextData"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must merge v2 dataPatch token: {token}")
    for token in ("mergeRowsByDataKey", "extractPatchRows", "isReplaceDataPatch", "syncRecordsFromDataPatch(nextData, tableRowsPatch, treeDataPatch)", "patch.updateType === 'full'", "rowOperation === 'replace'", "mergeRowsById(asList(baseRowsByKey[key])"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must preserve v2 row patch merge semantics token: {token}")
    # Runtime row identity and patch precedence are exercised by
    # verify.frontend.mobile_relation_row_patch.unit. Check the page wiring here.
    for token in ("from './relationRowPatch'", "line_patches: lineReceipts", "readRelationRowReceipts(lineReceipts)", "applyRelationRowReceipts(", "sidecar, relationBlocks.value"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must apply v2 relation line_patches token: {token}")
    for token in ("removeRelationRow", "confirmRelationRowRemove", "relation-block__remove", 'v-if="row.canRemove"', "captureRelationDraft(block, 'remove', row)", "!await confirmRelationRowRemove(block) || !ownsDraft()", "replaceRelationDraftRows(block.dataKey, relationRowsAt", "rememberRelationRemoval(block.dataKey, row.raw)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must provide bounded v2 relation row removal token: {token}")
    for token in ("RelationEditorState", "relationEditor", "relationEditorFields", "relation-block__add", "relation-block__edit", "openCreateRelationRow", "editRelationRow", "saveRelationEditor", "handleRelationEditorInput", "block.editPolicy.create", 'v-if="row.canEdit"', "captureRelationDraft(block, mode", "if (!block || !ownsDraft?.())", "projectedRelationValues(values, block.childProjection.fields)", "replaceRelationDraftRows(block.dataKey, row"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must provide bounded v2 relation row add/edit token: {token}")
    # Transport ordering and acceptance are covered by the mobile child interaction tests.
    for token in ("from './relationChildInteraction'", "buildChildOnchangeParent(baseline, current)",
                  "contextSource: widget.relationContextSource", "nativeOccurrence: widget.nativeOccurrence",
                  "childRequestOwner.invalidate()", "initializeRelationChild(send, projection, parent, scope, ownsRequest)",
                  "changeRelationChild(send, projection, parent, scope, { id, values, changed: editor.changed }, ownsRequest)",
                  "if (!result || !ownsRequest())", "if (phase !== 'ready') return;",
                  "if (relationEditor.value.visible || relationPicker.value) return;"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must bind child initialization and onchange to its draft token: {token}")
    # Candidate projection, identity and write encoding are covered by the
    # mobile relation candidate tests. Guard the shared picker and page wiring.
    for token in ('v-else-if="canUseRelationPicker(field)"', "hasRelationCandidateAuthority(field)",
                  "relationCandidateParams(field, baseline.scope", "readRelationCandidatePage(response.data",
                  "normalizeRelationOnchange(asDict(dataPatch.mainData))", "filter(isMemberWidget).map(field => field.fieldCode)",
                  "commitMany2oneSelection(previous, editor.selected", "pickerRequestOwner.begin(editor.ownsDraft)",
                  "await flushPendingFieldActions(generation)", "readMany2oneIdentity(record[field.fieldCode])",
                  '@confirm="searchRelationCandidates"', "stageRelationPickerValue(editor.field, result.value)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must bind native relation selection to its contract: {token}")
    # The mobile primary source's inline and pagination behavior is covered by
    # verify.frontend.mobile_primary_record_source.unit. Guard its page wiring here.
    for token in (
        "from './primaryRecordSource'",
        "resolvePrimaryRecordPlan(nextContract)",
        "readPrimaryRecordResult(plan,",
    ):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must wire the v2 primary record consumer: {token}")
    for token in ("dictKey", "formatFieldValue", "resolveDictLabel", "dictData[dictKey]", "row.label || row.name || row.display_name"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must map v2 dictData labels token: {token}")
    for token in ("isReadableStructuredField(widget)", "descriptor.referenceModelField",
                  "canInspectStructuredValue(field.fieldType, record, field.fieldCode)", '@click.stop="openStructuredInspector(field, record)"',
                  "structuredValuePages(record[field.fieldCode])", "records.value.includes(record)",
                  '<text class="structured-value" selectable>', "field.referenceModelField, record",
                  "widgets.value.filter(field => !isReadonlyStructuredType(field.fieldType)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must bind read-only structured values to their projection: {token}")
    for token in ("descriptor.filename", "isAttachmentField(",
                  "attachmentFieldText(field.fieldType, field.fieldCode, field.filename, record",
                  'v-else-if="field.attachment"', "if (widget.attachment || isReadonlyStructuredType",
                  "!isReadonlyStructuredType(field.fieldType) && !field.attachment",
                  "attachmentFields, memberFields"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must preserve the dedicated attachment boundary: {token}")
    for token in ("resolveAttachmentTimeline(runtimeContract.value, asDict(actionContract.value.surfacePolicies).attachment_timeline_paging)",
                  "attachmentTimelineTarget(pageInfo.value, baseline, currentRecordId(), records.value[0]?.id)",
                  "watch(persistenceBaseline, closeAttachmentTimeline", "current?.baseline === access.baseline",
                  "attachmentTimeline.value !== request", "session.token === access.session.token",
                  "await loadAttachmentTimelinePage({", "owns: ownsResponse",
                  "if (result && ownsResponse()) attachmentTimeline.value"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must bind record attachments to their live read owner: {token}")
    for token in ("attachmentTimelineRequest(target, policy.limit, start, continuation)",
                  "owns() ? readAttachmentTimelinePage(response, start, policy.limit, previous, policy.paging) : null"):
        if token not in mobile_attachment_timeline:
            _fail(errors, f"mobile attachment pagination must preserve its current read owner and continuation: {token}")
    for token in ("relationContextSource: !occurrence && widget.ownerContainerId && widget.nativeLocator ? null : fieldInfo.relationContext",
                  "active.relationContextSource === field.relationContextSource",
                  "const params = pickerCandidateParams(editor.field, baseline, '', 0)",
                  "relationCandidateLabelParams(params, baseline.scope, missingIds)"):
        if token not in mobile_source:
            _fail(errors, f"mobile relation candidates must carry the published field occurrence: {token}")
    for token in ("RelationBlock", "relationBlocks", "collectRelationBlocks", "isRelationWidget", "formatRelationRow", "currentDataContract.relationRows", "widget.dataKey"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must render v2 relationRows token: {token}")
    for token in ("summaryFields", "collectSummaryFields", "resolveRelationSummaryFields", "fieldNamesFromList", "currentDataContract.dataMeta", "meta.summaryFields || meta.summary_fields"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must use v2 relation summary metadata token: {token}")
    for token in ("currentDataContract.pagination", "moreCount", "resolveRelationPage(currentDataContract", "relation-block__more"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must expose v2 relation pagination token: {token}")
    for token in ("resolveRelationPage", "readRelationPage", "block.canLoadMore", "loadMoreRelationRows", "mergeRelationRowsResponse", "extractRelationResponseRows", "mergeRowsById", "relationRows: {"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must load v2 relationRows from dataSource token: {token}")
    for token in ("globalPatch", "containerPatchRows", "mergeStatusRows(asList(currentStatus.containerStatus), containerPatchRows, 'containerId')", "...asDict(currentStatus.globalStatus), ...globalPatch"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must merge v2 statusPatch token: {token}")
    for token in ("selectorPatchRows", "mergeStatusRows(asList(currentStatus.selectorStatus), selectorPatchRows, 'selector')"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must merge v2 selectorStatus patch token: {token}")
    for token in ("refreshMode", "normalizeRefreshMode", "applyActionRefreshMode", "mode === 'none'", "mode === 'full'", "loadRecords(endpoint, token, contract.value, false)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must honor v2 action refreshMode token: {token}")
    for token in ("targetIds", "dependencyTargets", "collectActionDependencyTargets", "action.dependencyGraph", "actionRefreshTargets", "needsFullContractRefresh", "target.startsWith('relationrows.')", "applyActionRefreshMode(action.refreshMode, endpoint, token, action)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must honor v2 action target dependencies token: {token}")
    for token in ("targetScope", "normalizeActionTargetScope", "row.targetScope || row.target_scope", "targetScope === 'runtime' || targetScope === 'contract'", "targetScope === 'dataSource' || targetScope === 'data_source'", "await loadContract()", "await loadRecords(endpoint, token, contract.value, false)", "scope === 'datasource'"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must honor v2 targetScope refresh token: {token}")
    for token in ("commandActions", "isEditableField", "handleFieldInput", "scheduleFieldAction", "runFieldAction", "resolveFieldAction", "intent: 'api.onchange'", "include_v2_patch: true", "contract_version: contractVersion.value", "changed_fields: [field.fieldCode]", "applyOnchangeDataPatch", "fieldActionTimer", "submitPolicy", "resolveActionDebounceMs", "action.dispatchMode !== 'serverDebounced'", "action.submitPolicy.debounceMs || action.submitPolicy.debounce_ms"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must trigger v2 field onchange token: {token}")
    for token in ('numericDigits: descriptor.digits', 'currencyField: asText(descriptor.currencyField)',
                  ':inputmode="numericInputMode(field.fieldType)"', "canEditNumericField(field)",
                  "setEditableFieldValue(active, detail.value)", "if (scalarDraftError(currentRecord) || temporalDrafts.value.size) return;",
                  "numericOnchangeValue(record[name], baseline?.row[name], policy)",
                  "const scalarError = scalarDraftError(draft)", "nativeNumericPolicies.value"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must honor typed scalar input contracts: {token}")
    for token in ("temporal: descriptor.temporal", "canEditTemporalField(field)", 'mode="date"', 'mode="time"',
                  "loadSessionTimeZone(session)", "sameMobileIntentSession(session, runtime)",
                  "readUserTimeZone(asDict(asDict(response.data).user).tz)",
                  "localDatetimeWire(parts, timezone", "combinePickedTime", "temporalDrafts.value.size",
                  "temporalOnchangeValue(record[name], baseline?.row[name], field.fieldType)", "const temporalFields = nativeTemporalPolicies.value"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must honor native temporal declarations: {token}")
    for token in ("nativeFieldType: asText(descriptor.fieldType)", "fieldSize: descriptor.size", "fieldTrim: descriptor.trim",
                  "canWritePlainScalar(field)", ':checked="records[0][field.fieldCode] === true"',
                  "typeof value !== 'boolean' || !widgets.value.includes(field)", ':maxlength="-1"',
                  "plainScalarOnchangeValue(record[name], baseline?.row[name], policy)", "plainScalarInputError(field)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must honor native boolean and text declarations: {token}")
    for token in ("isBooleanField", "isSelectionField", "setEditableFieldValue", "<switch", "<picker",
                  "nativeSelection: nativeSelectionOptions(descriptor.selection)", "openSelectionEditor(field)",
                  "sameSelectionOptions(editor.options, options)", "current?.find(option => option.value === value)",
                  "selectionOptionLabel(field.nativeSelection ?? [], value)", "clearNativeSelection(selectionEditor)",
                  "nativeSelectionOnchangeValue(policy, record[name], baseline?.row[name])",
                  "changedNativeSelectionFields(baseline, draft).some(name => !selectionFields.has(name))"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must wire native selection and compact controls to the contract: {token}")
    for token in ("isRemoteSelectionField", "loadFieldOptions", "mergeFieldOptions", "clearFieldOptionsByFieldCodes", "type.includes('select') || type.includes('selection') || type.includes('radio')", "v-else-if=\"isRemoteSelectionField(field)\"", "@click=\"loadFieldOptions(field)\"", "mergeFieldOptions(currentField, asDict(response.data))"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must load v2 remote selection options token: {token}")
    for token in ("fieldOptionKey", "resolveFieldOptionDataSource", "loadFieldOptions", "mergeFieldOptions",
                  "remoteSelectionLoadingKey", "resolveOptionDataSource(dataSources", "intent: source.intent",
                  "dataKey: key", "asDict(data.dictData)[key]", "[key]: rows", "normalizeError(err, '选项加载失败').slice(0, 48)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must load v2 declared selection options token: {token}")
    for token in ("optionDomain", "optionDomainRaw", "optionContextRaw", "fieldOptionDomainParams", "params.domain_raw = domainRaw", "params.context_raw = contextRaw", "params.domain = field.optionDomain", "clearFieldOptionsByFieldCodes", "delete dictData[key]", "domainChangedFields", "status.domain = row.domain", "status.domain_raw = row.domain_raw || row.domainRaw"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must refetch v2 field options with domain token: {token}")
    for token in ("isExecutableCommandAction", "hasContractTarget", "action.intent === 'execute_button'", "action.intent === 'api.data'", "action.intent === 'ui.contract'", "Boolean(asText(action.button.name || action.actionKey))", "target.scene_key || target.sceneKey"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must filter executable v2 command actions token: {token}")
    for token in ("STANDARD_FORM_ACTIONS", "'form.save', 'form.validate', 'record.delete'", "isStandardFormAction", "standardFormActionParams", "await prepareCommand(action, ownsCommand)", "await requestCommandDialog(", "intent: action.intent", "params.record_id = resId", "action.intent === 'record.delete'"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must dispatch standard v2 form commands token: {token}")
    command_entry = mobile_source.partition("async function selectAction(")[2]
    save_dispatch = command_entry.find("await saveMobileRecord(action, endpoint, token)")
    api_data_refresh = command_entry.find("if (action.intent === 'api.data')")
    if not 0 <= save_dispatch < api_data_refresh:
        _fail(errors, "mobile must route the formal record.save action before generic api.data refresh")
    for token in ("const semantics = asDict(row.actionSemantics)", "persistenceOperation({ intent, target, semantics }, modelName.value)",
                  "recordPersistenceReadParams(plan.params, runtimePolicy)",
                  "buildMobilePersistence(baseline, operation, model, id, draft, writable, relationCommands, {",
                  "memberFields, selections: selectionFields, numerics: nativeNumericPolicies.value, temporals: temporalFields,",
                  "plainScalars: nativePlainPolicies.value",
                  "const relationCommands = buildRelationWriteCommands(",
                  "retireWrittenRelationDrafts(bindings, relationFields)",
                  "await refreshWrittenRelations(relationCommands",
                  "intent: 'api.data', params: { ...params, ...contractTraceParams(snapshot) }",
                  "inspectRecordWriteReceipt(receipt, id, baseline.token, returnedFields)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must consume formal record persistence token: {token}")
    for token in ("tracePolicy", "onchangeRequestId", "action.tracePolicy.required === true", "`mobile.${action.actionId}.${Date.now()}`", "action_id: action.actionId", "source_widget_id: action.sourceWidgetId", "trigger_type: action.triggerType", "request_id: requestId"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must honor v2 onchange tracePolicy token: {token}")
    for token in ("applyOnchangeModifiersPatch(asDict(response.data).modifiers_patch, domainsOnly)", "Object.entries(asDict(raw))", "widgetId: `field.${fieldCode}`", "status.readonly = Boolean(row.readonly)", "status.required = Boolean(row.required)", "status.visible = !row.invisible",
                  "field.widgetId === patch.widgetId || supportsLegacyModifiers",
                  "widgetStatus: mergeStatusRows(asList(status.widgetStatus), widgetRows, 'widgetId')"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must fallback onchange modifiers_patch token: {token}")
    for token in ("resolveOnchangePagePatch(response)", "!await applyOnchangeDataPatch(response, baseline, runtime, ownsDraft)",
                  "if (!ownsDraft()) return false;\n  applyUnifiedPagePatchV2(projectedPatch, native)",
                  "prepareNativeRelations(values, baseline, 'onchange', runtime, ownsDraft)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must fallback onchange line_patches token: {token}")
    for token in ("applyResponseUnifiedPagePatch(response)", "readUnifiedPagePatch(response)", "applyUnifiedPagePatchV2(patch)", "await applyActionEffect(asDict(asDict(response.data).effect)", "if (mode === 'none') return;"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must consume v2 action response patch token: {token}")
    for token in ("showActionResponseFeedback", "firstResponseWarning", "response.warnings", "data.warnings", "effect.message || result.message || data.message", "uni.showToast({ title: message.slice(0, 48)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must expose v2 action feedback token: {token}")
    for token in ("warningMessages", "warningTimer", "warning-stack", "collectResponseWarnings", "pushWarningMessages", "clearWarningMessages", "warningMessages.value = next", "setTimeout(() => {", "warningMessages.value = []", "slice(0, 4)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must keep durable v2 warning feedback token: {token}")
    for token in ("parseMaybeJsonRecord", "actionTargetModel", "actionExecutionContext", "target.target_model", "target.view_mode", "...actionExecutionContext(action)", "...contractTraceContext(snapshot)"):
        if token not in mobile_source:
            _fail(errors, f"mobile terminal renderer must preserve v2 action target/button metadata token: {token}")

    assembler = _load(ASSEMBLER_PATH, "odoo.addons.smart_core.core.upc_v2_intent_guard_assembler")
    client = _load(CLIENT_PATH, "odoo.addons.smart_core.core.upc_v2_intent_guard_client")
    relation_receipt = {
        "field": "line_ids", "row_key": "row-12", "row_id": 12,
        "row_state": "remove", "command_hint": [2, 3], "patch": {},
    }
    produced_patch = assembler.assemble_unified_page_patch_v2({"line_patches": [relation_receipt]})
    if produced_patch.get("dataPatch", {}).get("relationRows") != {"line_patches": [relation_receipt]}:
        _fail(errors, "v2 onchange patches must retain the relation field, row identities and state")
    sample = {
        "title": "契约运行",
        "model": "construction.contract",
        "view_type": "tree",
        "fields": {
            "name": {"string": "名称", "type": "char"},
            "partner_id": {"string": "供应商", "type": "many2one"},
        },
        "buttons": [{"name": "action_confirm", "string": "确认", "type": "object"}],
        "domain_raw": "[('state','=','draft')]",
        "context_raw": "{'search_default_my': 1}",
    }
    contract = assembler.assemble_unified_page_contract_v2(sample, source_type="ui.contract", client_type="harmony_h5")
    contract = client.trim_unified_page_contract_v2(
        contract,
        client_type="harmony_h5",
        delivery_profile="mobile_compact",
        max_widgets=1,
        max_actions=1,
    )
    expected_keys = {
        "pageInfo",
        "layoutContract",
        "statusContract",
        "actionContract",
        "dataContract",
        "runtimeContract",
        "meta",
        "fieldOwnership",
        "pageComposition",
    }
    if set(contract.keys()) != expected_keys:
        _fail(errors, "v2 contract top-level keys drifted")
    if contract.get("pageInfo", {}).get("contractVersion") != assembler.CONTRACT_VERSION:
        _fail(errors, "v2 intent must emit the current assembler contract version")
    if contract.get("pageInfo", {}).get("clientType") != "harmony_h5":
        _fail(errors, "harmony_h5 client type must survive v2 assembly and trimming")
    if contract.get("layoutContract", {}).get("adaptMode") != "mobile":
        _fail(errors, "harmony_h5 must use mobile adapt mode")
    primary_source = (((contract.get("dataContract") or {}).get("dataSource") or {}).get("primary") or {})
    if primary_source.get("intent") != "api.data":
        _fail(errors, "list/tree v2 contracts must declare primary api.data dataSource")
    primary_params = primary_source.get("params") if isinstance(primary_source.get("params"), dict) else {}
    if primary_params.get("model") != "construction.contract":
        _fail(errors, "primary dataSource must carry model from contract source")
    if "fields" not in primary_params:
        _fail(errors, "primary dataSource must carry explicit fields")
    if primary_params.get("domain_raw") != "[('state','=','draft')]":
        _fail(errors, "primary dataSource must inherit domain_raw from v2 source")
    if primary_params.get("context_raw") != "{'search_default_my': 1}":
        _fail(errors, "primary dataSource must inherit context_raw from v2 source")
    actions = (contract.get("actionContract", {}) or {}).get("actionRuleList") or []
    if not actions or actions[0].get("label") != "确认" or actions[0].get("intent") != "execute_button":
        _fail(errors, "v2 action rules must carry renderable label and intent from source contract")
    if (actions[0].get("button") or {}).get("name") != "action_confirm":
        _fail(errors, "v2 execute_button action rules must carry original button name")
    widgets = ((contract.get("layoutContract", {}).get("containerTree") or [{}])[0].get("widgetList") or [])
    if len(widgets) != 1:
        _fail(errors, "mobile_compact must trim delivered widgets")
    meta = contract.get("meta", {}) if isinstance(contract.get("meta"), dict) else {}
    if meta.get("sourceType") != "ui.contract":
        _fail(errors, "mobile_compact must keep sourceType as ui.contract")
    if "compat" in meta:
        _fail(errors, "mobile_compact contract meta.compat must be removed")
    delivery_trim = contract.get("meta", {}).get("deliveryTrim") or {}
    if delivery_trim.get("omitted", {}).get("widgets", 0) < 1:
        _fail(errors, "mobile_compact must report omitted widgets")

    form_sample = {
        "title": "合同表单",
        "model": "construction.contract",
        "view_type": "form",
        "fields": {
            "name": {"string": "名称", "type": "char"},
            "amount_final": {"string": "金额", "type": "monetary"},
        },
        "record_id": 42,
    }
    form_contract = assembler.assemble_unified_page_contract_v2(form_sample, source_type="ui.contract", client_type="harmony_h5")
    form_primary = (((form_contract.get("dataContract") or {}).get("dataSource") or {}).get("primary") or {})
    form_params = form_primary.get("params") if isinstance(form_primary.get("params"), dict) else {}
    if form_params.get("op") != "read" or form_params.get("ids") != [42]:
        _fail(errors, "form v2 contracts with record_id must declare primary api.data read dataSource")
    action_sample = {
        "title": "合同表单",
        "model": "construction.contract",
        "view_type": "form",
        "fields": {"name": {"string": "名称", "type": "char"}},
        "buttons": [
            {
                "key": "module.action_contract",
                "kind": "open",
                "label": "打开合同",
                "intent": "open",
                "payload": {"action_id": 99, "view_mode": "tree,form"},
                "target_model": "construction.contract",
            },
            {
                "key": "module.server_action_contract",
                "kind": "server",
                "label": "服务端动作",
                "intent": "execute",
                "payload": {"server_action_id": 77, "xml_id": "module.server_action_contract"},
            },
        ],
        "record_id": 42,
    }
    action_contract = assembler.assemble_unified_page_contract_v2(action_sample, source_type="ui.contract", client_type="harmony_h5")
    action_rules = (action_contract.get("actionContract") or {}).get("actionRuleList") or []
    open_rule = next((row for row in action_rules if row.get("label") == "打开合同"), {})
    server_rule = next((row for row in action_rules if row.get("label") == "服务端动作"), {})
    if open_rule.get("intent") != "ui.contract" or (open_rule.get("target") or {}).get("action_id") != 99:
        _fail(errors, "v2 open actions must become ui.contract targets")
    if (server_rule.get("button") or {}).get("type") != "server_action" or (server_rule.get("button") or {}).get("server_action_id") != 77:
        _fail(errors, "v2 server actions must preserve server_action button metadata")

    if errors:
        print("Unified Page Contract v2 intent guard failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("Unified Page Contract v2 intent guard passed: platform ui.contract.v2 is the only terminal entry")
    return 0


if __name__ == "__main__":
    sys.exit(main())
