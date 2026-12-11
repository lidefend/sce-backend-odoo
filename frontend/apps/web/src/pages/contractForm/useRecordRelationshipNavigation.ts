/* eslint-disable @typescript-eslint/no-explicit-any */
import type { FieldDescriptor } from '@sc/schema';
import { contractGapError } from '../../app/contract/contractGap';
import { currentContextEpoch } from '../../app/contextEpoch';
import { resolveRecordOpenTarget } from '../../app/runtime/recordEntryContract';
import { buildPageRouteTarget } from '../../app/contracts/v2/pageEntry';

type NavigationDependencies = Record<string, any>;

export function useRecordRelationshipNavigation(dependencies: NavigationDependencies) {
  const { actionId, captureRelationRequest, createContractFormRecord, effectiveFieldDescriptor, fetchRelationOptions, formData, menuId: parentMenuId, nativeFieldSubview, selectOne2manySubview, model, normalizeFieldValue, one2manyRelationModel, openRelationCreateDialog, pickContractNavQuery, queryRelationOptions, recordId: parentRecordId, relationCreateMode, relationEntry, relationIds, relationInlineCreate, relationKeyword, relationModel, relationUiLabel, route, router, sanitizeUiErrorMessage, setMany2oneOption, validationErrors } = dependencies;
  async function ensureRelationFieldDescriptors(name: string) {
    const relation = one2manyRelationModel(name);
    if (!relation) return;
    const descriptor = effectiveFieldDescriptor?.(name);
    if (relationEntry(descriptor)?.canRead !== true) return;
    const subview = selectOne2manySubview(descriptor?.subview, nativeFieldSubview(name));
    if (!subview || !subview.fields || typeof subview.fields !== 'object') {
      throw contractGapError({ kind: 'contract_defect', missing: `subview.${name}.fields`,
        requiredDeclarationLayer: 'P0:smart_core:embedded_native_field_projection',
      }, `明细 ${name} 缺少当前子视图的字段描述`);
    }
  }

  async function openRelationCreateForm(
    fieldName: string,
    descriptor?: FieldDescriptor,
    options: { restoreSearchOnCancel?: boolean; ownsSelection?: () => boolean } = {},
  ) {
    const relation = String((descriptor as Record<string, unknown> | undefined)?.relation || '').trim();
    if (!relation) return;
    const mode = relationCreateMode(descriptor);
    if (mode === 'none') {
      validationErrors.value = [relationUiLabel(descriptor, 'missing_create_entry')];
      return;
    }
    if (mode === 'quick') {
      const currentKeyword = relationKeyword(fieldName).trim();
      if (!currentKeyword) {
        validationErrors.value = [relationUiLabel(descriptor, 'missing_name', relationUiLabel(descriptor, 'quick_create_prompt', '请先输入要新增的名称'))];
        return;
      }
      await quickCreateRelation(fieldName, descriptor, currentKeyword);
      return;
    }
    const entry = relationEntry(descriptor);
    const relationActionId = entry?.actionId || null;
    const relationSceneKey = String(entry?.sceneKey || '').trim();
    if (!relationActionId || !relationSceneKey) {
      validationErrors.value = [relationUiLabel(descriptor, 'missing_page_entry')];
      return;
    }
    const defaultQuery = Object.entries(entry?.defaultVals || {}).reduce<Record<string, unknown>>((acc, [key, value]) => {
      if (!key) return acc;
      acc[`default_${key}`] = value;
      return acc;
    }, {});
    Object.entries(entry?.defaultFromFields || {}).forEach(([targetField, sourceFieldRaw]) => {
      const sourceField = String(sourceFieldRaw || '').trim();
      if (!targetField || !sourceField) return;
      const value = normalizeFieldValue(sourceField, formData[sourceField]);
      if (value === undefined || value === null || value === '') return;
      defaultQuery[`default_${targetField}`] = value;
    });
    const nextQuery = {
      ...defaultQuery,
      render_profile: 'create',
    };
    if (mode === 'dialog') {
      const ownsCreateResult = captureRelationRequest('relation-create-dialog');
      const nonce = window.crypto.randomUUID();
      const dialogRoute = router.resolve(buildPageRouteTarget(relationSceneKey, {
          ...nextQuery,
          relation_create_mode: 'dialog',
          relation_dialog_nonce: nonce,
          relation_return_field: fieldName,
          relation_return_model: model.value,
      }) as never);
      openRelationCreateDialog({
        title: relationUiLabel(descriptor, 'create_and_edit', `新建${String((descriptor as Record<string, unknown>)?.string || '')}`),
        src: new URL(dialogRoute.href, window.location.origin).toString(),
        nonce,
        fieldName,
        parentModel: model.value,
        relationModel: relation,
        restoreSearchOnCancel: Boolean(options.restoreSearchOnCancel),
        ownsSelection: () => ownsCreateResult() && (options.ownsSelection?.() ?? true),
      });
      return;
    }
    const returnUrl = `${window.location.pathname}${window.location.search}`;
    const ownsNavigation = captureRelationRequest('relation-navigation');
    try {
      await router.push(buildPageRouteTarget(relationSceneKey, {
          ...nextQuery,
          return_url: encodeURIComponent(returnUrl),
          return_field: fieldName,
          return_model: model.value,
          return_action_id: actionId.value || undefined,
          return_menu_id: parentMenuId.value || undefined,
      }) as never);
    } catch (err) {
      if (!ownsNavigation()) return;
      validationErrors.value = [sanitizeUiErrorMessage(err instanceof Error ? err.message : err, relationUiLabel(descriptor, 'create_page_failed'))];
    }
  }

  function currentRelationRecordId(fieldName: string) {
    const id = Number(relationIds(fieldName)[0] || 0);
    return Number.isFinite(id) && id > 0 ? Math.trunc(id) : 0;
  }

  function canOpenRelationRecord(fieldName: string, recordId: number, descriptor?: FieldDescriptor) {
    const relation = relationModel(fieldName);
    const entry = relationEntry(descriptor);
    return Boolean(relation && Number.isFinite(recordId) && recordId > 0
      && entry?.canRead === true && entry?.canOpen === true);
  }

  function canOpenRelationRecordForm(fieldName: string, descriptor?: FieldDescriptor) {
    return canOpenRelationRecord(fieldName, currentRelationRecordId(fieldName), descriptor);
  }

  async function openRelationRecord(fieldName: string, recordId: number, descriptor?: FieldDescriptor) {
    const relation = relationModel(fieldName);
    const entry = relationEntry(descriptor);
    if (!relation || !Number.isFinite(recordId) || recordId <= 0) return;
    if (entry?.canRead !== true || entry?.canOpen !== true) {
      validationErrors.value = [relationUiLabel(descriptor, 'missing_read_entry')];
      return;
    }
    const relationActionId = entry?.actionId || null;
    const menuId = entry?.menuId || 0;
    const relationSceneKey = String(entry?.sceneKey || '').trim();
    if (!relationSceneKey) {
      validationErrors.value = [relationUiLabel(descriptor, 'missing_read_entry')];
      return;
    }
    const nextQuery = pickContractNavQuery(route.query as Record<string, unknown>, {
      action_id: relationActionId || undefined,
      menu_id: menuId || undefined,
      view_mode: 'form',
    });
    const returnUrl = `${window.location.pathname}${window.location.search}`;
    const ownsNavigation = captureRelationRequest('relation-navigation');
    try {
      const target = resolveRecordOpenTarget({
        model: relation,
        recordId,
        entryIntent: entry?.entryIntent || 'open',
        modelWriteAuthority: entry?.modelWriteAuthority ?? null,
        sceneKey: relationSceneKey,
        actionId: relationActionId || undefined,
        menuId: menuId || undefined,
        carryQuery: {
          ...nextQuery,
          return_url: encodeURIComponent(returnUrl),
          return_field: fieldName,
          return_model: model.value,
          return_record_id: parentRecordId.value || undefined,
          return_action_id: actionId.value || undefined,
          return_menu_id: parentMenuId.value || undefined,
        },
      });
      if (target) await router.push(target as never);
    } catch (err) {
      if (!ownsNavigation()) return;
      validationErrors.value = [sanitizeUiErrorMessage(err instanceof Error ? err.message : err, relationUiLabel(descriptor, 'open_record_failed'))];
    }
  }

  async function openRelationRecordForm(fieldName: string, descriptor?: FieldDescriptor) {
    await openRelationRecord(fieldName, currentRelationRecordId(fieldName), descriptor);
  }

  async function quickCreateRelation(
    fieldName: string,
    descriptor: FieldDescriptor | undefined,
    label: string,
    options: { stayInDialog?: boolean; ownsDialog?: () => boolean } = {},
  ) {
    const relation = String((descriptor as Record<string, unknown> | undefined)?.relation || '').trim();
    if (!relation) return;
    const entry = relationEntry(descriptor);
    const inline = relationInlineCreate(descriptor);
    if (entry?.canCreate !== true || !inline.enabled || !inline.createOnNoMatch) return;
    const ownsRequest = captureRelationRequest(`quick-create:${fieldName}`);
    const contextEpoch = currentContextEpoch();
    const isCurrent = () => ownsRequest()
      && currentContextEpoch() === contextEpoch
      && relationModel(fieldName) === relation
      && (options.ownsDialog?.() ?? true);
    if (!isCurrent()) return;
    try {
      const lookup = await fetchRelationOptions(fieldName, label);
      if (!isCurrent()) return;
      if (!lookup?.isCurrent()) {
        validationErrors.value = [relationUiLabel(descriptor, 'quick_create_failed', '当前候选查询未完成，请重试')];
        return;
      }
      const existing: import('./types').RelationOption[] = lookup.options;
      const currentDescriptor = effectiveFieldDescriptor(fieldName);
      const currentEntry = relationEntry(currentDescriptor);
      const currentInline = relationInlineCreate(currentDescriptor);
      if (currentEntry?.canCreate !== true || !currentInline.enabled || !currentInline.createOnNoMatch) return;
      const exact = existing.find((item) => item.label.trim().toLowerCase() === label.trim().toLowerCase());
      if (exact) {
        setMany2oneOption(fieldName, exact);
        return;
      }
      const vals: Record<string, unknown> = { ...currentEntry.defaultVals, [currentInline.nameField]: label };
      const created = await createContractFormRecord({ model: relation, vals });
      if (!isCurrent() || !lookup.isCurrent()) return;
      const id = Number(created?.id || 0);
      if (Number.isFinite(id) && id > 0) {
        const option = { id: Math.trunc(id), label };
        setMany2oneOption(fieldName, option);
        if (!options.stayInDialog) await queryRelationOptions(fieldName, label);
      }
    } catch (err) {
      if (!isCurrent()) return;
      const message = sanitizeUiErrorMessage(err instanceof Error ? err.message : err, relationUiLabel(descriptor, 'quick_create_failed'));
      validationErrors.value = [message];
    }
  }

  return { ensureRelationFieldDescriptors, openRelationCreateForm, currentRelationRecordId, canOpenRelationRecord, canOpenRelationRecordForm, openRelationRecord, openRelationRecordForm, quickCreateRelation };
}
