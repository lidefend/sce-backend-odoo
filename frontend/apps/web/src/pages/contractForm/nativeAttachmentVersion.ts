import { isRecordRowVersion } from '../../../../../packages/schema/src/recordWriteWire';
import type { readRecord } from '../../api/data';
import { canonicalIntentRequestValue } from '../../api/intentRequestIdentity';
import { currentContextEpoch } from '../../app/contextEpoch';

type ScopeOptions = {
  readContext: () => Record<string, unknown>;
  surface: () => string;
};

type Target = { model: string; res_id: number };

export function attachmentParentScope(options: ScopeOptions) {
  const context = canonicalIntentRequestValue(options.readContext()) as Record<string, unknown>;
  return { context, identity: JSON.stringify([options.surface(), currentContextEpoch(), context]) };
}

export function captureAttachmentMutationScope(options: ScopeOptions & { declaration: () => unknown }) {
  const scope = attachmentParentScope(options);
  const declaration = options.declaration();
  const declared = JSON.stringify(canonicalIntentRequestValue(declaration));
  return {
    ...scope, declaration,
    isCurrent: () => scope.identity === attachmentParentScope(options).identity
      && declared === JSON.stringify(canonicalIntentRequestValue(options.declaration())),
  };
}

type ParentScope = ReturnType<typeof attachmentParentScope>;

export const attachmentParentReturnFields = ['id'] as const;

export function createNativeAttachmentVersions() {
  const active = new Set<string>();
  let baseline: { key: string; token: string; field: string } | null = null;
  let generation = 0;
  const keyFor = (scope: ParentScope, target: Target) => JSON.stringify([scope.identity, target.model, target.res_id]);

  function invalidate() {
    generation += 1;
    baseline = null;
  }

  function observeRecord(scope: ParentScope, target: Target, version: { token: string; field: string }) {
    const key = keyFor(scope, target);
    if (baseline?.key === key && baseline.token === version.token && baseline.field === version.field) return;
    invalidate();
    if (!active.has(key)) baseline = { key, ...version };
  }

  function begin(scope: ParentScope, target: Target) {
    const key = keyFor(scope, target);
    if (active.has(key)) throw new Error('当前记录正在更新附件，请稍后再试。');
    active.add(key);
    const capturedGeneration = generation;
    const current = () => capturedGeneration === generation;
    function forget() {
      if (current() && baseline?.key === key) baseline = null;
    }
    function remember(field: string, token: string) {
      if (current()) baseline = { key, token, field };
    }
    async function readVersion(
      read: typeof readRecord, field: string, owns: () => boolean, invalidMessage: string,
    ) {
      if (!current() || !owns()) return null;
      if (baseline?.key === key && baseline.field === field) return baseline.token;
      const { records } = await read({ model: target.model, ids: [target.res_id], fields: ['id', field], context: scope.context });
      if (!current() || !owns()) return null;
      const row = records?.[0];
      const token = row?.[field];
      if (records?.length !== 1 || row?.id !== target.res_id || !isRecordRowVersion(token)) throw new Error(invalidMessage);
      remember(field, token);
      return token;
    }
    return { current, forget, remember, readVersion, release: () => active.delete(key) };
  }

  return { begin, observeRecord, invalidate };
}

export type NativeAttachmentVersions = ReturnType<typeof createNativeAttachmentVersions>;
