#!/usr/bin/env python3
"""Guard the shared detail/form product baseline without encoding business-specific fields."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "frontend/apps/web/src"


def read(relative: str) -> str:
    return (WEB / relative).read_text(encoding="utf-8")


def require(source: str, token: str, label: str) -> None:
    if token not in source:
        raise SystemExit(f"[frontend_detail_form_productization_guard] FAIL {label}: missing {token}")


page = read("pages/ContractFormPage.vue")
header = read("pages/contractForm/ContractFormProductHeader.vue")
canvas = read("pages/contractForm/ContractFormNativeCanvas.vue")
fields = read("components/template/FormSection.vue")
debug = read("config/debug.ts")
identity = read("app/pageIdentityAdapters.ts")
relations = read("pages/contractForm/useRecordFormFieldSchemas.ts")
actions = read("pages/contractForm/headerActionPresentation.ts")
settings = read("pages/contractForm/CurrentFormFieldSettingsPanel.css")
field_value = read("components/FieldValue.vue")
x2many = read("components/template/X2ManyRelationRenderer.vue")
professional_m2m = read("components/professional-fields/ProfessionalManyToManySelect.vue")

driver_tag = re.search(r"<ContractFormDriverHost\b[^>]*", page)
require(driver_tag.group() if driver_tag else "", 'v-if="!showCurrentFormFieldConfigScope"', "canonical product renderer")
profile_call = re.search(r"resolveRequestedContractRenderProfile\(\{([^}]+)\}\)", page)
profile_args = profile_call.group(1) if profile_call else ""
require(profile_args, "routeName: route.name", "explicit detail route identity")
require(profile_args, "recordId: recordId.value", "explicit detail record identity")
require(page, ":mode=\"renderProfile\"", "form mode projection")
require(page, ":dirty=\"hasChanges\"", "dirty-state projection")
require(page, "node.type === 'header' && !showCurrentFormFieldConfigScope.value", "duplicate native header suppression")
require(header, "aria-label=\"页面模式与保存状态\"", "mode and save-state semantics")
require(header, "有未保存修改（${changedFieldCount} 项）", "dirty feedback")
require(header, ':disabled="busy"', "busy workflow control is not interactive")
require(header, ':readonly="statusbar.readonly"', "readonly workflow is not interactive")
require(canvas, "填写业务信息", "create guidance")
require(canvas, "编辑业务信息", "edit guidance")
require(canvas, "showDefaultSectionTitle || mode === 'create'", "no redundant edit guidance above real sections")
require(fields, "field-state--required", "required-state label")
if '>只读</span>' in fields:
    raise SystemExit("[frontend_detail_form_productization_guard] FAIL generic readonly label must not repeat field state")
require(fields, ':data-field-state="fieldState(field)"', "machine-readable readonly state")
require(fields, "v-else-if=\"fieldConfigEditable\"", "field label editor isolation")
require(fields, "const displayFields = computed(() => props.fields)", "preserve contract field visibility for empty values")
require(fields, "field.type === 'one2many'", "readonly detail collection empty-state preservation")
require(fields, "displayFields.length || fieldSelectionMode || fieldConfigEditable || slots.action\"", "empty readonly card suppression")
require(identity, "normalizedFieldName === 'display_name'", "concise contract identity preference")
require(relations, "value:[Math.trunc(id),label]", "authorized relation label projection")
require(actions, ".filter((action) => !action.destructive).slice(0, 1)", "single direct action hierarchy")
statusbar_style = re.search(r"\.native-statusbar--header\s*\{([^}]+)\}", header)
statusbar_rules = statusbar_style.group(1) if statusbar_style else ""
require(statusbar_rules, "flex-wrap: wrap", "workflow controls wrap within the header")
require(statusbar_rules, "max-width: 100%", "workflow controls respect the available width")
require(canvas, "behavior: 'auto'", "deterministic sticky anchor navigation")
require(settings, ".contract-form-field-search-item span", "designer field label containment")
require(settings, "overflow-wrap: anywhere", "designer field label wrapping")
require(field_value, "class=\"field-value\"", "readonly value containment")
require(x2many, "<ProfessionalManyToManySelect", "professional many2many delegation")
require(professional_m2m, 'v-else-if="field.readonly" class="m2m-readonly"', "readonly many2many facts")
native_tree = read("components/template/NativeFormTreeRenderer.vue")
native_bridge = read("pages/contractForm/canonicalNativeFormBridge.ts")
require(native_bridge, "tier: action.tier", "canonical action tier projection")
require(native_tree, "'data-action-tier': String(action.tier", "native primary action evidence")
object_task_page = read("pages/contractForm/ObjectTaskPage.vue")
require(object_task_page, ".object-task-page__current-task-actions {\n    position: fixed;", "mobile task priority")
require(object_task_page, "grid-template-columns: repeat(2, minmax(0, 1fr));", "mobile summary density")
require(object_task_page, "import ScInlineState", "professional feedback component")
require(object_task_page, 'data-floorplan-region="supplementary-input"', "supplementary input region")
require(object_task_page, 'data-supplementary-presentation="direct"', "supplementary inputs remain directly visible")
require(object_task_page, 'data-floorplan-region="overflow-context"', "overflow context disclosure")
require(object_task_page, 'data-contract-classification-gap="unclassified-readonly-fields"', "unclassified readonly visibility boundary")

if "import.meta.env.DEV ||" in debug:
    raise SystemExit("[frontend_detail_form_productization_guard] FAIL development mode still exposes HUD")
if '<FinancialRelationshipWorkspace v-if="financialWorkspace"' in page:
    raise SystemExit("[frontend_detail_form_productization_guard] FAIL edit route still renders readonly workspace first")
if "showContinueProcessing" in page or "continueProcessingLabel" in page:
    raise SystemExit("[frontend_detail_form_productization_guard] FAIL frontend still infers continue-processing authority")

print("[frontend_detail_form_productization_guard] PASS")
