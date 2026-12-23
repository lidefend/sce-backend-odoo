#!/usr/bin/env python3
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

DIALOG_CONFIG_KEY = "introduceDialog"

# Every term, payload key and action identity the introduce dialog renders is a
# business semantic.  It is declared once in the construction product layer and
# must be required exactly once by the frontend resolver: a hand-shortened
# requirement list silently re-opens "frontend guesses the missing semantic".
_TS_PATH_LITERAL = re.compile(r"['\"`]([^'\"`]+)['\"`]")


def _flatten_leaf_paths(value, prefix: str = "") -> set[str]:
    paths: set[str] = set()
    if isinstance(value, ast.Dict):
        for key_node, item in zip(value.keys, value.values):
            if not isinstance(key_node, ast.Constant) or not isinstance(key_node.value, str):
                continue
            paths |= _flatten_leaf_paths(item, f"{prefix}{key_node.value}.")
        return paths
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        paths.add(prefix.rstrip("."))
    return paths


# The product layer declares the vocabulary as a module-level table keyed by the
# semantic it belongs to (FE-CONTRACT-RUNTIME-01); the entries that own the
# introduce dialog are the ones carrying both the entry label and the dialog
# terms, so this reads the declaration wherever the table sits.
DIALOG_VOCABULARY_TABLE = "SEMANTIC_PRESENTATION_VOCABULARY"


def _assignment_targets(node) -> set[str]:
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return {node.target.id}
    if isinstance(node, ast.Assign):
        return {target.id for target in node.targets if isinstance(target, ast.Name)}
    return set()


def _declared_dialog_paths(normalizer_text: str) -> set[str]:
    """Flatten the contract declaration that owns the introduce vocabulary."""
    tree = ast.parse(normalizer_text)
    declared: set[str] = set()
    for node in ast.walk(tree):
        if DIALOG_VOCABULARY_TABLE not in _assignment_targets(node):
            continue
        if not isinstance(node.value, ast.Dict):
            continue
        for entry in node.value.values:
            if not isinstance(entry, ast.Dict):
                continue
            keys = {
                key.value for key in entry.keys
                if isinstance(key, ast.Constant) and isinstance(key.value, str)
            }
            if not {"introduceLabel", DIALOG_CONFIG_KEY} <= keys:
                continue
            for key_node, value in zip(entry.keys, entry.values):
                if not isinstance(key_node, ast.Constant) or not isinstance(key_node.value, str):
                    continue
                key = key_node.value
                if key in ("introduceLabel", "actionModel", "actionMethods"):
                    declared |= _flatten_leaf_paths(value, f"{key}.")
                elif key == DIALOG_CONFIG_KEY:
                    declared |= _flatten_leaf_paths(value, f"{DIALOG_CONFIG_KEY}.")
    return declared


def _required_dialog_paths(model_text: str) -> set[str]:
    """Read the requirement list the frontend resolver enforces."""
    required: set[str] = set()
    for name in (
        "REQUIRED_ENTRY_PATHS",
        "REQUIRED_TERM_PATHS",
        "REQUIRED_PAYLOAD_PATHS",
        "REQUIRED_ACTION_PATHS",
    ):
        match = re.search(
            rf"const {name}: readonly string\[\] = Object\.freeze\(\[(.*?)\]\);",
            model_text,
            re.S,
        )
        if not match:
            continue
        for literal in _TS_PATH_LITERAL.findall(match.group(1)):
            required.add(literal.replace("${DIALOG_CONFIG_KEY}", DIALOG_CONFIG_KEY))
    return required


def validate(read_text=lambda path: (ROOT / path).read_text(encoding="utf-8")) -> list[str]:
    failures: list[str] = []
    component = read_text("frontend/apps/web/src/components/professional-fields/ProfessionalDetailCollectionControl.vue")
    model = read_text("frontend/apps/web/src/components/professional-fields/professionalDetailCollectionModel.ts")
    section = read_text("frontend/apps/web/src/components/template/FormSection.vue")
    renderer = read_text("frontend/apps/web/src/components/template/X2ManyRelationRenderer.vue")
    pagination = read_text("frontend/apps/web/src/components/template/detailCollectionPagination.ts")
    cell_editor = read_text("frontend/apps/web/src/components/template/One2ManyCellEditor.vue")
    sc_select = read_text("frontend/apps/web/src/components/design-system/ScSelect.vue")
    relation_types = read_text("frontend/apps/web/src/components/template/relationField.types.ts")
    relation_utils = read_text("frontend/apps/web/src/pages/contractForm/one2manyUtils.ts")
    relation_row_runtime = read_text("frontend/apps/web/src/pages/contractForm/useOne2manyRuntime.ts")
    relation_runtime = "\n".join((
        read_text("frontend/apps/web/src/pages/contractForm/useRecordRelationships.ts"),
        read_text("frontend/apps/web/src/pages/contractForm/one2manyColumnOptionsRuntime.ts"),
    ))
    relation_query = read_text("frontend/apps/web/src/components/template/one2manyRelationQuery.ts")
    relation_descriptor = read_text("frontend/apps/web/src/pages/contractForm/relationDescriptor.ts")
    action_presentation = read_text("frontend/apps/web/src/pages/contractForm/useRecordActionPresentation.ts")
    load_contract = read_text("addons/smart_core/handlers/load_contract.py")
    registry = read_text("frontend/apps/web/src/app/presentation/professionalComponentRegistry.ts")
    dialog = read_text("frontend/apps/web/src/components/professional-fields/PaymentSettlementIntroduceDialog.vue")
    dialog_control = read_text("frontend/apps/web/src/components/professional-fields/PaymentSettlementDetailCollectionControl.vue")
    dialog_model_path = "frontend/apps/web/src/components/professional-fields/paymentSettlementIntroduceDialogModel.ts"
    dialog_model = read_text(dialog_model_path)
    normalizer = read_text("addons/smart_construction_core/core_extension_contract_normalizers.py")
    assembler = read_text("addons/smart_core/core/unified_page_contract_v2_assembler.py")
    # The one2many -> detail-collection mapping is declared once, in the contract
    # registry, and projected into the runtime carrier.  Asserting a literal in
    # the assembler would re-create the private second vocabulary the registry
    # replaced, so the authority check follows the declaration.
    semantic_declaration = read_text("contracts/registry/semantic.yaml")
    implementation_declaration = read_text(
        "frontend/apps/web/src/app/presentation/implementation_registry.yaml"
    )
    carrier = read_text("addons/smart_core/core/contract_runtime/semantic_registry_generated.py")
    project_layout = read_text("addons/smart_construction_core/core_extension_project_layout.py")
    example = read_text("docs/architecture/unified_page_contract_v2/examples/nested_form_relation.json")
    if "sc.relation.table" not in model or "ProfessionalDetailCollectionControl" not in registry:
        failures.append("detail collection registry authority is incomplete")
    if "field_types: [one2many]" not in semantic_declaration:
        failures.append("one2many is not declared as a detail collection field type")
    if "detail_collection:" not in implementation_declaration or "sc.relation.table" not in implementation_declaration:
        failures.append("frontend detail collection implementation is not declared")
    if "'detail_collection'" not in carrier:
        failures.append("runtime semantic carrier does not declare detail_collection")
    if "contract_runtime.semantic_resolver" not in assembler:
        failures.append("assembler does not resolve component keys through the contract registry")
    if '"componentKey"' in project_layout:
        failures.append("project layout extension publishes frontend component identity")
    if 'semantic_type = "detail_collection"' not in project_layout:
        failures.append("project layout extension does not publish detail_collection semantics")
    if '"componentKey"' in example:
        failures.append("nested form relation example publishes frontend component identity")
    if '"semanticType": "detail_collection"' not in example:
        failures.append("nested form relation example does not publish detail_collection semantics")
    for marker in (
        'data-semantic-component="ProfessionalDetailCollectionControl"', 'data-professional-field-family="detail-collection"', ':data-row-count', ':data-column-count',
        ':data-can-create', ':data-can-inline-edit', ':data-removed-row-count', ':data-validation-visible', ':data-summary-present',
    ):
        if marker not in component:
            failures.append(f"professional detail collection missing marker {marker}")
    for marker in ("data-detail-collection-heading", "data-detail-collection-title", "data-detail-collection-count", "data-detail-collection-actions", "data-detail-collection-content"):
        if marker not in renderer:
            failures.append(f"detail collection hierarchy missing {marker}")
    if "usesProfessionalOne2many(field) && relationAdapter" not in section:
        failures.append("FormSection does not route one2many through the detail collection adapter")
    if '!detailCollectionOwnsVisibleTitle(field)' not in section:
        failures.append("FormSection does not defer editable detail title ownership to the detail collection")
    if "if (!props.relationAdapter) return false;" not in section or "if (field.readonly || !props.relationAdapter)" in section:
        failures.append("readonly detail collections duplicate the collection-owned title as an external field label")
    if "return usesProfessionalOne2many(field) || usesIndustryRenderer(field);" not in section:
        failures.append("detail collection title ownership is not shared across formal detail renderers")
    if "<X2ManyRelationRenderer" not in section:
        failures.append("detail collection bypasses the governed x2many runtime")
    # The page size is a contract declaration (relation_entry.page_size), not a
    # frontend constant: the renderer consumes resolveDetailCollectionPageSize
    # and the pagination module stops (ContractGapError) when it is missing or
    # illegal, so the visible record set can no longer be decided by a hardcoded
    # 20 in the frontend.
    if ("data-detail-collection-pagination" not in renderer
            or "resolveDetailCollectionPageSize" not in renderer
            or "props.field.one2manyPageSize" not in renderer
            or "one2manyPageSize = 20" in renderer):
        failures.append("detail collection pagination is not bounded and explicit")
    if ("resolveDetailCollectionPageSize" not in pagination
            or "ContractGapError" not in pagination
            or "requiredDeclarationLayer" not in pagination):
        failures.append("detail collection pagination does not fail closed on an undeclared page size")
    # The declared visible set is decided once, in the row runtime: only rows the
    # contract declared removed leave the collection.  A blank display value is
    # not a visibility fact, so no consumer may re-filter the set by display text
    # and no renderer may add a second visibility rule.
    visible_helper = relation_utils.split("export function visibleOne2manyRows(", 1)
    visible_helper_body = visible_helper[1].split("\n}", 1)[0] if len(visible_helper) == 2 else ""
    if ("return rows.filter((row) => !row.removed);" not in visible_helper_body
            or "one2manyColumnDisplayValue" in visible_helper_body
            or "trim()" in visible_helper_body):
        failures.append("declared-visible detail rows are not decided by declared removal alone")
    if "return visibleOne2manyRows(rowsByField, name);" not in relation_row_runtime:
        failures.append("detail collection visibility is not delegated to the single declared-set authority")
    if ("return props.adapter.visibleOne2manyRows(props.field.name);" not in renderer
            or "one2manyRows.value.filter(" in renderer
            or "visibleOne2manyRows(props.field.name).filter(" in renderer):
        failures.append("readonly detail renderer drops declared-visible rows through a second visibility rule")
    if ("detailCollectionColumnPresentation(column, columnIndex, false)" not in renderer
            or "ellipsis: readonly &&" not in model):
        failures.append("detail collection editable controls are wrapped by TDesign text ellipsis")
    if ('<ScPopover' not in renderer
            or 'readonlyCellCanExpand(column, row[column.name])' not in renderer
            or ':aria-label="`查看完整${column.label}：${readonlyCellValue(row[column.name])}`"' not in renderer):
        failures.append("readonly detail truncation does not provide an actionable complete-value viewer")
    if ("detailCollectionMobileColumnSplit" not in model
            or "detailCollectionMobileColumnSplit" not in renderer
            or '<ScDisclosure' not in renderer
            or '查看其余 ${readonlyMobileAdditionalColumns.length} 项信息' not in renderer):
        failures.append("readonly mobile details do not preserve trailing facts behind an actionable disclosure")
    if "return one2manyRows.value.reduce" not in renderer:
        failures.append("detail collection amount total is not authoritative across every visible row")
    if "return paginatedOne2manyRows.value.reduce" in renderer:
        failures.append("detail collection amount total is incorrectly narrowed to the current page")
    if "if (!amountColumns.length || !one2manyRows.value.length) return [];" not in renderer:
        failures.append("detail collection does not preserve an explicit zero amount total")
    if "if (!o2mAmountTotal.value) return [];" in renderer:
        failures.append("detail collection hides the authoritative amount total when it is zero")
    if "_stateLabel: `全部 ${one2manyRows.value.length} 条合计`" not in renderer:
        failures.append("detail collection amount total does not explain its all-row aggregate scope")
    if ".filter(isO2mAmountColumn)" not in renderer or "amountColumns.forEach" not in renderer:
        failures.append("detail collection does not aggregate every authoritative monetary column")
    if ".find(isO2mAmountColumn)" in renderer:
        failures.append("detail collection silently narrows aggregation to the first monetary column")
    if "detailCollectionAggregateColumn(" not in renderer or "one2manyRows.value[0]" in renderer:
        failures.append("detail collection footer does not fail closed on mixed or missing row currency")
    if ("row.values?.[column.currencyField!]" not in model
            or "Number.isSafeInteger(id) && id > 0 && label" not in model
            or "const ids = new Set(currencies.map" not in model
            or "ids.size !== 1" not in model):
        failures.append("detail collection aggregate currency identity is not validated by row currency record ids")
    if "one2manyCanUnlink: (name: string) => boolean;" not in relation_types:
        failures.append("detail collection adapter omits backend unlink authority")
    if "return policies.can_create === true;" not in relation_utils:
        failures.append("detail collection create authority does not fail closed")
    if "return policies.can_unlink === true;" not in relation_utils:
        failures.append("detail collection unlink authority does not fail closed")
    if 'v-if="adapter.one2manyCanUnlink(field.name)"' not in renderer:
        failures.append("detail collection exposes row removal without unlink authority")
    if "if (!one2manyCanUnlink(fieldName)) return;" not in action_presentation:
        failures.append("detail collection row removal handler does not fail closed")
    if "one2manyRemovalLabels: (name: string, removedCount?: number)" not in relation_types:
        failures.append("detail collection adapter omits authoritative removal labels")
    if "one2manyRemovalLabelsFromPolicies" not in relation_utils:
        failures.append("detail collection removal labels do not consume backend policy")
    if renderer.count("one2manyRowRemovalLabel(") < 5:
        failures.append("detail collection removal actions do not use authoritative labels")
    if "labels.cancel_create || '取消新增'" not in relation_utils:
        failures.append("detail collection removal labels omit unsaved-row cancellation semantics")
    if "row.isNew === true" not in renderer or "labels.cancelCreate" not in renderer:
        failures.append("detail collection presents an unsaved row as a persistent deletion")
    if "persistedRow" not in component:
        failures.append("optional detail removal confirmation does not distinguish persisted rows")
    if '>移除</ScButton>' in renderer:
        failures.append("detail collection hardcodes ambiguous removal wording")
    if '"解除关联" if field_meta.get("type") == "many2many" else "删除"' not in load_contract:
        failures.append("legacy relation actions do not distinguish unlink from child deletion")
    if "one2manyCanInlineEdit: (name: string) => boolean;" not in relation_types:
        failures.append("detail collection adapter omits backend inline-edit authority")
    if "return policies.inline_edit === true;" not in relation_utils:
        failures.append("detail collection inline-edit authority does not fail closed")
    if (cell_editor.count("!adapter.one2manyCanInlineEdit(fieldName)") != 6
            or cell_editor.count(':disabled="!canEditRelation"') != 4
            or "&& props.adapter.one2manyCanInlineEdit(props.fieldName) && !props.adapter.busy" not in cell_editor):
        failures.append("detail collection inputs do not consistently consume inline-edit authority")
    if "queryOne2manyColumnOptions" not in relation_types or "column.relationReadable !== true" not in renderer:
        failures.append("detail collection relation columns do not consume authoritative relation access")
    if "one2manyColumnQueryScope" not in relation_types or "relationDependencies" not in relation_types:
        failures.append("detail collection relation query scope omits authoritative dependencies")
    if ("createOne2manyRelationRequestAuthority" not in renderer
            or "one2manyRelationResponseIsRelevant" not in renderer
            or renderer.count("one2manyRelationResponseIsRelevant(key, revision)") < 2
            or "return relationQueryAuthority.isCurrent(key, revision)" not in renderer
            or "relationActiveRequestRevisions[key] === revision" not in renderer
            or "!relationQueryTimers[key]" not in renderer):
        failures.append("detail collection relation requests are not latest-condition authoritative")
    if ("captureRelationRequest?.(" not in relation_runtime
            or "currentContextEpoch() === contextEpoch" not in relation_runtime
            or "if (!isCurrent()) return [];" not in relation_runtime):
        failures.append("detail collection column option requests are not page/context authoritative")
    if ("function invalidateAllOne2manyRelationQueries()" not in renderer
            or "props.adapter.relationRuntimeGeneration?.()" not in renderer
            or "{ flush: 'sync' }" not in renderer):
        failures.append("detail collection does not invalidate cell queries with the shared page generation")
    if (':disabled="adapter.busy || attachmentUploading"' not in renderer
            or "attachment-upload:${field.name}" not in renderer
            or "attachment-name:${id}" not in renderer
            or "props.adapter.currentRecordId === resId" not in renderer
            or "attachmentNameAttempted.clear()" not in renderer):
        failures.append("detail collection attachment requests are not bound to the shared page and record identity")
    if "JSON.stringify(row.values)" in renderer:
        failures.append("detail collection relation queries still depend on unrelated row values")
    if "preserveSelectedOne2manyRelationOption" not in renderer or "currentValue" not in relation_query:
        failures.append("detail collection search can discard the selected relation label")
    if ("selectedOne2manyRelationOption" not in renderer
            or "selectedOne2manyRelationOption" not in relation_query):
        failures.append("detail collection cannot render a selected relation without enumerating candidates")
    if "relationPopupAuthority.isOpen(key) && relationColumnCanQuery" not in renderer:
        failures.append("detail collection eagerly enumerates relation candidates before interaction")
    if ("popup-change" not in renderer
            or "o2mRelationSearchMap.value[key] === normalizedKeyword" not in renderer
            or '@search="onSearch"' not in sc_select
            or '@input-change=' in sc_select):
        failures.append("detail collection search lifecycle is not explicitly controlled")
    if "data-relation-query-state=\"error\"" not in cell_editor or "@click=\"$emit('retry')\"" not in cell_editor:
        failures.append("detail collection relation failure does not expose retry")
    if "if (!analysis.supported) throw contractGapError(" not in relation_descriptor:
        failures.append("unsupported detail relation domains do not fail closed")
    if "rowKey: string" not in relation_types or "rowValues[normalized]" not in relation_runtime:
        failures.append("detail collection relation domain is not bound to the current row and parent form")
    if "one2manyCellError" not in relation_types or 'role="alert"' not in cell_editor:
        failures.append("detail collection cell validation is not associated with its control")
    for marker in (
        ':id="controlId"',
        ':aria-label="column.label"',
        ':described-by="describedBy"',
        ':invalid="invalid"',
        "errorText.value ? props.errorId",
        "props.relationError ? relationErrorId.value",
        ':id="relationErrorId"',
    ):
        if marker not in cell_editor:
            failures.append(f"detail collection cell feedback association missing {marker}")
    if (cell_editor.count(':id="controlId"') != 7
            or cell_editor.count(':control-id="controlId"') != 1
            or cell_editor.count(':described-by="describedBy"') != 8):
        failures.append("detail collection controls do not consistently receive unique identity and active feedback references")
    if (renderer.count(':control-id="one2manyCellControlId(') != 2
            or ':control-id="one2manyCellControlId(field.name, row._key, column.name)"' not in renderer
            or ':control-id="one2manyCellControlId(field.name, row.key, column.name, \'mobile\')"' not in renderer):
        failures.append("desktop and mobile detail controls do not receive layout-scoped identities")
    if ':for="one2manyCellControlId(field.name, row.key, column.name, \'mobile\')"' not in renderer:
        failures.append("mobile detail labels are not associated with their visible controls")
    if "function one2manyCellControlId" not in renderer or "suffix = 'desktop'" not in renderer:
        failures.append("detail collection control identities are not stable and responsive-layout scoped")
    if renderer.count("<One2ManyCellEditor") != 2:
        failures.append("desktop and mobile detail layouts do not share the same cell editor")
    if renderer.count("adapter.one2manyEffectiveColumn(field.name,") != 2:
        failures.append("desktop and mobile detail cells do not consume row-specific modifiers")
    readonly_columns = renderer.split("const readonlyO2mTableColumns", 1)[-1].split("const o2mTableData", 1)[0]
    if "title: '行变更'" in readonly_columns or "stateColumn" in readonly_columns:
        failures.append("readonly detail collections expose draft row-change status as a primary column")
    readonly_template = renderer.split('<div v-if="field.readonly" class="o2m-readonly"', 1)[-1].split("<template v-else>", 1)[0]
    if "one2manyRowStateLabel(row)" in readonly_template:
        failures.append("readonly mobile detail cards expose draft row-change status")
    if "第 {{ (one2manyPage - 1) * (one2manyPageSize || 1) + rowIndex + 1 }} 条" not in readonly_template:
        failures.append("readonly mobile detail cards omit stable row identity")
    if "one2manyEffectiveColumn: (name: string, row: RelationFieldRow, column: RelationFieldColumn)" not in relation_types:
        failures.append("detail collection adapter omits row-specific modifier consumption")
    if "title: column.label" not in renderer:
        failures.append("detail collection columns do not expose authoritative labels")
    if "if (!one2manyCanInlineEdit(fieldName)) return;" not in action_presentation:
        failures.append("detail collection field update handler does not fail closed")
    if "if (!one2manyCanCreate(fieldName)) return;" not in action_presentation:
        failures.append("detail collection row creation handler does not fail closed")
    if "Promise.resolve(dependencies.ensureRelationFieldDescriptors" in action_presentation:
        failures.append("detail collection row creation incorrectly waits for optional column hydration")
    if "one2manyCanOpenRow: (name: string, row: RelationFieldRow) => boolean;" not in relation_types:
        failures.append("detail collection adapter omits governed row-open authority")
    if 'v-if="adapter.one2manyCanOpenRow(field.name, row._row)"' not in renderer:
        failures.append("detail collection does not hide row-open without authority")
    if "recordId <= 0 || !dependencies.canOpenRelationRecord(" not in action_presentation:
        failures.append("detail collection row-open handler does not fail closed")
    if "<ScInput" not in cell_editor or "<ScSelect" not in cell_editor:
        failures.append("editable detail rows bypass the governed input/select primitives")
    if "--sc-component-relation-dropdown-z-index" not in renderer or "--sc-component-relation-dropdown-shadow" not in renderer:
        failures.append("relation dropdown stacking and elevation are not token governed")
    for forbidden in ("payment.request", "project.project", "action_id", "menu_id", "付款", "项目"):
        if forbidden in component or forbidden in model:
            failures.append(f"detail collection contains forbidden product special case {forbidden}")
    declared_paths = _declared_dialog_paths(normalizer)
    required_paths = _required_dialog_paths(dialog_model)
    if not declared_paths:
        failures.append("introduce dialog contract declaration is missing from the product normalizer")
    if declared_paths != required_paths:
        missing_in_frontend = sorted(declared_paths - required_paths)
        unknown_in_frontend = sorted(required_paths - declared_paths)
        failures.append(
            "introduce dialog contract requirement list drifted from the declared vocabulary "
            f"(unrequired={missing_in_frontend} undeclared={unknown_in_frontend})"
        )
    if "resolveSettlementIntroduceContract(props.field)" not in dialog_control:
        failures.append("settlement detail collection does not resolve the introduce contract from the field")
    if "introduceReady" not in dialog_control or "data-contract-semantic-gap" not in dialog_control:
        failures.append("settlement detail collection does not fail closed when the introduce contract is incomplete")
    if "introduceMissing" not in dialog_control:
        failures.append("settlement detail collection does not surface the missing introduce semantics")
    if ':contract="introduceContract"' not in dialog_control:
        failures.append("settlement detail collection does not inject the resolved contract into the dialog")
    for marker in (
        ':data-dialog-purpose="contract.purpose"',
        ':title="contract.title"',
        ':description="contract.description"',
        'props.contract.actions.search',
        'props.contract.actions.preview',
        'props.contract.actions.introduce',
        'props.contract.payloadFields.record',
        'props.contract.payloadFields.source',
        'props.contract.payloadFields.sourceLines',
        'props.contract.payloadFields.applyMode',
        'props.contract.payloadFields.ratio',
        'props.contract.payloadFields.totalAmount',
        'props.contract.payloadFields.searchKeyword',
        'props.contract.recordRequiredMessage',
    ):
        if marker not in dialog:
            failures.append(f"introduce dialog does not consume declared contract semantic {marker}")
    for forbidden in (
        "requiredActionRef",
        "PAYMENT_SETTLEMENT_ACTION_REF_MISSING",
        "payment_request_id",
        "settlement_id",
        "settlement_line_ids",
        "apply_mode",
        "total_amount",
        "付款",
        "结算",
        "合同",
        "明细",
    ):
        if forbidden in dialog:
            failures.append(f"introduce dialog keeps an undeclared business semantic {forbidden}")
    return failures


def main() -> int:
    failures = validate()
    if failures:
        print("[frontend_professional_detail_collection_guard] FAIL")
        for failure in failures:
            print(f" - {failure}")
        return 1
    print("[frontend_professional_detail_collection_guard] PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
