#!/usr/bin/env python3
"""Guard one2many inline edit wiring remains active in ContractFormPage."""

from __future__ import annotations

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
FORM_PATHS = [
    ROOT / 'frontend/apps/web/src/pages/ContractFormPage.vue',
    ROOT / 'frontend/apps/web/src/pages/contractForm/useContractFormPageState.ts',
    ROOT / 'frontend/apps/web/src/pages/contractForm/useOne2manyRuntime.ts',
    ROOT / 'frontend/apps/web/src/pages/contractForm/useRecordRelationshipFields.ts',
    ROOT / 'frontend/apps/web/src/pages/contractForm/useContractFormPageState.ts',
    ROOT / 'frontend/apps/web/src/pages/contractForm/one2manyUtils.ts',
    ROOT / 'frontend/apps/web/src/pages/contractForm/valueUtils.ts',
    ROOT / 'frontend/apps/web/src/pages/contractForm/onchangeNormalization.ts',
]
ENGINE = ROOT / 'frontend/apps/web/src/app/x2manyCommands.ts'
RELATION_RENDERER = ROOT / 'frontend/apps/web/src/components/template/X2ManyRelationRenderer.vue'
RELATION_CELL_EDITOR = ROOT / 'frontend/apps/web/src/components/template/One2ManyCellEditor.vue'
RELATION_ADAPTER = ROOT / 'frontend/apps/web/src/components/template/relationField.types.ts'

ONE2MANY_COLUMNS_CALL = re.compile(
    r'\b(?:props\.)?adapter\.one2manyColumns\(\s*(?:props\.)?field\.name\s*\)'
)


def _read(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(str(path))
    return path.read_text(encoding='utf-8')


def _has_one2many_columns_call(source: str) -> bool:
    return bool(ONE2MANY_COLUMNS_CALL.search(source))


def _detector_counterexample_errors() -> list[str]:
    errors: list[str] = []
    passing = [
        'adapter.one2manyColumns(field.name)',
        'props.adapter.one2manyColumns(props.field.name)',
    ]
    failing = [
        'adapter.visibleOne2manyRows(field.name)',
        'adapter.one2manyColumns(otherField.name)',
    ]
    if not all(_has_one2many_columns_call(source) for source in passing):
        errors.append('one2manyColumns detector rejects a supported invocation')
    if any(_has_one2many_columns_call(source) for source in failing):
        errors.append('one2manyColumns detector accepts a missing or mismatched invocation')
    return errors


def _editor_errors(source: str) -> list[str]:
    """Check each live editable branch independently, including relation helpers."""
    source = re.sub(r'<!--.*?-->', '', source, flags=re.S)
    template = source.partition('<script')[0]
    errors = []
    authority = {'column.readonly', '!adapter.one2manyCanInlineEdit(fieldName)'}
    for component, discriminator, policy in (
        ('NativeColorPicker', 'color_picker', 'color'),
        ('ScCheckbox', 'boolean', 'field'),
        ('ScSelect', 'many2one', 'field'),
        ('ScSelect', 'selection', 'field'),
        ('ScTextarea', 'section_and_note_text', 'field'),
        ('ScInput', 'v-else', 'field'),
        ('ScButton', 'toggleTag', 'relation'),
        ('ScRelationField', 'availableTags', 'relation'),
        ('ScRelationField', 'barcodeRelation', 'relation'),
        ('NativeRelationBarcodeScan', 'selectBarcode', 'relation'),
    ):
        tags = [tag for tag in re.findall(r'<' + component + r'\b(?:[^">]|"[^"]*")*>', template)
                if discriminator in tag]
        if len(tags) != 1:
            errors.append(f'{component} {discriminator}: missing or ambiguous editor')
            continue
        attrs = dict(re.findall(r':(disabled|readonly)="([^"]*)"', tags[0]))
        disabled = {term.strip() for term in attrs.get('disabled', '').split('||')}
        if policy == 'color':
            readonly = {term.strip() for term in attrs.get('readonly', '').split('||')}
            valid = readonly == authority and disabled == {'adapter.busy'}
        elif policy == 'relation':
            valid = disabled == {'!canEditRelation'}
        else:
            valid = disabled == authority | {'adapter.busy'}
        if not valid:
            errors.append(f'{component} {discriminator}: lost readonly, inline authority or busy guard')
    relation = ('const canEditRelation = computed(() => !props.column.readonly '
                '&& props.adapter.one2manyCanInlineEdit(props.fieldName) && !props.adapter.busy);')
    if relation not in ' '.join(source.split()):
        errors.append('relation editor must combine readonly, edit authority and busy state')
    return errors


def _editor_counterexamples(source: str) -> list[str]:
    """Removing any one restriction must fail even when other controls stay intact."""
    errors = []
    bindings = r':(?:readonly|disabled)="[^"]*"|const canEditRelation = computed\([^;]+;'
    terms = r'column\.readonly|adapter\.one2manyCanInlineEdit|adapter\.busy|canEditRelation'
    for binding in re.finditer(bindings, source):
        for term in re.finditer(terms, binding.group()):
            if binding.group().startswith('const ') and term.group() == 'canEditRelation':
                continue
            start = binding.start() + term.start()
            broken = source[:start] + 'removed' + source[start + len(term.group()):]
            if not _editor_errors(broken):
                errors.append(f'editor counterexample undetected at {start}: {term.group()}')
    return errors


def _creation_errors(files: dict[str, str]) -> list[str]:
    """Follow the key and the distinct no-control branch in their owning files."""
    required = {
        'renderer': (
            '@click="sectionCreateControls.length ? adapter.addOne2manyRow(field.name, control.key) '
            ': adapter.addOne2manyRow(field.name)"',
        ),
        'adapter': ('addOne2manyRow: (name: string, createControlKey?: string) => void;',),
        'presentation': (
            'addOne2manyRow: (fieldName: string, createControlKey?: string) => { '
            'if (!one2manyCanCreate(fieldName)) return; addOne2manyRow(fieldName, createControlKey);',
        ),
        'runtime': (
            'function addRow(name: string, createControlKey?: string)',
            'loadDefaults?: (fieldName: string, requestIsCurrent: () => boolean, createControlKey?: string)',
            'await params.loadDefaults(name, ownsRequest, createControlKey)',
        ),
        'page': (
            'addRow: addOne2manyRow,',
            'useRecordActionPresentation({',
            'loadDefaults: (fieldName, requestIsCurrent, createControlKey) => '
            'loadOne2manyCreateDefaults( fieldName, one2manyParentDraftRequest(), requestIsCurrent, createControlKey, )',
        ),
        'defaults': (
            'requestIsCurrent: () => boolean = () => true, createControlKey?: string)',
            'const control = createControlKey === undefined ? undefined : '
            'one2manyCreateControls(subview).find(option => option.key === createControlKey);',
            'if (createControlKey !== undefined && !control) throw',
            '...(fieldContext as Record<string, unknown> | undefined), ...control?.context',
            'defaultContractFormRecord)({ model, fields, context })',
        ),
    }
    errors = []
    for owner, checks in required.items():
        code = re.sub(r'<!--.*?-->|/\*.*?\*/|//[^\n]*', '', files[owner], flags=re.S)
        compact = re.sub(r'\s+', '', code)
        if owner == 'page':
            props = compact.partition('useRecordActionPresentation({')[2].partition('});')[0]
            if not re.search(r'(?:^|,)addOne2manyRow,', props):
                errors.append('presentation adapter missing runtime addRow')
        for check in checks:
            if re.sub(r'\s+', '', check) not in compact:
                errors.append(f'create control lost in {owner}: {check}')
    return errors


def _creation_counterexamples(files: dict[str, str]) -> list[str]:
    mutations = (
        ('renderer', 'field.name, control.key)', 'field.name)'),
        ('renderer', ': adapter.addOne2manyRow(field.name)', ': undefined'),
        ('adapter', ', createControlKey?: string', ''),
        ('presentation', ', createControlKey?: string', ''),
        ('presentation', 'addOne2manyRow(fieldName, createControlKey)', 'addOne2manyRow(fieldName)'),
        ('page', 'addRow: addOne2manyRow,', ''),
        ('page', ',addOne2manyRow,', ','),
        ('runtime', 'addRow(name: string, createControlKey?: string)', 'addRow(name: string)'),
        ('runtime', 'boolean, createControlKey?: string)', 'boolean)'),
        ('runtime', 'loadDefaults(name, ownsRequest, createControlKey)', 'loadDefaults(name, ownsRequest)'),
        ('page', 'requestIsCurrent, createControlKey) =>', 'requestIsCurrent) =>'),
        ('page', 'requestIsCurrent, createControlKey,', 'requestIsCurrent,'),
        ('defaults', ', createControlKey?: string', ''),
        ('defaults', 'option.key === createControlKey', 'true'),
        ('defaults', ', ...control?.context', ''),
        ('defaults', 'model, fields, context })', 'model, fields })'),
    )
    errors = []
    for owner, fragment, replacement in mutations:
        pattern = r'\s*'.join(map(re.escape, re.sub(r'\s+', '', fragment)))
        modified = re.sub(pattern, replacement, files[owner], count=1)
        if modified == files[owner] or not _creation_errors({**files, owner: modified}):
            errors.append(f'undetected create-control removal in {owner}: {fragment}')
    if not errors:
        print(f'- create control transfer counterexamples: {len(mutations)}')
    return errors


def main() -> int:
    errors = _detector_counterexample_errors()
    try:
        form = '\n'.join(_read(path) for path in FORM_PATHS)
        engine = _read(ENGINE)
        relation_renderer = _read(RELATION_RENDERER)
        relation_cell_editor = _read(RELATION_CELL_EDITOR)
        relation_adapter = _read(RELATION_ADAPTER)
        pages = ROOT / 'frontend/apps/web/src/pages'
        creation = {
            'renderer': relation_renderer, 'adapter': relation_adapter,
            'presentation': _read(pages / 'contractForm/useRecordActionPresentation.ts'),
            'page': _read(pages / 'ContractFormPage.vue'),
            'runtime': _read(pages / 'contractForm/useOne2manyRuntime.ts'),
            'defaults': _read(pages / 'contractForm/useRecordRelationshipFields.ts'),
        }
    except FileNotFoundError as exc:
        print('[FAIL] x2many_inline_edit_guard')
        print(f'- {exc}')
        return 1

    engine_markers = [
        'export function buildOne2ManyInlineCommands(params: {',
        "mode: 'onchange' | 'write';",
        "commands.push([0, params.mode === 'onchange' ? row.key! : 0, values]);",
        'commands.push([1, id, values]);',
        'commands.push([2, id]);',
    ]
    for marker in engine_markers:
        if marker not in engine:
            errors.append(f'engine missing marker: {marker}')

    form_markers = [
        'showOne2manyErrors: ref(false),',
        'const one2manyValidation = computed(() => collectOne2manyDraftValidation());',
        'function one2manyColumns(name: string): One2ManyColumn[] {',
        'export function one2manyColumnInputType(column: One2ManyColumn)',
        'function addRow(name: string, createControlKey?: string)',
        'function setRowField(fieldName: string, rowKey: string, column: One2ManyColumn, value: unknown)',
        'function removeRow(fieldName: string, rowKey: string)',
        'function restoreRow(fieldName: string, rowKey: string)',
        'function one2manyRowLabel(fieldName: string, row: One2ManyInlineRow) {',
        'export function one2manyRowStateLabel(row: One2ManyInlineRow)',
        'function one2manySummary(name: string) {',
        'export function isOne2manyEmptyValue(column: One2ManyColumn, value: unknown)',
        'function collectValidation()',
        'function one2manyRowErrors(fieldName: string, rowKey: string) {',
        'required: Boolean(descriptor?.required),',
        "params.mode || 'write'",
        "mode: 'onchange'",
    ]
    for marker in form_markers:
        if marker not in form:
            errors.append(f'form missing marker: {marker}')

    renderer_markers = [
        "v-else-if=\"field.type === 'one2many'\"",
        "adapter.one2manyCanCreate(field.name)",
        "<One2ManyCellEditor",
        "adapter.addOne2manyRow(field.name)",
        "adapter.one2manyCreateLabel(field.name, field.label)",
        "adapter.setOne2manyRowField(field.name, row._key, column",
        "adapter.removeOne2manyRow(field.name, row._key)",
        "props.adapter.one2manyRowErrors(name, row.key)",
        "adapter.restoreOne2manyRow(field.name, row.key)",
    ]
    for marker in renderer_markers:
        if marker not in relation_renderer:
            errors.append(f'relation_renderer missing marker: {marker}')
    if not _has_one2many_columns_call(relation_renderer):
        errors.append('relation_renderer missing one2manyColumns(field.name) invocation')

    if relation_renderer.count('<One2ManyCellEditor') != 2:
        errors.append('relation_renderer must reuse one cell editor for desktop and mobile')
    errors.extend(_editor_errors(relation_cell_editor))
    errors.extend(_editor_counterexamples(relation_cell_editor))
    errors.extend(_creation_errors(creation))
    errors.extend(_creation_counterexamples(creation))

    adapter_markers = [
        "one2manyCanCreate: (name: string) => boolean;",
        "one2manyCanInlineEdit: (name: string) => boolean;",
        "one2manyCreateLabel: (name: string, fieldLabel?: string) => string;",
        "addOne2manyRow: (name: string, createControlKey?: string) => void;",
        "setOne2manyRowField: (name: string, rowKey: string, column: RelationFieldColumn, value: unknown) => void;",
        "removeOne2manyRow: (name: string, rowKey: string) => void;",
        "restoreOne2manyRow: (name: string, rowKey: string) => void;",
    ]
    for marker in adapter_markers:
        if marker not in relation_adapter:
            errors.append(f'relation_adapter missing marker: {marker}')

    if errors:
        print('[FAIL] x2many_inline_edit_guard')
        for line in errors:
            print(f'- {line}')
        return 1

    print('[OK] x2many_inline_edit_guard')
    print(f'- form modules: {len(FORM_PATHS)}')
    print(f'- engine: {ENGINE}')
    print(f'- relation_renderer: {RELATION_RENDERER}')
    print(f'- relation_cell_editor: {RELATION_CELL_EDITOR}')
    print(f'- relation_adapter: {RELATION_ADAPTER}')
    print('- one2manyColumns detector counterexamples: 4')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
