#!/usr/bin/env python3
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT_RE = re.compile(r"//[^\n]*")


def _compact(text: str) -> str:
    """Bind an assertion to statements, not to layout or comments.

    A handler body may be re-wrapped across lines or gain a comment without
    changing behaviour (a search-keyword handler was reformatted exactly that
    way). Dropping comments first keeps the binding statement-level: a
    commented-out guard still disappears and fails the assertion, while an
    unrelated comment no longer breaks it.
    """
    text = _BLOCK_COMMENT_RE.sub("", text)
    text = _LINE_COMMENT_RE.sub("", text)
    return re.sub(r"\s+", "", text)


def validate(read_text=lambda path: (ROOT / path).read_text(encoding="utf-8")) -> list[str]:
    failures: list[str] = []
    component = read_text("frontend/apps/web/src/components/professional-fields/ProfessionalBaseFieldControl.vue")
    html_editor = read_text("frontend/apps/web/src/components/editor/RestrictedHtmlEditor.vue")
    model = read_text("frontend/apps/web/src/components/professional-fields/professionalBaseFieldModel.ts")
    section = read_text("frontend/apps/web/src/components/template/FormSection.vue")
    renderer = read_text("frontend/apps/web/src/pages/contractForm/canonicalFormRenderer.ts")
    registry = read_text("frontend/apps/web/src/app/presentation/professionalComponentRegistry.ts")
    form_state = read_text("frontend/apps/web/src/pages/contractForm/useRecordFormState.ts")
    action_presentation = read_text("frontend/apps/web/src/pages/contractForm/useRecordActionPresentation.ts")
    for field_type in ("char", "text", "html", "integer", "float", "date", "datetime", "boolean", "selection"):
        if f"'{field_type}'" not in model:
            failures.append(f"base field model missing {field_type}")
    for marker in (
        'data-professional-field-family="base"', ":data-professional-field-type", ":data-control-kind",
        ":data-presentation-mode", ":data-render-profile", ":data-control-state", 'name="readonly"', "hasReadonlyOverride",
        ":deep([data-semantic-component='ScDateField'])", "width: 100%;",
    ):
        if marker not in component:
            failures.append(f"professional base field missing marker {marker}")
    if "padding-inline: calc(var(--sc-component-input-padding-x) * 1px);" in component:
        failures.append("professional base field must not duplicate primitive inline padding on ScInput")
    html_field_branch = component.split('<RestrictedHtmlEditor', 1)[1].split('/>', 1)[0] if '<RestrictedHtmlEditor' in component else ''
    for marker in (
        ':id="controlId"', ':required="field.required"', ':invalid="field.invalid"',
        ':described-by="describedBy"', ':placeholder="placeholder"',
    ):
        if marker not in html_field_branch:
            failures.append(f"professional html field does not pass through {marker}")
    field_branches = {
        "boolean": component.split('<ScCheckbox', 1)[1].split('/>', 1)[0] if '<ScCheckbox' in component else '',
        "text": component.split('<ScTextarea', 1)[1].split('/>', 1)[0] if '<ScTextarea' in component else '',
        "number": component.split('<ScNumberInput', 1)[1].split('/>', 1)[0] if '<ScNumberInput' in component else '',
        "input": component.split('<ScInput', 1)[1].split('/>', 1)[0] if '<ScInput' in component else '',
    }
    for field_type, markers in {
        "boolean": (':id="controlId"', ':required="field.required"', ':invalid="field.invalid"', ':described-by="describedBy"'),
        "text": (':id="controlId"', ':required="field.required"', ':status="field.invalid ? \'error\' : \'default\'"', ':described-by="describedBy"'),
        "number": (':id="controlId"', ':required="field.required"', ':invalid="field.invalid"', ':described-by="describedBy"'),
        "input": (':id="controlId"', ':required="field.required"', ':described-by="describedBy"'),
    }.items():
        for marker in markers:
            if marker not in field_branches[field_type]:
                failures.append(f"professional {field_type} field does not pass through {marker}")
    if ":aria-required=" in field_branches["input"]:
        failures.append("professional input must declare required through the native control")
    for marker in (
        ':id="id"', 'role="textbox"', 'aria-multiline="true"',
        ':aria-required="required ? \'true\' : undefined"',
        ':aria-invalid="invalid ? \'true\' : undefined"',
        ':aria-describedby="describedBy"', ':data-placeholder="placeholder || copy.placeholder"',
    ):
        if marker not in html_editor:
            failures.append(f"restricted html editor missing control semantics {marker}")
    if "<ProfessionalBaseFieldControl" not in section or "isProfessionalBaseFieldCandidate" not in section:
        failures.append("FormSection does not route through the professional base field family")
    for marker in (
        'class="native-date-range__control"',
        'class="native-date-range__label"',
        'aria-label="开始日期"',
        'aria-label="结束日期"',
        'placeholder="请输入开始日期"',
        'placeholder="请输入结束日期"',
        "dateRangeEndControlId(field)",
    ):
        if marker not in section:
            failures.append(f"date range accessibility missing marker {marker}")
    if "ProfessionalBaseFieldControl" not in registry or "rendererByFieldType[fieldType]" not in registry:
        failures.append("component registry does not authorize the professional base field renderer")
    for marker in ("presentationMode: field.presentationMode", "renderProfile: field.renderProfile"):
        if marker not in renderer:
            failures.append(f"canonical renderer missing profile projection {marker}")
    compact_form_state = _compact(form_state)
    for marker in (
        "const setBooleanField=(name:string,checked:boolean,occurrenceKey?:string)=>{if(!isFieldWritable(name,occurrenceKey))return;",
        "const queryMany2oneInline=(name:string,_descriptor:FieldDescriptor|undefined,value:string,occurrenceKey?:string)=>{if(!isFieldWritable(name,occurrenceKey))return;",
        "const setSelectionField=(name:string,value:string,occurrenceKey?:string)=>{if(!isFieldWritable(name,occurrenceKey))return;",
        "const setTextField=(name:string,value:string|Record<string,unknown>,occurrenceKey?:string)=>{if(!isFieldWritable(name,occurrenceKey))return;",
    ):
        # Whitespace-normalized on both sides: the assertion still requires the
        # declaration signature to be immediately followed by the fail-closed
        # guard as the first statement of the body.
        if _compact(marker) not in compact_form_state:
            failures.append(f"base field handler does not fail closed: {marker}")
    if "setTechnicalCompanionTextField(filenameField, payload.fileName);" not in action_presentation:
        failures.append("binary filename companion does not use its narrow technical write path")
    if "setTextField(filenameField, payload.fileName);" in action_presentation:
        failures.append("binary filename companion bypasses the technical write path")
    for forbidden in ("payment.request", "project.project", "action_id", "menu_id", "付款", "项目"):
        if forbidden in component or forbidden in model:
            failures.append(f"base field family contains forbidden product special case {forbidden}")
    return failures


def main() -> int:
    failures = validate()
    if failures:
        print("[frontend_professional_base_field_guard] FAIL")
        for failure in failures:
            print(f" - {failure}")
        return 1
    print("[frontend_professional_base_field_guard] PASS fields=9")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
