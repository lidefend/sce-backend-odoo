import type { InjectionKey } from 'vue';
import type { FileUploadRequest, FileUploadResponse } from '@sc/schema';
import { inspectRecordWriteReceipt } from '../../../../../packages/schema/src/recordWriteWire';
import { ApiError } from '../../api/client';
import { readRecord } from '../../api/data';
import { uploadFile } from '../../api/files';
import { canonicalIntentRequestValue } from '../../api/intentRequestIdentity';
import { currentContextEpoch } from '../../app/contextEpoch';
import { isRecordRowVersion, type RecordWritePolicy } from './recordWriteProtocol';

type UploadEffect = 'attachment_only' | 'parent_link' | 'versioned_parent_link';
type AttachmentUploadResult = { id: number; name: string; effect?: UploadEffect; warning?: string };

function resolveUploadEffect(value: unknown): UploadEffect | undefined {
  if (value === undefined) return undefined;
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    const policy = value as Record<string, unknown>;
    if (policy.intent === 'file.upload' && policy.receipt_field === 'parent_record') {
      if (policy.effect === 'attachment_only' && policy.field === undefined && policy.version_policy === undefined) return policy.effect;
      if (policy.field === 'attachment_ids') {
        if (policy.effect === 'parent_link' && policy.version_policy === undefined) return policy.effect;
        if (policy.effect === 'versioned_parent_link' && policy.version_policy === 'recordVersionPolicy') return policy.effect;
      }
    }
  }
  throw new Error('当前表单的附件上传协议无效，请重新加载。');
}

export type UploadParentAttachment = (
  file: FileUploadRequest, ownsOperation: () => boolean,
) => Promise<AttachmentUploadResult | null>;

export const nativeFormAttachmentUpload: InjectionKey<{
  canUpload: () => boolean;
  upload: UploadParentAttachment;
}> = Symbol('native-form-attachment-upload');

export function createNativeAttachmentUpload(options: {
  declaration: () => unknown;
  recordPolicy: () => RecordWritePolicy | null;
  readContext: () => Record<string, unknown>;
  surface: () => string;
  read?: typeof readRecord;
  write?: typeof uploadFile;
}): UploadParentAttachment {
  const read = options.read ?? readRecord;
  const write = options.write ?? uploadFile;
  const returnFields = ['id'];
  let baseline: { identity: string; token: string } | null = null;
  let writing = false;

  function resolveScope() {
    const context = canonicalIntentRequestValue(options.readContext()) as Record<string, unknown>;
    const declaration = options.declaration();
    const identity = JSON.stringify({ surface: options.surface(), epoch: currentContextEpoch(),
      context, declaration: canonicalIntentRequestValue(declaration) });
    return { context, declaration, identity };
  }

  return async (file, ownsOperation) => {
    if (!ownsOperation()) return null;
    if (writing) throw new Error('正在上传另一份附件，请稍后再试。');
    const { identity: scope, context, declaration } = resolveScope();
    const effect = resolveUploadEffect(declaration);
    const policy = effect === 'versioned_parent_link' ? options.recordPolicy() : null;
    if (effect === 'versioned_parent_link' && !policy) throw new Error('当前表单缺少父记录版本协议。');
    const identity = JSON.stringify([scope, file.model, file.res_id, policy?.tokenField]);
    const stillOwned = () => ownsOperation() && scope === resolveScope().identity;
    async function readParentVersion(tokenField: string) {
      const { records } = await read({ model: file.model, ids: [file.res_id], fields: ['id', tokenField], context });
      if (!stillOwned()) return null;
      const row = records?.[0];
      const token = row?.[tokenField];
      if (records?.length !== 1 || row.id !== file.res_id || !isRecordRowVersion(token)) {
        throw new Error('无法读取当前父记录版本，请重新加载后再上传。');
      }
      baseline = { identity, token };
      return token;
    }

    writing = true;
    let receipt: FileUploadResponse;
    let previousVersion: string | null = null;
    try {
      if (policy) {
        previousVersion = baseline?.identity === identity ? baseline.token : await readParentVersion(policy.tokenField);
        if (!previousVersion || !stillOwned()) return null;
      }
      receipt = await write({ ...file, context,
        ...(previousVersion ? { if_match: previousVersion, return_fields: returnFields } : {}),
      });
    } catch (error) {
      if (policy && previousVersion && error instanceof ApiError && error.reasonCode === policy.conflictReasonCode) {
        baseline = null;
        if (stillOwned()) {
          try {
            if (!await readParentVersion(policy.tokenField)) return null;
          } catch {
            throw new Error('父记录已更新，但暂无法重新读取。请重新加载后再上传。');
          }
          throw new Error('父记录已更新，已重新读取版本。请重新选择附件上传。');
        }
      }
      throw error;
    } finally {
      writing = false;
    }
    if (!Number.isSafeInteger(receipt?.id) || receipt.id <= 0 || receipt.model !== file.model || receipt.res_id !== file.res_id) {
      throw new Error('附件上传回执与目标记录不一致，请核对附件列表。');
    }
    if (previousVersion) baseline = null;
    if (!stillOwned()) return { id: receipt.id, name: receipt.name, effect };
    const parent = receipt.parent_record;
    if (previousVersion) {
      const projection = parent?.effect === effect
        ? inspectRecordWriteReceipt({ ...parent, ids: [file.res_id] }, file.res_id, previousVersion, returnFields)
        : null;
      if (projection?.kind === 'available') baseline = { identity, token: projection.token };
      else return { id: receipt.id, name: receipt.name, effect, warning: '附件已上传，无法核对父记录的新版本，请重新加载。' };
    } else if (effect && (parent?.effect !== effect || parent.record_version !== undefined)) {
      return { id: receipt.id, name: receipt.name, effect, warning: '附件已上传，父记录回执与上传协议不一致。' };
    }
    return { id: receipt.id, name: receipt.name, effect };
  };
}
