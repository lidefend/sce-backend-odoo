#!/usr/bin/env python3
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]


def validate(read_text=lambda path: (ROOT / path).read_text(encoding="utf-8")) -> list[str]:
    failures: list[str] = []
    component = read_text("frontend/apps/web/src/components/professional-fields/ProfessionalRelationFieldControl.vue")
    many2one = read_text("frontend/apps/web/src/components/professional-fields/ProfessionalMany2oneFieldControl.vue")
    many2many = read_text("frontend/apps/web/src/components/professional-fields/ProfessionalManyToManySelect.vue")
    model = read_text("frontend/apps/web/src/components/professional-fields/professionalRelationFieldModel.ts")
    relation_field = read_text("frontend/apps/web/src/components/design-system/ScRelationField.vue")
    section = read_text("frontend/apps/web/src/components/template/FormSection.vue")
    registry = read_text("frontend/apps/web/src/app/presentation/professionalComponentRegistry.ts")
    # The frontend vocabulary is projected into the generated table; the registry
    # module consumes it and no longer carries the relation keys as literals, so
    # the key authority is the generated carrier.
    generated = read_text("frontend/apps/web/src/app/presentation/semantic_registry.generated.ts")
    assembler = read_text("addons/smart_core/core/unified_page_contract_v2_assembler.py")
    x2many = read_text("frontend/apps/web/src/components/template/X2ManyRelationRenderer.vue")
    relationship_fields = read_text("frontend/apps/web/src/pages/contractForm/useRecordRelationshipFields.ts")
    relation_descriptor = read_text("frontend/apps/web/src/pages/contractForm/relationDescriptor.ts")
    form_state = read_text("frontend/apps/web/src/pages/contractForm/useRecordFormState.ts")
    action_presentation = read_text("frontend/apps/web/src/pages/contractForm/useRecordActionPresentation.ts")
    relationship_navigation = read_text("frontend/apps/web/src/pages/contractForm/useRecordRelationshipNavigation.ts")
    relationships = read_text("frontend/apps/web/src/pages/contractForm/useRecordRelationships.ts")
    page = read_text("frontend/apps/web/src/pages/ContractFormPage.vue")
    for key in ("sc.relation.many2one", "sc.relation.many2many", "sc.select.tags"):
        if key not in model or key not in generated:
            failures.append(f"relation authority is incomplete for {key}")
    if "contract_runtime.semantic_resolver" not in assembler:
        failures.append("assembler does not resolve relation component keys through the contract registry")
    for marker in (
        'data-professional-field-family="relation"', ':data-relation-kind', ':data-relation-model',
        ':data-relation-create-mode', ':data-presentation-mode', ':data-render-profile', ':data-control-state',
    ):
        if marker not in component:
            failures.append(f"professional relation field missing marker {marker}")
    if section.count("<ProfessionalRelationFieldControl") < 2:
        failures.append("FormSection does not route many2one and many2many through the relation family")
    if "import ScButton from '../design-system/ScButton.vue'" not in many2one or many2one.count("<ScButton") != 5:
        failures.append("many2one panel actions must consume the five shared ScButton primitives")
    if "import ScInput from '../design-system/ScInput.vue'" not in section or '<ScInput\n              v-else-if="fieldConfigEditable"' not in section:
        failures.append("field configuration label editor must consume the shared ScInput primitive")
    if ".field-label-editor {\n  flex: 1 1 140px;\n  min-width: 96px;\n  max-width: 220px;\n  height:" in section:
        failures.append("field configuration label editor overrides shared ScInput appearance")
    for marker in (
        'v-if="field.many2oneOpenToken"',
        'v-if="field.many2oneSearchToken"',
        'field.many2oneCreateToken',
        'v-if="showInlineCreate"',
    ):
        if marker not in many2one:
            failures.append(f"many2one lifecycle command authority is incomplete: {marker}")
    # The business wrapper must project explicit channels instead of rebuilding a
    # second candidate list, a second keyboard loop and a delayed blur.
    for marker in (
        ':query-value="queryKeyword"',
        '@update:query-value="onQueryValueChange"',
        '@update:model-value="onValueChange"',
        '@mousedown.prevent',
    ):
        if marker not in many2one:
            failures.append(f"many2one state channel is incomplete: {marker}")
    for retired in (
        "ScPopover",
        'role="listbox"',
        'role="option"',
        "activeIndex",
        "activeDescendant",
        "suppressRestoredFocus",
        "focused",
        "blur()",
        "setTimeout",
        "handleKeydown",
        "emitSelect",
        "emitCommit",
    ):
        if retired in many2one:
            failures.append(f"many2one reimplements official select interaction: {retired}")
    # The many2many control delegates selection, keyboard handling and the popup to
    # the official multi-select. The installed Select (1.20.5) resets its own
    # keyword on a check selection and on a hidden popup without emitting `search`,
    # so the runtime keyword follows those two official signals instead of a
    # hand-written focus/blur timer.
    for marker in (
        '@search="onSearch"',
        '@change="onChange"',
        '@popup-visible-change="onPopupVisibleChange"',
        ':model-value="selectedIds"',
        "if (visible) onSearch('');",
        'else props.adapter.closeRelationCandidatePanel(props.field.name, props.field.key);',
        ':popup-props="popupProps"',
        "overlayInnerStyle: { maxWidth:",
    ):
        if marker not in many2many:
            failures.append(f"many2many state channel is incomplete: {marker}")
    for retired in (
        'onMounted',
        'v-model="selectedIds"',
        "setTimeout",
        "focused",
        "@blur=",
        "@focus=",
        "activeIndex",
        'role="listbox"',
        'role="option"',
        "blur()",
        "handleKeydown",
    ):
        if retired in many2many:
            failures.append(f"many2many reimplements official select interaction: {retired}")
    # The official multi-select also owns keyboard selection, so this control must
    # not grow a second keyboard loop. The one official Enter gap it does hit has
    # to stay recorded in place together with its exit condition.
    # Keyboard commit under a live keyword is restored through the official
    # TagInput `max` channel, so the control must keep that configuration and the
    # note that records why it exists and when it can go away. A hand-written
    # keyboard loop, a delayed blur or a synthesised event must never come back.
    for marker in (
        ':tag-input-props="tagInputProps"',
        "const tagInputProps = { max: -1 }",
        "official-enter-keyword:",
        "official-enter-keyword-exit:",
    ):
        if marker not in many2many:
            failures.append(f"many2many official keyboard commit channel is incomplete: {marker}")
    for retired in ("upstream-gap: m2m-enter-with-keyword",):
        if retired in many2many:
            failures.append(f"many2many records a retired keyboard gap note: {retired}")
    if "resolveProfessionalMany2oneDisplayValue(props.field)" not in many2one or "resolveProfessionalMany2oneDisplayValue" not in model:
        failures.append("many2one input does not consume the authoritative projected display value")
    if "resolveProfessionalMany2oneQueryKeyword(props.field)" not in many2one or "resolveProfessionalMany2oneQueryKeyword" not in model:
        failures.append("many2one input does not consume the runtime search keyword channel")
    for marker in ("<TDesignSelect", "v-native-control-projection", "panelBottomContent", ":popup-visible=", ":input-value="):
        if marker not in relation_field:
            failures.append(f"ScRelationField does not delegate to the official select driver: {marker}")
    for retired in ("TDesignAutoComplete", "ScPopover", 'role="listbox"', "activeIndex", "@keydown", "as unknown as Event"):
        if retired in relation_field:
            failures.append(f"ScRelationField retains a retired hand-written interaction: {retired}")
    if ".many2one-action:hover" in many2one or ".many2one-action {\n  min-height:" in many2one:
        failures.append("many2one lifecycle commands override shared ScButton presentation")
    if "<button" in many2one:
        failures.append("many2one panel actions must not regress to a private button element")
    # Bind loading checks to the readonly block. A matching editable sibling
    # must not conceal a missing readonly hydration gate.
    readonly_loading_blocks = re.findall(
        r"<ScInlineState\b([^>]*\bdata-readonly-relation-loading\b[^>]*)/>",
        x2many,
    )
    if not readonly_loading_blocks or any(
        'v-else-if="adapter.isOne2manyHydrating(field.name)"' not in block
        or 'state="loading"' not in block
        for block in readonly_loading_blocks
    ):
        failures.append("readonly one2many loading semantics are incomplete: readonly hydration block")
    for marker in (
        'const one2manyHydrating = reactive<Record<string, boolean>>({})',
        'function prepareVisibleOne2manyHydration()',
        'one2manyHydrating[name] = true',
        'one2manyHydrating[name] = false',
        'finally',
    ):
        if marker not in relationship_fields:
            failures.append(f"one2many hydration lifecycle is incomplete: {marker}")
    if "entry?.canCreate === true && entry.inlineCreate?.enabled" not in relation_descriptor:
        failures.append("relation inline-create authority does not fail closed")
    if "if (ttype === 'many2many')" in relation_descriptor:
        failures.append("many2many inline-create retains a frontend default-allow fallback")
    if "!label || !key || !isFieldWritable(name, key) || !Array.isArray(context.formData[name])" not in form_state:
        failures.append("many2many quick-create handler does not independently fail closed")
    if "fallbackMap: Record<string, string>" in action_presentation or "res.partner.category" in action_presentation:
        failures.append("many2many quick-create retains frontend field/model inference")
    if (
        "await execute(fieldName, options.occurrenceKey, label, owns)" not in relationship_navigation
        or "if (!option || !owns()) return false;" not in relationship_navigation
    ):
        failures.append("many2one quick-create handler does not fail closed")
    for marker in (
        "const source = relationSearchSource(name, relationSearchDialog.occurrenceKey);",
        "if (!source) return [];",
        "fieldOccurrenceDecision(name, widgetId) !== 'writable'",
        "const descriptor = relationOccurrenceDescriptor(name, widgetId);",
        "if (relationEntry(descriptor)?.canRead !== true) return;",
    ):
        if marker not in relationships:
            failures.append(f"relation search read authority is incomplete: {marker}")
    modal_source = relationships.partition("function relationSearchSource(")[2].partition("function relationSearchScope(")[0]
    if "if (!model || entry?.canRead !== true) return null;" not in modal_source:
        failures.append("relation search rows retain fail-open read authority")
    compact_form_state = "".join(form_state.split())
    selection_entry = "functionsetRelationIds(name:string,ids:number[],occurrenceKey?:string){"
    if selection_entry + "if(!isFieldWritable(name,occurrenceKey))return;" not in compact_form_state:
        failures.append("relation selection write authority is incomplete: setRelationIds")
    # Opening an existing relation is a read command and returns before the
    # write gate. The exact prefix permits only normalization and that command;
    # clear/select/create and any mutation must remain after occurrence authority.
    readonly_open_prefix = (
        "functionsetMany2oneField(name:string,descriptor:FieldDescriptor|undefined,"
        "value:string,occurrenceKey?:string){constnormalized=String(value||'').trim();"
        "if(normalized===MANY2ONE_OPEN_RECORD_OPTION){"
        "voidcontext.openRelationRecordForm(name,descriptor);return;}"
        "if(!isFieldWritable(name,occurrenceKey))return;"
    )
    if readonly_open_prefix not in compact_form_state:
        failures.append("relation selection write authority is incomplete: readonly open must return before the occurrence write gate")
    # The many2one search channel checks write authority before it reads the
    # keyword, and it keeps the two projections separate: the stored keyword is
    # the exact typed text that owns the controlled Select input, while the
    # trimmed request key is derived from it. Normalizing in place would delete a
    # character that is still being typed.
    if (
        "if(!isFieldWritable(name,occurrenceKey))return;"
        "consttypedKeyword=resolveProfessionalMany2oneSearchInput(value);"
        "constkeyword=resolveProfessionalMany2oneQueryKey(value);"
    ) not in compact_form_state:
        failures.append(
            "relation selection write authority is incomplete: "
            "if(!isFieldWritable(name,occurrenceKey))return;const keyword="
        )
    if (
        "functionsetMany2oneOption(name:string,option:RelationOption,occurrenceKey?:string){if(!isFieldWritable(name,occurrenceKey))return;" not in compact_form_state
        or "setMany2oneOption(field, item, relationSearchDialog.occurrenceKey)" not in relationships
        or "recordFormStateRuntime.setMany2oneOption(...args)" not in page
        or "constcanonical=context.canonicalFieldWritable?.(name);" not in compact_form_state
        or "canonicalFieldWritable," not in page
    ):
        failures.append("relation search selection does not delegate to canonical write authority")
    if (
        "return isFieldWritable(name, key) &&" not in form_state
        or "context.executeRelationQuickCreate?.(name, key, label, owns)" not in form_state
        or "setRelationIds(name, [...context.relationIds(name), option.id], key);" not in form_state
    ):
        failures.append("professional many2many create handler does not require field write authority")
    if (
        "dependencies.quickCreateMany2manyTag(fieldName, { keyword, occurrenceKey })" not in action_presentation
        or "=> quickCreateMany2manyTag(...args)" not in page
        or "props.adapter.quickCreateRelationMany?.(props.field.name, keyword, props.field.key)" not in many2many
        or "createContractFormRecord" in action_presentation
    ):
        failures.append("professional many2many create must delegate to the shared record form handler")
    for forbidden in ("payment.request", "project.project", "action_id", "menu_id", "付款", "项目"):
        if forbidden in component or forbidden in many2one or forbidden in model or forbidden in relation_field:
            failures.append(f"relation family contains forbidden product special case {forbidden}")
    return failures


def main() -> int:
    failures = validate()
    if failures:
        print("[frontend_professional_relation_field_guard] FAIL")
        for failure in failures:
            print(f" - {failure}")
        return 1
    print("[frontend_professional_relation_field_guard] PASS relation_types=2 readonly_hydration=field_scoped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
