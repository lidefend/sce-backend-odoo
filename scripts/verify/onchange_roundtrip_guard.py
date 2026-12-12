#!/usr/bin/env python3
"""Guard onchange roundtrip is wired end-to-end (backend handler + frontend consumer)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / 'addons/smart_core/handlers/api_onchange.py'
FRONTEND_API = ROOT / 'frontend/apps/web/src/api/onchange.ts'
FORM_PATHS = [
    ROOT / 'frontend/apps/web/src/pages/ContractFormPage.vue',
    ROOT / 'frontend/apps/web/src/pages/contractForm/useRecordFormState.ts',
    ROOT / 'frontend/apps/web/src/pages/contractForm/onchangeNormalization.ts',
]


def _read(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(str(path))
    return path.read_text(encoding='utf-8')


def main() -> int:
    errors: list[str] = []
    try:
        backend = _read(BACKEND)
        api = _read(FRONTEND_API)
        form = '\n'.join(_read(path) for path in FORM_PATHS)
    except FileNotFoundError as exc:
        print('[FAIL] onchange_roundtrip_guard')
        print(f'- {exc}')
        return 1

    backend_markers = [
        'class ApiOnchangeHandler(BaseIntentHandler):',
        'INTENT_TYPE = "api.onchange"',
        'env_model.onchange(',
        'native_input if authority else values, applied_fields, fields_spec',
        '"patch": patch',
        '"modifiers_patch": modifiers_patch',
    ]
    for marker in backend_markers:
        if marker not in backend:
            errors.append(f'backend missing marker: {marker}')

    api_markers = [
        'export async function triggerOnchange(',
        "intent: 'api.onchange'",
        'changed_fields: params.changed_fields',
        'include_v2_patch: true',
        'rawBody as OnchangeResponse',
    ]
    for marker in api_markers:
        if marker not in api:
            errors.append(f'frontend api missing marker: {marker}')

    form_markers = [
        'function markFieldChanged(name: string) {',
        'context.changedFieldSet.add(key)',
        'function queueOnchange()',
        'onchangeRequests.currentIdentityKey()',
        'watch([onchangeSurfaceIdentity, () => formContractStore.value.loaded], ([surface]) => {\n'
        '  invalidateOne2manyRequests();\n'
        '  recordFormStateRuntime.adoptOnchangeSurface(surface);',
        'onContextEpochChange(() => {\n'
        '  invalidateOne2manyRequests();\n'
        '  recordFormStateRuntime.resetOnchange();',
        'childInteractionsPending: () => one2manyDefaultsPending.value',
        "onchangeRequests.begin('onchange')",
        'if (!ownsOnchangeDraft(ticket, draft)) return false;',
        'onchangeRequests.isCurrent(ticket) && matchesOnchangeDraft',
    ]
    for marker in form_markers:
        if marker not in form:
            errors.append(f'form missing marker: {marker}')

    apply = form.partition('  async function applyOnchangeRoundtrip(')[2]
    response = apply.find('await (context.requestOnchange || triggerOnchange)')
    ownership = apply.find('if (!ownsOnchangeDraft(ticket, draft)) return false;')
    normalize = apply.find('normalizeOnchangeResponse(response)')
    publish = apply.find('Object.entries(patch)')
    publish_status = apply.find('context.applyOnchangeWidgetStatus?.(widgetStatus)')
    if not 0 <= response < ownership < normalize < publish < publish_status:
        errors.append('onchange output must be checked for current draft ownership before publication')

    if errors:
        print('[FAIL] onchange_roundtrip_guard')
        for line in errors:
            print(f'- {line}')
        return 1

    print('[OK] onchange_roundtrip_guard')
    print(f'- backend: {BACKEND}')
    print(f'- frontend_api: {FRONTEND_API}')
    print(f'- form modules: {len(FORM_PATHS)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
